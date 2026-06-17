# -*- coding: utf-8 -*-
"""word坐标法深入验证 — 问题发现与算法完善

聚焦问题：
1. 页眉页脚过滤
2. 多行表头合并
3. 附注列("五、1")的处理
4. 跨页表格合并
5. 列边界自动检测的鲁棒性
"""

import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import pdfplumber
import pandas as pd
import logging

logging.basicConfig(level=logging.WARNING)

# ── 增强版 word坐标法 ──

def extract_table_by_words(page, col_thresholds=None, y_tolerance=5,
                           header_top_ratio=0.15, footer_bottom_ratio=0.05):
    """基于word位置提取表格（增强版，含页眉页脚过滤）

    Args:
        page: pdfplumber页面对象
        col_thresholds: 列分界阈值列表，None则自动检测
        y_tolerance: y坐标分行容限
        header_top_ratio: 页眉区域占比（页面顶部）
        footer_bottom_ratio: 页脚区域占比（页面底部）

    Returns:
        list[list[str]]: 二维字符串列表
    """
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if not words:
        return []

    page_height = page.height
    header_y = page_height * header_top_ratio
    footer_y = page_height * (1 - footer_bottom_ratio)

    # ── 过滤页眉页脚 ──
    # 页眉特征：文字在顶部区域，且不含数字（页码除外）
    # 页脚特征：文字在底部区域，通常是页码
    filtered_words = []
    for w in words:
        # 跳过底部页脚区域（纯页码）
        if w['bottom'] > footer_y:
            text = w['text'].strip()
            # 页码通常是纯数字
            if text.isdigit() or re_match_page_number(text):
                continue
            # 也跳过底部其他文字（公司名等）
            continue

        # 跳过顶部页眉区域的标题性文字
        if w['top'] < header_y:
            text = w['text'].strip()
            # 页眉通常包含公司名、报表名、年份等非数据文字
            if _is_header_text(text, w):
                continue

        filtered_words.append(w)

    if not filtered_words:
        return []

    # ── 分行 ──
    sorted_words = sorted(filtered_words, key=lambda w: (w['top'], w['x0']))
    rows_raw = _group_by_y(sorted_words, y_tolerance)

    # ── 检测列边界 ──
    if col_thresholds is None:
        col_thresholds = _detect_column_boundaries(rows_raw)

    if not col_thresholds:
        return [[w['text'] for w in row] for row in rows_raw]

    # ── 分列 ──
    num_cols = len(col_thresholds) + 1
    result = []
    for row_words in rows_raw:
        col_words = [[] for _ in range(num_cols)]
        for w in row_words:
            col_idx = _assign_to_column(w, col_thresholds)
            col_words[col_idx].append(w['text'])
        row_data = [' '.join(col_words[i]).strip() for i in range(num_cols)]
        result.append(row_data)

    return result


import re

def re_match_page_number(text):
    """判断是否是页码"""
    return bool(re.match(r'^[-—]?\d+[-—]?$', text.strip()))


def _is_header_text(text, word):
    """判断是否是页眉文字

    页眉特征：
    1. 文字位于页面顶部
    2. 内容是公司名、报表名、日期等
    3. 通常跨多列（x范围宽）
    """
    # 公司名关键词
    company_kw = ['股份有限公司', '有限责任公司', '集团', '公司']
    if any(kw in text for kw in company_kw):
        return True

    # 报表标题关键词
    title_kw = ['合并资产负债表', '合并利润表', '合并现金流量表',
                '资产负债表', '利润表', '现金流量表',
                '所有者权益变动表', '2024年度', '2023年度', '2025年度',
                '年度', '金额单位']
    if any(kw in text for kw in title_kw):
        return True

    # 页眉通常是居中的，word的x范围可能跨多个列区域
    # 但这只是辅助判断，不做严格过滤

    return False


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


def _detect_column_boundaries(rows_raw, min_gap_ratio=0.02):
    """自动检测列边界"""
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

    boundaries = [sum(c) / len(c) for c in clusters if len(c) >= len(rows_raw) * 0.15]
    boundaries.sort()
    return boundaries


def _assign_to_column(word, col_thresholds):
    """将word分配到列"""
    x_center = (word['x0'] + word['x1']) / 2
    for i, threshold in enumerate(col_thresholds):
        if x_center < threshold:
            return i
    return len(col_thresholds)


# ── 详细验证 ──

def analyze_page(pdf_path, page_num, statement_name):
    """详细分析单个页面的提取效果"""
    pdf = pdfplumber.open(pdf_path)
    page = pdf.pages[page_num]

    print(f"\n{'=' * 60}")
    print(f"分析: 第{page_num}页 — {statement_name}")
    print(f"{'=' * 60}")

    # 基础信息
    text = page.extract_text() or ""
    print(f"页面文本前200字: {text[:200]}")
    print(f"页面尺寸: {page.width} x {page.height}")

    # lines策略提取
    tables_lines = page.extract_tables(table_settings={})
    print(f"\nlines策略: {len(tables_lines)} 个表格")
    if tables_lines:
        for i, table in enumerate(tables_lines[:1]):
            print(f"  表格{i}: {len(table)} 行, 列数={max(len(r) for r in table) if table else 0}")
            if table:
                print(f"  首行: {table[0][:4]}")

    # text策略提取
    tables_text = page.extract_tables(table_settings={
        "vertical_strategy": "text", "horizontal_strategy": "text"
    })
    print(f"\ntext策略: {len(tables_text)} 个表格")
    if tables_text:
        for i, table in enumerate(tables_text[:1]):
            print(f"  表格{i}: {len(table)} 行, 列数={max(len(r) for r in table) if table else 0}")
            if table:
                print(f"  首行: {table[0][:4]}")

    # word坐标法提取
    rows = extract_table_by_words(page)
    print(f"\nword坐标法: {len(rows)} 行")
    col_counts = {}
    for row in rows:
        n = len(row)
        col_counts[n] = col_counts.get(n, 0) + 1
    print(f"列数分布: {col_counts}")

    # 打印所有行
    print("\n全部行内容:")
    for i, row in enumerate(rows):
        display = [c[:40] if len(c) > 40 else c for c in row]
        print(f"  [{i}] {display}")

    pdf.close()
    return rows


def find_financial_pages(pdf_path):
    """查找财务报表页面"""
    pdf = pdfplumber.open(pdf_path)
    pages_info = {}

    for i, page in enumerate(pdf.pages):
        text = page.extract_text() or ""
        if '合并资产负债表' in text:
            pages_info.setdefault('bs', []).append(i)
        if '合并利润表' in text:
            pages_info.setdefault('is', []).append(i)
        if '合并现金流量表' in text:
            pages_info.setdefault('cf', []).append(i)

    pdf.close()
    return pages_info


def main():
    print("word坐标法深入验证 — 问题发现与算法完善\n")

    # ── 2024年报详细分析 ──
    pdf_path = 'data/test/600585_2024_年报.pdf'
    pages = find_financial_pages(pdf_path)
    print(f"2024年报财务报表页面: {pages}")

    for p in pages.get('is', [])[:1]:
        analyze_page(pdf_path, p, '合并利润表')

    for p in pages.get('bs', [])[:1]:
        analyze_page(pdf_path, p, '合并资产负债表')

    for p in pages.get('cf', [])[:1]:
        analyze_page(pdf_path, p, '合并现金流量表')

    # ── 2025年报 ──
    pdf_path = 'data/600585_2025_年报.pdf'
    pages = find_financial_pages(pdf_path)
    print(f"\n2025年报财务报表页面: {pages}")

    for p in pages.get('is', [])[:1]:
        analyze_page(pdf_path, p, '合并利润表')

    # ── 跨页测试 ──
    print(f"\n{'=' * 60}")
    print("跨页合并测试")
    print(f"{'=' * 60}")

    pdf_path = 'data/test/600585_2024_年报.pdf'
    pages = find_financial_pages(pdf_path)

    for key, page_list in pages.items():
        if len(page_list) >= 2:
            pdf = pdfplumber.open(pdf_path)
            print(f"\n  {key}: {page_list}")
            all_rows = []
            for p in page_list[:2]:
                rows = extract_table_by_words(pdf.pages[p])
                all_rows.extend(rows)
                print(f"  第{p}页: {len(rows)} 行, 列数分布={dict(sorted([[len(r), sum(1 for rr in rows if len(rr)==len(r))] for r in rows[:1]]))}")

            # 检查跨页数据是否连贯
            # 查找重复的表头行
            headers_found = 0
            for row in all_rows:
                first_text = row[0] if row else ''
                if first_text in ['项目', '附注']:
                    headers_found += 1
            print(f"  跨页合并后: {len(all_rows)} 行, 表头行数={headers_found}")

            pdf.close()


if __name__ == '__main__':
    main()
