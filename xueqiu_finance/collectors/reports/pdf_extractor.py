"""PDF年报表格提取模块

使用 pdfplumber 从年报PDF中提取表格数据，支持：
- 跨页表格自动合并（借鉴 paddleocr-table-recognition 表头相似度算法）
- 多行表头检测与合并
- 合并单元格填充
- 子表格自动拆分
- 财务报表专用提取（利润表/资产负债表/现金流量表）
- 表格完整性校验
"""

import re
import logging
from typing import Optional

import pandas as pd
import pdfplumber

from xueqiu_finance.config.pdf_config import PDFExtractionConfig

logger = logging.getLogger(__name__)

# 向后兼容别名（已废弃，请使用 PDFExtractionConfig）
# 注意: 这些在导入时求值，clear_cache() 后不会更新
HEADER_KEYWORDS = PDFExtractionConfig.get_header_keywords()
SUB_TABLE_KEYWORDS = PDFExtractionConfig.get_sub_table_keywords()
FINANCIAL_STATEMENT_KEYWORDS = PDFExtractionConfig.get_financial_statement_keywords()
PERCENTAGE_POINT_RE = re.compile(PDFExtractionConfig.get_percentage_point_pattern())


class AnnualReportExtractor:
    """年报PDF表格提取器（增强版）"""

    def __init__(self, pdf_path: str):
        self.pdf_path = pdf_path
        self._pdf = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *args):
        self.close()

    def open(self):
        self._pdf = pdfplumber.open(self.pdf_path)
        return self

    def close(self):
        if self._pdf:
            self._pdf.close()
            self._pdf = None

    @property
    def page_count(self) -> int:
        return len(self._pdf.pages) if self._pdf else 0

    # ── 表格搜索 ──

    def find_table_pages(self, keywords: list[str],
                         start_page: int = 0,
                         end_page: Optional[int] = None,
                         match_all: bool = True) -> list[int]:
        """搜索包含指定关键词的页面

        Args:
            keywords: 关键词列表
            start_page: 起始页码
            end_page: 结束页码
            match_all: True=所有关键词都必须出现(AND), False=任一关键词出现(OR)
        """
        if not self._pdf:
            raise RuntimeError("PDF未打开，请先调用 open()")

        end = end_page or self.page_count
        matched = []

        for i in range(start_page, min(end, self.page_count)):
            text = self._pdf.pages[i].extract_text() or ""
            if match_all:
                if all(kw in text for kw in keywords):
                    matched.append(i)
            else:
                if any(kw in text for kw in keywords):
                    matched.append(i)

        return matched

    def find_table_pages_fast(self, keywords: list[str],
                              start_ratio: Optional[float] = None,
                              match_all: bool = True) -> list[int]:
        """快速搜索表格页（从PDF中间开始搜索）"""
        if start_ratio is None:
            start_ratio = PDFExtractionConfig.get_threshold('search_start_ratio', 0.3)
        start = int(self.page_count * start_ratio)
        return self.find_table_pages(keywords, start_page=start, match_all=match_all)

    def find_pages_by_title(self, title: str,
                            start_page: int = 0,
                            end_page: Optional[int] = None) -> list[int]:
        """按标题搜索页面（如"合并利润表"）"""
        return self.find_table_pages([title], start_page, end_page, match_all=True)

    # ── 表格提取 ──

    def extract_tables(self, pages: list[int],
                       table_settings: Optional[dict] = None) -> dict[int, list[pd.DataFrame]]:
        """从指定页面提取表格（基础方法，不合并跨页）"""
        if not self._pdf:
            raise RuntimeError("PDF未打开")

        settings = table_settings or {}
        result = {}

        for page_num in pages:
            if page_num >= self.page_count:
                continue
            page = self._pdf.pages[page_num]
            tables = page.extract_tables(table_settings=settings)

            dfs = []
            for table in tables:
                df = self._table_to_dataframe(table)
                if df is not None and len(df) > 0:
                    # 检测并合并多行表头
                    df = self._process_header(df)
                    # 检测并拆分子表格
                    sub_dfs = self._split_sub_tables(df)
                    dfs.extend(sub_dfs)

            if dfs:
                result[page_num] = dfs

        return result

    def extract_tables_merged(self, pages: list[int],
                              table_settings: Optional[dict] = None) -> list[pd.DataFrame]:
        """提取表格并自动合并跨页表格"""
        pages = sorted(pages)
        page_tables = self.extract_tables(pages, table_settings)

        # 按页码顺序展平表格，记录每张表对应的页码
        all_tables = []
        for page_num in pages:
            if page_num in page_tables:
                for df in page_tables[page_num]:
                    all_tables.append((page_num, df))

        if not all_tables:
            return []

        merged = self._merge_cross_page_tables(all_tables)

        # 校验合并结果
        for df in merged:
            issues = self._validate_merged_table(df)
            if issues:
                logger.warning("表格校验问题: %s", issues)

        return merged

    def extract_tables_smart(self, pages: list[int],
                             table_settings: Optional[dict] = None) -> list[pd.DataFrame]:
        """智能提取表格（自动选择最佳提取策略）"""
        pages = sorted(pages)

        # 策略1：线条策略（适合有边框的表格）
        result = self.extract_tables_merged(pages, table_settings)
        if result and self._check_quality(result):
            return result

        # 策略2：文本策略（适合无边框的表格）
        text_settings = {"vertical_strategy": "text", "horizontal_strategy": "text"}
        result = self.extract_tables_merged(pages, text_settings)
        if result and self._check_quality(result):
            return result

        # 策略3：混合策略
        mixed_settings = {"vertical_strategy": "lines", "horizontal_strategy": "text"}
        result = self.extract_tables_merged(pages, mixed_settings)

        return result

    def extract_financial_statement(self, statement_type: str,
                                     years: Optional[list[int]] = None) -> Optional[pd.DataFrame]:
        """提取财务报表（利润表/资产负债表/现金流量表）

        Args:
            statement_type: 报表类型，如'合并利润表'、'合并资产负债表'
            years: 年份列表，用于定位具体年报

        Returns:
            DataFrame或None
        """
        pages = self.find_pages_by_title(statement_type)
        if not pages:
            logger.warning("未找到报表: %s", statement_type)
            return None

        # 财务报表通常列数较多，使用显式列线策略
        all_tables = []
        for page_num in pages:
            page = self._pdf.pages[page_num]

            # 尝试多种策略
            strategies = [
                # 策略1: 检测页面中的竖线位置
                self._detect_columns_from_lines(page),
                # 策略2: 文本策略
                {"vertical_strategy": "text", "horizontal_strategy": "text"},
                # 策略3: 默认线条策略
                {},
            ]

            for settings in strategies:
                if settings is None:
                    continue
                try:
                    tables = page.extract_tables(table_settings=settings)
                    for table in tables:
                        df = self._table_to_dataframe(table)
                        if df is not None and len(df) >= 3:
                            # 检查是否是目标报表
                            text = ' '.join(str(v) for v in df.iloc[0])
                            if any(kw in text for kw in ['项目', '营业收入', '资产', '现金']):
                                df = self._process_header(df)
                                all_tables.append((page_num, df))
                                break
                except Exception as e:
                    logger.debug("策略 %s 失败: %s", settings, e)
                    continue

        if not all_tables:
            return None

        # 合并跨页表格
        merged = self._merge_cross_page_tables(all_tables)
        return merged[0] if merged else None

    def _detect_columns_from_lines(self, page) -> Optional[dict]:
        """从页面线条检测列位置，生成显式列线设置"""
        lines = page.lines
        if not lines:
            return None

        # 收集竖线位置
        vertical_lines = set()
        for line in lines:
            x0, x1 = line.get('x0', 0), line.get('x1', 0)
            y0, y1 = line.get('top', 0), line.get('bottom', 0)

            # 判断是否是竖线（高度大于宽度）
            if (y1 - y0) > (x1 - x0) * 2 and (y1 - y0) > 50:
                # 取中点作为列线位置
                mid = round((x0 + x1) / 2)
                vertical_lines.add(mid)

        if len(vertical_lines) < 2:
            return None

        return {
            "vertical_strategy": "explicit",
            "explicit_vertical_lines": sorted(vertical_lines),
        }

    # ── 表格转换 ──

    def _table_to_dataframe(self, table: list) -> Optional[pd.DataFrame]:
        """将pdfplumber表格数据转为DataFrame，处理合并单元格和子表格标题"""
        if not table or len(table) < 2:
            return None

        # 检测第一行是否是子表格标题行（如"主营业务分行业情况"）
        first_row = table[0]
        first_text = ' '.join(str(v) for v in first_row if v)

        # 如果第一行是子表格标题，使用通用表头
        if self._is_raw_sub_title_row(first_row):
            # 子表格标题行作为数据的一部分，使用通用列名
            headers = [f'列{i+1}' for i in range(len(first_row))]
            data = table  # 保留所有行
        else:
            headers = first_row
            data = table[1:]

        # 填充合并单元格
        filled_data = self._fill_merged_cells(data)

        # 清理数据
        cleaned_data = []
        for row in filled_data:
            cleaned_row = [self._clean_cell(cell) for cell in row]
            if any(v for v in cleaned_row if v != ''):  # 跳过全空行
                cleaned_data.append(cleaned_row)

        if not cleaned_data:
            return None

        # 确保列数一致
        max_cols = max(len(headers), max(len(row) for row in cleaned_data))
        headers = list(headers) + [''] * (max_cols - len(headers))
        cleaned_data = [row + [''] * (max_cols - len(row)) for row in cleaned_data]

        return pd.DataFrame(cleaned_data, columns=headers)

    @staticmethod
    def _is_raw_sub_title_row(row) -> bool:
        """判断原始表格行是否是子表格标题行"""
        non_empty = [str(v).strip() for v in row if v and str(v).strip()]
        if len(non_empty) > 1:
            return False
        text = ' '.join(non_empty)
        return any(kw in text for kw in PDFExtractionConfig.get_sub_table_keywords()) and len(text) <= 25

    def _fill_merged_cells(self, data: list) -> list:
        """向下填充合并单元格"""
        if not data:
            return data

        filled = [list(row) for row in data]
        num_rows = len(filled)

        for col_idx in range(max(len(row) for row in filled)):
            last_value = None
            empty_count = 0
            for row_idx in range(num_rows):
                if col_idx >= len(filled[row_idx]):
                    continue
                cell = filled[row_idx][col_idx]
                if cell is not None and str(cell).strip():
                    last_value = cell
                    empty_count = 0
                elif last_value is not None:
                    empty_count += 1
                    if empty_count <= int(PDFExtractionConfig.get_threshold('max_empty_cells_fill', 2)):
                        filled[row_idx][col_idx] = last_value
                    else:
                        last_value = None
                        empty_count = 0

        return filled

    @staticmethod
    def _clean_cell(cell) -> str:
        """清理单元格文本"""
        if cell is None:
            return ''
        text = str(cell).strip()
        text = text.replace('\n', ' ')
        text = re.sub(r'\s+', ' ', text)
        return text

    # ── 多行表头处理 ──

    def _process_header(self, df: pd.DataFrame) -> pd.DataFrame:
        """检测并合并多行表头"""
        header_rows = self._detect_header_rows(df)
        if len(header_rows) <= 1:
            return df
        return self._merge_header_rows(df, header_rows)

    def _detect_header_rows(self, df: pd.DataFrame, max_rows: Optional[int] = None) -> list[int]:
        """检测前N行中哪些是表头行"""
        if max_rows is None:
            max_rows = int(PDFExtractionConfig.get_threshold('max_header_rows', 3))
        header_rows = []
        for i in range(min(max_rows, len(df))):
            row = df.iloc[i]
            # 跳过子标题行
            if self._is_sub_title_row(row):
                continue
            if self._is_header_row(row):
                header_rows.append(i)
            else:
                break
        return header_rows

    def _is_header_row(self, row) -> bool:
        """判断是否是表头行"""
        text = ' '.join(str(v) for v in row)
        text_no_year = re.sub(r'20\d{2}年?', '', text)
        has_kw = any(kw in text for kw in PDFExtractionConfig.get_header_keywords())
        no_decimal = not re.search(r'\d+\.\d{2,}', text_no_year)
        return has_kw and no_decimal

    def _merge_header_rows(self, df: pd.DataFrame, indices: list[int]) -> pd.DataFrame:
        """合并多行表头为单行

        同一列的多行表头文本用换行连接
        注意：处理跨列合并的情况（如"2023年"跨2列）
        """
        if len(indices) <= 1:
            return df

        merged_header = []
        num_cols = len(df.columns)

        for col_idx in range(num_cols):
            parts = []
            for row_idx in indices:
                if col_idx < len(df.iloc[row_idx]):
                    val = str(df.iloc[row_idx, col_idx]).strip()
                    if val and val != 'None' and val != '':
                        parts.append(val)
                    # 如果当前值为空，尝试从上一行获取值（处理跨列合并）
                    elif row_idx > 0 and col_idx > 0:
                        prev_val = str(df.iloc[row_idx - 1, col_idx]).strip()
                        if prev_val and prev_val != 'None' and prev_val != '':
                            parts.append(prev_val)
            merged_header.append('\n'.join(parts) if parts else '')

        new_df = df.iloc[len(indices):].copy()
        new_df.columns = merged_header
        new_df = new_df.reset_index(drop=True)
        return new_df

    # ── 子表格拆分（增强版） ──

    def _split_sub_tables(self, df: pd.DataFrame) -> list[pd.DataFrame]:
        """检测并拆分子表格

        处理场景：
        1. 一个表格区域包含"主营业务分行业"和"主营业务分品种"等多个子表格
        2. 子表格之间有标题行分隔
        3. 每个子表格有自己的表头
        """
        if len(df) < 3:
            return [df]

        # 检测子标题行位置
        sub_title_indices = []
        for i in range(len(df)):
            if self._is_sub_title_row(df.iloc[i]):
                sub_title_indices.append(i)

        if len(sub_title_indices) <= 1:
            # 只有一个子标题，检查是否是表格开头
            if len(sub_title_indices) == 1 and sub_title_indices[0] == 0:
                # 第一行是子标题，跳过它，保留表头和数据
                title = str(df.iloc[0, 0]).strip() if len(df.columns) > 0 else ''
                if len(df) > 1 and self._is_header_row(df.iloc[1]):
                    return [self._merge_sub_title_with_header(df, title)]
                else:
                    return [df.iloc[1:].reset_index(drop=True)]
            return [df]

        # 按子标题行拆分
        result = []
        for idx, start in enumerate(sub_title_indices):
            title = str(df.iloc[start, 0]).strip() if len(df.columns) > 0 else ''
            end = sub_title_indices[idx + 1] if idx + 1 < len(sub_title_indices) else len(df)

            sub_df = df.iloc[start:end].copy()
            sub_df = sub_df.reset_index(drop=True)

            if len(sub_df) > 1:
                if self._is_header_row(sub_df.iloc[1]):
                    sub_df = self._merge_sub_title_with_header(sub_df, title)
                else:
                    sub_df = sub_df.iloc[1:].reset_index(drop=True)

            if len(sub_df) > 0:
                result.append(sub_df)

        return result if result else [df]

    def _is_sub_title_row(self, row) -> bool:
        """判断DataFrame行是否是子标题行

        特征：
        1. 第一列包含子表格关键词（如"主营业务分行业"）
        2. 第一列文本较短（通常<=20字）
        3. 第一列不含数字数据
        4. 其他列可能因合并单元格填充而有数据
        """
        if len(row) == 0:
            return False

        # 主要检查第一列
        first_col = str(row.iloc[0]).strip() if row.iloc[0] is not None else ''

        # 必须包含子表格关键词
        has_keyword = any(kw in first_col for kw in PDFExtractionConfig.get_sub_table_keywords())
        if not has_keyword:
            return False

        # 文本长度适中
        if len(first_col) > 20 or len(first_col) == 0:
            return False

        # 不含数字（排除数据行）
        if re.search(r'[\d,]+\.?\d{2,}', first_col):
            return False

        return True

    def _merge_sub_title_with_header(self, df: pd.DataFrame, title: str) -> pd.DataFrame:
        """将子标题行与表头行合并"""
        if len(df) < 2:
            return df

        header_row = df.iloc[1]

        merged_header = []
        for i in range(len(df.columns)):
            head_val = str(header_row.iloc[i]).strip() if i < len(header_row) else ''
            merged_header.append(head_val if head_val else '')

        new_df = df.iloc[2:].copy()
        new_df.columns = merged_header
        new_df = new_df.reset_index(drop=True)
        return new_df

    # ── 跨页合并 ──

    @staticmethod
    def _align_for_concat(prev_df: pd.DataFrame, curr_df: pd.DataFrame) -> pd.DataFrame:
        """对齐两个DataFrame的列，使其可以concat"""
        prev_cols = len(prev_df.columns)
        curr_cols = len(curr_df.columns)
        max_cols = max(prev_cols, curr_cols)

        def _normalize(df, n_cols):
            if len(df.columns) == n_cols:
                return df
            if len(df.columns) < n_cols:
                extra = pd.DataFrame('', index=df.index, columns=[''] * (n_cols - len(df.columns)))
                return pd.concat([df.reset_index(drop=True), extra], axis=1)
            return df.iloc[:, :n_cols]

        prev = _normalize(prev_df, max_cols)
        curr = _normalize(curr_df, max_cols)

        curr.columns = prev.columns
        return curr

    def _merge_cross_page_tables(self, tables: list[tuple[int, pd.DataFrame]]) -> list[pd.DataFrame]:
        """合并跨页表格"""
        if not tables:
            return []

        merged = []
        current_page, current_df = tables[0]

        for i in range(1, len(tables)):
            next_page, next_df = tables[i]

            if self._should_merge(current_page, current_df, next_page, next_df):
                next_data = self._strip_duplicate_header(current_df, next_df)
                next_data = self._align_for_concat(current_df, next_data)
                current_df = pd.concat([current_df, next_data], ignore_index=True)
                logger.debug("合并: 第%d页 + 第%d页", current_page, next_page)
            else:
                merged.append(current_df)
                current_page, current_df = next_page, next_df

        merged.append(current_df)
        return merged

    def _should_merge(self, prev_page: int, prev_df: pd.DataFrame,
                      curr_page: int, curr_df: pd.DataFrame) -> bool:
        """判断两个表格是否应该合并"""
        # 条件1：必须相邻页
        if curr_page - prev_page > 1:
            return False

        # 条件2：列数必须相同或接近
        if abs(len(prev_df.columns) - len(curr_df.columns)) > 1:
            return False

        # 条件3：否定条件 — 前表已完整且后表是新表
        if self._is_table_complete(prev_df) and self._is_new_table_start(curr_df):
            return False

        # 条件4【新增】：后表首行是子标题行 → 新子表格，不合并
        if len(curr_df) > 0 and self._is_sub_title_row(curr_df.iloc[0]):
            return False

        # 条件5：表头相似度（核心判断）
        prev_header = self._normalize_row(prev_df.columns)
        curr_first_row = self._normalize_row(curr_df.iloc[0])
        similarity = self._calc_header_similarity(prev_header, curr_first_row)

        if similarity >= PDFExtractionConfig.get_threshold('header_similarity', 0.85):
            return True

        # 条件6：首行不是表头行 → 续表数据
        if not self._is_header_row(curr_df.iloc[0]):
            return True

        return False

    @staticmethod
    def _normalize_row(row) -> list[str]:
        """规范化行数据：去空白、去换行、小写"""
        return [re.sub(r'\s+', '', str(c)).replace('\n', '').strip().lower()
                for c in row]

    @staticmethod
    def _calc_header_similarity(row1: list[str], row2: list[str]) -> float:
        """计算两行的表头相似度（逐列精确匹配）"""
        max_len = max(len(row1), len(row2))
        if max_len == 0:
            return 1.0
        matches = sum(1 for a, b in zip(row1, row2) if a == b)
        return matches / max_len

    def _strip_duplicate_header(self, prev_df: pd.DataFrame,
                                curr_df: pd.DataFrame) -> pd.DataFrame:
        """去掉续表中重复的表头行"""
        prev_header = self._normalize_row(prev_df.columns)
        curr_first = self._normalize_row(curr_df.iloc[0])
        similarity = self._calc_header_similarity(prev_header, curr_first)

        if similarity >= PDFExtractionConfig.get_threshold('header_similarity', 0.85):
            return curr_df.iloc[1:].reset_index(drop=True)
        return curr_df

    @staticmethod
    def _is_table_complete(df: pd.DataFrame) -> bool:
        """判断表格是否已完整（末行为合计/小计）"""
        if len(df) == 0:
            return False
        last_row = df.iloc[-1]
        last_text = ' '.join(str(v) for v in last_row)
        complete_keywords = PDFExtractionConfig.get_table_complete_keywords()
        return any(kw in last_text for kw in complete_keywords)

    @staticmethod
    def _is_new_table_start(df: pd.DataFrame) -> bool:
        """判断是否是新表格的开始"""
        if len(df) == 0:
            return False
        first_row = df.iloc[0]
        first_text = ' '.join(str(v) for v in first_row)
        start_keywords = PDFExtractionConfig.get_new_table_start_keywords()
        return any(kw in first_text for kw in start_keywords)

    # ── 校验 ──

    def _validate_merged_table(self, df: pd.DataFrame) -> list[str]:
        """校验合并后表格的完整性"""
        issues = []

        if len(df) <= 1:
            return issues

        # 检查内部重复表头行
        if len(df) > 2:
            first_row = self._normalize_row(df.iloc[0])
            for i in range(2, min(5, len(df))):
                row = self._normalize_row(df.iloc[i])
                sim = self._calc_header_similarity(first_row, row)
                if sim >= PDFExtractionConfig.get_threshold('duplicate_header_similarity', 0.9):
                    issues.append(f'第{i+1}行疑似重复表头(相似度{sim:.0%})')
                    break

        # 检查列数一致性
        col_count = len(df.columns)
        for i in range(min(5, len(df))):
            row = df.iloc[i]
            non_empty = sum(1 for v in row if str(v).strip())
            if non_empty > col_count:
                issues.append(f'第{i+1}行数据列数({non_empty})超出表头列数({col_count})')
                break

        return issues

    # ── 质量评估 ──

    @staticmethod
    def _check_quality(tables: list[pd.DataFrame]) -> bool:
        """评估提取结果质量"""
        for df in tables:
            if len(df) >= 3 and len(df.columns) >= 3:
                return True
        return False

    # ── 便捷方法 ──

    def extract_by_keywords(self, keywords: list[str],
                            table_settings: Optional[dict] = None,
                            start_ratio: Optional[float] = None,
                            match_all: bool = True) -> list[pd.DataFrame]:
        """按关键词搜索并提取表格（最常用的高层接口）"""
        if start_ratio is None:
            start_ratio = PDFExtractionConfig.get_threshold('search_start_ratio', 0.3)
        pages = self.find_table_pages_fast(keywords, start_ratio, match_all)
        if not pages:
            logger.info("未找到包含关键词 %s 的页面", keywords)
            return []

        logger.info("在 %d 个页面找到关键词 %s", len(pages), keywords)
        return self.extract_tables_smart(pages, table_settings)

    def extract_main_business_tables(self) -> list[pd.DataFrame]:
        """提取主营业务相关表格（分行业/分品种/分地区/分销售模式）"""
        # 搜索包含"主营业务"的页面
        pages = self.find_table_pages(['主营业务'], match_all=False)
        if not pages:
            return []

        # 提取并拆分子表格
        all_tables = []
        for page_num in pages:
            page_tables = self.extract_tables([page_num])
            if page_num in page_tables:
                all_tables.extend(page_tables[page_num])

        return all_tables

    def to_excel(self, tables: list[pd.DataFrame], output_path: str,
                 sheet_prefix: str = "表格") -> None:
        """将提取的表格保存为Excel"""
        with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
            for i, df in enumerate(tables, 1):
                sheet_name = f"{sheet_prefix}{i}"
                if len(sheet_name) > 31:
                    sheet_name = f"T{i}"
                df.to_excel(writer, sheet_name=sheet_name, index=False)
        logger.info("已保存 %d 个表格到 %s", len(tables), output_path)


# ── 表格数据解析器（增强版） ──

class TableDataParser:
    """表格数据解析器

    从DataFrame中提取结构化数据，处理：
    - 年份列识别（含调整后/调整前）
    - 单位提取（千元、元/吨、%）
    - 百分点描述解析（"下降X.XX个百分点"）
    - 数值标准化
    """

    # 年份正则
    YEAR_RE = re.compile(r'(20\d{2})')
    # 单位正则
    UNIT_RE = re.compile(r'\(([^)]+)\)')
    # 百分点描述（从配置加载，导入时求值，clear_cache() 后不会更新）
    PP_RE = re.compile(PDFExtractionConfig.get_percentage_point_pattern())

    def __init__(self, df: pd.DataFrame):
        self.df = df
        self.columns = list(df.columns)
        self.year_map = self._build_year_map()
        self.unit_map = self._build_unit_map()

    def _build_year_map(self) -> dict[int, dict]:
        """构建年份列映射"""
        year_map = {}
        for i, col in enumerate(self.columns):
            col_str = str(col).replace('\n', ' ')
            match = self.YEAR_RE.search(col_str)
            if match:
                year = int(match.group(1))
                # 判断是否调整前
                is_adjusted = '调整前' not in col_str
                year_map[i] = {
                    'year': year,
                    'adjusted': is_adjusted,
                    'raw': col_str,
                }
        return year_map

    def _build_unit_map(self) -> dict[int, str]:
        """构建单位映射"""
        unit_map = {}
        for i, col in enumerate(self.columns):
            col_str = str(col)
            # 从括号中提取单位
            match = self.UNIT_RE.search(col_str)
            if match:
                unit_map[i] = match.group(1)
            # 检测百分点列
            elif '百分点' in col_str:
                unit_map[i] = '个百分点'
            # 检测百分比列
            elif '%' in col_str or '百分比' in col_str:
                unit_map[i] = '%'
        return unit_map

    @staticmethod
    def parse_number(text: str) -> Optional[float]:
        """解析数字，处理各种格式"""
        if not text or text.strip() in ('', '—', '-', 'None', 'nan'):
            return None

        text = text.strip()

        # 处理"上升/下降X.XX个百分点"
        pp_match = TableDataParser.PP_RE.match(text)
        if pp_match:
            val = float(pp_match.group(2))
            return -val if pp_match.group(1) == '下降' else val

        # 处理普通数字
        text = text.replace(',', '').replace('%', '').strip()
        try:
            return float(text)
        except ValueError:
            return None

    def extract_indicator(self, indicator_name: str) -> dict[int, float]:
        """提取指定指标的数据"""
        result = {}
        for _, row in self.df.iterrows():
            first_col = str(row.iloc[0]).strip()
            if indicator_name not in first_col:
                continue

            for col_idx, meta in self.year_map.items():
                if col_idx < len(row):
                    val = self.parse_number(str(row.iloc[col_idx]))
                    if val is not None:
                        year = meta['year']
                        # 如果有调整前/调整后，用年份+类型作为key
                        if not meta['adjusted']:
                            year = f"{year}_调整前"
                        result[year] = val

        return result

    def extract_all_indicators(self) -> dict[str, dict]:
        """提取所有指标的数据"""
        result = {}
        for _, row in self.df.iterrows():
            indicator = str(row.iloc[0]).strip()
            if not indicator or len(indicator) > 30:
                continue
            if indicator in ('项目', '合计', '小计', ''):
                continue

            values = {}
            for col_idx, meta in self.year_map.items():
                if col_idx < len(row):
                    val = self.parse_number(str(row.iloc[col_idx]))
                    if val is not None:
                        year = meta['year']
                        if not meta['adjusted']:
                            year = f"{year}_调整前"
                        values[year] = val

            if values:
                result[indicator] = values

        return result

    def get_column_info(self, col_idx: int) -> dict:
        """获取列的详细信息"""
        if col_idx >= len(self.columns):
            return {}

        col_name = str(self.columns[col_idx])
        info = {
            'name': col_name,
            'unit': self.unit_map.get(col_idx),
        }

        if col_idx in self.year_map:
            info.update(self.year_map[col_idx])

        return info


# ── 使用示例 ──

if __name__ == '__main__':
    # 示例：解析数字
    parser = TableDataParser(pd.DataFrame())
    test_cases = [
        '246,189,200',
        '-105,245',
        '下降3.90个百分点',
        '上升0.76个百分点',
        '—',
    ]
    print("数字解析测试:")
    for case in test_cases:
        print(f"  '{case}' → {parser.parse_number(case)}")
