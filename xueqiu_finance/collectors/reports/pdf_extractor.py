"""PDF年报表格提取模块

使用 pdfplumber 从年报PDF中提取表格数据，支持：
- 跨页表格自动合并（借鉴 paddleocr-table-recognition 表头相似度算法）
- 多行表头检测与合并
- 合并单元格填充
- 子表格自动拆分
- 财务报表专用提取（利润表/资产负债表/现金流量表）
- word坐标法提取（不依赖边框线，解决无边框表格缺列问题）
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

    def find_statement_pages(self, statement_type: str,
                              start_page: int = 0,
                              end_page: Optional[int] = None,
                              max_continuation: int = 5) -> list[int]:
        """智能搜索财务报表页面（解决页面定位错误+续表遗漏）

        改进：
        1. 数据验证：候选页面必须包含"项目"/"附注"等表头关键词
        2. 排除审计报告：排除含"审计报告"/"我们审计了"等关键词的页面
        3. 续表扩展：找到标题页后，向后扩展搜索直到表格结束

        Args:
            statement_type: 报表标题，如'合并利润表'
            start_page: 起始页码
            end_page: 结束页码
            max_continuation: 最大续表扩展页数

        Returns:
            页码列表（含标题页+续表页）
        """
        if not self._pdf:
            raise RuntimeError("PDF未打开，请先调用 open()")

        end = end_page or self.page_count

        # Step 1: 搜索包含标题的候选页面
        candidates = self.find_table_pages([statement_type], start_page, end, match_all=True)

        if not candidates:
            return []

        # Step 2: 数据验证 — 排除非报表页面
        # 审计报告特征词（这些页面只有文字引用，没有数据表）
        audit_kw = ['审计报告', '我们审计了', '注册会计师', '审计意见']
        # 表头特征词（真正的报表页面应有这些）
        header_kw = ['项目', '附注']

        valid_pages = []
        for page_num in candidates:
            if page_num >= self.page_count:
                continue
            text = self._pdf.pages[page_num].extract_text() or ''

            # 排除审计报告页面
            if any(kw in text for kw in audit_kw):
                logger.debug("排除审计报告页面: %d", page_num)
                continue

            # 检查是否有表头特征（"项目"或"附注"）
            if any(kw in text for kw in header_kw):
                valid_pages.append(page_num)
            else:
                # 可能是续表页（只有数据没有表头），也保留
                # 但如果是第一个候选页且无表头，可能定位错误
                logger.debug("候选页无表头特征: %d", page_num)
                # 检查是否有数值数据（至少3个千分位数字）
                if len(re.findall(r'[\d,]+\.\d{2}', text)) >= 3:
                    valid_pages.append(page_num)

        if not valid_pages:
            # 回退：使用原始候选页
            valid_pages = candidates

        # Step 3: 续表扩展 — 从最后一个有效页向后搜索
        # 续表页面特征：不含完整标题但含同类数据
        last_page = valid_pages[-1]
        continuation_pages = []

        # 提取报表类型关键词（如"资产负债表"从"合并资产负债表"中提取）
        short_title = statement_type.replace('合并', '').replace('母公司', '')

        for offset in range(1, max_continuation + 1):
            next_page = last_page + offset
            if next_page >= end or next_page >= self.page_count:
                break

            text = self._pdf.pages[next_page].extract_text() or ''

            # 续表标记：含"续"/"（续）"/"续表"
            is_continuation = bool(re.search(r'续[表）)]|（续）|\(续\)', text))

            # 含同类报表关键词（如"资产负债表(续)"）
            has_similar_title = short_title in text

            # 有数据特征（"项目"或数值数据）
            has_data = '项目' in text or len(re.findall(r'[\d,]+\.\d{2}', text)) >= 3

            # 遇到其他报表标题 → 停止扩展
            other_statements = ['合并利润表', '合并资产负债表', '合并现金流量表',
                                '母公司利润表', '母公司资产负债表', '母公司现金流量表',
                                '所有者权益变动表', '股东权益变动表']
            is_other_statement = any(kw in text for kw in other_statements
                                     if kw != statement_type)

            if is_other_statement:
                break

            if is_continuation or (has_similar_title and has_data) or has_data:
                continuation_pages.append(next_page)
                last_page = next_page  # 继续从这页往后找
            elif not has_data:
                # 无数据页面 → 可能是空页或非报表页，停止
                break

        result = valid_pages + continuation_pages
        if continuation_pages:
            logger.debug("续表扩展: %s 页面 %s → %s",
                         statement_type, valid_pages, result)

        return result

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
        """智能提取表格（自动选择最佳提取策略）

        策略优先级:
        1. 线条策略（适合有边框的表格）
        2. 文本策略（适合无边框的表格）
        3. 混合策略
        4. word坐标法（解决无边框表格缺列问题）

        在所有策略中，选择列数最多（质量最好）的结果返回。
        """
        pages = sorted(pages)
        candidates = []

        # 策略1：线条策略
        result = self.extract_tables_merged(pages, table_settings)
        if result and self._check_quality(result):
            max_cols = max(len(df.columns) for df in result)
            candidates.append(('lines', result, max_cols))

        # 策略2：文本策略
        text_settings = {"vertical_strategy": "text", "horizontal_strategy": "text"}
        result = self.extract_tables_merged(pages, text_settings)
        if result and self._check_quality(result):
            max_cols = max(len(df.columns) for df in result)
            candidates.append(('text', result, max_cols))

        # 策略3：混合策略
        mixed_settings = {"vertical_strategy": "lines", "horizontal_strategy": "text"}
        result = self.extract_tables_merged(pages, mixed_settings)
        if result and self._check_quality(result):
            max_cols = max(len(df.columns) for df in result)
            candidates.append(('mixed', result, max_cols))

        # 策略4：word坐标法
        word_result = self.extract_tables_by_words(pages)
        if word_result and self._check_quality(word_result):
            max_cols = max(len(df.columns) for df in word_result)
            candidates.append(('word_coord', word_result, max_cols))

        if not candidates:
            # 没有高质量结果，返回第一个有结果的策略
            if result:
                return result
            return word_result if word_result else []

        # 选择列数最多的策略结果
        best = max(candidates, key=lambda x: x[2])
        return best[1]

    def extract_financial_statement(self, statement_type: str,
                                     years: Optional[list[int]] = None) -> Optional[pd.DataFrame]:
        """提取财务报表（利润表/资产负债表/现金流量表）

        优先使用word坐标法（不依赖边框线），回退到传统策略。

        Args:
            statement_type: 报表类型，如'合并利润表'、'合并资产负债表'
            years: 年份列表，用于定位具体年报

        Returns:
            DataFrame或None
        """
        pages = self.find_statement_pages(statement_type)
        if not pages:
            logger.warning("未找到报表: %s", statement_type)
            return None

        wc = PDFExtractionConfig.get_word_coord_config()
        min_cols = wc.get('min_cols_financial', 4)

        # 策略1: word坐标法（不依赖边框线，解决财务报表缺列问题）
        word_tables = self.extract_tables_by_words(pages)
        if word_tables:
            # 选择最佳表格：优先列数>=min_cols，然后选行数最多的
            valid_tables = [df for df in word_tables if len(df.columns) >= min_cols]
            if valid_tables:
                best = max(valid_tables, key=lambda df: len(df))
                logger.info("word坐标法提取%s成功: %d列%d行",
                            statement_type, len(best.columns), len(best))
                return best

        # 策略2: 传统pdfplumber多策略
        all_tables = []
        for page_num in pages:
            page = self._pdf.pages[page_num]

            strategies = [
                self._detect_columns_from_lines(page),
                {"vertical_strategy": "text", "horizontal_strategy": "text"},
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
                            text = ' '.join(str(v) for v in df.iloc[0])
                            if any(kw in text for kw in ['项目', '营业收入', '资产', '现金']):
                                df = self._process_header(df)
                                all_tables.append((page_num, df))
                                break
                except Exception as e:
                    logger.debug("策略 %s 失败: %s", settings, e)
                    continue

        if not all_tables:
            # 如果word坐标法有结果但列数不足，仍然返回（比没有好）
            if word_tables:
                best_word = max(word_tables, key=lambda df: len(df.columns))
                return best_word
            return None

        # 合并跨页表格
        merged = self._merge_cross_page_tables(all_tables)
        result = merged[0] if merged else None

        # 检查列数，如果不足则尝试回退到word坐标法的结果
        if result is not None and len(result.columns) < min_cols and word_tables:
            word_best = max(word_tables, key=lambda df: len(df.columns))
            if len(word_best.columns) > len(result.columns):
                logger.info("传统策略列数不足(%d)，回退word坐标法(%d列)",
                            len(result.columns), len(word_best.columns))
                return word_best

        return result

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
        """清理单元格文本

        处理：
        - None → 空字符串
        - 去除多余空格和换行
        - 修复数字中的空格（如"2 ,849,534,873" → "2,849,534,873"）
        - 修复数字中"1 0"这样的断行（如"1 0,744,517,436" → "10,744,517,436"）
        """
        if cell is None:
            return ''
        text = str(cell).strip()
        text = text.replace('\n', ' ')
        text = re.sub(r'\s+', ' ', text)

        # 修复数字中的空格：匹配"数字 空格 数字"模式（千分位断行）
        # 如 "2 ,849,534,873" → "2,849,534,873"
        # 如 "1 0,744,517,436" → "10,744,517,436"
        # 如 "1 0 ,427,551,650" → "10,427,551,650"
        text = re.sub(r'(\d)\s+(,\d)', r'\1\2', text)  # "2 ," → "2,"
        text = re.sub(r'(\d)\s+(\d)', r'\1\2', text)    # "1 0" → "10"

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
        def _is_bracket_modifier(text):
            """Check if text starts with a bracket modifier like '(损失以'"""
            if not text:
                return False
            first = text[0]
            if first not in '(()（）':  # half-width and full-width brackets
                return False
            return '损失以' in text or '收益以' in text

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
        """对齐两个DataFrame的列，使其可以concat

        使用位置索引对齐，避免因列名重复导致 InvalidIndexError。
        """
        prev_cols = len(prev_df.columns)
        curr_cols = len(curr_df.columns)
        max_cols = max(prev_cols, curr_cols)

        def _normalize(df, n_cols):
            if len(df.columns) == n_cols:
                return df
            if len(df.columns) < n_cols:
                extra = pd.DataFrame('', index=df.index, columns=range(len(df.columns), n_cols))
                result = pd.concat([df.reset_index(drop=True), extra], axis=1)
                result.columns = range(n_cols)  # 用整数位置索引，避免列名重复
                return result
            result = df.iloc[:, :n_cols]
            result.columns = range(n_cols)  # 用整数位置索引
            return result

        prev = _normalize(prev_df, max_cols)
        curr = _normalize(curr_df, max_cols)

        # 对齐后恢复 prev 的列名（用整数索引避免列名重复问题）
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
                # 确保列名唯一，避免 InvalidIndexError
                # 统一用整数位置索引做 concat，再恢复列名
                orig_cols = list(current_df.columns)
                n_cols = len(orig_cols)
                current_df.columns = range(n_cols)
                next_data.columns = range(len(next_data.columns))
                current_df = pd.concat([current_df, next_data], ignore_index=True)
                # 恢复列名（concat后列数可能变化，取前n_cols列名）
                current_df.columns = list(orig_cols) + list(current_df.columns[n_cols:])
                logger.debug("合并: 第%d页 + 第%d页", current_page, next_page)
            else:
                merged.append(current_df)
                current_page, current_df = next_page, next_df

        merged.append(current_df)
        return merged

    def _merge_statement_pages(self, tables: list[tuple[int, pd.DataFrame]]) -> list[pd.DataFrame]:
        """基于内容连续性合并报表跨页（不按列数分组）

        与 _merge_cross_page_tables 不同，此方法：
        1. 不按列数分组 — 允许不同列数的续表合并
        2. 列数差异≤2时仍可合并
        3. 合并时清理列名中的页眉污染

        Args:
            tables: (页码, DataFrame) 列表，按页码排序

        Returns:
            合并后的DataFrame列表
        """
        if not tables:
            return []

        # 按页码排序
        tables = sorted(tables, key=lambda t: (t[0], len(t[1])))

        merged = []
        current_page, current_df = tables[0]

        # 清理当前表列名中的页眉污染
        current_df = self._clean_column_names(current_df)

        for i in range(1, len(tables)):
            next_page, next_df = tables[i]
            next_df = self._clean_column_names(next_df)

            col_diff = abs(len(current_df.columns) - len(next_df.columns))

            # 判断是否应该合并
            should_merge = False

            # 条件1: 页码相邻或接近（允许1页间隔）
            if next_page - current_page > 2:
                should_merge = False
            elif col_diff <= 2:
                # 条件2: 列数差异≤2
                # 判断后表是否是续表
                if len(next_df) > 0:
                    first_row_text = ' '.join(str(v) for v in next_df.iloc[0])

                    # 检查列名是否完全相同（同报表跨页的强信号）
                    same_columns = (list(current_df.columns) == list(next_df.columns)
                                    and col_diff == 0)

                    # 后表首行是重复表头（与前一表表头相似） → 剔除表头后合并
                    prev_header = self._normalize_row(current_df.columns)
                    curr_first = self._normalize_row(next_df.iloc[0])
                    similarity = self._calc_header_similarity(prev_header, curr_first)

                    if similarity >= 0.7:
                        should_merge = True
                    elif not self._is_header_row(next_df.iloc[0]):
                        # 后表首行不是表头 → 是续表数据，合并
                        should_merge = True
                    elif '续' in first_row_text or '（续）' in first_row_text or '(续)' in first_row_text:
                        # 续表标记 → 合并
                        should_merge = True
                    elif same_columns:
                        # 列名完全相同且页码相邻 → 大概率是同一报表跨页，合并
                        # （如资产负债表：资产页+负债页，列名相同）
                        should_merge = True
                    # 否否条件：前表已完整且后表是新表
                    elif self._is_table_complete(current_df) and self._is_new_table_start(next_df):
                        should_merge = False

            if should_merge:
                # 合并：对齐列名后concat
                if col_diff > 0:
                    next_data = self._align_for_concat(current_df, next_df)
                else:
                    next_data = self._strip_duplicate_header(current_df, next_df)

                # 用整数位置索引做 concat
                orig_cols = list(current_df.columns)
                n_cols = len(orig_cols)
                current_df.columns = range(n_cols)
                next_data.columns = range(len(next_data.columns))
                current_df = pd.concat([current_df, next_data], ignore_index=True)
                # 恢复列名
                extra_cols = len(current_df.columns) - n_cols
                if extra_cols > 0:
                    current_df.columns = list(orig_cols) + [f'列{j+1}' for j in range(n_cols, n_cols + extra_cols)]
                else:
                    current_df.columns = orig_cols
                logger.debug("报表合并: 第%d页 + 第%d页 (%d列→%d列)",
                             current_page, next_page, n_cols, len(current_df.columns))
            else:
                merged.append(current_df)
                current_page, current_df = next_page, next_df

        merged.append(current_df)
        return merged

    @staticmethod
    def _clean_column_names(df: pd.DataFrame) -> pd.DataFrame:
        """清理DataFrame列名中的页眉污染

        将列名中的报表标题、日期、单位等页眉内容移除，
        只保留真正的列名（项目、附注、年份等）。

        Args:
            df: 原始DataFrame

        Returns:
            清理后的DataFrame
        """
        if len(df.columns) == 0:
            return df

        cleaned_cols = []
        for col in df.columns:
            col_str = str(col).strip()
            # 移除报表标题（如"合并资产负债表"）
            for kw in PDFExtractionConfig.get_financial_statement_keywords():
                if kw in col_str:
                    col_str = col_str.replace(kw, '').strip()
            # 移除"所有者权益变动表"等
            for kw in ['所有者权益变动表', '股东权益变动表']:
                if kw in col_str:
                    col_str = col_str.replace(kw, '').strip()
            # 移除章节标题（如"第八章 财务报告"）
            col_str = re.sub(r'第[一二三四五六七八九十百]+章\s*\S*', '', col_str).strip()
            # 移除"金额单位"/"人民币"等
            col_str = re.sub(r'金额单位[：:]?\s*人民币\S*', '', col_str).strip()
            # 移除纯数字（页码）
            if re.match(r'^\d{1,3}$', col_str):
                col_str = ''
            # 日期列名（如"2024年12月31日"、"2024年"）是有效列名，不再删除
            # 注意：_clean_financial_columns 已负责正确处理列名，此处只清理混入的页眉
            # "年度"和"2024年度"也是有效列名，不再删除
            cleaned_cols.append(col_str)

        df.columns = cleaned_cols
        return df

    def _should_merge(self, prev_page: int, prev_df: pd.DataFrame,
                      curr_page: int, curr_df: pd.DataFrame) -> bool:
        """判断两个表格是否应该合并"""
        # 条件1：必须相邻页
        if curr_page - prev_page > 1:
            return False

        # 条件2：列数必须相同或接近（允许±2差异，财务报表续表可能有列数差异）
        if abs(len(prev_df.columns) - len(curr_df.columns)) > 2:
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

    # ── word坐标法提取 ──

    def extract_tables_by_words(self, pages: list[int],
                                 col_thresholds: Optional[list[float]] = None) -> list[pd.DataFrame]:
        """使用word坐标法从指定页面提取表格

        基于pdfplumber extract_words()的坐标信息，按y分行、按x分列，
        不依赖边框线。适用于财务报表等无边框表格。

        当提取多页时，自动统一列边界：使用第一页检测到的列边界
        作为所有页面的列边界参考，确保跨页列对齐。

        Args:
            pages: 页码列表（0-based）
            col_thresholds: 列分界x坐标列表，None则自动检测

        Returns:
            DataFrame列表（已合并跨页表格）
        """
        pages = sorted(pages)
        all_tables = []

        # 多页提取时，先检测第一页的列边界，后续页复用
        # 这确保跨页列结构一致，避免列错位
        unified_col_thresholds = col_thresholds
        if unified_col_thresholds is None and len(pages) > 1:
            for page_num in pages:
                if page_num >= self.page_count:
                    continue
                page = self._pdf.pages[page_num]
                # 先用第一页检测列边界
                unified_col_thresholds = self._detect_page_col_thresholds(page)
                if unified_col_thresholds:
                    logger.debug("多页统一列边界(基于第%d页): %s",
                                 page_num, [round(t, 1) for t in unified_col_thresholds])
                    break

        for page_num in pages:
            if page_num >= self.page_count:
                continue
            page = self._pdf.pages[page_num]
            rows = self._extract_table_by_words(page, unified_col_thresholds)

            if not rows:
                continue

            # 转为DataFrame
            df = self._rows_to_dataframe(rows, page_num)
            if df is not None and len(df) > 0:
                all_tables.append((page_num, df))

        if not all_tables:
            return []

        # 智能合并跨页表格（不再按列数分组）
        merged = self._merge_statement_pages(all_tables)

        # 按页码排序
        return merged

    def _detect_page_col_thresholds(self, page) -> Optional[list[float]]:
        """检测单页的列边界（辅助方法，用于多页统一列边界）

        Args:
            page: pdfplumber页面对象

        Returns:
            列边界列表或None
        """
        wc = PDFExtractionConfig.get_word_coord_config()

        words = page.extract_words(
            x_tolerance=wc.get('word_merge_x_tolerance',
                               wc.get('x_tolerance', 3)),
            y_tolerance=wc.get('word_merge_y_tolerance',
                               wc.get('x_tolerance', 3)),
        )
        if not words:
            return None

        filtered = self._filter_header_footer(words, page)
        if not filtered:
            return None

        filtered_sorted = sorted(filtered, key=lambda w: (w['top'], w['x0']))
        y_tol = wc.get('row_group_y_tolerance',
                        wc.get('y_tolerance', 5))
        rows_raw = self._group_words_by_y(filtered_sorted, y_tol)
        if not rows_raw:
            return None

        return self._detect_column_boundaries(
            rows_raw,
            min_gap_ratio=wc.get('min_gap_ratio', 0.02),
            cluster_tolerance=wc.get('cluster_tolerance', 15),
            min_cluster_ratio=wc.get('min_cluster_ratio', 0.15),
        )

    def _extract_table_by_words(self, page,
                                 col_thresholds: Optional[list[float]] = None) -> list[list[str]]:
        """基于word位置提取单页表格（核心方法）

        流程:
        1. extract_words() 获取文字坐标
        2. 过滤页眉页脚
        3. 按y分行
        4. 检测列边界（自动或手动）
        5. 按列阈值分配word
        6. 后处理：续行合并、多行表头、末行脚注过滤

        Args:
            page: pdfplumber页面对象
            col_thresholds: 列分界阈值，None则自动检测

        Returns:
            二维字符串列表
        """
        wc = PDFExtractionConfig.get_word_coord_config()

        words = page.extract_words(
            x_tolerance=wc.get('word_merge_x_tolerance',
                               wc.get('x_tolerance', 3)),
            y_tolerance=wc.get('word_merge_y_tolerance',
                               wc.get('x_tolerance', 3)),
        )
        if not words:
            return []

        # 过滤页眉页脚
        filtered = self._filter_header_footer(words, page)
        if not filtered:
            return []

        # 按y分行（先排序确保正确性）
        filtered_sorted = sorted(filtered, key=lambda w: (w['top'], w['x0']))
        y_tol = wc.get('row_group_y_tolerance',
                        wc.get('y_tolerance', 5))
        rows_raw = self._group_words_by_y(filtered_sorted, y_tol)
        if not rows_raw:
            return []

        # 检测列边界
        if col_thresholds is None:
            col_thresholds = self._detect_column_boundaries(
                rows_raw,
                min_gap_ratio=wc.get('min_gap_ratio', 0.02),
                cluster_tolerance=wc.get('cluster_tolerance', 15),
                min_cluster_ratio=wc.get('min_cluster_ratio', 0.15),
            )

        if not col_thresholds:
            # 无法检测列边界，按word顺序拼接每行
            logger.debug("word坐标法: 无法检测列边界，按行拼接")
            return [[w['text'] for w in row] for row in rows_raw]

        # 按列阈值分配word
        num_cols = len(col_thresholds) + 1
        rows = []
        for row_words in rows_raw:
            col_words = [[] for _ in range(num_cols)]
            for w in row_words:
                col_idx = self._assign_to_column(w, col_thresholds)
                col_words[col_idx].append(w['text'])
            row_data = [' '.join(col_words[i]).strip() for i in range(num_cols)]
            rows.append(row_data)

        # 预处理1：清理单元格文本（数字断行修复等）
        # 在续行合并之前清理，避免数字中间的空格影响合并判断
        rows = [[AnnualReportExtractor._clean_cell(cell) for cell in row] for row in rows]

        # 预处理2：识别并合并同行内的括号修饰语
        # PDF排版中 "(损失以"－"号填列)" 和项目名在同一行但x坐标重叠
        # 导致word坐标法把它们分配到同一个列，形成 "(损失以 公允价值变动收益" 这样的混合文本
        rows = AnnualReportExtractor._merge_bracket_modifiers(rows)

        # 后处理
        rows = self._merge_continuation_rows(rows)
        rows = self._filter_footer_rows(rows)

        logger.debug("word坐标法: %d行 x %d列, 列边界=%s",
                     len(rows), num_cols,
                     [round(t, 1) for t in col_thresholds])

        return rows

    @staticmethod
    def _filter_header_footer(words: list, page) -> list:
        """过滤页眉页脚文字

        页眉特征：页面顶部区域，含公司名、报表名、日期等
        页脚特征：页面底部区域，含页码、"刊载于..."等

        Args:
            words: extract_words() 返回的文字列表
            page: pdfplumber页面对象

        Returns:
            过滤后的文字列表
        """
        wc = PDFExtractionConfig.get_word_coord_config()
        page_height = page.height
        header_y = page_height * wc.get('header_top_ratio', 0.12)
        footer_y = page_height * (1 - wc.get('footer_bottom_ratio', 0.05))

        filtered = []
        for w in words:
            text = w['text'].strip()

            # 底部页脚区域：全部跳过（页码、公司名等）
            if w['bottom'] > footer_y:
                continue

            # 顶部页眉区域：跳过标题性文字
            if w['top'] < header_y:
                if AnnualReportExtractor._is_page_header_text(text):
                    continue

            filtered.append(w)

        return filtered

    @staticmethod
    def _is_page_header_text(text: str) -> bool:
        """判断文字是否是页眉标题

        页眉特征：公司名、报表标题、日期、金额单位、章节名等
        """
        # 公司名关键词
        company_kw = ['股份有限公司', '有限责任公司', '集团有限公司']
        if any(kw in text for kw in company_kw):
            return True

        # 报表标题关键词（复用配置中的财务报表关键词）
        fs_keywords = PDFExtractionConfig.get_financial_statement_keywords()
        if any(kw in text for kw in fs_keywords):
            return True
        # 补充：所有者权益变动表等不在financial_statement关键词中
        extra_title_kw = ['所有者权益变动表', '股东权益变动表']
        if any(kw in text for kw in extra_title_kw):
            return True

        # 日期/单位
        if re.match(r'^20\d{2}(年|年度)(\d+月)?(\d+日)?$', text):
            return True
        if '金额单位' in text or '人民币' in text:
            return True

        # 章节标题（如"第八章 财务报告"）
        if re.match(r'^第[一二三四五六七八九十百]+章', text):
            return True

        # 纯数字（页码，1-3位）
        if re.match(r'^\d{1,3}$', text):
            return True

        # "续表"/"（续）"不是页眉，是续表标记 → 不过滤
        # "资产负债表（续）" 是续表标题，不是页眉

        return False

    @staticmethod
    def _group_words_by_y(words: list, y_tolerance: float = 5) -> list[list]:
        """按y坐标将words分行

        相邻word的y坐标差 <= y_tolerance 视为同一行。

        Args:
            words: 已按(top, x0)排序的word列表
            y_tolerance: 分行容限（像素）

        Returns:
            分行后的word列表（每行是一个word列表）
        """
        if not words:
            return []

        rows = []
        current_row = [words[0]]
        current_y = words[0]['top']

        for w in words[1:]:
            if abs(w['top'] - current_y) > y_tolerance:
                rows.append(current_row)
                current_row = [w]
                current_y = w['top']
            else:
                current_row.append(w)
                # 移动平均减少误差
                n = len(current_row)
                current_y = (current_y * (n - 1) + w['top']) / n

        if current_row:
            rows.append(current_row)

        return rows

    @staticmethod
    def _detect_column_boundaries(rows_raw: list[list],
                                   min_gap_ratio: float = 0.02,
                                   cluster_tolerance: float = 15,
                                   min_cluster_ratio: float = 0.15) -> list[float]:
        """自动检测列边界

        策略：
        1. 收集所有行内word间的x间隙
        2. 聚类合并相近间隙
        3. 过滤噪声（出现频率太低的间隙）

        Args:
            rows_raw: 分行后的word列表
            min_gap_ratio: 最小间隙比例（相对页面宽度）
            cluster_tolerance: 聚类容限（像素）
            min_cluster_ratio: 最小聚类行数占比

        Returns:
            列分界x坐标列表（升序）
        """
        if not rows_raw:
            return []

        # 页面宽度（从word推算）
        page_width = max(w['x1'] for row in rows_raw for w in row)
        min_gap = page_width * min_gap_ratio

        # 收集x间隙
        gaps = []
        for row_words in rows_raw:
            sorted_row = sorted(row_words, key=lambda w: w['x0'])
            for i in range(len(sorted_row) - 1):
                gap = sorted_row[i + 1]['x0'] - sorted_row[i]['x1']
                if gap > min_gap:
                    mid = (sorted_row[i]['x1'] + sorted_row[i + 1]['x0']) / 2
                    gaps.append(mid)

        if not gaps:
            return []

        # 聚类
        gaps.sort()
        clusters = []
        current_cluster = [gaps[0]]

        for g in gaps[1:]:
            if abs(g - current_cluster[-1]) < cluster_tolerance:
                current_cluster.append(g)
            else:
                clusters.append(current_cluster)
                current_cluster = [g]
        clusters.append(current_cluster)

        # 过滤噪声
        total_rows = len(rows_raw)
        min_count = max(2, int(total_rows * min_cluster_ratio))
        boundaries = [sum(c) / len(c) for c in clusters if len(c) >= min_count]
        boundaries.sort()
        return boundaries

    @staticmethod
    def _assign_to_column(word, col_thresholds: list[float]) -> int:
        """将word分配到对应的列

        根据word中心x坐标与列分界阈值比较，确定所属列。

        Args:
            word: pdfplumber word字典
            col_thresholds: 列分界x坐标列表（升序）

        Returns:
            列索引（0-based）
        """
        x_center = (word['x0'] + word['x1']) / 2
        for i, threshold in enumerate(col_thresholds):
            if x_center < threshold:
                return i
        return len(col_thresholds)

    @staticmethod
    def _merge_bracket_modifiers(rows: list[list[str]]) -> list[list[str]]:
        """合并括号修饰语（如"(损失以"－"号填列)"）

        年报中的括号修饰语常跨行：
          "资产减值损失 (损失以"
          "      ""－""号填列)"

        或与数值混在一行：
          "公允价值变动收益 (损失以"－"号填列)  五、50  -90,018,690"

        策略：
        1. 如果一行第1列含未闭合的括号修饰语，标记为待合并
        2. 将后续第1列为空或为括号续行的行合并到该行
        3. 但如果下一行第1列有文本且是新的项目名，则不合并

        同时处理第1列中混合了括号修饰语和项目名的文本：
        例如: "(损失以 公允价值变动收益" → 重排为 "公允价值变动收益(损失以"

        Args:
            rows: 二维字符串列表

        Returns:
            合并括号修饰语后的行列表
        """
        if len(rows) < 2:
            return rows

        # 括号修饰语常见模式
        _bracket_start_re = re.compile(r'[（(](损失以|收益以|减值以|冲减)')
        # 括号续行模式（第1列以引号、减号、"号"等开头）
        _bracket_cont_re = re.compile(r'^[""\"""－"\-号填列）)]+')
        # 判断是否有真正的数值数据（和续行合并相同的逻辑）
        _amount_re = re.compile(r'-?\s*[\d,]+\.\d{2,}')
        _large_int_re = re.compile(r'-?\s*[\d,]{6,}')

        def _has_numeric_data(row):
            for v in row[1:]:
                s = v.strip()
                if not s:
                    continue
                if _amount_re.search(s) or _large_int_re.search(s):
                    return True
                if re.match(r'^-?\s*[\d,]+$', s) and ',' in s and len(s.replace(',', '')) >= 4:
                    return True
                if re.match(r'^-\s*[\d,]+$', s) and len(s.replace(',', '').replace('-', '')) >= 4:
                    return True
            return False

        result = []
        i = 0
        while i < len(rows):
            row = rows[i]
            first_col = row[0].strip() if row else ''

            # 处理第1列中混合了括号修饰语和项目名的情况
            match = re.match(r'^([（(](?:损失以|收益以)[^）)]*)\s+(.+)$', first_col)
            if match:
                bracket_part = match.group(1)
                item_part = match.group(2)
                new_row = list(row)
                new_row[0] = item_part + bracket_part
                first_col = new_row[0]
                row = new_row

            # 处理"短文本+编号+长文本"的拆分
            match = re.match(r'^(.{2,10}?[）)]?)\s*([（(][一二三四五六七八九十]+[）)].+)$', first_col)
            if match and len(match.group(2)) > 5:
                part1 = match.group(1)
                part2 = match.group(2)
                new_row1 = list(row)
                new_row1[0] = part1
                result.append(new_row1)
                new_row2 = [''] * len(row)
                new_row2[0] = part2
                result.append(new_row2)
                i += 1
                continue

            # 检查第1列是否含未闭合的括号修饰语
            if first_col and _bracket_start_re.search(first_col):
                open_count = first_col.count('(') + first_col.count('（')
                close_count = first_col.count(')') + first_col.count('）')

                if open_count > close_count:
                    # 未闭合，只合并括号续行文本到第1列
                    # 数值数据行（第1列空但有数值）不合并到第1列
                    merged_text = first_col
                    j = i + 1

                    while j < len(rows):
                        next_row = rows[j]
                        next_first = next_row[0].strip() if next_row else ''

                        # 第1列有括号续行文本 → 合并到当前第1列
                        if next_first and _bracket_cont_re.match(next_first):
                            merged_text += next_first
                            j += 1
                            continue

                        # 第1列为空且无数值数据 → 合并文本
                        if not next_first and not _has_numeric_data(next_row):
                            cont_text = ' '.join(v.strip() for v in next_row if v.strip())
                            if cont_text:
                                merged_text += cont_text
                            j += 1
                            continue

                        # 第1列为空但有数值 → 停止（数值属于当前项目）
                        # 或第1列有文本且不是括号续行 → 停止
                        break

                    # 输出合并后的第1列文本，数值列保留原始行的值
                    new_row = list(row)
                    new_row[0] = merged_text
                    result.append(new_row)
                    i = j
                    continue

            result.append(list(row))
            i += 1

        return result

    @staticmethod
    def _merge_continuation_rows(rows: list[list[str]]) -> list[list[str]]:
        """合并续行（长文字换行导致的多行）

        年报财务报表中常见的续行模式：

        模式A — 项目名跨行（第1列分段，无数值）：
          "其中：对联营企业和合营企业"  →  "其中：对联营企业和合营企业的投资收益"
          "的投资收益"

        模式B — 括号修饰语与项目名同行但数值在下一行：
          "公允价值变动收益 (损失以"    →  "公允价值变动收益(损失以"－"号填列)"
          "          五、50 -90,018,690"
          ""－"号填列)"

        模式C — 数值独占一行（项目名完整但数值溢出）：
          "其中：同一控制下企业合并..."  →  "其中：同一控制下企业合并...被合并方合并前净利润"
          "  - 3,485,323"
          "并前净利润"

        关键原则：不把不同项目合并在一起。

        Args:
            rows: 二维字符串列表

        Returns:
            合并续行后的行列表
        """
        if len(rows) < 2:
            return rows

        # 判断一行是否有真正的数值数据（千分位格式或金额格式）
        # 排除脚注中的页码数字（如"刊载于第118页至第275页"中的118、275）
        _amount_re = re.compile(r'-?\s*[\d,]+\.\d{2,}')  # 至少2位小数（金额）
        _large_int_re = re.compile(r'-?\s*[\d,]{6,}')    # 6位以上整数（千分位金额）

        def _has_numeric_data(row):
            """判断数值列是否有真正的财务数据（非脚注中的页码等）"""
            for v in row[1:]:
                s = v.strip()
                if not s:
                    continue
                # 优先匹配金额格式（千分位+小数 或 6位以上大数字）
                if _amount_re.search(s) or _large_int_re.search(s):
                    return True
                # 匹配千分位格式（如 "70,229,347,994"）
                if re.match(r'^-?\s*[\d,]+$', s) and ',' in s and len(s.replace(',', '')) >= 4:
                    return True
                # 匹配负号+数字（如 "-90,018,690"）
                if re.match(r'^-\s*[\d,]+$', s) and len(s.replace(',', '').replace('-', '')) >= 4:
                    return True
            return False

        # 判断一行是否是纯文本续行（第1列有短文本，数值列全空）
        def _is_text_only_row(row):
            """纯文本行：第1列有文本，其他列全空"""
            first_col = row[0].strip() if row else ''
            if not first_col:
                return False
            return not any(v.strip() for v in row[1:])

        # 判断行是否只有数值（第1列空，数值列有数据）
        def _is_data_only_row(row):
            first_col = row[0].strip() if row else ''
            return not first_col and _has_numeric_data(row)

        # 判断第1列文本是否像独立项目名（而非续行文本）
        def _is_independent_item(text):
            """独立项目名特征：有编号前缀、含关键合计词、或足够长的项目名"""
            if not text:
                return False
            # 有编号前缀："一、" "二、" "(一)" "(二)" "1." "2."
            if re.match(r'^[一二三四五六七八九十]+、', text):
                return True
            if re.match(r'^[（(][一二三四五六七八九十]+[）)]', text):
                return True
            if re.match(r'^\d+[.、]', text):
                return True
            # 常见独立项目名关键词（含"总计"/"合计"的行绝不合并）
            independent_kw = ['营业利润', '利润总额', '净利润', '营业收入',
                              '营业成本', '综合收益', '每股收益', '所得税',
                              '营业外收入', '营业外支出', '资产总计',
                              '负债合计', '股东权益', '所有者权益',
                              '流动资产合计', '非流动资产合计',
                              '流动负债合计', '非流动负债合计',
                              '负债和股东权益总计', '归属于母公司']
            if any(kw in text for kw in independent_kw):
                return True
            # 含"总计"或"合计"关键词的行一定是独立行
            if re.search(r'总计|合计', text):
                return True
            return False

        # 判断第1列文本是否是分类标签（如"流动资产："、"非流动负债："）
        def _is_category_label(text):
            """分类标签：以"："或":"结尾的短文本，如"流动资产："、"股东权益："""
            if not text:
                return False
            # 以冒号结尾
            if text.endswith('：') or text.endswith(':'):
                # 分类标签通常较短（≤15字）
                if len(text) <= 15:
                    return True
            return False

        # 判断第1列文本是否以括号修饰语开头
        def _is_bracket_modifier(text):
            """括号修饰语：以"(损失以"、"（收益以"等开头"""
            if not text:
                return False
            return bool(re.match(r'^[（(](损失以|收益以|减值以|冲减)', text))

        # 判断第1列文本是否以未闭合的括号结尾（括号续行待合并）
        def _is_bracket_continuation(text):
            """未闭合括号：文本含"(损失以"等但括号未闭合"""
            if not text:
                return False
            if not re.search(r'[（(](损失以|收益以|减值以|冲减)', text):
                return False
            open_count = text.count('(') + text.count('（')
            close_count = text.count(')') + text.count('）')
            return open_count > close_count

        # 判断当前行是否是上一行项目名的续行部分
        def _is_name_continuation(row):
            """项目名续行：第1列有短文本、其他列全空，看起来像项目名的续行

            特征：
            - 第1列文本较短（≤8字）
            - 其他列全空
            - 不以"："结尾（不是分类标签）
            - 不是括号修饰语
            - 文本看起来像续行（以"的"、"和"、"及"等开头，或以常见词结尾）
            """
            first = row[0].strip() if row else ''
            if not first:
                return False
            # 其他列必须全空
            if any(v.strip() for v in row[1:]):
                return False
            # 不以冒号结尾
            if first.endswith('：') or first.endswith(':'):
                return False
            # 不是括号修饰语
            if _is_bracket_modifier(first):
                return False
            # 含"总计"/"合计"的行绝不作为续行（这些是独立汇总行）
            if re.search(r'总计|合计', first):
                return False
            # 短文本更可能是续行，但长文本也可能是续行（如"资产收回的现金净额"9字）
            # 放宽长度限制，但要求有明确的续行特征
            if len(first) > 16:
                return False
            # 单字续行：1个字且其他列全空 → 几乎一定是项目名截断
            if len(first) == 1:
                return True
            # 续行特征：以常见连接词开头
            if re.match(r'^(的|和|及|与|或|等|之)', first):
                return True
            # 续行特征：以常见名词结尾（项目名被截断）
            if re.search(r'(企业|公司|净额|收益|利润|损失|费用|资产|负债|权益|现金|收入|支出|股利|利息|折算|变动)$', first):
                return True
            return False

        # 判断当前行是否是脚注/签名行（应跳过）
        def _is_footer_text(row):
            """脚注行：含页码引用、脚注标记、签名等，不是数据"""
            text = ' '.join(v.strip() for v in row if v.strip())
            footer_kw = ['刊载于', '财务报表附注', '组成部分', '注册会计师',
                         '审计报告', '董事会批准', '公司负责人', '会计机构',
                         '主管会计', '会计工作负责人']
            if any(kw in text for kw in footer_kw):
                return True
            # 签名行模式：第1列短中文文本+其他列也有短中文文本，无数值
            # 如 "杨军 | | 李群峰" 或 "凡展"
            if not _has_numeric_data(row):
                first = row[0].strip() if row else ''
                # 中文姓名2-4字，不含项目关键词
                if first and 2 <= len(first) <= 4:
                    # 检查是否只含中文字符
                    if re.match(r'^[一-鿿]+$', first):
                        # 不是常见项目名或表头关键词
                        project_kw = ['资产', '负债', '权益', '利润', '收入', '费用',
                                      '合计', '总计', '减：', '存货', '商誉',
                                      '项目', '附注']
                        if not any(kw in first for kw in project_kw):
                            return True
            return False

        merged = [list(rows[0])]  # 深拷贝
        i = 1
        while i < len(rows):
            row = rows[i]
            prev = merged[-1]

            first_col = row[0].strip() if row else ''
            prev_first_col = prev[0].strip() if prev else ''

            should_merge = False

            # === 跳过脚注行（不合并，直接丢弃） ===
            if _is_footer_text(row):
                i += 1
                continue

            # === 模式A: 第1列为空，上一行第1列有文本 ===
            if not first_col and prev_first_col:
                if _is_data_only_row(row):
                    # 纯数值行 → 上一行的数值补充
                    should_merge = True
                elif _is_text_only_row(row):
                    # 第1列空且其他列也空 → 全空行，跳过
                    i += 1
                    continue
                # else: 第1列空但有非数值文本 → 不合并（如脚注残留）

            # === 第1列有文本的情况 ===
            elif first_col and prev_first_col:
                # 上一行以未闭合的括号结尾 → 当前行的文本是括号续行
                if _is_bracket_continuation(prev_first_col):
                    # 括号续行（如""－"号填列)"、"填列)"） → 合并到上一行第1列
                    # 但只合并第1列文本，数值列保留
                    should_merge = True
                # 上一行是分类标签（如"流动资产："）→ 不与下一行合并
                elif _is_category_label(prev_first_col):
                    should_merge = False
                # 当前行是项目名续行 → 合并到上一行（优先于独立项目判断）
                elif _is_name_continuation(row):
                    should_merge = True
                # 当前行是独立项目 → 不合并
                elif _is_independent_item(first_col):
                    should_merge = False
                else:
                    prev_has_data = _has_numeric_data(prev)
                    curr_has_data = _has_numeric_data(row)

                    # 上一行有数据 + 当前行也有数据 → 独立数据行
                    if prev_has_data and curr_has_data:
                        should_merge = False

                    # 上一行有数据 + 当前行无数据（纯文本）
                    elif prev_has_data and not curr_has_data:
                        # 项目名续行（如"的投资收益"、"并前净利润"）
                        if _is_name_continuation(row):
                            should_merge = True
                        else:
                            should_merge = False

                    # 上一行无数据 + 当前行有数据 → 可能是续行
                    elif not prev_has_data and curr_has_data:
                        if _is_independent_item(first_col):
                            should_merge = False
                        # 括号修饰语开头 → 独立项目，不合并
                        elif _is_bracket_modifier(first_col):
                            should_merge = False
                        else:
                            should_merge = True

                    # 上一行无数据 + 当前行无数据 → 两行都是文本
                    elif not prev_has_data and not curr_has_data:
                        # 分类标签不与下一行合并
                        if _is_category_label(first_col):
                            should_merge = False
                        # 当前行以括号修饰语开头（如"(损失以"、"（收益以"）
                        # → 这是新项目的修饰语，不应与上一行项目名串接
                        elif _is_bracket_modifier(first_col):
                            should_merge = False
                        # 上一行以未闭合的括号结尾
                        # → 下一行是括号续行，应该合并
                        elif _is_bracket_continuation(prev_first_col):
                            should_merge = True
                        # 其他纯文本 → 检查是否像续行文本
                        # 短文本（≤4字）像续行，长文本像新项目
                        elif len(first_col) <= 4:
                            should_merge = True
                        else:
                            should_merge = False

            if should_merge:
                # 合并到上一行
                num_cols = max(len(prev), len(row))
                new_row = []
                for j in range(num_cols):
                    prev_val = prev[j].strip() if j < len(prev) else ''
                    curr_val = row[j].strip() if j < len(row) else ''

                    if j == 0:
                        # 第1列：拼接文本
                        new_row.append(prev_val + curr_val)
                    else:
                        # 数值列：取有值的那个（优先保留上一行的值）
                        if prev_val and curr_val:
                            new_row.append(prev_val)
                        elif curr_val:
                            new_row.append(curr_val)
                        else:
                            new_row.append(prev_val)

                merged[-1] = new_row
            else:
                merged.append(list(row))

            i += 1

        return merged

    @staticmethod
    def _filter_footer_rows(rows: list[list[str]]) -> list[list[str]]:
        """过滤末行脚注

        年报财务报表末行常有"刊载于第XXX页至第XXX页的财务报表附注..."
        这不是表格数据，需要过滤。关键词从配置文件读取。

        Args:
            rows: 二维字符串列表

        Returns:
            过滤后的行列表
        """
        if not rows:
            return rows

        footer_keywords = PDFExtractionConfig.get_table_footer_keywords()
        filtered = list(rows)
        while filtered:
            last = filtered[-1]
            text = ' '.join(v for v in last if v).strip()
            if any(kw in text for kw in footer_keywords):
                filtered.pop()
            else:
                break

        return filtered

    def _rows_to_dataframe(self, rows: list[list[str]],
                            page_num: int = 0) -> Optional[pd.DataFrame]:
        """将word坐标法的行数据转为DataFrame

        处理：
        - 列数一致性
        - 多行表头合并
        - 空行过滤

        Args:
            rows: 二维字符串列表
            page_num: 页码（用于日志）

        Returns:
            DataFrame或None
        """
        if not rows:
            return None

        # 统一列数
        max_cols = max(len(row) for row in rows)
        if max_cols < 2:
            return None

        rows = [row + [''] * (max_cols - len(row)) for row in rows]

        # 过滤全空行
        rows = [row for row in rows if any(v.strip() for v in row)]
        if not rows:
            return None

        # 检测表头行（含"项目"、"附注"等关键词的行）
        header_end = self._detect_word_header_end(rows)
        if header_end > 0:
            # 合并多行表头
            merged_header = self._merge_word_header(rows[:header_end + 1], max_cols)
            data_rows = rows[header_end + 1:]
        else:
            # 第一行作为表头
            merged_header = rows[0]
            data_rows = rows[1:]

        if not data_rows:
            return None

        # 清理数据
        cleaned_data = []
        for row in data_rows:
            cleaned_row = [self._clean_cell(cell) for cell in row]
            if any(v for v in cleaned_row if v != ''):
                cleaned_data.append(cleaned_row)

        if not cleaned_data:
            return None

        # 确保列数一致
        max_cols2 = max(len(merged_header), max(len(r) for r in cleaned_data))
        merged_header = list(merged_header) + [f'列{i+1}' for i in range(len(merged_header), max_cols2)]
        cleaned_data = [r + [''] * (max_cols2 - len(r)) for r in cleaned_data]

        # 清理列名：分离"附注"和"年份"，移除空列
        merged_header = AnnualReportExtractor._clean_financial_columns(merged_header)

        # 移除尾部全空列
        while merged_header and not merged_header[-1].strip():
            merged_header.pop()
            for r in cleaned_data:
                if len(r) > len(merged_header):
                    r.pop()

        return pd.DataFrame(cleaned_data, columns=merged_header)

    @staticmethod
    def _detect_word_header_end(rows: list[list[str]]) -> int:
        """检测word坐标法提取结果的表头结束行

        改进：严格识别表头行，排除报表标题行（公司名、报表名、日期、单位）。
        真正的表头行必须包含"项目"或"附注"等关键词。

        表头行特征：包含"项目"、"附注"、"2024年"等关键词，
        且不包含金额格式的数字数据。

        Args:
            rows: 行数据

        Returns:
            表头结束行索引，0表示第一行就是数据行
        """
        header_kw = {'项目', '附注', '金额', '单位'}
        year_re = re.compile(r'20\d{2}年?')

        # 先跳过标题行（报表名、日期、单位等非数据行）
        data_start = 0
        for i, row in enumerate(rows[:10]):
            text = ' '.join(v for v in row if v).strip()
            # 报表标题行特征：含报表名关键词但无"项目"/"附注"
            title_kw = ['资产负债表', '利润表', '现金流量表', '所有者权益变动表',
                        '年度', '金额单位', '人民币']
            is_title_row = (any(kw in text for kw in title_kw)
                            and '项目' not in text and '附注' not in text)
            if is_title_row:
                data_start = i + 1
            else:
                break

        # 从标题行之后找核心表头行（含"项目"或"附注"的行）
        core_header = None
        for i in range(data_start, min(data_start + 6, len(rows))):
            row = rows[i]
            text = ' '.join(v for v in row if v)
            if '项目' in text or '附注' in text:
                core_header = i
                break

        if core_header is None:
            # 没找到核心表头行，回退到旧逻辑
            header_end = data_start
            for i in range(data_start, min(data_start + 4, len(rows))):
                row = rows[i]
                text = ' '.join(v for v in row if v)
                has_header_kw = any(kw in text for kw in header_kw)
                has_year = bool(year_re.search(text))
                text_no_year = year_re.sub('', text)
                no_amount = not re.search(r'\d{4,}', text_no_year.replace(',', ''))

                if (has_header_kw or has_year) and no_amount:
                    header_end = i
                elif has_header_kw and no_amount:
                    header_end = i
                else:
                    break
            return header_end

        # 从核心表头行向后扩展：找日期补充行（含年份、月份、经重述等）
        header_end = core_header
        for i in range(core_header + 1, min(core_header + 4, len(rows))):
            row = rows[i]
            text = ' '.join(v for v in row if v)
            # 日期补充行特征：含年份/月份/经重述，无数值数据
            is_date_supplement = bool(year_re.search(text) or
                                      re.search(r'\d+月\d+日', text) or
                                      '经重述' in text or
                                      '12月31日' in text)
            # 不含金额格式数字
            text_no_year = year_re.sub('', text)
            no_amount = not re.search(r'\d{4,}', text_no_year.replace(',', ''))

            if is_date_supplement and no_amount:
                header_end = i
            else:
                break

        # 从核心表头行向前扩展：找日期行（在核心表头之前的年份/日期行）
        # 这些行提供了列的年份信息
        for i in range(data_start, core_header):
            row = rows[i]
            text = ' '.join(v for v in row if v)
            has_year = bool(year_re.search(text)) or '12月31日' in text
            if has_year:
                # 这是日期补充行，应包含在表头中
                # 但不需要调整 header_end（它已经在 core_header 之后）
                pass

        return header_end

    @staticmethod
    def _merge_word_header(header_rows: list[list[str]],
                            num_cols: int) -> list[str]:
        """合并多行表头为单行

        同一列的多行文本用换行连接。例如：
        行1: ['', '', '2024年', '']
        行2: ['项目', '附注', '12月31日', '12月31日']
        → ['项目', '附注', '2024年\n12月31日', '12月31日']

        Args:
            header_rows: 表头行列表
            num_cols: 列数

        Returns:
            合并后的单行表头列表
        """
        merged = [''] * num_cols
        for row in header_rows:
            for i in range(min(len(row), num_cols)):
                val = row[i].strip() if i < len(row) else ''
                if val:
                    if merged[i]:
                        merged[i] = merged[i] + '\n' + val
                    else:
                        merged[i] = val
        return merged

    @staticmethod
    def _clean_financial_columns(columns: list[str]) -> list[str]:
        """清理财务报表列名

        处理：
        1. 移除报表标题（如"合并资产负债表"）
        2. 移除"金额单位：人民币元"等
        3. 移除"（经重述）"等标记
        4. 分离"附注"和"年份"（如"2024年12月31日\\n附注" → 拆为两个列名）
        5. 合并跨行的日期列名（如"2024年\\n12月31日" → "2024年12月31日"）
        6. 规范化列名，补全空列名

        Args:
            columns: 原始列名列表

        Returns:
            清理后的列名列表
        """
        cleaned = []
        for col in columns:
            col_str = str(col).strip()

            # 移除报表标题
            for kw in PDFExtractionConfig.get_financial_statement_keywords():
                col_str = col_str.replace(kw, '')
            for kw in ['所有者权益变动表', '股东权益变动表']:
                col_str = col_str.replace(kw, '')

            # 移除"金额单位：人民币元"等
            col_str = re.sub(r'金额单位[：:]?\s*人民币元', '', col_str)
            col_str = re.sub(r'金额单位[：:]?\s*人民币千元', '', col_str)
            col_str = re.sub(r'人民币元', '', col_str)

            # 移除"（经重述）"
            col_str = re.sub(r'[（(]经重述[）)]', '', col_str)

            col_str = col_str.strip()
            if not col_str:
                cleaned.append('')
                continue

            # 处理换行分隔的列名
            parts = [p.strip() for p in col_str.split('\n') if p.strip()]
            if not parts:
                cleaned.append('')
                continue

            # 检查是否混合了"附注"和日期
            has_foozhu = any('附注' in p for p in parts)
            has_date = any(re.search(r'20\d{2}年', p) for p in parts)

            if has_foozhu and has_date:
                # 分离：附注单独一列，日期丢弃（日期会在其他列出现）
                foozhu_parts = [p for p in parts if '附注' in p]
                cleaned.append(foozhu_parts[0] if foozhu_parts else '附注')
            else:
                # 合并日期部分：如 "2024年" + "12月31日" → "2024年12月31日"
                # 或 "2023年" + "12月31日" → "2023年12月31日"
                # 去重（同一日期可能出现在多行）
                merged = []
                for p in parts:
                    # 跳过纯"12月31日"（如果已经有"2024年12月31日"）
                    if re.match(r'^\d+月\d+日$', p) and merged:
                        # 检查是否需要拼接
                        last = merged[-1]
                        if re.search(r'20\d{2}年$', last) and '月' not in last:
                            merged[-1] = last + p
                        elif re.search(r'20\d{2}年\d+月\d+日$', last):
                            # 已有完整日期，跳过重复
                            continue
                        else:
                            if p not in merged:
                                merged.append(p)
                    else:
                        if p not in merged:
                            merged.append(p)
                cleaned.append(''.join(merged) if merged else '')

        # 补全空列名
        if len(cleaned) >= 4:
            if not cleaned[0]:
                cleaned[0] = '项目'
            if not cleaned[1]:
                cleaned[1] = '附注'
            elif '附注' in cleaned[1] and cleaned[1] != '附注':
                cleaned[1] = '附注'
            # 第3、4列应该是年份日期
            for j in range(2, len(cleaned)):
                if not cleaned[j]:
                    # 尝试从前一列推断
                    if j == 3 and cleaned[2] and re.search(r'20\d{2}', cleaned[2]):
                        m = re.search(r'(20\d{2})', cleaned[2])
                        if m:
                            prev_year = int(m.group(1)) - 1
                            suffix = cleaned[2].replace(m.group(1), str(prev_year))
                            cleaned[j] = suffix
                        else:
                            cleaned[j] = f'列{j+1}'
                    else:
                        cleaned[j] = f'列{j+1}'

        return cleaned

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
