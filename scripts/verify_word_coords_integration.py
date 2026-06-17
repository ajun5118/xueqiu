# -*- coding: utf-8 -*-
"""word坐标法集成验证脚本

验证 extract_tables_by_words 和 extract_financial_statement 在多份年报上的效果。
"""

import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor
import pandas as pd

def verify_financial_statement(pdf_path, statement_type, expected_items):
    """验证财务报表提取

    Args:
        pdf_path: PDF文件路径
        statement_type: 报表类型名称
        expected_items: 验证项目列表 [(项目名, 期望值str), ...]

    Returns:
        dict: 验证结果
    """
    with AnnualReportExtractor(pdf_path) as ext:
        df = ext.extract_financial_statement(statement_type)

    if df is None:
        return {'statement': statement_type, 'result': 'FAIL', 'reason': '未找到报表'}

    col_count = len(df.columns)
    row_count = len(df)

    # 验证期望项目
    verified = []
    for item_name, expected_val in expected_items:
        found = False
        for _, row in df.iterrows():
            first_col = str(row.iloc[0]).strip()
            if item_name in first_col:
                # 找数值列
                values = [str(row.iloc[i]).strip() for i in range(1, len(row))
                          if str(row.iloc[i]).strip() and not str(row.iloc[i]).strip().startswith('五')]
                if expected_val:
                    match = expected_val in ' '.join(values)
                else:
                    match = len(values) > 0  # 只验证找到项目
                verified.append({
                    'item': item_name,
                    'expected': expected_val,
                    'found_values': values[:3],
                    'match': match,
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
    min_cols = 4  # 财务报表应至少有4列

    return {
        'statement': statement_type,
        'result': 'PASS' if all_match and col_count >= min_cols else 'PARTIAL',
        'col_count': col_count,
        'row_count': row_count,
        'verified': verified,
    }


def print_result(result):
    """打印验证结果"""
    print(f"  {result['statement']}: {result['result']}")
    print(f"    列数: {result['col_count']}, 行数: {result['row_count']}")
    for v in result['verified']:
        status = '✅' if v['match'] else '❌'
        val_str = str(v['found_values'][:3]) if v['found_values'] else '未找到'
        print(f"    {status} {v['item']}: {val_str}")


def test_word_coords_method(pdf_path, page_nums, description):
    """直接测试extract_tables_by_words方法"""
    with AnnualReportExtractor(pdf_path) as ext:
        dfs = ext.extract_tables_by_words(page_nums)

    print(f"\n  {description}:")
    print(f"    提取表格数: {len(dfs)}")
    for i, df in enumerate(dfs[:3]):
        print(f"    表格{i+1}: {len(df)}行 x {len(df.columns)}列")
        print(f"    列名: {list(df.columns)[:5]}")
        if len(df) > 0:
            print(f"    首行: {[str(v)[:20] for v in df.iloc[0][:4]]}")
            # 查找货币资金/营业收入等关键行
            for _, row in df.iterrows():
                first = str(row.iloc[0]).strip()
                if '货币资金' in first or '营业收入' in first or '销售商品' in first:
                    print(f"    关键行: {first} → {[str(v)[:25] for v in row.iloc[1:4]]}")
                    break


def main():
    print("=" * 60)
    print("word坐标法集成验证测试")
    print("=" * 60)

    # ── 1. 2024年报：extract_financial_statement ──
    print("\n1. 2024年报 — extract_financial_statement")
    pdf_path = 'data/test/600585_2024_年报.pdf'

    r_bs = verify_financial_statement(
        pdf_path, '合并资产负债表',
        [('货币资金', '70,229,347,994'), ('货币资金', '68,382,205,847')],
    )
    print_result(r_bs)

    r_is = verify_financial_statement(
        pdf_path, '合并利润表',
        [('营业收入', '91,029,615,303')],
    )
    print_result(r_is)

    r_cf = verify_financial_statement(
        pdf_path, '合并现金流量表',
        [('销售商品', '100,983,809,524')],
    )
    print_result(r_cf)

    # ── 2. 2024年报：extract_tables_by_words 直接调用 ──
    print("\n2. 2024年报 — extract_tables_by_words")
    with AnnualReportExtractor(pdf_path) as ext:
        pages_bs = ext.find_pages_by_title('合并资产负债表')
        pages_is = ext.find_pages_by_title('合并利润表')
        pages_cf = ext.find_pages_by_title('合并现金流量表')

    test_word_coords_method(pdf_path, pages_bs[:2], '资产负债表(word法)')
    test_word_coords_method(pdf_path, pages_is[:2], '利润表(word法)')
    test_word_coords_method(pdf_path, pages_cf[:2], '现金流量表(word法)')

    # ── 3. 2025年报 ──
    print("\n3. 2025年报 — extract_financial_statement")
    pdf_path = 'data/600585_2025_年报.pdf'

    r_bs5 = verify_financial_statement(
        pdf_path, '合并资产负债表',
        [('货币资金', '')],
    )
    print_result(r_bs5)

    r_is5 = verify_financial_statement(
        pdf_path, '合并利润表',
        [('营业收入', '82,532,050,796')],
    )
    print_result(r_is5)

    # ── 4. 配置加载验证 ──
    print("\n4. 配置加载验证")
    from xueqiu_finance.config.pdf_config import PDFExtractionConfig
    wc = PDFExtractionConfig.get_word_coord_config()
    print(f"    word_coord配置: {wc}")
    print(f"    min_cols_financial: {wc.get('min_cols_financial', 4)}")

    # ── 5. 汇总 ──
    print("\n" + "=" * 60)
    results = [r_bs, r_is, r_cf, r_bs5, r_is5]
    passed = sum(1 for r in results if r['result'] == 'PASS')
    print(f"汇总: {passed}/{len(results)} 通过")
    for r in results:
        print(f"  {r['statement']}: {r['result']} (列数={r['col_count']})")
    print("=" * 60)


if __name__ == '__main__':
    main()
