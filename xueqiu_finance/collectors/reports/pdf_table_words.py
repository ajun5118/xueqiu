"""word 坐标法表格提取模块

基于 pdfplumber extract_words() 的坐标信息，按 y 分行、按 x 分列，
不依赖边框线。适用于财务报表等无边框表格。

支持：
- 多页统一列边界（跨页列对齐）
- 列边界检测（间隙聚类法 + 垂直投影密度法）
- 括号修饰语合并
- 续行合并
- 多行表头合并
- 末行脚注过滤
"""

import re
import logging
from typing import Optional

import pandas as pd

from xueqiu_finance.config.pdf_config import PDFExtractionConfig
from .pdf_table_plumber import (
    clean_cell,
    merge_statement_pages,
    clean_column_names,
)

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════
#  页眉页脚过滤纯函数
# ═══════════════════════════════════════════════

def filter_header_footer(words: list, page) -> list:
    """过滤页眉页脚文字

    页眉特征：页面顶部区域，含公司名、报表名、日期等
    页脚特征：页面底部区域，含页码、"刊载于..."等
    """
    wc = PDFExtractionConfig.get_word_coord_config()
    page_height = page.height
    header_y = page_height * wc.get('header_top_ratio', 0.12)
    footer_y = page_height * (1 - wc.get('footer_bottom_ratio', 0.05))

    filtered = []
    for w in words:
        text = w['text'].strip()

        # 底部页脚区域：全部跳过
        if w['bottom'] > footer_y:
            continue

        # 顶部页眉区域：跳过标题性文字
        if w['top'] < header_y:
            if is_page_header_text(text):
                continue

        filtered.append(w)

    return filtered


def is_page_header_text(text: str) -> bool:
    """判断文字是否是页眉标题

    页眉特征：公司名、报表标题、日期、金额单位、章节名等
    """
    # 公司名关键词
    company_kw = ['股份有限公司', '有限责任公司', '集团有限公司']
    if any(kw in text for kw in company_kw):
        return True

    # 报表标题关键词
    fs_keywords = PDFExtractionConfig.get_financial_statement_keywords()
    if any(kw in text for kw in fs_keywords):
        return True
    extra_title_kw = ['所有者权益变动表', '股东权益变动表']
    if any(kw in text for kw in extra_title_kw):
        return True

    # 日期/单位
    if re.match(r'^20\d{2}(年|年度)(\d+月)?(\d+日)?$', text):
        return True
    if '金额单位' in text or '人民币' in text:
        return True

    # 章节标题
    if re.match(r'^第[一二三四五六七八九十百]+章', text):
        return True

    # 纯数字（页码）
    if re.match(r'^\d{1,3}$', text):
        return True

    return False


# ═══════════════════════════════════════════════
#  分行纯函数
# ═══════════════════════════════════════════════

def group_words_by_y(words: list, y_tolerance: float = 5) -> list[list]:
    """按 y 坐标将 words 分行

    相邻 word 的 y 坐标差 <= y_tolerance 视为同一行。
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


# ═══════════════════════════════════════════════
#  列边界检测纯函数
# ═══════════════════════════════════════════════

def detect_column_boundaries(rows_raw: list[list],
                              min_gap_ratio: float = 0.02,
                              cluster_tolerance: float = 15,
                              min_cluster_ratio: float = 0.15,
                              expected_cols: Optional[int] = None) -> list[float]:
    """自动检测列边界（间隙聚类法 + 垂直投影密度法修正）

    策略：
    1. 优先使用间隙聚类法（对标准格式 PDF 效果最好）
    2. 如果间隙聚类法检测到过多/过少列，使用垂直投影密度法修正
    3. 结合列结构约束
    """
    if not rows_raw:
        return []

    # 策略1: 间隙聚类法
    boundaries = detect_boundaries_by_gap_clustering(
        rows_raw, min_gap_ratio, cluster_tolerance, min_cluster_ratio
    )

    # 判断是否需要投影密度法修正
    num_cols = len(boundaries) + 1
    need_projection = False

    if num_cols > 5:
        need_projection = True
    elif num_cols < 3 and expected_cols and expected_cols >= 3:
        need_projection = True
    elif expected_cols and num_cols > expected_cols:
        need_projection = True

    if need_projection:
        projection_boundaries = detect_boundaries_by_projection(
            rows_raw, expected_cols=expected_cols
        )
        if projection_boundaries:
            proj_cols = len(projection_boundaries) + 1
            if (expected_cols and proj_cols <= expected_cols + 1
                    and proj_cols < num_cols):
                logger.debug("投影密度法修正: %d列 → %d列", num_cols, proj_cols)
                boundaries = projection_boundaries

    return boundaries


def detect_boundaries_by_projection(rows_raw: list[list],
                                     expected_cols: Optional[int] = None,
                                     num_bins: int = 200,
                                     valley_threshold: float = 0.3,
                                     min_boundary_gap_ratio: float = 0.10) -> list[float]:
    """基于垂直投影密度的列边界检测

    原理：
    1. 将页面 x 方向分成 num_bins 个区间
    2. 统计每个区间被多少行的 word 覆盖（投影密度）
    3. 找密度低谷区域作为列边界候选
    4. 用贪心算法选出最佳边界
    """
    if not rows_raw:
        return []

    all_x_ranges = []
    for row in rows_raw:
        for w in row:
            all_x_ranges.append((w['x0'], w['x1']))

    if not all_x_ranges:
        return []

    min_x = min(x0 for x0, x1 in all_x_ranges)
    max_x = max(x1 for x0, x1 in all_x_ranges)
    page_width = max_x - min_x
    if page_width <= 0:
        return []

    bin_width = page_width / num_bins
    min_boundary_gap = page_width * min_boundary_gap_ratio

    # 垂直投影
    projection = [0] * num_bins
    for row in rows_raw:
        row_bins = set()
        for w in row:
            start_bin = max(0, int((w['x0'] - min_x) / bin_width))
            end_bin = min(num_bins - 1, int((w['x1'] - min_x) / bin_width))
            for b in range(start_bin, end_bin + 1):
                row_bins.add(b)
        for b in row_bins:
            projection[b] += 1

    # 平滑投影
    smoothed = list(projection)
    for _ in range(2):
        temp = list(smoothed)
        for i in range(1, num_bins - 1):
            smoothed[i] = (temp[i - 1] + temp[i] + temp[i + 1]) / 3

    max_density = max(smoothed) if smoothed else 0
    if max_density == 0:
        return []

    valley_threshold_abs = max_density * valley_threshold

    # 找连续低谷区间
    in_valley = False
    valley_start = 0
    valley_min_density = max_density
    valley_min_idx = 0

    valley_candidates = []

    for i in range(num_bins):
        if smoothed[i] < valley_threshold_abs:
            if not in_valley:
                in_valley = True
                valley_start = i
                valley_min_density = smoothed[i]
                valley_min_idx = i
            elif smoothed[i] < valley_min_density:
                valley_min_density = smoothed[i]
                valley_min_idx = i
        else:
            if in_valley:
                valley_width = (i - valley_start) * bin_width
                x_pos = min_x + (valley_min_idx + 0.5) * bin_width
                valley_candidates.append((x_pos, valley_min_density, valley_width))
                in_valley = False

    if in_valley:
        valley_width = (num_bins - valley_start) * bin_width
        x_pos = min_x + (valley_min_idx + 0.5) * bin_width
        valley_candidates.append((x_pos, valley_min_density, valley_width))

    if not valley_candidates:
        return []

    # 贪心选择边界
    valley_candidates.sort(key=lambda c: c[1])
    boundaries = []
    for x_pos, density, width in valley_candidates:
        too_close = False
        for b in boundaries:
            if abs(x_pos - b) < min_boundary_gap:
                too_close = True
                break
        if not too_close:
            boundaries.append(x_pos)

    boundaries.sort()

    # 列结构约束
    if expected_cols and len(boundaries) > expected_cols - 1:
        boundary_densities = []
        for b in boundaries:
            bin_idx = min(num_bins - 1, int((b - min_x) / bin_width))
            boundary_densities.append((b, smoothed[bin_idx]))

        boundary_densities.sort(key=lambda x: x[1])
        boundaries = sorted([b for b, d in boundary_densities[:expected_cols - 1]])

    # 合并相近边界
    if len(boundaries) > 6:
        boundaries = merge_close_boundaries(boundaries)

    if len(boundaries) < 1 or len(boundaries) > 7:
        return []

    return boundaries


def merge_close_boundaries(boundaries: list[float],
                            min_gap: float = 30) -> list[float]:
    """合并距离过近的列边界"""
    if not boundaries:
        return []

    merged = [boundaries[0]]
    for b in boundaries[1:]:
        if b - merged[-1] < min_gap:
            merged[-1] = (merged[-1] + b) / 2
        else:
            merged.append(b)
    return merged


def detect_boundaries_by_gap_clustering(rows_raw: list[list],
                                         min_gap_ratio: float = 0.02,
                                         cluster_tolerance: float = 15,
                                         min_cluster_ratio: float = 0.15) -> list[float]:
    """间隙聚类法检测列边界

    策略：
    1. 收集所有行内 word 间的 x 间隙
    2. 聚类合并相近间隙
    3. 过滤噪声（出现频率太低的间隙）
    """
    if not rows_raw:
        return []

    page_width = max(w['x1'] for row in rows_raw for w in row)
    min_gap = page_width * min_gap_ratio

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


def assign_to_column(word, col_thresholds: list[float]) -> int:
    """将 word 分配到对应的列"""
    x_center = (word['x0'] + word['x1']) / 2
    for i, threshold in enumerate(col_thresholds):
        if x_center < threshold:
            return i
    return len(col_thresholds)


# ═══════════════════════════════════════════════
#  文本后处理纯函数
# ═══════════════════════════════════════════════

def merge_bracket_modifiers(rows: list[list[str]]) -> list[list[str]]:
    """合并括号修饰语（如"(损失以"－"号填列)"）

    年报中的括号修饰语常跨行或与数值混在一行。
    策略：
    1. 如果一行第1列含未闭合的括号修饰语，标记为待合并
    2. 将后续第1列为空或为括号续行的行合并到该行
    3. 但如果下一行第1列有文本且是新的项目名，则不合并
    """
    if len(rows) < 2:
        return rows

    _bracket_start_re = re.compile(r'[（(](损失以|收益以|减值以|冲减)')
    _bracket_cont_re = re.compile(r'^[""\"""－"\-号填列）)]+')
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
                merged_text = first_col
                j = i + 1

                while j < len(rows):
                    next_row = rows[j]
                    next_first = next_row[0].strip() if next_row else ''

                    if next_first and _bracket_cont_re.match(next_first):
                        merged_text += next_first
                        j += 1
                        continue

                    if not next_first and not _has_numeric_data(next_row):
                        cont_text = ' '.join(v.strip() for v in next_row if v.strip())
                        if cont_text:
                            merged_text += cont_text
                        j += 1
                        continue

                    break

                new_row = list(row)
                new_row[0] = merged_text
                result.append(new_row)
                i = j
                continue

        result.append(list(row))
        i += 1

    return result


def merge_continuation_rows(rows: list[list[str]]) -> list[list[str]]:
    """合并续行（长文字换行导致的多行）

    年报财务报表中常见的续行模式：
    A. 项目名跨行（第1列分段，无数值）
    B. 括号修饰语与项目名同行但数值在下一行
    C. 数值独占一行

    关键原则：不把不同项目合并在一起。
    """
    if len(rows) < 2:
        return rows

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

    def _is_text_only_row(row):
        first_col = row[0].strip() if row else ''
        if not first_col:
            return False
        return not any(v.strip() for v in row[1:])

    def _is_data_only_row(row):
        first_col = row[0].strip() if row else ''
        return not first_col and _has_numeric_data(row)

    def _is_independent_item(text):
        if not text:
            return False
        if re.match(r'^[一二三四五六七八九十]+、', text):
            return True
        if re.match(r'^[（(][一二三四五六七八九十]+[）)]', text):
            return True
        if re.match(r'^\d+[.、]', text):
            return True
        independent_kw = ['营业利润', '利润总额', '净利润', '营业收入',
                          '营业成本', '综合收益', '每股收益', '所得税',
                          '营业外收入', '营业外支出', '资产总计',
                          '负债合计', '股东权益', '所有者权益',
                          '流动资产合计', '非流动资产合计',
                          '流动负债合计', '非流动负债合计',
                          '负债和股东权益总计', '归属于母公司']
        if any(kw in text for kw in independent_kw):
            return True
        if re.search(r'总计|合计', text):
            return True
        return False

    def _is_category_label(text):
        if not text:
            return False
        if text.endswith('：') or text.endswith(':'):
            if len(text) <= 15:
                return True
        return False

    def _is_bracket_modifier(text):
        if not text:
            return False
        return bool(re.match(r'^[（(](损失以|收益以|减值以|冲减)', text))

    def _is_bracket_continuation(text):
        if not text:
            return False
        if not re.search(r'[（(](损失以|收益以|减值以|冲减)', text):
            return False
        open_count = text.count('(') + text.count('（')
        close_count = text.count(')') + text.count('）')
        return open_count > close_count

    def _is_name_continuation(row):
        first = row[0].strip() if row else ''
        if not first:
            return False
        if any(v.strip() for v in row[1:]):
            return False
        if first.endswith('：') or first.endswith(':'):
            return False
        if _is_bracket_modifier(first):
            return False
        if re.search(r'总计|合计', first):
            return False
        if len(first) > 16:
            return False
        if len(first) == 1:
            return True
        if re.match(r'^(的|和|及|与|或|等|之)', first):
            return True
        if re.search(r'(企业|公司|净额|收益|利润|损失|费用|资产|负债|权益|现金|收入|支出|股利|利息|折算|变动)$', first):
            return True
        return False

    def _is_footer_text(row):
        text = ' '.join(v.strip() for v in row if v.strip())
        footer_kw = ['刊载于', '财务报表附注', '组成部分', '注册会计师',
                     '审计报告', '董事会批准', '公司负责人', '会计机构',
                     '主管会计', '会计工作负责人']
        if any(kw in text for kw in footer_kw):
            return True
        if not _has_numeric_data(row):
            first = row[0].strip() if row else ''
            if first and 2 <= len(first) <= 4:
                if re.match(r'^[一-鿿]+$', first):
                    project_kw = ['资产', '负债', '权益', '利润', '收入', '费用',
                                  '合计', '总计', '减：', '存货', '商誉',
                                  '项目', '附注']
                    if not any(kw in first for kw in project_kw):
                        return True
        return False

    merged = [list(rows[0])]
    i = 1
    while i < len(rows):
        row = rows[i]
        prev = merged[-1]

        first_col = row[0].strip() if row else ''
        prev_first_col = prev[0].strip() if prev else ''

        should_merge_flag = False

        # 跳过脚注行
        if _is_footer_text(row):
            i += 1
            continue

        # 模式A: 第1列为空，上一行第1列有文本
        if not first_col and prev_first_col:
            if _is_data_only_row(row):
                should_merge_flag = True
            elif _is_text_only_row(row):
                i += 1
                continue

        # 第1列有文本的情况
        elif first_col and prev_first_col:
            if _is_bracket_continuation(prev_first_col):
                should_merge_flag = True
            elif _is_category_label(prev_first_col):
                should_merge_flag = False
            elif _is_name_continuation(row):
                should_merge_flag = True
            elif _is_independent_item(first_col):
                should_merge_flag = False
            else:
                prev_has_data = _has_numeric_data(prev)
                curr_has_data = _has_numeric_data(row)

                if prev_has_data and curr_has_data:
                    should_merge_flag = False
                elif prev_has_data and not curr_has_data:
                    if _is_name_continuation(row):
                        should_merge_flag = True
                    else:
                        should_merge_flag = False
                elif not prev_has_data and curr_has_data:
                    if _is_independent_item(first_col):
                        should_merge_flag = False
                    elif _is_bracket_modifier(first_col):
                        should_merge_flag = False
                    else:
                        should_merge_flag = True
                elif not prev_has_data and not curr_has_data:
                    if _is_category_label(first_col):
                        should_merge_flag = False
                    elif _is_bracket_modifier(first_col):
                        should_merge_flag = False
                    elif _is_bracket_continuation(prev_first_col):
                        should_merge_flag = True
                    elif len(first_col) <= 4:
                        should_merge_flag = True
                    else:
                        should_merge_flag = False

        if should_merge_flag:
            num_cols = max(len(prev), len(row))
            new_row = []
            for j in range(num_cols):
                prev_val = prev[j].strip() if j < len(prev) else ''
                curr_val = row[j].strip() if j < len(row) else ''

                if j == 0:
                    new_row.append(prev_val + curr_val)
                else:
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


def filter_footer_rows(rows: list[list[str]]) -> list[list[str]]:
    """过滤末行脚注"""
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


# ═══════════════════════════════════════════════
#  表头检测纯函数
# ═══════════════════════════════════════════════

def is_multi_level_title(text: str) -> bool:
    """判断文本是否是多级标题行（应跳过，不作为表头或数据）"""
    if not text:
        return False

    if re.match(r'^[一二三四五六七八九十百]+、', text):
        return True
    if re.match(r'^\d+[、.]\s*', text):
        return True
    if re.match(r'^[（(][一二三四五六七八九十]+[）)]', text):
        return True
    if re.match(r'^第[一二三四五六七八九十百]+章', text):
        return True
    if re.search(r'单位[为：:]\s*[千万元元]', text):
        return True
    if '金额单位' in text:
        return True
    if re.search(r'报表.*单位[为：:]', text):
        return True

    fs_kw = ['资产负债表', '利润表', '现金流量表',
             '所有者权益变动表', '股东权益变动表']
    has_fs = any(kw in text for kw in fs_kw)
    has_project = '项目' in text
    if has_fs and not has_project:
        return True

    return False


def detect_word_header_end(rows: list[list[str]]) -> int:
    """检测 word 坐标法提取结果的表头结束行

    严格识别表头行，排除多级标题行。
    真正的表头行必须包含"项目"或"附注"等关键词。
    """
    header_kw = {'项目', '附注', '金额', '单位'}
    year_re = re.compile(r'20\d{2}年?')

    # 先跳过多级标题行
    data_start = 0
    for i, row in enumerate(rows[:15]):
        text = ' '.join(v for v in row if v).strip()
        if is_multi_level_title(text):
            data_start = i + 1
        else:
            break

    # 从标题行之后找核心表头行
    core_header = None
    for i in range(data_start, min(data_start + 6, len(rows))):
        row = rows[i]
        text = ' '.join(v for v in row if v)
        if '项目' in text or '附注' in text:
            core_header = i
            break

    if core_header is None:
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

    # 从核心表头行向后扩展
    header_end = core_header
    for i in range(core_header + 1, min(core_header + 4, len(rows))):
        row = rows[i]
        text = ' '.join(v for v in row if v)
        is_date_supplement = bool(year_re.search(text) or
                                  re.search(r'\d+月\d+日', text) or
                                  '经重述' in text or
                                  '12月31日' in text)
        text_no_year = year_re.sub('', text)
        no_amount = not re.search(r'\d{4,}', text_no_year.replace(',', ''))

        if is_date_supplement and no_amount:
            header_end = i
        else:
            break

    return header_end


def merge_word_header(header_rows: list[list[str]],
                       num_cols: int) -> list[str]:
    """合并多行表头为单行"""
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


def clean_financial_columns(columns: list[str]) -> list[str]:
    """清理财务报表列名

    处理：
    1. 移除报表标题
    2. 移除"金额单位"等
    3. 移除"（经重述）"等标记
    4. 分离"附注"和"年份"
    5. 合并跨行的日期列名
    6. 规范化列名，补全空列名
    """
    cleaned = []
    for col in columns:
        col_str = str(col).strip()

        # 移除报表标题
        for kw in PDFExtractionConfig.get_financial_statement_keywords():
            col_str = col_str.replace(kw, '')
        for kw in ['所有者权益变动表', '股东权益变动表']:
            col_str = col_str.replace(kw, '')

        # 移除"金额单位"等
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
            foozhu_parts = [p for p in parts if '附注' in p]
            cleaned.append(foozhu_parts[0] if foozhu_parts else '附注')
        else:
            merged = []
            for p in parts:
                if re.match(r'^\d+月\d+日$', p) and merged:
                    last = merged[-1]
                    if re.search(r'20\d{2}年$', last) and '月' not in last:
                        merged[-1] = last + p
                    elif re.search(r'20\d{2}年\d+月\d+日$', last):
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
        for j in range(2, len(cleaned)):
            if not cleaned[j]:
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


# ═══════════════════════════════════════════════
#  word 坐标法表格提取器类
# ═══════════════════════════════════════════════

class WordCoordTableExtractor:
    """word 坐标法表格提取器"""

    def __init__(self, pdf, page_count: int):
        self._pdf = pdf
        self.page_count = page_count

    def extract_tables_by_words(self, pages: list[int],
                                 col_thresholds: Optional[list[float]] = None) -> list[pd.DataFrame]:
        """使用 word 坐标法从指定页面提取表格

        当提取多页时，自动统一列边界：使用第一页检测到的列边界
        作为所有页面的列边界参考，确保跨页列对齐。
        """
        pages = sorted(pages)
        all_tables = []

        # 多页提取时，先检测第一页的列边界
        unified_col_thresholds = col_thresholds
        if unified_col_thresholds is None and len(pages) > 1:
            for page_num in pages:
                if page_num >= self.page_count:
                    continue
                page = self._pdf.pages[page_num]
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

            df = self._rows_to_dataframe(rows, page_num)
            if df is not None and len(df) > 0:
                all_tables.append((page_num, df))

        if not all_tables:
            return []

        # 智能合并跨页表格
        merged = merge_statement_pages(all_tables)

        return merged

    def _detect_page_col_thresholds(self, page) -> Optional[list[float]]:
        """检测单页的列边界"""
        wc = PDFExtractionConfig.get_word_coord_config()

        words = page.extract_words(
            x_tolerance=wc.get('word_merge_x_tolerance',
                               wc.get('x_tolerance', 3)),
            y_tolerance=wc.get('word_merge_y_tolerance',
                               wc.get('x_tolerance', 3)),
        )
        if not words:
            return None

        filtered = filter_header_footer(words, page)
        if not filtered:
            return None

        filtered_sorted = sorted(filtered, key=lambda w: (w['top'], w['x0']))
        y_tol = wc.get('row_group_y_tolerance',
                        wc.get('y_tolerance', 5))
        rows_raw = group_words_by_y(filtered_sorted, y_tol)
        if not rows_raw:
            return None

        return detect_column_boundaries(
            rows_raw,
            min_gap_ratio=wc.get('min_gap_ratio', 0.02),
            cluster_tolerance=wc.get('cluster_tolerance', 15),
            min_cluster_ratio=wc.get('min_cluster_ratio', 0.15),
        )

    def _extract_table_by_words(self, page,
                                 col_thresholds: Optional[list[float]] = None) -> list[list[str]]:
        """基于 word 位置提取单页表格（核心方法）"""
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
        filtered = filter_header_footer(words, page)
        if not filtered:
            return []

        # 按 y 分行
        filtered_sorted = sorted(filtered, key=lambda w: (w['top'], w['x0']))
        y_tol = wc.get('row_group_y_tolerance',
                        wc.get('y_tolerance', 5))
        rows_raw = group_words_by_y(filtered_sorted, y_tol)
        if not rows_raw:
            return []

        # 检测列边界
        if col_thresholds is None:
            col_thresholds = detect_column_boundaries(
                rows_raw,
                min_gap_ratio=wc.get('min_gap_ratio', 0.02),
                cluster_tolerance=wc.get('cluster_tolerance', 15),
                min_cluster_ratio=wc.get('min_cluster_ratio', 0.15),
            )

        if not col_thresholds:
            logger.debug("word坐标法: 无法检测列边界，按行拼接")
            return [[w['text'] for w in row] for row in rows_raw]

        # 按列阈值分配 word
        num_cols = len(col_thresholds) + 1
        rows = []
        for row_words in rows_raw:
            col_words = [[] for _ in range(num_cols)]
            for w in row_words:
                col_idx = assign_to_column(w, col_thresholds)
                col_words[col_idx].append(w['text'])
            row_data = [' '.join(col_words[i]).strip() for i in range(num_cols)]
            rows.append(row_data)

        # 预处理1：清理单元格文本
        rows = [[clean_cell(cell) for cell in row] for row in rows]

        # 预处理2：合并括号修饰语
        rows = merge_bracket_modifiers(rows)

        # 后处理
        rows = merge_continuation_rows(rows)
        rows = filter_footer_rows(rows)

        logger.debug("word坐标法: %d行 x %d列, 列边界=%s",
                     len(rows), num_cols,
                     [round(t, 1) for t in col_thresholds])

        return rows

    def _rows_to_dataframe(self, rows: list[list[str]],
                            page_num: int = 0) -> Optional[pd.DataFrame]:
        """将 word 坐标法的行数据转为 DataFrame"""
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

        # 检测表头行
        header_end = detect_word_header_end(rows)
        if header_end > 0:
            merged_header = merge_word_header(rows[:header_end + 1], max_cols)
            data_rows = rows[header_end + 1:]
        else:
            merged_header = rows[0]
            data_rows = rows[1:]

        if not data_rows:
            return None

        # 清理数据
        cleaned_data = []
        for row in data_rows:
            cleaned_row = [clean_cell(cell) for cell in row]
            if any(v for v in cleaned_row if v != ''):
                cleaned_data.append(cleaned_row)

        if not cleaned_data:
            return None

        # 确保列数一致
        max_cols2 = max(len(merged_header), max(len(r) for r in cleaned_data))
        merged_header = list(merged_header) + [f'列{i+1}' for i in range(len(merged_header), max_cols2)]
        cleaned_data = [r + [''] * (max_cols2 - len(r)) for r in cleaned_data]

        # 清理列名
        merged_header = clean_financial_columns(merged_header)

        # 移除尾部全空列
        while merged_header and not merged_header[-1].strip():
            merged_header.pop()
            for r in cleaned_data:
                if len(r) > len(merged_header):
                    r.pop()

        return pd.DataFrame(cleaned_data, columns=merged_header)
