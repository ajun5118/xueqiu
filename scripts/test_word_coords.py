# -*- coding: utf-8 -*-
"""word坐标法表格提取验证脚本

基于 pdfplumber extract_words() 的坐标信息提取无边框表格。
在多个PDF上测试，发现并记录问题。
"""

import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import pdfplumber
import pandas as pd
from collections import defaultdict
import logging

logging.basicConfig(level=logging.WARNING)

# ── word坐标法核心算法 ──

def extract_table_by_words(page, col_thresholds=None, y_tolerance=5):
    """基于word位置提取表格（解决pdfplumber线条策略缺失列的问题）

    核心原理: extract_words()获取每个文字的精确坐标，
    按y坐标分行、按x坐标分列，还原完整表格——不依赖边框线。

    Args:
        page: pdfplumber页面对象
        col_thresholds: 列分界阈值列表（x坐标），None则自动检测
        y_tolerance: y坐标分行容限（像素）

    Returns:
        二维字符串列表（行x列），每行是一个列表
    """
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if not words:
        return []

    # ── Step 1: 按y坐标分行 ──
    # 收集所有y坐标，按y_tolerance分组
    sorted_words = sorted(words, key=lambda w: (w['top'], w['x0']))

    # 分行：相邻word y坐标差 > y_tolerance 则新行
    rows_raw = []
    current_row = [sorted_words[0]]
    current_y = sorted_words[0]['top']

    for w in sorted_words[1:]:
        if abs(w['top'] - current_y) > y_tolerance:
            rows_raw.append(current_row)
            current_row = [w]
            current_y = w['top']
        else:
            current_row.append(w)
            # 更新y参考值（取平均值减少误差）
            current_y = (current_y * len(current_row) + w['top']) / (len(current_row) + 1)

    if current_row:
        rows_raw.append(current_row)

    if not rows_raw:
        return []

    # ── Step 2: 检测列边界 ──
    if col_thresholds is None:
        col_thresholds = _detect_column_boundaries(rows_raw)

    if not col_thresholds:
        # 无法检测列边界，按word顺序拼接每行
        return [[w['text'] for w in row] for row in rows_raw]

    # ── Step 3: 按列阈值分配word到列 ──
    num_cols = len(col_thresholds) + 1
    result = []

    for row_words in rows_raw:
        # 初始化每列的word列表
        col_words = [[] for _ in range(num_cols)]

        for w in row_words:
            # 找到word所属列
            col_idx = _assign_to_column(w, col_thresholds)
            col_words[col_idx].append(w['text'])

        # 拼接每列文本
        row_data = [' '.join(col_words[i]).strip() for i in range(num_cols)]
        result.append(row_data)

    return result


def _detect_column_boundaries(rows_raw, min_gap_ratio=0.02):
    """自动检测列边界

    策略：
    1. 收集所有word的x0坐标（起始位置）
    2. 计算word间的x间隙（当前word x0 - 上一个word x1）
    3. 找出显著的x间隙作为列边界

    Args:
        rows_raw: 分行后的word列表
        min_gap_ratio: 最小间隙比例（相对于页面宽度）

    Returns:
        列分界阈值列表（x坐标）
    """
    if not rows_raw:
        return []

    # 获取页面宽度（从第一个word推算）
    page_width = max(w['x1'] for row in rows_raw for w in row)
    min_gap = page_width * min_gap_ratio

    # 收集所有行内的x间隙
    gaps = []
    for row_words in rows_raw:
        # 每行内按x0排序
        sorted_row = sorted(row_words, key=lambda w: w['x0'])
        for i in range(len(sorted_row) - 1):
            gap = sorted_row[i + 1]['x0'] - sorted_row[i]['x1']
            if gap > min_gap:
                # 间隙的中点作为候选分界
                mid = (sorted_row[i]['x1'] + sorted_row[i + 1]['x0']) / 2
                gaps.append(mid)

    if not gaps:
        return []

    # ── 聚类：将相近的间隙合并为一个列边界 ──
    # 按x坐标排序
    gaps.sort()

    # 聚类容限：间隙差 < 15像素视为同一列边界
    cluster_tolerance = 15
    clusters = []
    current_cluster = [gaps[0]]

    for g in gaps[1:]:
        if abs(g - current_cluster[-1]) < cluster_tolerance:
            current_cluster.append(g)
        else:
            clusters.append(current_cluster)
            current_cluster = [g]
    clusters.append(current_cluster)

    # 每个聚类的中点作为列边界
    boundaries = [sum(c) / len(c) for c in clusters if len(c) >= len(rows_raw) * 0.15]

    # 过滤掉太少的聚类（噪声）
    boundaries.sort()
    return boundaries


def _assign_to_column(word, col_thresholds):
    """将word分配到对应的列

    Args:
        word: pdfplumber word字典
        col_thresholds: 列分界阈值列表

    Returns:
        列索引（0-based）
    """
    x_center = (word['x0'] + word['x1']) / 2

    for i, threshold in enumerate(col_thresholds):
        if x_center < threshold:
            return i

    return len(col_thresholds)


# ── 验证函数 ──

def verify_extraction(pdf_path, page_nums, statement_name, expected_items, col_thresholds=None):
    """验证word坐标法在指定页面的提取效果

    Args:
        pdf_path: PDF文件路径
        page_nums: 页码列表（0-based）
        statement_name: 报表名称（用于日志）
        expected_items: 期望验证的项目列表 [(项目名, 期望值), ...]
        col_thresholds: 列分界阈值（可选）

    Returns:
        dict: 验证结果
    """
    pdf = pdfplumber.open(pdf_path)

    all_rows = []
    for p in page_nums:
        if p >= len(pdf.pages):
            continue
        page = pdf.pages[p]
        rows = extract_table_by_words(page, col_thresholds=col_thresholds)
        if rows:
            all_rows.extend(rows)

    pdf.close()

    if not all_rows:
        return {'statement': statement_name, 'result': 'FAIL', 'reason': '无提取结果'}

    # 统计列数
    col_counts = [len(row) for row in all_rows]
    max_cols = max(col_counts) if col_counts else 0
    min_cols = min(col_counts) if col_counts else 0

    # 验证期望项目
    verified = []
    for item_name, expected_val in expected_items:
        found = False
        for row in all_rows:
            if row and item_name in row[0]:
                # 找到数值列（非第一列的非空值）
                values = [v for v in row[1:] if v.strip()]
                if values:
                    verified.append({
                        'item': item_name,
                        'expected': expected_val,
                        'found_values': values,
                        'match': str(expected_val) in ' '.join(values),
                    })
                    found = True
                    break
        if not found:
            verified.append({
                'item': item_name,
                'expected': expected_val,
                'found_values': [],
                'match': False,
            })

    all_match = all(v['match'] for v in verified)

    return {
        'statement': statement_name,
        'result': 'PASS' if all_match else 'PARTIAL',
        'max_cols': max_cols,
        'min_cols': min_cols,
        'total_rows': len(all_rows),
        'verified': verified,
    }


def print_result(result):
    """打印验证结果"""
    print(f"\n  {result['statement']}: {result['result']}")
    print(f"    列数: max={result['max_cols']}, min={result['min_cols']}")
    print(f"    总行数: {result['total_rows']}")
    for v in result['verified']:
        status = '✅' if v['match'] else '❌'
        print(f"    {status} {v['item']}: found={v['found_values']}, expected={v['expected']}")


# ── 多PDF测试 ──

def test_conch_cement_2024():
    """海螺水泥 2024 年报 — 基准验证"""
    pdf_path = 'data/test/600585_2024_年报.pdf'
    print("=" * 60)
    print("测试: 海螺水泥 2024 年报")
    print("=" * 60)

    # 合并资产负债表 (约第107-108页)
    r1 = verify_extraction(
        pdf_path, [107, 108],
        '合并资产负债表',
        [('货币资金', '70,229,347,994'), ('货币资金', '68,382,205,847')],
    )
    print_result(r1)

    # 合并利润表 (约第109页)
    r2 = verify_extraction(
        pdf_path, [109],
        '合并利润表',
        [('营业收入', '91,029,615,303'), ('营业收入', '141,157,206,613')],
    )
    print_result(r2)

    # 合并现金流量表 (约第110-111页)
    r3 = verify_extraction(
        pdf_path, [110, 111],
        '合并现金流量表',
        [('销售商品、提供劳务收到的现金', '100,983,809,524')],
    )
    print_result(r3)

    return r1, r2, r3


def test_conch_cement_2023():
    """海螺水泥 2023 年报 — 同公司不同年份"""
    pdf_path = 'data/test/600585_2023_年报.pdf'
    print("\n" + "=" * 60)
    print("测试: 海螺水泥 2023 年报（不同年份）")
    print("=" * 60)

    # 先搜索财务报表页面
    pdf = pdfplumber.open(pdf_path)
    pages = pdf.pages

    # 搜索财务报表页
    bs_pages = []
    is_pages = []
    cf_pages = []

    for i, page in enumerate(pages):
        text = page.extract_text() or ""
        if '合并资产负债表' in text and '货币资金' in text:
            bs_pages.append(i)
        if '合并利润表' in text and '营业收入' in text:
            is_pages.append(i)
        if '合并现金流量表' in text and '销售商品' in text:
            cf_pages.append(i)

    print(f"  资产负债表页: {bs_pages}")
    print(f"  利润表页: {is_pages}")
    print(f"  现金流量表页: {cf_pages}")

    pdf.close()

    results = []

    if bs_pages:
        r = verify_extraction(
            pdf_path, bs_pages[:2],
            '合并资产负债表(2023)',
            [('货币资金', '')],  # 不验证具体数值，只验证列数
        )
        print_result(r)
        results.append(r)

    if is_pages:
        r = verify_extraction(
            pdf_path, is_pages[:2],
            '合并利润表(2023)',
            [('营业收入', '')],
        )
        print_result(r)
        results.append(r)

    if cf_pages:
        r = verify_extraction(
            pdf_path, cf_pages[:2],
            '合并现金流量表(2023)',
            [('销售商品', '')],
        )
        print_result(r)
        results.append(r)

    return results


def test_conch_cement_2025():
    """海螺水泥 2025 年报 — 最新年份"""
    pdf_path = 'data/600585_2025_年报.pdf'
    print("\n" + "=" * 60)
    print("测试: 海螺水泥 2025 年报（最新年份）")
    print("=" * 60)

    pdf = pdfplumber.open(pdf_path)
    pages = pdf.pages

    # 搜索财务报表页
    bs_pages = []
    is_pages = []
    cf_pages = []

    for i, page in enumerate(pages):
        text = page.extract_text() or ""
        if '合并资产负债表' in text and '货币资金' in text:
            bs_pages.append(i)
        if '合并利润表' in text and '营业收入' in text:
            is_pages.append(i)
        if '合并现金流量表' in text and '销售商品' in text:
            cf_pages.append(i)

    print(f"  总页数: {len(pages)}")
    print(f"  资产负债表页: {bs_pages}")
    print(f"  利润表页: {is_pages}")
    print(f"  现金流量表页: {cf_pages}")

    pdf.close()

    results = []

    if bs_pages:
        r = verify_extraction(
            pdf_path, bs_pages[:2],
            '合并资产负债表(2025)',
            [('货币资金', '')],
        )
        print_result(r)
        results.append(r)

    if is_pages:
        r = verify_extraction(
            pdf_path, is_pages[:2],
            '合并利润表(2025)',
            [('营业收入', '')],
        )
        print_result(r)
        results.append(r)

    if cf_pages:
        r = verify_extraction(
            pdf_path, cf_pages[:2],
            '合并现金流量表(2025)',
            [('销售商品', '')],
        )
        print_result(r)
        results.append(r)

    return results


def test_detail_analysis():
    """详细分析：查看提取结果的行内容"""
    pdf_path = 'data/test/600585_2024_年报.pdf'
    print("\n" + "=" * 60)
    print("详细分析: word坐标法提取结果的逐行内容")
    print("=" * 60)

    pdf = pdfplumber.open(pdf_path)

    # 第107页（合并资产负债表）
    page = pdf.pages[107]
    rows = extract_table_by_words(page)

    print(f"\n第107页: {len(rows)} 行, 列数分布:")
    col_counts = {}
    for row in rows:
        n = len(row)
        col_counts[n] = col_counts.get(n, 0) + 1
    print(f"  {col_counts}")

    # 打印前20行
    print("\n前20行内容:")
    for i, row in enumerate(rows[:20]):
        # 清理显示
        display = [c[:30] if len(c) > 30 else c for c in row]
        print(f"  行{i}: {display}")

    # 查看自动检测的列边界
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    sorted_words = sorted(words, key=lambda w: (w['top'], w['x0']))
    rows_raw = _group_by_y(sorted_words, 5)
    boundaries = _detect_column_boundaries(rows_raw)
    print(f"\n自动检测列边界: {boundaries}")
    print(f"检测到的列数: {len(boundaries) + 1}")

    pdf.close()


def _group_by_y(words, y_tolerance=5):
    """按y坐标分行"""
    rows_raw = []
    current_row = [words[0]]
    current_y = words[0]['top']

    for w in words[1:]:
        if abs(w['top'] - current_y) > y_tolerance:
            rows_raw.append(current_row)
            current_row = [w]
            current_y = w['top']
        else:
            current_row.append(w)
            current_y = (current_y * len(current_row) + w['top']) / (len(current_row) + 1)

    if current_row:
        rows_raw.append(current_row)

    return rows_raw


def test_page_header_footer():
    """测试：页眉页脚过滤"""
    pdf_path = 'data/test/600585_2024_年报.pdf'
    print("\n" + "=" * 60)
    print("测试: 页眉页脚识别与过滤")
    print("=" * 60)

    pdf = pdfplumber.open(pdf_path)
    page = pdf.pages[107]

    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    page_height = page.height

    print(f"  页面高度: {page_height}")

    # 查看words的y分布
    y_values = [w['top'] for w in words]
    y_min = min(y_values) if y_values else 0
    y_max = max(y_values) if y_values else 0

    print(f"  words y范围: {y_min} ~ {y_max}")

    # 查看顶部和底部的words（可能是页眉页脚）
    top_words = sorted([w for w in words if w['top'] < y_min + 30], key=lambda w: w['x0'])
    bottom_words = sorted([w for w in words if w['bottom'] > y_max - 30], key=lambda w: w['x0'])

    print(f"\n  顶部words (y < {y_min + 30}):")
    for w in top_words[:5]:
        print(f"    y={w['top']:.1f}, x={w['x0']:.1f}~{w['x1']:.1f}: '{w['text']}'")

    print(f"\n  底部words (y > {y_max - 30}):")
    for w in bottom_words[:5]:
        print(f"    y={w['top']:.1f}, x={w['x0']:.1f}~{w['x1']:.1f}: '{w['text']}'")

    pdf.close()


if __name__ == '__main__':
    print("word坐标法表格提取 — 多PDF验证测试\n")

    # 1. 基准验证（2024年报）
    r1, r2, r3 = test_conch_cement_2024()

    # 2. 不同年份验证（2023年报）
    test_conch_cement_2023()

    # 3. 最新年份验证（2025年报）
    test_conch_cement_2025()

    # 4. 详细分析
    test_detail_analysis()

    # 5. 页眉页脚分析
    test_page_header_footer()

    print("\n" + "=" * 60)
    print("验证测试完成")
    print("=" * 60)
