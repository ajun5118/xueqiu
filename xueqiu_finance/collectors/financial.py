"""财务数据采集函数

从雪球API、东方财富API采集财务指标、公司概览、分红、可比公司数据。

数据源优先级：
- 公司概览：雪球优先，东方财富回退
- 分红数据：雪球优先，东方财富回退
- 财务指标：雪球API
- 可比公司：雪球API
"""
import re
import logging
from datetime import date
from typing import Optional

from xueqiu_finance.collectors.xueqiu import XueqiuClient
from xueqiu_finance.collectors.utils import normalize_symbol
from xueqiu_finance.config import ORG_TYPE_DISPLAY

logger = logging.getLogger(__name__)


def resolve_symbol(name_or_code: str) -> str:
    """将公司名称或股票代码解析为标准化的雪球格式代码

    支持以下输入格式：
    - 纯数字代码：'688270' → 'sh688270'
    - 带前缀代码：'SH688270' → 'sh688270'
    - 公司名称：'臻镭科技' → 'sh688270'（通过雪球搜索API）
    - 部分匹配：'茅台' → 'sh600519'

    Args:
        name_or_code: 股票代码或公司名称

    Returns:
        标准化代码（如'sh688270'），未找到返回空字符串
    """
    # 1. 先尝试纯代码格式化（输入为纯数字或已有sh/sz前缀）
    stripped = name_or_code.strip()
    code_only = re.sub(r'[^0-9]', '', stripped)

    if code_only and len(code_only) == 6:
        # 纯6位数字，直接格式化
        return normalize_symbol(stripped)

    # 2. 非纯数字，尝试雪球搜索API
    try:
        from xueqiu_finance.collectors.xueqiu_signed_client import XueqiuSignedClient
        client = XueqiuSignedClient()
        client.init()
        results = client.suggest_stock(stripped, count=10)

        if results:
            # 优先选A股/科创板（stock_type=11或82）且状态正常的结果
            for item in results:
                if item.get('state') == 1 and item.get('stock_type') in (11, 82):
                    code = item.get('code', '')
                    if code:
                        return code.lower()  # SH688270 → sh688270
            # 次选：任何正常状态的股票（含科创板stock_type=82）
            for item in results:
                if item.get('state') == 1:
                    code = item.get('code', '')
                    if code:
                        return code.lower()
    except Exception as e:
        logger.warning(f'雪球股票搜索失败: {e}')

    # 3. 搜索失败，回退到normalize_symbol（可能产生无效代码）
    if code_only:
        return normalize_symbol(code_only)
    return ''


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


def collect_company_overview_xueqiu(symbol: str) -> Optional[dict]:
    """采集公司概览数据（雪球行情）

    利用雪球 get_quote() 获取行情，字段比东方财富更丰富（含 industry, pe_ttm）。

    Args:
        symbol: 标准化股票代码，如 sh688270

    Returns:
        公司概览字典，包含 name, price, market_cap, pe_ttm, pb, industry 等；
        失败返回 None
    """
    try:
        from xueqiu_finance.collectors.xueqiu_signed_client import XueqiuSignedClient
        client = XueqiuSignedClient()
        client.init()
        quote = client.get_quote(symbol.upper())  # sh688270 → SH688270
        if not quote:
            return None

        return {
            'symbol': symbol,
            'name': quote.get('name', ''),
            'price': quote.get('current'),
            'change_pct': quote.get('percent'),
            'market_cap': round(quote['market_capital'] / 1e8, 2) if quote.get('market_capital') else None,
            'circ_market_cap': round(quote['float_market_capital'] / 1e8, 2) if quote.get('float_market_capital') else None,
            'pe_ttm': quote.get('pe_ttm'),
            'pe_dynamic': quote.get('pe_ttm'),  # 兼容旧字段名
            'pb': quote.get('pb'),
            'high': quote.get('high'),
            'low': quote.get('low'),
            'pre_close': quote.get('last_close'),
            'turnover_rate': quote.get('turnover_rate'),
            'industry': quote.get('industry'),
        }
    except Exception as e:
        logger.warning(f'雪球行情采集失败: {e}')
        return None


def collect_company_overview(symbol: str) -> dict:
    """采集公司概览数据（雪球优先，东方财富回退）

    先尝试雪球行情API（字段更丰富），失败则回退到东方财富。

    Args:
        symbol: 标准化股票代码，如 sh600585

    Returns:
        公司概览字典，包含市值、股价、估值等字段
    """
    # 雪球优先
    result = collect_company_overview_xueqiu(symbol)
    if result:
        result['_source'] = 'xueqiu'
        return result

    # 回退到东方财富
    logger.info('雪球行情失败，回退到东方财富')
    from xueqiu_finance.collectors.eastmoney.client import EastMoneyClient
    client = EastMoneyClient()
    quote = client.fetch_quote(symbol)

    result = {
        'symbol': quote.symbol,
        'name': quote.name,
        'price': quote.price,
        'change_pct': quote.change_pct,
        'market_cap': round(quote.market_cap / 1e8, 2) if quote.market_cap else None,
        'circ_market_cap': round(quote.circ_market_cap / 1e8, 2) if quote.circ_market_cap else None,
        'pe_dynamic': quote.pe_dynamic if quote.pe_dynamic else None,
        'pb': quote.pb if quote.pb else None,
        'high': quote.high,
        'low': quote.low,
        'pre_close': quote.pre_close,
        'turnover_rate': quote.turnover_rate,
        '_source': 'eastmoney',
    }
    return result


def collect_dividend_xueqiu(symbol: str, years: int = 5) -> Optional[list]:
    """采集雪球分红送配数据

    利用雪球 f10/cn/bonus.json 获取分红记录。

    Args:
        symbol: 标准化股票代码
        years: 获取年数（默认5年）

    Returns:
        分红记录列表，格式兼容 collect_dividend() 输出；
        失败返回 None
    """
    try:
        from xueqiu_finance.collectors.xueqiu_signed_client import XueqiuSignedClient
        client = XueqiuSignedClient()
        client.init()
        data = client.get_bonus(symbol.upper())
        if not data or 'items' not in data:
            return None

        records = []
        now_year = date.today().year
        min_year = now_year - years

        for item in data['items']:
            # 提取年度（从 dividend_year 字段获取，如"2025年报"）
            div_year = item.get('dividend_year', '') or ''
            year_match = re.search(r'(\d{4})', div_year)
            if not year_match:
                continue
            yr = int(year_match.group(1))
            if yr < min_year:
                continue

            # 解析分红方案：如 "10派4.26元(实施方案)"、"10送4.9股(实施方案)"
            plan = item.get('plan_explain', '') or ''
            cash_per_10 = None
            stock_per_10 = None

            m_cash = re.search(r'派([\d.]+)元', plan)
            if m_cash:
                cash_per_10 = float(m_cash.group(1))
            m_stock = re.search(r'送([\d.]+)股', plan)
            if m_stock:
                stock_per_10 = float(m_stock.group(1))
            m_conv = re.search(r'转([\d.]+)股', plan)
            if m_conv:
                conv = float(m_conv.group(1))
                stock_per_10 = (stock_per_10 or 0) + conv

            # 除权除息日（时间戳转日期）
            ex_ts = item.get('ashare_ex_dividend_date')
            if ex_ts:
                from datetime import datetime
                ex_date = datetime.fromtimestamp(ex_ts / 1000).strftime('%Y-%m-%d')
            else:
                ex_date = ''

            if cash_per_10 or stock_per_10:
                records.append({
                    '年度': yr,
                    '每10股派息(元)': cash_per_10,
                    '每10股送转(股)': stock_per_10,
                    '分红总额(亿元)': None,  # 雪球API未直接提供分红总额
                    '除权除息日': ex_date,
                })

        return sorted(records, key=lambda x: x['年度'], reverse=True)

    except Exception as e:
        logger.warning(f'雪球分红数据采集失败: {e}')
        return None


def collect_dividend(symbol: str, years: int) -> list:
    """采集分红送转数据（雪球优先，东方财富回退）

    先尝试雪球 F10 分红API，失败则回退到东方财富。

    Args:
        symbol: 标准化股票代码
        years: 获取年数

    Returns:
        分红记录列表
    """
    # 雪球优先
    result = collect_dividend_xueqiu(symbol, years)
    if result is not None:
        return result

    # 回退到东方财富
    logger.info('雪球分红失败，回退到东方财富')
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
        '_source': peers._source,
        '_error': peers._error,
    }
