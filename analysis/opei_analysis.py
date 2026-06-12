# 欧派家居财务基本分析脚本
# 使用雪球API获取数据

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from xueqiu_finance import XueqiuClient
import pandas as pd

# 欧派家居集团股份有限公司
# 股票代码: 603833 (上海证券交易所)
OPEI_SYMBOL = "sh603833"


def fetch_opei_financial_data():
    """获取欧派家居财务数据"""
    client = XueqiuClient()

    print(f"正在获取欧派家居 ({OPEI_SYMBOL}) 的财务数据...")
    try:
        data = client.fetch(OPEI_SYMBOL)
        return data
    except Exception as e:
        print(f"获取失败: {e}")
        return None


def extract_key_metrics(fin_data, start_year=2018):
    """提取关键财务指标"""

    records = []

    # 获取各报表数据
    income_df = fin_data.income.to_dataframe() if fin_data.income else None
    balance_df = fin_data.balance.to_dataframe() if fin_data.balance else None
    cashflow_df = fin_data.cash_flow.to_dataframe() if fin_data.cash_flow else None
    indicator_df = fin_data.indicator.to_dataframe() if fin_data.indicator else None

    # 筛选年报数据
    for year in range(start_year, 2026):
        year_str = str(year)

        record = {
            '年份': year,
        }

        # 从利润表提取
        if income_df is not None and not income_df.empty:
            year_data = income_df[(income_df['year'] == year_str) & (income_df['period'] == 'Q4')]

            if not year_data.empty:
                # 营业收入
                revenue = year_data[year_data['original_field'] == 'total_revenue']['value'].values
                record['营业收入(亿元)'] = float(revenue[0]) / 1e8 if len(revenue) > 0 and revenue[0] else None

                # 净利润
                net_profit = year_data[year_data['original_field'] == 'net_profit']['value'].values
                record['净利润(亿元)'] = float(net_profit[0]) / 1e8 if len(net_profit) > 0 and net_profit[0] else None

                # 归属母公司净利润 (net_profit_atsopc)
                net_profit_attr = year_data[year_data['original_field'] == 'net_profit_atsopc']['value'].values
                record['归母净利润(亿元)'] = float(net_profit_attr[0]) / 1e8 if len(net_profit_attr) > 0 and net_profit_attr[0] else None

                # 营业成本
                cost = year_data[year_data['original_field'] == 'operating_costs']['value'].values
                record['营业成本(亿元)'] = float(cost[0]) / 1e8 if len(cost) > 0 and cost[0] else None

                # 销售费用 (sales_fee)
                sales_exp = year_data[year_data['original_field'] == 'sales_fee']['value'].values
                record['销售费用(亿元)'] = float(sales_exp[0]) / 1e8 if len(sales_exp) > 0 and sales_exp[0] else None

                # 管理费用 (manage_fee)
                admin_exp = year_data[year_data['original_field'] == 'manage_fee']['value'].values
                record['管理费用(亿元)'] = float(admin_exp[0]) / 1e8 if len(admin_exp) > 0 and admin_exp[0] else None

                # 研发费用
                rd_exp = year_data[year_data['original_field'] == 'research_expense']['value'].values
                if len(rd_exp) == 0:
                    rd_exp = year_data[year_data['original_field'] == 'rd_expenses']['value'].values
                record['研发费用(亿元)'] = float(rd_exp[0]) / 1e8 if len(rd_exp) > 0 and rd_exp[0] else None

        # 从现金流量表提取
        if cashflow_df is not None and not cashflow_df.empty:
            year_data = cashflow_df[(cashflow_df['year'] == year_str) & (cashflow_df['period'] == 'Q4')]

            if not year_data.empty:
                # 经营活动现金流
                ocf = year_data[year_data['original_field'] == 'ncf_from_oa']['value'].values
                record['经营活动现金流(亿元)'] = float(ocf[0]) / 1e8 if len(ocf) > 0 and ocf[0] else None

                # 资本支出
                capex = year_data[year_data['original_field'] == 'cash_paid_for_assets']['value'].values
                capex_val = float(capex[0]) / 1e8 if len(capex) > 0 and capex[0] else 0

                # 自由现金流
                if record.get('经营活动现金流(亿元)') is not None:
                    record['自由现金流(亿元)'] = record['经营活动现金流(亿元)'] - capex_val

        # 从资产负债表提取
        if balance_df is not None and not balance_df.empty:
            year_data = balance_df[(balance_df['year'] == year_str) & (balance_df['period'] == 'Q4')]

            if not year_data.empty:
                # 总资产
                total_assets = year_data[year_data['original_field'] == 'total_assets']['value'].values
                total_assets_val = float(total_assets[0]) / 1e8 if len(total_assets) > 0 and total_assets[0] else None

                # 总负债
                total_liab = year_data[year_data['original_field'] == 'total_liab']['value'].values
                total_liab_val = float(total_liab[0]) / 1e8 if len(total_liab) > 0 and total_liab[0] else None

                # 净资产（归属母公司股东权益 total_quity_atsopc）
                net_assets = year_data[year_data['original_field'] == 'total_quity_atsopc']['value'].values
                net_assets_val = float(net_assets[0]) / 1e8 if len(net_assets) > 0 and net_assets[0] else None

                record['总资产(亿元)'] = total_assets_val
                record['总负债(亿元)'] = total_liab_val
                record['净资产(亿元)'] = net_assets_val

                # 资产负债率
                if total_assets_val and total_liab_val and total_assets_val > 0:
                    record['资产负债率(%)'] = round(total_liab_val / total_assets_val * 100, 2)

                # 存货
                inventory = year_data[year_data['original_field'] == 'inventory']['value'].values
                record['存货(亿元)'] = float(inventory[0]) / 1e8 if len(inventory) > 0 and inventory[0] else None

                # 应收账款
                receivables = year_data[year_data['original_field'] == 'account_receivable']['value'].values
                record['应收账款(亿元)'] = float(receivables[0]) / 1e8 if len(receivables) > 0 and receivables[0] else None

        # 从财务指标提取
        if indicator_df is not None and not indicator_df.empty:
            year_data = indicator_df[(indicator_df['year'] == year_str) & (indicator_df['period'] == 'Q4')]

            if not year_data.empty:
                # 毛利率
                gross_margin = year_data[year_data['original_field'] == 'gross_selling_rate']['value'].values
                if len(gross_margin) > 0 and gross_margin[0]:
                    record['毛利率(%)'] = round(float(gross_margin[0]), 2)

                # 净利率
                net_margin = year_data[year_data['original_field'] == 'net_selling_rate']['value'].values
                if len(net_margin) > 0 and net_margin[0]:
                    record['净利率(%)'] = round(float(net_margin[0]), 2)

                # ROE (avg_roe)
                roe = year_data[year_data['original_field'] == 'avg_roe']['value'].values
                if len(roe) > 0 and roe[0]:
                    record['ROE(%)'] = round(float(roe[0]), 2)

                # ROA (net_interest_of_total_assets)
                roa = year_data[year_data['original_field'] == 'net_interest_of_total_assets']['value'].values
                if len(roa) > 0 and roa[0]:
                    record['ROA(%)'] = round(float(roa[0]), 2)

                # 存货周转天数 (inventory_turnover_days)
                inv_turnover = year_data[year_data['original_field'] == 'inventory_turnover_days']['value'].values
                if len(inv_turnover) > 0 and inv_turnover[0]:
                    record['存货周转天数'] = round(float(inv_turnover[0]), 2)

                # 应收账款周转天数 (receivable_turnover_days)
                ar_turnover = year_data[year_data['original_field'] == 'receivable_turnover_days']['value'].values
                if len(ar_turnover) > 0 and ar_turnover[0]:
                    record['应收账款周转天数'] = round(float(ar_turnover[0]), 2)

        # 计算同比增长率
        if record.get('营业收入(亿元)') is not None:
            records.append(record)

    df = pd.DataFrame(records)

    # 计算同比增长率
    df['营收同比(%)'] = df['营业收入(亿元)'].pct_change(fill_method=None) * 100
    df['净利润同比(%)'] = df['归母净利润(亿元)'].pct_change(fill_method=None) * 100
    df['营收同比(%)'] = df['营收同比(%)'].round(2)
    df['净利润同比(%)'] = df['净利润同比(%)'].round(2)

    return df


def calculate_derived_metrics(df):
    """计算衍生指标"""

    # 费用率
    if '营业收入(亿元)' in df.columns and '销售费用(亿元)' in df.columns:
        df['销售费用率(%)'] = (df['销售费用(亿元)'] / df['营业收入(亿元)'] * 100).round(2)
    if '营业收入(亿元)' in df.columns and '管理费用(亿元)' in df.columns:
        df['管理费用率(%)'] = (df['管理费用(亿元)'] / df['营业收入(亿元)'] * 100).round(2)
    if '营业收入(亿元)' in df.columns and '研发费用(亿元)' in df.columns:
        df['研发费用率(%)'] = (df['研发费用(亿元)'] / df['营业收入(亿元)'] * 100).round(2)

    # 净现比（经营现金流/净利润）
    if '经营活动现金流(亿元)' in df.columns and '归母净利润(亿元)' in df.columns:
        df['净现比'] = (df['经营活动现金流(亿元)'] / df['归母净利润(亿元)']).round(2)

    # 总资产周转率（营收/平均总资产）
    if '营业收入(亿元)' in df.columns and '总资产(亿元)' in df.columns:
        avg_assets = df['总资产(亿元)'].rolling(2).mean()
        df['总资产周转率'] = (df['营业收入(亿元)'] / avg_assets).round(2)

    return df


def generate_analysis_report(df):
    """生成分析报告"""

    report = []
    report.append("=" * 60)
    report.append("欧派家居(603833) 财务基本分析报告")
    report.append("=" * 60)

    # 1. 成长性分析
    report.append("\n【一、成长性分析】")
    report.append("-" * 40)

    latest = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else None

    report.append(f"\n最新年度: {int(latest['年份'])}年")

    # 安全格式化函数
    def fmt(val, suffix=""):
        if pd.isna(val) or val is None:
            return "N/A"
        return f"{val:.2f}{suffix}"

    report.append(f"  营业收入: {fmt(latest.get('营业收入(亿元)'))} 亿元")
    report.append(f"  同比增长: {fmt(latest.get('营收同比(%)'), '%')}")
    report.append(f"  归母净利润: {fmt(latest.get('归母净利润(亿元)'))} 亿元")
    report.append(f"  同比增长: {fmt(latest.get('净利润同比(%)'), '%')}")

    # 计算复合增长率
    if len(df) >= 3:
        first_year = df.iloc[0]
        years = latest['年份'] - first_year['年份']
        rev_first = first_year.get('营业收入(亿元)')
        rev_last = latest.get('营业收入(亿元)')
        profit_first = first_year.get('归母净利润(亿元)')
        profit_last = latest.get('归母净利润(亿元)')
        if years > 0 and rev_first and rev_first > 0 and rev_last:
            cagr_revenue = ((rev_last / rev_first) ** (1/years) - 1) * 100
            cagr_profit = ((profit_last / profit_first) ** (1/years) - 1) * 100 if profit_first and profit_first > 0 else None
            report.append(f"\n{int(first_year['年份'])}-{int(latest['年份'])}年复合增长率:")
            report.append(f"  营收CAGR: {cagr_revenue:.2f}%")
            if cagr_profit:
                report.append(f"  净利润CAGR: {cagr_profit:.2f}%")

    # 2. 盈利能力分析
    report.append("\n\n【二、盈利能力分析】")
    report.append("-" * 40)
    report.append(f"\n毛利率: {fmt(latest.get('毛利率(%)'), '%')}")
    report.append(f"净利率: {fmt(latest.get('净利率(%)'), '%')}")
    report.append(f"ROE: {fmt(latest.get('ROE(%)'), '%')}")
    report.append(f"ROA: {fmt(latest.get('ROA(%)'), '%')}")

    if '销售费用率(%)' in df.columns:
        report.append(f"\n销售费用率: {fmt(latest.get('销售费用率(%)'), '%')}")
    if '管理费用率(%)' in df.columns:
        report.append(f"管理费用率: {fmt(latest.get('管理费用率(%)'), '%')}")
    if '研发费用率(%)' in df.columns:
        report.append(f"研发费用率: {fmt(latest.get('研发费用率(%)'), '%')}")

    # 3. 财务健康度分析
    report.append("\n\n【三、财务健康度分析】")
    report.append("-" * 40)
    report.append(f"\n资产负债率: {fmt(latest.get('资产负债率(%)'), '%')}")
    report.append(f"总资产: {fmt(latest.get('总资产(亿元)'))} 亿元")
    report.append(f"净资产: {fmt(latest.get('净资产(亿元)'))} 亿元")
    report.append(f"存货: {fmt(latest.get('存货(亿元)'))} 亿元")
    if '应收账款(亿元)' in df.columns:
        report.append(f"应收账款: {fmt(latest.get('应收账款(亿元)'))} 亿元")

    # 4. 现金流分析
    report.append("\n\n【四、现金流分析】")
    report.append("-" * 40)
    report.append(f"\n经营活动现金流: {fmt(latest.get('经营活动现金流(亿元)'))} 亿元")
    report.append(f"自由现金流: {fmt(latest.get('自由现金流(亿元)'))} 亿元")
    if '净现比' in df.columns:
        report.append(f"净现比: {fmt(latest.get('净现比'))}")

    # 5. 运营效率分析
    report.append("\n\n【五、运营效率分析】")
    report.append("-" * 40)
    report.append(f"\n存货周转天数: {fmt(latest.get('存货周转天数'))} 天")
    if '应收账款周转天数' in df.columns:
        report.append(f"应收账款周转天数: {fmt(latest.get('应收账款周转天数'))} 天")
    if '总资产周转率' in df.columns:
        report.append(f"总资产周转率: {fmt(latest.get('总资产周转率'))} 次")

    # 6. 趋势分析
    report.append("\n\n【六、近年趋势分析】")
    report.append("-" * 40)

    # 显示近5年数据 - 只选择存在的列
    available_cols = ['年份', '营业收入(亿元)', '归母净利润(亿元)',
                      '毛利率(%)', '净利率(%)', 'ROE(%)', '资产负债率(%)']
    existing_cols = [col for col in available_cols if col in df.columns]
    recent = df.tail(5)[existing_cols].copy()
    report.append("\n近5年核心指标:")
    report.append(recent.to_string(index=False))

    return "\n".join(report)


def main():
    """主函数"""
    print("=" * 60)
    print("欧派家居(603833) 财务基本分析")
    print("=" * 60)

    # 获取数据
    print("\n1. 正在从雪球获取财务数据...")
    fin_data = fetch_opei_financial_data()

    if fin_data is None:
        print("获取数据失败，程序退出")
        return

    print(f"   成功获取数据，公司名称: {fin_data.name}")

    # 提取关键指标
    print("\n2. 正在提取关键财务指标...")
    df = extract_key_metrics(fin_data, start_year=2018)

    if df.empty:
        print("   未获取到有效数据")
        return

    # 计算衍生指标
    print("\n3. 正在计算衍生指标...")
    df = calculate_derived_metrics(df)

    # 保存到Excel
    output_path = Path(__file__).parent.parent / "data" / "欧派家居财务分析.xlsx"
    print(f"\n4. 正在保存到 {output_path}...")

    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
        # 主要指标表
        df.to_excel(writer, sheet_name='主要指标', index=False)

        # 利润表数据
        if fin_data.income:
            income_df = fin_data.income.to_dataframe()
            income_pivot = income_df[(income_df['period'] == 'Q4')].pivot_table(
                index='field_name',
                columns='year',
                values='value',
                aggfunc='first'
            )
            income_pivot.to_excel(writer, sheet_name='利润表')

        # 资产负债表数据
        if fin_data.balance:
            balance_df = fin_data.balance.to_dataframe()
            balance_pivot = balance_df[(balance_df['period'] == 'Q4')].pivot_table(
                index='field_name',
                columns='year',
                values='value',
                aggfunc='first'
            )
            balance_pivot.to_excel(writer, sheet_name='资产负债表')

        # 现金流量表数据
        if fin_data.cash_flow:
            cashflow_df = fin_data.cash_flow.to_dataframe()
            cashflow_pivot = cashflow_df[(cashflow_df['period'] == 'Q4')].pivot_table(
                index='field_name',
                columns='year',
                values='value',
                aggfunc='first'
            )
            cashflow_pivot.to_excel(writer, sheet_name='现金流量表')

        # 财务指标数据
        if fin_data.indicator:
            indicator_df = fin_data.indicator.to_dataframe()
            indicator_pivot = indicator_df[(indicator_df['period'] == 'Q4')].pivot_table(
                index='field_name',
                columns='year',
                values='value',
                aggfunc='first'
            )
            indicator_pivot.to_excel(writer, sheet_name='财务指标')

    print(f"   数据已保存")

    # 生成分析报告
    print("\n5. 生成分析报告...")
    report = generate_analysis_report(df)

    # 保存报告
    report_path = Path(__file__).parent.parent / "data" / "欧派家居分析报告.txt"
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(report)

    # 打印报告
    print(report)

    print(f"\n完成！")
    print(f"  Excel文件: {output_path}")
    print(f"  分析报告: {report_path}")


if __name__ == "__main__":
    main()
