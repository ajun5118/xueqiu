# 水泥行业上市公司财务数据分析脚本
# 使用雪球API获取数据

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from xueqiu_finance import XueqiuClient
import pandas as pd

# 水泥行业主要A股上市公司
# 数据来源：行业公开信息整理
CEMENT_STOCKS = {
    # 龙头企业
    "sh600585": "海螺水泥",      # 行业龙头
    "sh600801": "华新水泥",      # 华新水泥
    "sz000935": "四川双马",      # 四川双马
    "sz000401": "冀东水泥",      # 冀东水泥
    "sz000789": "万年青",        # 万年青
    "sh600720": "祁连山",        # 祁连山
    "sz000877": "天山股份",      # 天山股份
    "sh600553": "拉法基",        # 拉法基（已退市可能）
    "sz002466": "上峰水泥",      # 上峰水泥
    "sh600449": "宁夏建材",      # 宁夏建材
    "sz000885": "同力水泥",      # 同力水泥
    "sh600318": "巢东股份",      # 巢东股份（新力金融）
    "sz002233": "塔牌集团",      # 塔牌集团
    "sh600539": "狮头股份",      # 狮头股份
    "sz000937": "冀中能源",      # 冀中能源（含水泥业务）
}

def fetch_cement_financial_data():
    """获取水泥行业财务数据"""
    client = XueqiuClient()

    all_data = []

    for symbol, name in CEMENT_STOCKS.items():
        print(f"正在获取 {name} ({symbol}) 的数据...")
        try:
            data = client.fetch(symbol)
            all_data.append({
                'symbol': symbol,
                'name': name,
                'data': data
            })
        except Exception as e:
            print(f"  获取失败: {e}")
            continue

    return all_data

def extract_key_metrics(data_list, start_year=2020):
    """提取关键财务指标"""

    records = []

    for item in data_list:
        symbol = item['symbol']
        name = item['name']
        fin_data = item['data']

        # 获取利润表数据
        income_df = fin_data.income.to_dataframe() if fin_data.income else None
        # 获取资产负债表数据
        balance_df = fin_data.balance.to_dataframe() if fin_data.balance else None
        # 获取现金流量表数据
        cashflow_df = fin_data.cash_flow.to_dataframe() if fin_data.cash_flow else None
        # 获取财务指标数据
        indicator_df = fin_data.indicator.to_dataframe() if fin_data.indicator else None

        # 筛选年报数据 (2020-2025)
        for year in range(start_year, 2026):
            year_str = str(year)

            record = {
                '股票代码': symbol,
                '公司名称': name,
                '年份': year,
            }

            # 从利润表提取
            if income_df is not None and not income_df.empty:
                year_data = income_df[(income_df['year'] == year_str) & (income_df['period'] == 'Q4')]

                if not year_data.empty:
                    # 营业收入 (total_revenue)
                    revenue = year_data[year_data['original_field'] == 'total_revenue']['value'].values
                    record['营业收入(亿元)'] = float(revenue[0]) / 1e8 if len(revenue) > 0 and revenue[0] else None

                    # 净利润 (net_profit)
                    net_profit = year_data[year_data['original_field'] == 'net_profit']['value'].values
                    record['净利润(亿元)'] = float(net_profit[0]) / 1e8 if len(net_profit) > 0 and net_profit[0] else None

                    # 营业成本 (operating_costs)
                    cost = year_data[year_data['original_field'] == 'operating_costs']['value'].values
                    record['营业成本(亿元)'] = float(cost[0]) / 1e8 if len(cost) > 0 and cost[0] else None

            # 从现金流量表提取
            if cashflow_df is not None and not cashflow_df.empty:
                year_data = cashflow_df[(cashflow_df['year'] == year_str) & (cashflow_df['period'] == 'Q4')]

                if not year_data.empty:
                    # 经营活动现金流 (ncf_from_oa)
                    ocf = year_data[year_data['original_field'] == 'ncf_from_oa']['value'].values
                    record['经营活动现金流(亿元)'] = float(ocf[0]) / 1e8 if len(ocf) > 0 and ocf[0] else None

                    # 资本支出（购建固定资产支付的现金 cash_paid_for_assets）
                    capex = year_data[year_data['original_field'] == 'cash_paid_for_assets']['value'].values
                    capex_val = float(capex[0]) / 1e8 if len(capex) > 0 and capex[0] else 0

                    # 自由现金流 = 经营现金流 - 资本支出
                    if record.get('经营活动现金流(亿元)') is not None and capex_val:
                        record['自由现金流(亿元)'] = record['经营活动现金流(亿元)'] - capex_val

            # 从资产负债表提取
            if balance_df is not None and not balance_df.empty:
                year_data = balance_df[(balance_df['year'] == year_str) & (balance_df['period'] == 'Q4')]

                if not year_data.empty:
                    # 总资产 (total_assets)
                    total_assets = year_data[year_data['original_field'] == 'total_assets']['value'].values
                    total_assets_val = float(total_assets[0]) / 1e8 if len(total_assets) > 0 and total_assets[0] else None

                    # 总负债 (total_liab)
                    total_liab = year_data[year_data['original_field'] == 'total_liab']['value'].values
                    total_liab_val = float(total_liab[0]) / 1e8 if len(total_liab) > 0 and total_liab[0] else None

                    record['总资产(亿元)'] = total_assets_val
                    record['总负债(亿元)'] = total_liab_val

                    # 资产负债率
                    if total_assets_val and total_liab_val and total_assets_val > 0:
                        record['资产负债率(%)'] = round(total_liab_val / total_assets_val * 100, 2)

            # 从财务指标提取
            if indicator_df is not None and not indicator_df.empty:
                year_data = indicator_df[(indicator_df['year'] == year_str) & (indicator_df['period'] == 'Q4')]

                if not year_data.empty:
                    # 毛利率 (gross_selling_rate)
                    gross_margin = year_data[year_data['original_field'] == 'gross_selling_rate']['value'].values
                    if len(gross_margin) > 0 and gross_margin[0]:
                        record['毛利率(%)'] = round(float(gross_margin[0]), 2)

                    # 净利率 (net_selling_rate)
                    net_margin = year_data[year_data['original_field'] == 'net_selling_rate']['value'].values
                    if len(net_margin) > 0 and net_margin[0]:
                        record['净利率(%)'] = round(float(net_margin[0]), 2)

            # 只添加有数据的记录
            if record.get('营业收入(亿元)') is not None:
                records.append(record)

    return pd.DataFrame(records)

def create_pivot_tables(df, writer):
    """创建按指标分表的数据透视表"""

    # 定义需要分表的指标
    metrics = [
        ('营业收入(亿元)', '营业收入'),
        ('净利润(亿元)', '净利润'),
        ('毛利率(%)', '毛利率'),
        ('净利率(%)', '净利率'),
        ('经营活动现金流(亿元)', '经营现金流'),
        ('自由现金流(亿元)', '自由现金流'),
        ('资产负债率(%)', '资产负债率'),
    ]

    for col, sheet_name in metrics:
        if col in df.columns:
            # 创建透视表：行=公司名称，列=年份
            pivot = df.pivot_table(
                index='公司名称',
                columns='年份',
                values=col,
                aggfunc='first'
            )
            # 按最新年份营收排序
            latest_year = pivot.columns.max()
            pivot = pivot.sort_values(latest_year, ascending=False)
            # 保留两位小数
            pivot = pivot.round(2)
            # 写入工作表
            pivot.to_excel(writer, sheet_name=sheet_name)
            print(f"   创建工作表: {sheet_name}")

def main():
    """主函数"""
    print("=" * 50)
    print("水泥行业上市公司财务数据分析")
    print("=" * 50)

    # 获取数据
    print("\n1. 正在从雪球获取财务数据...")
    data_list = fetch_cement_financial_data()
    print(f"   成功获取 {len(data_list)} 家公司数据")

    # 提取关键指标
    print("\n2. 正在提取关键财务指标...")
    df = extract_key_metrics(data_list, start_year=2020)

    if df.empty:
        print("   未获取到有效数据")
        return

    print(f"   提取了 {len(df)} 条记录")

    # 保存到Excel
    output_path = Path(__file__).parent.parent / "data" / "水泥行业财务分析.xlsx"
    print(f"\n3. 正在保存到 {output_path}...")

    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
        # 创建按指标分表的透视表
        print("\n   创建分指标工作表:")
        create_pivot_tables(df, writer)

        # 创建原始数据表（放在最后）
        df_sorted = df.sort_values(['公司名称', '年份'])
        df_sorted.to_excel(writer, sheet_name='原始数据', index=False)
        print("   创建工作表: 原始数据")

    print(f"\n完成！数据已保存到 {output_path}")

    # 显示简要统计
    print("\n" + "=" * 50)
    print("数据概览")
    print("=" * 50)
    print(f"\n公司数量: {df['公司名称'].nunique()} 家")
    print(f"数据年份: {df['年份'].min()} - {df['年份'].max()}")
    print(f"\n工作表列表:")
    print("   - 营业收入: 各公司各年营业收入对比")
    print("   - 净利润: 各公司各年净利润对比")
    print("   - 毛利率: 各公司各年毛利率对比")
    print("   - 净利率: 各公司各年净利率对比")
    print("   - 经营现金流: 各公司各年经营现金流对比")
    print("   - 自由现金流: 各公司各年自由现金流对比")
    print("   - 资产负债率: 各公司各年资产负债率对比")
    print("   - 原始数据: 完整明细数据")

if __name__ == "__main__":
    main()
