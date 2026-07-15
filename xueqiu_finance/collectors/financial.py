"""财务数据采集函数

从雪球API、东方财富API采集财务指标、公司概览、分红、可比公司数据。
"""
import re
from datetime import date

from xueqiu_finance.collectors.xueqiu import XueqiuClient
from xueqiu_finance.config import ORG_TYPE_DISPLAY


def collect_financial_metrics(symbol: str, years: int) -> dict:
    """采集雪球财务指标（5年+最近一季）"""
    client = XueqiuClient()
    data = client.fetch_financial(symbol, period_type='Q4', count=years + 2)

    result = {'symbol': symbol, 'years': [], 'metrics': {}, 'latest_quarter': {}}

    # 公司基本信息
    result['name'] = data.name
    result['org_type'] = data.org_type
    result['industry_name'] = ORG_TYPE_DISPLAY.get(data.org_type, '')

    # 获取年份列表
    year_list = []
    if data.income and data.income.records:
        for item in data.income.records:
            rn = item.get('report_name', '')
            m = re.match(r'(\d{4})', rn)
            if m:
                year_list.append(m.group(1))
    year_list = sorted(set(year_list), reverse=True)[:years]
    year_list.sort()
    # 确保 year_list 与 DataFrame year 列类型一致（DataFrame 中 year 为 str）
    result['years'] = year_list

    # 指标定义: (field_key, source, display_name, unit_divisor)
    indicators = [
        ('total_revenue', 'income', '营业收入', 1e8),
        ('net_profit_atsopc', 'income', '归母净利润', 1e8),
        ('gross_selling_rate', 'indicator', '毛利率', 1),
        ('net_selling_rate', 'indicator', '净利率', 1),
        ('avg_roe', 'indicator', 'ROE', 1),
        ('asset_liab_ratio', 'indicator', '资产负债率', 1),
        ('ncf_from_oa', 'cash_flow', '经营现金流', 1e8),
        ('cash_paid_for_assets', 'cash_flow', '资本支出', 1e8),
        ('operating_income_yoy', 'indicator', '营收增长率', 1),
        ('net_profit_atsopc_yoy', 'indicator', '净利润增长率', 1),
    ]

    for field_key, source, display_name, divisor in indicators:
        report = getattr(data, source, None)
        if report is None:
            continue
        df = report.to_dataframe()
        if df is None or df.empty:
            continue
        year_df = df[(df['period'] == 'Q4') & (df['year'].isin(year_list))]
        field_df = year_df[year_df['original_field'] == field_key]

        values = {}
        for y in year_list:
            y_data = field_df[field_df['year'] == y]['value']
            if not y_data.empty:
                try:
                    v = float(y_data.values[0])
                    values[y] = round(v / divisor, 2) if divisor != 1 else round(v, 2)
                except (ValueError, TypeError):
                    values[y] = None
            else:
                values[y] = None
        result['metrics'][display_name] = values

    # 计算自由现金流（API不直接提供）
    ocf = result['metrics'].get('经营现金流', {})
    capex = result['metrics'].get('资本支出', {})
    fcf = {}
    for y in year_list:
        o, c = ocf.get(y), capex.get(y)
        fcf[y] = round(o - c, 2) if o is not None and c is not None else None
    result['metrics']['自由现金流'] = fcf

    # 最近一季数据
    data_q = client.fetch_financial(symbol, period_type='all', count=4)
    if data_q.income and data_q.income.records:
        for item in data_q.income.records:
            rn = item.get('report_name', '')
            if '年报' not in rn:
                ym = re.match(r'(\d{4})', rn)
                period = 'Q1' if '一季' in rn else ('Q2' if '中报' in rn or '半年' in rn else ('Q3' if '三季' in rn else ''))
                if ym and period:
                    result['latest_quarter'] = {'label': f'{ym.group(1)}年{period}'}
                    rev = item.get('total_revenue')
                    if rev:
                        try:
                            result['latest_quarter']['营业收入'] = round(float(rev if not isinstance(rev, list) else rev[0]) / 1e8, 2)
                        except:
                            pass
                    np = item.get('net_profit_atsopc')
                    if np:
                        try:
                            result['latest_quarter']['归母净利润'] = round(float(np if not isinstance(np, list) else np[0]) / 1e8, 2)
                        except:
                            pass
                    break

    return result


def collect_company_overview(symbol: str) -> dict:
    """采集公司概览数据（市值、股价、PE/PB等行情信息）

    利用东方财富实时行情API，补充公司概览所需的市值、估值等数据。

    Args:
        symbol: 标准化股票代码，如 sh600585

    Returns:
        公司概览字典，包含市值、股价、估值等字段
    """
    from xueqiu_finance.collectors.eastmoney.client import EastMoneyClient

    client = EastMoneyClient()
    quote = client.fetch_quote(symbol)

    return {
        'symbol': quote.symbol,
        'name': quote.name,
        'price': quote.price,
        'change_pct': quote.change_pct,
        'market_cap': round(quote.market_cap / 1e8, 2) if quote.market_cap else None,  # 亿元
        'circ_market_cap': round(quote.circ_market_cap / 1e8, 2) if quote.circ_market_cap else None,
        'pe_dynamic': quote.pe_dynamic if quote.pe_dynamic else None,
        'pb': quote.pb if quote.pb else None,
        'high': quote.high,
        'low': quote.low,
        'pre_close': quote.pre_close,
        'turnover_rate': quote.turnover_rate,
    }


def collect_dividend(symbol: str, years: int) -> list:
    """采集东方财富分红送转数据"""
    from xueqiu_finance.reports.dividend_fetcher import DividendFetcher
    fetcher = DividendFetcher()
    records = fetcher.fetch(symbol, years=years)
    return fetcher.to_dict_list()


def collect_peers(symbol: str, industry: str = None) -> dict:
    """采集行业可比公司数据"""
    from xueqiu_finance.reports.industry_peers import IndustryPeers
    peers = IndustryPeers()
    peer_list = peers.fetch(symbol, top_n=5, industry_key=industry)
    return {
        'industry_name': peers._industry_name,
        'peers': peers.to_dict_list(),
    }
