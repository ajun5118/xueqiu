"""pdfplumber 表格提取模块

使用 pdfplumber 从 PDF 页面提取表格，支持：
- 基础提取、跨页合并、智能策略选择
- 表格转换（合并单元格填充、单元格清理）
- 多行表头检测与合并
- 子表格自动拆分
- 跨页表格合并（基于表头相似度）
- 完整性校验与质量评估
"""

import re
import logging
from typing import Optional

import pandas as pd

from xueqiu_finance.config.pdf_config import PDFExtractionConfig

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════
#  表格转换纯函数
# ═══════════════════════════════════════════════

def clean_cell(cell) -> str:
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
    text = re.sub(r'(\d)\s+(,\d)', r'\1\2', text)  # "2 ," → "2,"
    text = re.sub(r'(\d)\s+(\d)', r'\1\2', text)    # "1 0" → "10"

    return text


def table_to_dataframe(table: list) -> Optional[pd.DataFrame]:
    """将 pdfplumber 表格数据转为 DataFrame，处理合并单元格和子表格标题"""
    if not table or len(table) < 2:
        return None

    # 检测第一行是否是子表格标题行（如"主营业务分行业情况"）
    first_row = table[0]
    first_text = ' '.join(str(v) for v in first_row if v)

    # 如果第一行是子表格标题，使用通用表头
    if is_raw_sub_title_row(first_row):
        headers = [f'列{i+1}' for i in range(len(first_row))]
        data = table  # 保留所有行
    else:
        headers = first_row
        data = table[1:]

    # 填充合并单元格
    filled_data = fill_merged_cells(data)

    # 清理数据
    cleaned_data = []
    for row in filled_data:
        cleaned_row = [clean_cell(cell) for cell in row]
        if any(v for v in cleaned_row if v != ''):  # 跳过全空行
            cleaned_data.append(cleaned_row)

    if not cleaned_data:
        return None

    # 确保列数一致
    max_cols = max(len(headers), max(len(row) for row in cleaned_data))
    headers = list(headers) + [''] * (max_cols - len(headers))
    cleaned_data = [row + [''] * (max_cols - len(row)) for row in cleaned_data]

    return pd.DataFrame(cleaned_data, columns=headers)


def is_raw_sub_title_row(row) -> bool:
    """判断原始表格行是否是子表格标题行"""
    non_empty = [str(v).strip() for v in row if v and str(v).strip()]
    if len(non_empty) > 1:
        return False
    text = ' '.join(non_empty)
    return any(kw in text for kw in PDFExtractionConfig.get_sub_table_keywords()) and len(text) <= 25


def fill_merged_cells(data: list) -> list:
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


# ═══════════════════════════════════════════════
#  多行表头处理纯函数
# ═══════════════════════════════════════════════

def process_header(df: pd.DataFrame) -> pd.DataFrame:
    """检测并合并多行表头"""
    header_rows = detect_header_rows(df)
    if len(header_rows) <= 1:
        return df
    return merge_header_rows(df, header_rows)


def detect_header_rows(df: pd.DataFrame, max_rows: Optional[int] = None) -> list[int]:
    """检测前N行中哪些是表头行"""
    if max_rows is None:
        max_rows = int(PDFExtractionConfig.get_threshold('max_header_rows', 3))
    header_rows = []
    for i in range(min(max_rows, len(df))):
        row = df.iloc[i]
        # 跳过子标题行
        if is_sub_title_row(row):
            continue
        if is_header_row(row):
            header_rows.append(i)
        else:
            break
    return header_rows


def is_header_row(row) -> bool:
    """判断是否是表头行

    改进：排除编号前缀的数据行（如"八、其他综合收益"）。
    含编号前缀且有数值数据的行不是表头行。
    """
    text = ' '.join(str(v) for v in row)
    text_no_year = re.sub(r'20\d{2}年?', '', text)
    has_kw = any(kw in text for kw in PDFExtractionConfig.get_header_keywords())
    no_decimal = not re.search(r'\d+\.\d{2,}', text_no_year)

    if not (has_kw and no_decimal):
        return False

    # 排除编号前缀的数据行：含"X、"编号且第2列起有数值
    first_col = str(row.iloc[0]).strip() if hasattr(row, 'iloc') else str(row[0]).strip()
    if re.match(r'^[一二三四五六七八九十]+、', first_col):
        rest_values = row.iloc[1:] if hasattr(row, 'iloc') else row[1:]
        if any(re.search(r'[\d,]{4,}', str(v)) for v in rest_values):
            return False  # 有数据，不是表头

    return True


def merge_header_rows(df: pd.DataFrame, indices: list[int]) -> pd.DataFrame:
    """合并多行表头为单行

    同一列的多行表头文本用换行连接，处理跨列合并的情况。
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
                elif row_idx > 0 and col_idx > 0:
                    prev_val = str(df.iloc[row_idx - 1, col_idx]).strip()
                    if prev_val and prev_val != 'None' and prev_val != '':
                        parts.append(prev_val)
        merged_header.append('\n'.join(parts) if parts else '')

    new_df = df.iloc[len(indices):].copy()
    new_df.columns = merged_header
    new_df = new_df.reset_index(drop=True)
    return new_df


# ═══════════════════════════════════════════════
#  子表格拆分纯函数
# ═══════════════════════════════════════════════

def split_sub_tables(df: pd.DataFrame) -> list[pd.DataFrame]:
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
        if is_sub_title_row(df.iloc[i]):
            sub_title_indices.append(i)

    if len(sub_title_indices) <= 1:
        if len(sub_title_indices) == 1 and sub_title_indices[0] == 0:
            title = str(df.iloc[0, 0]).strip() if len(df.columns) > 0 else ''
            if len(df) > 1 and is_header_row(df.iloc[1]):
                return [merge_sub_title_with_header(df, title)]
            else:
                return [df.iloc[1:].reset_index(drop=True)]
        return [df]

    def _is_bracket_modifier(text):
        """Check if text starts with a bracket modifier like '(损失以'"""
        if not text:
            return False
        first = text[0]
        if first not in '(()（）':
            return False
        return '损失以' in text or '收益以' in text

    result = []
    for idx, start in enumerate(sub_title_indices):
        title = str(df.iloc[start, 0]).strip() if len(df.columns) > 0 else ''
        end = sub_title_indices[idx + 1] if idx + 1 < len(sub_title_indices) else len(df)

        sub_df = df.iloc[start:end].copy()
        sub_df = sub_df.reset_index(drop=True)

        if len(sub_df) > 1:
            if is_header_row(sub_df.iloc[1]):
                sub_df = merge_sub_title_with_header(sub_df, title)
            else:
                sub_df = sub_df.iloc[1:].reset_index(drop=True)

        if len(sub_df) > 0:
            result.append(sub_df)

    return result if result else [df]


def is_sub_title_row(row) -> bool:
    """判断 DataFrame 行是否是子标题行

    特征：
    1. 第一列包含子表格关键词（如"主营业务分行业"）
    2. 第一列文本较短（通常<=20字）
    3. 第一列不含数字数据
    4. 其他列可能因合并单元格填充而有数据
    """
    if len(row) == 0:
        return False

    first_col = str(row.iloc[0]).strip() if row.iloc[0] is not None else ''

    has_keyword = any(kw in first_col for kw in PDFExtractionConfig.get_sub_table_keywords())
    if not has_keyword:
        return False

    if len(first_col) > 20 or len(first_col) == 0:
        return False

    if re.search(r'[\d,]+\.?\d{2,}', first_col):
        return False

    return True


def merge_sub_title_with_header(df: pd.DataFrame, title: str) -> pd.DataFrame:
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


# ═══════════════════════════════════════════════
#  跨页合并纯函数
# ═══════════════════════════════════════════════

def normalize_row(row) -> list[str]:
    """规范化行数据：去空白、去换行、小写"""
    return [re.sub(r'\s+', '', str(c)).replace('\n', '').strip().lower()
            for c in row]


def calc_header_similarity(row1: list[str], row2: list[str]) -> float:
    """计算两行的表头相似度（逐列精确匹配）"""
    max_len = max(len(row1), len(row2))
    if max_len == 0:
        return 1.0
    matches = sum(1 for a, b in zip(row1, row2) if a == b)
    return matches / max_len


def align_for_concat(prev_df: pd.DataFrame, curr_df: pd.DataFrame) -> pd.DataFrame:
    """对齐两个 DataFrame 的列，使其可以 concat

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
            result.columns = range(n_cols)
            return result
        result = df.iloc[:, :n_cols]
        result.columns = range(n_cols)
        return result

    prev = _normalize(prev_df, max_cols)
    curr = _normalize(curr_df, max_cols)

    return curr


def should_merge(prev_page: int, prev_df: pd.DataFrame,
                 curr_page: int, curr_df: pd.DataFrame) -> bool:
    """判断两个表格是否应该合并"""
    # 条件1：必须相邻页
    if curr_page - prev_page > 1:
        return False

    # 条件2：列数必须相同或接近
    if abs(len(prev_df.columns) - len(curr_df.columns)) > 2:
        return False

    # 条件3：否定条件 — 前表已完整且后表是新表
    if is_table_complete(prev_df) and is_new_table_start(curr_df):
        return False

    # 条件4：后表首行是子标题行 → 新子表格，不合并
    if len(curr_df) > 0 and is_sub_title_row(curr_df.iloc[0]):
        return False

    # 条件5：表头相似度（核心判断）
    prev_header = normalize_row(prev_df.columns)
    curr_first_row = normalize_row(curr_df.iloc[0])
    similarity = calc_header_similarity(prev_header, curr_first_row)

    if similarity >= PDFExtractionConfig.get_threshold('header_similarity', 0.85):
        return True

    # 条件6：首行不是表头行 → 续表数据
    if not is_header_row(curr_df.iloc[0]):
        return True

    return False


def strip_duplicate_header(prev_df: pd.DataFrame,
                           curr_df: pd.DataFrame) -> pd.DataFrame:
    """去掉续表中重复的表头行"""
    prev_header = normalize_row(prev_df.columns)
    curr_first = normalize_row(curr_df.iloc[0])
    similarity = calc_header_similarity(prev_header, curr_first)

    if similarity >= PDFExtractionConfig.get_threshold('header_similarity', 0.85):
        return curr_df.iloc[1:].reset_index(drop=True)
    return curr_df


def is_table_complete(df: pd.DataFrame) -> bool:
    """判断表格是否已完整（末行为合计/小计）"""
    if len(df) == 0:
        return False
    last_row = df.iloc[-1]
    last_text = ' '.join(str(v) for v in last_row)
    complete_keywords = PDFExtractionConfig.get_table_complete_keywords()
    return any(kw in last_text for kw in complete_keywords)


def is_new_table_start(df: pd.DataFrame) -> bool:
    """判断是否是新表格的开始"""
    if len(df) == 0:
        return False
    first_row = df.iloc[0]
    first_text = ' '.join(str(v) for v in first_row)
    start_keywords = PDFExtractionConfig.get_new_table_start_keywords()
    return any(kw in first_text for kw in start_keywords)


def clean_column_names(df: pd.DataFrame) -> pd.DataFrame:
    """清理 DataFrame 列名中的页眉污染

    将列名中的报表标题、日期、单位等页眉内容移除，
    只保留真正的列名（项目、附注、年份等）。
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
        # "年度"和"2024年度"也是有效列名，不再删除
        cleaned_cols.append(col_str)

    df.columns = cleaned_cols
    return df


def merge_cross_page_tables(tables: list[tuple[int, pd.DataFrame]]) -> list[pd.DataFrame]:
    """合并跨页表格"""
    if not tables:
        return []

    merged = []
    current_page, current_df = tables[0]

    for i in range(1, len(tables)):
        next_page, next_df = tables[i]

        if should_merge(current_page, current_df, next_page, next_df):
            next_data = strip_duplicate_header(current_df, next_df)
            next_data = align_for_concat(current_df, next_data)
            # 用整数位置索引做 concat，再恢复列名
            orig_cols = list(current_df.columns)
            n_cols = len(orig_cols)
            current_df.columns = range(n_cols)
            next_data.columns = range(len(next_data.columns))
            current_df = pd.concat([current_df, next_data], ignore_index=True)
            current_df.columns = list(orig_cols) + list(current_df.columns[n_cols:])
            logger.debug("合并: 第%d页 + 第%d页", current_page, next_page)
        else:
            merged.append(current_df)
            current_page, current_df = next_page, next_df

    merged.append(current_df)
    return merged


def merge_statement_pages(tables: list[tuple[int, pd.DataFrame]]) -> list[pd.DataFrame]:
    """基于内容连续性合并报表跨页（不按列数分组）

    与 merge_cross_page_tables 不同，此方法：
    1. 不按列数分组 — 允许不同列数的续表合并
    2. 列数差异≤2时仍可合并
    3. 合并时清理列名中的页眉污染
    """
    if not tables:
        return []

    # 按页码排序
    tables = sorted(tables, key=lambda t: (t[0], len(t[1])))

    merged = []
    current_page, current_df = tables[0]

    # 清理当前表列名中的页眉污染
    current_df = clean_column_names(current_df)

    for i in range(1, len(tables)):
        next_page, next_df = tables[i]
        next_df = clean_column_names(next_df)

        col_diff = abs(len(current_df.columns) - len(next_df.columns))

        # 判断是否应该合并
        should_merge_flag = False

        # 条件1: 页码相邻或接近（允许1页间隔）
        if next_page - current_page > 2:
            should_merge_flag = False
        elif col_diff <= 2:
            # 条件2: 列数差异≤2
            if len(next_df) > 0:
                first_row_text = ' '.join(str(v) for v in next_df.iloc[0])

                # 检查列名是否完全相同
                same_columns = (list(current_df.columns) == list(next_df.columns)
                                and col_diff == 0)

                # 后表首行是重复表头
                prev_header = normalize_row(current_df.columns)
                curr_first = normalize_row(next_df.iloc[0])
                similarity = calc_header_similarity(prev_header, curr_first)

                if similarity >= 0.7:
                    should_merge_flag = True
                elif not is_header_row(next_df.iloc[0]):
                    should_merge_flag = True
                elif '续' in first_row_text or '（续）' in first_row_text or '(续)' in first_row_text:
                    should_merge_flag = True
                elif same_columns:
                    should_merge_flag = True
                elif is_table_complete(current_df) and is_new_table_start(next_df):
                    should_merge_flag = False

        if should_merge_flag:
            if col_diff > 0:
                next_data = align_for_concat(current_df, next_df)
            else:
                next_data = strip_duplicate_header(current_df, next_df)

            orig_cols = list(current_df.columns)
            n_cols = len(orig_cols)
            current_df.columns = range(n_cols)
            next_data.columns = range(len(next_data.columns))
            current_df = pd.concat([current_df, next_data], ignore_index=True)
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


# ═══════════════════════════════════════════════
#  校验纯函数
# ═══════════════════════════════════════════════

def validate_merged_table(df: pd.DataFrame) -> list[str]:
    """校验合并后表格的完整性"""
    issues = []

    if len(df) <= 1:
        return issues

    # 检查内部重复表头行
    if len(df) > 2:
        first_row = normalize_row(df.iloc[0])
        for i in range(2, min(5, len(df))):
            row = normalize_row(df.iloc[i])
            sim = calc_header_similarity(first_row, row)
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


def check_quality(tables: list[pd.DataFrame]) -> bool:
    """评估提取结果质量"""
    for df in tables:
        if len(df) >= 3 and len(df.columns) >= 3:
            return True
    return False


# ═══════════════════════════════════════════════
#  pdfplumber 表格提取器类
# ═══════════════════════════════════════════════

class PlumberTableExtractor:
    """pdfplumber 表格提取器"""

    def __init__(self, pdf, page_count: int):
        self._pdf = pdf
        self.page_count = page_count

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
                df = table_to_dataframe(table)
                if df is not None and len(df) > 0:
                    # 检测并合并多行表头
                    df = process_header(df)
                    # 检测并拆分子表格
                    sub_dfs = split_sub_tables(df)
                    dfs.extend(sub_dfs)

            if dfs:
                result[page_num] = dfs

        return result

    def extract_tables_merged(self, pages: list[int],
                              table_settings: Optional[dict] = None) -> list[pd.DataFrame]:
        """提取表格并自动合并跨页表格"""
        pages = sorted(pages)
        page_tables = self.extract_tables(pages, table_settings)

        # 按页码顺序展平表格
        all_tables = []
        for page_num in pages:
            if page_num in page_tables:
                for df in page_tables[page_num]:
                    all_tables.append((page_num, df))

        if not all_tables:
            return []

        merged = merge_cross_page_tables(all_tables)

        # 校验合并结果
        for df in merged:
            issues = validate_merged_table(df)
            if issues:
                logger.warning("表格校验问题: %s", issues)

        return merged

    def extract_tables_smart(self, pages: list[int],
                             table_settings: Optional[dict] = None) -> list[pd.DataFrame]:
        """智能提取表格（自动选择最佳 pdfplumber 策略）

        策略优先级:
        1. 线条策略（适合有边框的表格）
        2. 文本策略（适合无边框的表格）
        3. 混合策略

        注意: 本方法仅使用 pdfplumber 策略，不含 word 坐标法。
        如需包含 word 坐标法的完整策略选择，请使用 PdfExtractor.extract_tables_smart()。

        在所有策略中，选择列数最多（质量最好）的结果返回。
        """
        pages = sorted(pages)
        candidates = []

        # 策略1：线条策略
        result = self.extract_tables_merged(pages, table_settings)
        if result and check_quality(result):
            max_cols = max(len(df.columns) for df in result)
            candidates.append(('lines', result, max_cols))

        # 策略2：文本策略
        text_settings = {"vertical_strategy": "text", "horizontal_strategy": "text"}
        result = self.extract_tables_merged(pages, text_settings)
        if result and check_quality(result):
            max_cols = max(len(df.columns) for df in result)
            candidates.append(('text', result, max_cols))

        # 策略3：混合策略
        mixed_settings = {"vertical_strategy": "lines", "horizontal_strategy": "text"}
        result = self.extract_tables_merged(pages, mixed_settings)
        if result and check_quality(result):
            max_cols = max(len(df.columns) for df in result)
            candidates.append(('mixed', result, max_cols))

        if not candidates:
            if result:
                return result
            return []

        # 选择列数最多的策略结果
        best = max(candidates, key=lambda x: x[2])
        return best[1]

    def detect_columns_from_lines(self, page) -> Optional[dict]:
        """从页面线条检测列位置，生成显式列线设置"""
        lines = page.lines
        if not lines:
            return None

        vertical_lines = set()
        for line in lines:
            x0, x1 = line.get('x0', 0), line.get('x1', 0)
            y0, y1 = line.get('top', 0), line.get('bottom', 0)

            if (y1 - y0) > (x1 - x0) * 2 and (y1 - y0) > 50:
                mid = round((x0 + x1) / 2)
                vertical_lines.add(mid)

        if len(vertical_lines) < 2:
            return None

        return {
            "vertical_strategy": "explicit",
            "explicit_vertical_lines": sorted(vertical_lines),
        }

    def to_excel(self, tables: list[pd.DataFrame], output_path: str,
                 sheet_prefix: str = "表格") -> None:
        """将提取的表格保存为 Excel"""
        with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
            for i, df in enumerate(tables, 1):
                sheet_name = f"{sheet_prefix}{i}"
                if len(sheet_name) > 31:
                    sheet_name = f"T{i}"
                df.to_excel(writer, sheet_name=sheet_name, index=False)
        logger.info("已保存 %d 个表格到 %s", len(tables), output_path)
