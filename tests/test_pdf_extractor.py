# -*- coding: utf-8 -*-
"""PDF表格提取器测试

验证 pdf_extractor.py 改进后的效果
"""

import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor, TableDataParser
import pandas as pd

PDF_PATH = 'data/test/600585_2024_年报.pdf'


def test_sub_table_splitting():
    """测试子表格拆分"""
    print("=" * 60)
    print("测试: 子表格拆分（主营业务分行业/分品种/分地区）")
    print("=" * 60)

    with AnnualReportExtractor(PDF_PATH) as ext:
        page_tables = ext.extract_tables([14])

        for page_num, dfs in page_tables.items():
            print(f"\n第 {page_num} 页: {len(dfs)} 个子表格")
            for i, df in enumerate(dfs):
                print(f"\n--- 子表格 {i+1}: {len(df)} 行 x {len(df.columns)} 列 ---")
                print(f"列名: {list(df.columns)}")
                print(df.head(min(3, len(df))).to_string())

        # 验证
        assert len(dfs) == 3, f"预期3个子表格，实际{len(dfs)}个"
        print("\n✅ 子表格拆分测试通过")


def test_table_data_parser():
    """测试表格数据解析器"""
    print("\n" + "=" * 60)
    print("测试: TableDataParser")
    print("=" * 60)

    # 创建测试DataFrame
    data = {
        '指标': ['营业收入', '营业成本', '毛利率'],
        '2024年\n（千元）': ['91,029,615', '71,272,049', '24.81'],
        '2023年\n（千元）': ['141,157,207', '117,745,646', '24.81'],
        '同比增减': ['-35.51%', '-39.46%', '下降0.91个百分点'],
    }
    df = pd.DataFrame(data)
    parser = TableDataParser(df)

    # 测试数字解析
    test_cases = [
        ('91,029,615', 91029615.0),
        ('-35.51%', -35.51),
        ('下降0.91个百分点', -0.91),
        ('上升2.87个百分点', 2.87),
        ('—', None),
    ]

    for case, expected in test_cases:
        result = parser.parse_number(case)
        assert result == expected, f"'{case}' -> {result}, 预期 {expected}"
        print(f"  '{case}' → {result} ✅")

    # 测试年份列识别
    assert 1 in parser.year_map, "2024年列未识别"
    assert parser.year_map[1]['year'] == 2024, "年份识别错误"
    print("\n✅ TableDataParser测试通过")


def test_search_strategies():
    """测试搜索策略"""
    print("\n" + "=" * 60)
    print("测试: 搜索策略增强")
    print("=" * 60)

    with AnnualReportExtractor(PDF_PATH) as ext:
        # OR搜索
        pages_or = ext.find_table_pages(['分行业', '分品种'], match_all=False)
        assert len(pages_or) > 0, "OR搜索失败"
        print(f"  OR搜索: {len(pages_or)} 页 ✅")

        # AND搜索
        pages_and = ext.find_table_pages(['主营业务', '分行业'], match_all=True)
        assert len(pages_and) > 0, "AND搜索失败"
        print(f"  AND搜索: {len(pages_and)} 页 ✅")

        # 按标题搜索
        pages_title = ext.find_pages_by_title('合并利润表')
        assert len(pages_title) > 0, "按标题搜索失败"
        print(f"  按标题搜索: {pages_title} ✅")

    print("\n✅ 搜索策略测试通过")


def test_main_business_extraction():
    """测试主营业务表格提取"""
    print("\n" + "=" * 60)
    print("测试: 主营业务表格提取")
    print("=" * 60)

    with AnnualReportExtractor(PDF_PATH) as ext:
        tables = ext.extract_main_business_tables()

        print(f"提取到 {len(tables)} 个表格")
        for i, df in enumerate(tables[:3]):
            print(f"  表格 {i+1}: {len(df)} 行 x {len(df.columns)} 列")

        assert len(tables) > 0, "未提取到表格"
        print("\n✅ 主营业务表格提取测试通过")


if __name__ == '__main__':
    test_sub_table_splitting()
    test_table_data_parser()
    test_search_strategies()
    test_main_business_extraction()

    print("\n" + "=" * 60)
    print("所有测试通过!")
    print("=" * 60)
