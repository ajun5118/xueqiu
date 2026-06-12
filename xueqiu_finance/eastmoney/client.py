"""东方财富数据客户端

统一入口类，提供A股上市公司多维度数据获取。
使用东方财富F10财务分析页面API，数据完整带同比。
"""
import re
import time
from typing import List, Optional, Dict

from .config import (
    REPORT_NAME_MAP, STYLE_MAP, DATE_TYPE_MAP, KLINE_PERIOD_MAP, FQ_TYPE_MAP,
    MARKET_FILTER, QUOTE_FIELDS, REQUEST_DELAY,
)
from .models import (
    FinancialReport, IndicatorData, QuoteData,
    KlineData, ShareholderData, DividendData,
)
from .utils import (
    normalize_code, to_em_code, to_secid, to_secucode,
    CacheManager, request_datacenter_sec, request_push2_list,
    request_push2_stock, request_kline, request_emweb,
    safe_float,
)


class EastMoneyClient:
    """东方财富数据客户端

    支持的数据类型:
    - 财务报表（利润表、资产负债表、现金流量表）— 带同比
    - 财务指标（ROE、毛利率、净利率等）
    - 利润表占比
    - 杜邦分析
    - 实时行情
    - K线历史
    - 股东数据（十大股东、股东户数、机构持仓）
    - 分红送转
    - 行业板块与成分股

    用法:
        client = EastMoneyClient()
        report = client.fetch_financial('600028', 'income')
        df = report.to_dataframe()
    """

    def __init__(self, use_cache: bool = True, cache_dir: str = None):
        self.cache = CacheManager(use_cache, cache_dir)

    # ========== 财务报表 ==========

    def fetch_financial(self, symbol: str, report_type: str = 'income',
                        date_type: str = None, count: int = 20) -> FinancialReport:
        """获取财务报表数据

        数据来自F10财务分析页面，字段完整，每个值带_YOY同比。

        Args:
            symbol: 股票代码，如 '600028', 'sh600028'
            report_type: 报表类型 'income' / 'balance' / 'cashflow'
            date_type: 报告期类型 'annual'/'semi'/'q1'/'q3'，None=全部
            count: 返回记录数

        Returns:
            FinancialReport 对象
        """
        code = normalize_code(symbol)
        secucode = to_secucode(symbol)
        type_name = REPORT_NAME_MAP.get(report_type)
        sty = STYLE_MAP.get(report_type, 'ALL')

        if not type_name:
            raise ValueError(f"不支持的报表类型: {report_type}，可选: income/balance/cashflow")

        # 缓存
        cache_key = f'financial_{code}_{report_type}_{date_type or "all"}'
        cached = self.cache.load(cache_key)
        if cached:
            return FinancialReport(
                symbol=code, name=cached.get('name', ''),
                report_type=report_type, records=cached.get('records', []),
                date_type=DATE_TYPE_MAP.get(date_type, '') if date_type else ''
            )

        # 请求数据
        items = request_datacenter_sec(type_name, secucode, sty, page_size=count)
        if not items:
            return FinancialReport(symbol=code, name='', report_type=report_type,
                                   records=[], date_type='')

        name = items[0].get('SECURITY_NAME_ABBR', '') if items else ''

        # 按报告期筛选
        if date_type:
            dt_code = DATE_TYPE_MAP.get(date_type)
            if dt_code:
                # 新API用 REPORT_TYPE 字段筛选
                type_filter = {'annual': '年报', 'semi': '中报', 'q1': '一季报', 'q3': '三季报'}
                target_type = type_filter.get(date_type)
                if target_type:
                    items = [i for i in items if i.get('REPORT_TYPE') == target_type]

        self.cache.save(cache_key, {'name': name, 'records': items})

        return FinancialReport(
            symbol=code, name=name,
            report_type=report_type, records=items,
            date_type=DATE_TYPE_MAP.get(date_type, '') if date_type else ''
        )

    # ========== 财务指标 ==========

    def fetch_indicators(self, symbol: str, count: int = 20) -> IndicatorData:
        """获取主要财务指标

        包含: ROE、毛利率、净利率、EPS、资产负债率、流动比率、速动比率等

        Args:
            symbol: 股票代码
            count: 返回记录数

        Returns:
            IndicatorData 对象
        """
        code = normalize_code(symbol)
        secucode = to_secucode(symbol)
        type_name = REPORT_NAME_MAP['indicator']
        sty = STYLE_MAP['indicator']

        # 缓存
        cache_key = f'indicator_{code}'
        cached = self.cache.load(cache_key)
        if cached:
            return IndicatorData(
                symbol=code, name=cached.get('name', ''),
                records=cached.get('records', [])
            )

        # 请求
        items = request_datacenter_sec(type_name, secucode, sty, page_size=count)
        if not items:
            return IndicatorData(symbol=code, name='', records=[])

        name = items[0].get('SECURITY_NAME_ABBR', '') if items else ''
        self.cache.save(cache_key, {'name': name, 'records': items})

        return IndicatorData(symbol=code, name=name, records=items)

    # ========== 利润表占比 ==========

    def fetch_income_ratio(self, symbol: str, count: int = 12) -> FinancialReport:
        """获取利润表各项目占营业总收入比

        Args:
            symbol: 股票代码
            count: 返回记录数

        Returns:
            FinancialReport 对象（report_type='income_ratio'）
        """
        code = normalize_code(symbol)
        secucode = to_secucode(symbol)
        type_name = REPORT_NAME_MAP['income_ratio']
        sty = STYLE_MAP['income_ratio']

        cache_key = f'income_ratio_{code}'
        cached = self.cache.load(cache_key)
        if cached:
            return FinancialReport(
                symbol=code, name=cached.get('name', ''),
                report_type='income_ratio', records=cached.get('records', [])
            )

        items = request_datacenter_sec(type_name, secucode, sty, page_size=count)
        if not items:
            return FinancialReport(symbol=code, name='', report_type='income_ratio',
                                   records=[])

        name = items[0].get('SECURITY_NAME_ABBR', '') if items else ''
        self.cache.save(cache_key, {'name': name, 'records': items})

        return FinancialReport(symbol=code, name=name, report_type='income_ratio',
                               records=items)

    # ========== 杜邦分析 ==========

    def fetch_dupont(self, symbol: str, count: int = 12) -> List[Dict]:
        """获取杜邦分析数据

        Args:
            symbol: 股票代码
            count: 返回记录数

        Returns:
            杜邦分析记录列表
        """
        code = normalize_code(symbol)
        secucode = to_secucode(symbol)
        type_name = REPORT_NAME_MAP['dupont']
        sty = STYLE_MAP['dupont']

        cache_key = f'dupont_{code}'
        cached = self.cache.load(cache_key)
        if cached:
            return cached

        items = request_datacenter_sec(type_name, secucode, sty, page_size=count)
        if not items:
            return []

        self.cache.save(cache_key, items)
        return items

    # ========== 实时行情 ==========

    def fetch_quote(self, symbol: str) -> QuoteData:
        """获取个股实时行情"""
        code = normalize_code(symbol)
        secid = to_secid(symbol)

        # 请求字段
        fields = ('f43,f44,f45,f46,f47,f48,f50,f51,f52,f55,f57,f58,f60,'
                  'f116,f117,f162,f167,f168,f169,f170,f171')

        data = request_push2_stock(secid, fields)
        if not data or not data.get('data'):
            return QuoteData(symbol=code, name='')

        d = data['data']
        return QuoteData(
            symbol=code,
            name=d.get('f58', ''),
            price=safe_float(d.get('f43')),
            change_pct=safe_float(d.get('f170')),
            change_amt=safe_float(d.get('f169')),
            open=safe_float(d.get('f46')),
            high=safe_float(d.get('f44')),
            low=safe_float(d.get('f45')),
            pre_close=safe_float(d.get('f60')),
            volume=safe_float(d.get('f47')),
            amount=safe_float(d.get('f48')),
            amplitude=safe_float(d.get('f171')),
            turnover_rate=safe_float(d.get('f168')),
            pe_dynamic=safe_float(d.get('f162')),
            pb=safe_float(d.get('f167')),
            market_cap=safe_float(d.get('f116')),
            circ_market_cap=safe_float(d.get('f117')),
        )

    def fetch_quotes_batch(self, fs: str = None, sort_field: str = 'f3',
                           sort_dir: int = 1, page_size: int = 5000) -> List[QuoteData]:
        """批量获取行情列表"""
        if fs and fs in MARKET_FILTER:
            fs = MARKET_FILTER[fs]
        if not fs:
            fs = MARKET_FILTER['all_a']

        data = request_push2_list(fs, page_size=page_size,
                                  sort_field=sort_field, sort_dir=sort_dir)
        if not data or not data.get('data', {}).get('diff'):
            return []

        results = []
        for item in data['data']['diff']:
            quote = QuoteData(
                symbol=item.get('f12', ''),
                name=item.get('f14', ''),
                price=safe_float(item.get('f2')),
                change_pct=safe_float(item.get('f3')),
                change_amt=safe_float(item.get('f4')),
                volume=safe_float(item.get('f5')),
                amount=safe_float(item.get('f6')),
                amplitude=safe_float(item.get('f7')),
                turnover_rate=safe_float(item.get('f8')),
                pe_dynamic=safe_float(item.get('f9')),
                high=safe_float(item.get('f15')),
                low=safe_float(item.get('f16')),
                open=safe_float(item.get('f17')),
                pre_close=safe_float(item.get('f18')),
                market_cap=safe_float(item.get('f20')),
                circ_market_cap=safe_float(item.get('f21')),
                pb=safe_float(item.get('f23')),
                main_net_inflow=safe_float(item.get('f62')),
                pe_static=safe_float(item.get('f115')),
            )
            results.append(quote)
        return results

    # ========== K线历史 ==========

    def fetch_kline(self, symbol: str, period: str = 'daily',
                    start: str = '0', end: str = '20500101',
                    fq: str = 'before', limit: int = 0) -> KlineData:
        """获取K线历史数据"""
        code = normalize_code(symbol)
        secid = to_secid(symbol)
        klt = KLINE_PERIOD_MAP.get(period, 101)
        fqt = FQ_TYPE_MAP.get(fq, 1)

        cache_key = f'kline_{code}_{period}_{start}_{end}_{fq}'
        cached = self.cache.load(cache_key)
        if cached:
            return KlineData(
                symbol=code, name=cached.get('name', ''),
                period=period, records=cached.get('records', [])
            )

        data = request_kline(secid, klt=klt, fqt=fqt, beg=start, end=end, lmt=limit)
        if not data or not data.get('data'):
            return KlineData(symbol=code, name='', period=period, records=[])

        name = data['data'].get('name', '')
        klines = data['data'].get('klines', [])

        records = []
        for line in klines:
            parts = line.split(',')
            if len(parts) >= 11:
                records.append({
                    '日期': parts[0],
                    '开盘': safe_float(parts[1]),
                    '收盘': safe_float(parts[2]),
                    '最高': safe_float(parts[3]),
                    '最低': safe_float(parts[4]),
                    '成交量': safe_float(parts[5]),
                    '成交额': safe_float(parts[6]),
                    '振幅(%)': safe_float(parts[7]),
                    '涨跌幅(%)': safe_float(parts[8]),
                    '涨跌额': safe_float(parts[9]),
                    '换手率(%)': safe_float(parts[10]),
                })

        self.cache.save(cache_key, {'name': name, 'records': records})
        return KlineData(symbol=code, name=name, period=period, records=records)

    # ========== 股东数据 ==========

    def fetch_shareholders(self, symbol: str) -> ShareholderData:
        """获取股东综合数据"""
        code = normalize_code(symbol)
        em_code = to_em_code(symbol)

        cache_key = f'shareholder_{code}'
        cached = self.cache.load(cache_key)
        if cached:
            return ShareholderData(
                symbol=code, name=cached.get('name', ''),
                holder_count=cached.get('holder_count', []),
                top10=cached.get('top10', []),
                top10_circulate=cached.get('top10_circulate', []),
                institutional=cached.get('institutional', []),
                actual_controller=cached.get('actual_controller', ''),
            )

        data = request_emweb(
            'https://emweb.securities.eastmoney.com/PC_HSF10/ShareholderResearch/PageAjax',
            em_code
        )
        if not data:
            return ShareholderData(symbol=code, name='')

        holder_count = self._parse_holder_count(data.get('gdrs', []))
        top10 = self._parse_top10(data.get('sdgd', []))
        top10_circulate = self._parse_top10_circulate(data.get('sdltgd', []))
        institutional = self._parse_institutional(data.get('jgcc', []))

        actual_controller = ''
        sjkzr = data.get('sjkzr', [])
        if sjkzr:
            controller = sjkzr[0] if isinstance(sjkzr, list) else sjkzr
            actual_controller = controller.get('HOLDER_NAME', '') if isinstance(controller, dict) else ''

        name = ''

        result = ShareholderData(
            symbol=code, name=name,
            holder_count=holder_count,
            top10=top10,
            top10_circulate=top10_circulate,
            institutional=institutional,
            actual_controller=actual_controller,
        )

        self.cache.save(cache_key, {
            'name': name,
            'holder_count': holder_count,
            'top10': top10,
            'top10_circulate': top10_circulate,
            'institutional': institutional,
            'actual_controller': actual_controller,
        })
        return result

    @staticmethod
    def _parse_holder_count(items: list) -> List[dict]:
        records = []
        for item in items:
            records.append({
                '报告期': str(item.get('END_DATE', ''))[:10],
                '股东户数': safe_float(item.get('HOLDER_TOTAL_NUM')),
                '户数增减比(%)': safe_float(item.get('TOTAL_NUM_RATIO')),
                '户均持股数': safe_float(item.get('AVG_FREE_SHARES')),
                '户均持股市值': safe_float(item.get('AVG_HOLD_AMT')),
                '筹码集中度': item.get('HOLD_FOCUS', ''),
            })
        return records

    @staticmethod
    def _parse_top10(items: list) -> List[dict]:
        records = []
        for item in items:
            records.append({
                '排名': safe_float(item.get('HOLDER_RANK')),
                '股东名称': item.get('HOLDER_NAME', ''),
                '持股数(万股)': round(safe_float(item.get('HOLD_NUM')) / 1e4, 2),
                '占总股本比(%)': safe_float(item.get('HOLD_NUM_RATIO')),
                '增减': item.get('HOLD_NUM_CHANGE', ''),
                '股份类型': item.get('SHARES_TYPE', ''),
            })
        return records

    @staticmethod
    def _parse_top10_circulate(items: list) -> List[dict]:
        records = []
        for item in items:
            records.append({
                '排名': safe_float(item.get('HOLDER_RANK')),
                '股东名称': item.get('HOLDER_NAME', ''),
                '持股数(万股)': round(safe_float(item.get('HOLD_NUM')) / 1e4, 2),
                '占流通股比(%)': safe_float(item.get('FREE_HOLDNUM_RATIO')),
                '股东类型': item.get('HOLDER_TYPE', ''),
                '增减': item.get('HOLD_NUM_CHANGE', ''),
                '增减比例(%)': safe_float(item.get('CHANGE_RATIO')),
            })
        return records

    @staticmethod
    def _parse_institutional(items: list) -> List[dict]:
        org_type_names = {
            '00': '全部', '01': '基金', '02': 'QFII',
            '03': '社保', '04': '券商', '05': '信托',
        }
        records = []
        for item in items:
            org_type = item.get('ORG_TYPE', '')
            records.append({
                '机构类型': org_type_names.get(org_type, org_type),
                '机构数量': safe_float(item.get('TOTAL_ORG_NUM')),
                '持有流通股(万股)': round(safe_float(item.get('TOTAL_FREE_SHARES')) / 1e4, 2),
                '占流通股比(%)': safe_float(item.get('TOTAL_SHARES_RATIO')),
                '占总股本比(%)': safe_float(item.get('ALL_SHARES_RATIO')),
            })
        return records

    # ========== 分红送转 ==========

    def fetch_dividend(self, symbol: str, years: int = 5) -> DividendData:
        """获取分红送转数据"""
        code = normalize_code(symbol)
        em_code = to_em_code(symbol)

        cache_key = f'dividend_{code}'
        cached = self.cache.load(cache_key)
        if cached:
            records = cached.get('records', [])
            name = cached.get('name', '')
        else:
            from .config import EMWEB_DIVIDEND_URL
            data = request_emweb(EMWEB_DIVIDEND_URL, em_code)
            if not data:
                return DividendData(symbol=code, name='')

            items = data.get('fhyx', [])
            annual = data.get('lnfhrz', [])

            # 构建年度分红总额映射
            annual_total = {}
            for a in annual:
                yr = a.get('STATISTICS_YEAR')
                total = a.get('TOTAL_DIVIDEND', 0)
                if yr and total:
                    annual_total[str(yr)] = round(float(total) / 1e8, 2)

            # 解析分红记录
            records = []
            seen_years = set()

            for item in items:
                profile = item.get('IMPL_PLAN_PROFILE', '')
                progress = item.get('ASSIGN_PROGRESS', '')
                if progress not in ('实施方案',):
                    continue

                notice_date = item.get('NOTICE_DATE', '')
                year_match = re.search(r'(\d{4})', str(notice_date))
                if not year_match:
                    continue
                year = int(year_match.group(1))

                if '不分配' in profile:
                    continue

                cash_per_10 = None
                stock_per_10 = None

                cash_match = re.search(r'10派([\d.]+)元', profile)
                if cash_match:
                    cash_per_10 = float(cash_match.group(1))

                stock_div_match = re.search(r'10送([\d.]+)股', profile)
                stock_div = float(stock_div_match.group(1)) if stock_div_match else 0

                stock_trans_match = re.search(r'10转([\d.]+)股', profile)
                stock_trans = float(stock_trans_match.group(1)) if stock_trans_match else 0

                total_stock = stock_div + stock_trans
                if total_stock > 0:
                    stock_per_10 = total_stock

                if cash_per_10 is None and stock_per_10 is None:
                    continue

                if year in seen_years:
                    continue
                seen_years.add(year)

                cash_amount = annual_total.get(str(year))

                ex_date = item.get('EX_DIVIDEND_DATE')
                if ex_date:
                    ex_date = str(ex_date).split(' ')[0]

                records.append({
                    '年度': year,
                    '分红方案': profile,
                    '每10股派息(元)': cash_per_10,
                    '每10股送转(股)': stock_per_10,
                    '分红总额(亿元)': cash_amount,
                    '除权除息日': ex_date,
                })

            name = ''
            records.sort(key=lambda r: r['年度'], reverse=True)
            self.cache.save(cache_key, {'name': name, 'records': records})

        if records and years > 0:
            latest_year = records[0]['年度']
            records = [r for r in records if r['年度'] >= latest_year - years + 1]

        return DividendData(symbol=code, name=name, records=records)

    # ========== 行业板块 ==========

    def fetch_industry_list(self, industry_type: str = 'industry') -> List[Dict]:
        """获取行业/概念板块列表"""
        fs = MARKET_FILTER.get(industry_type, MARKET_FILTER['industry'])
        fields = 'f12,f14,f2,f3,f104,f105,f128,f136'

        data = request_push2_list(fs, fields=fields, page_size=200,
                                  sort_field='f3', sort_dir=1)
        if not data or not data.get('data', {}).get('diff'):
            return []

        results = []
        for item in data['data']['diff']:
            results.append({
                '板块代码': item.get('f12', ''),
                '板块名称': item.get('f14', ''),
                '板块指数': safe_float(item.get('f2')),
                '涨跌幅(%)': safe_float(item.get('f3')),
                '上涨家数': safe_float(item.get('f104')),
                '下跌家数': safe_float(item.get('f105')),
                '领涨股': item.get('f128', ''),
                '领涨股涨跌(%)': safe_float(item.get('f136')),
            })
        return results

    def fetch_industry_stocks(self, industry_code: str,
                              page_size: int = 100) -> List[QuoteData]:
        """获取行业板块成分股"""
        fs = f'b:{industry_code}+f:!50'
        data = request_push2_list(fs, page_size=page_size,
                                  sort_field='f20', sort_dir=1)
        if not data or not data.get('data', {}).get('diff'):
            return []

        results = []
        for item in data['data']['diff']:
            quote = QuoteData(
                symbol=item.get('f12', ''),
                name=item.get('f14', ''),
                price=safe_float(item.get('f2')),
                change_pct=safe_float(item.get('f3')),
                volume=safe_float(item.get('f5')),
                amount=safe_float(item.get('f6')),
                turnover_rate=safe_float(item.get('f8')),
                pe_dynamic=safe_float(item.get('f9')),
                market_cap=safe_float(item.get('f20')),
                pb=safe_float(item.get('f23')),
            )
            results.append(quote)
        return results