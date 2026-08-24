"""东方财富数据客户端

继承 DataCollector 抽象基类，实现东方财富 API 数据采集。
支持可选的 StorageManager 集成，自动持久化原始数据。
提供 fetch_financial()/fetch_indicators() 等向后兼容方法。

数据类型:
- financial: 财务报表（利润表、资产负债表、现金流量表）
- indicator: 财务指标
- quote: 实时行情
- kline: K线历史
- shareholder: 股东数据
- dividend: 分红送转
- industry: 行业板块
"""
import logging
import re
import time
from typing import Any, Dict, Iterator, List, Optional, Union

import pandas as pd

from xueqiu_finance.storage.manager import StorageManager

from ..base import DataCollector, DataFetchError, RawData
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
    CacheManager, request_datacenter_sec, request_datacenter_with_fallback,
    request_push2_list, request_push2_stock, request_kline, request_emweb,
    safe_float,
)


class EastMoneyClient(DataCollector):
    """东方财富数据采集器

    继承 DataCollector 抽象基类，提供东方财富 API 多维度数据采集能力。

    类属性:
        name: 采集器名称标识，固定为 ``"eastmoney"``
        source_type: 数据源类型，固定为 ``"financial"``

    Args:
        storage: 可选的 StorageManager 实例，提供时 fetch() 会自动持久化原始数据
        use_cache: 是否启用文件缓存，默认 True
        cache_dir: 缓存目录路径

    Example:
        >>> # 基本用法（无存储）
        >>> client = EastMoneyClient()
        >>> report = client.fetch_financial('600028', 'income')
        >>>
        >>> # DataCollector 接口用法
        >>> raw = client.fetch("600028", data_type="financial", report_type="income")
        >>> client.validate(raw)  # True
        >>>
        >>> # 带存储
        >>> from xueqiu_finance.storage import StorageManager
        >>> mgr = StorageManager("/tmp/data")
        >>> client = EastMoneyClient(storage=mgr)
        >>> raw = client.fetch("600028", data_type="financial")  # 自动保存到 raw 层
    """

    name: str = "eastmoney"
    source_type: str = "financial"

    # 支持的 data_type 值
    VALID_DATA_TYPES = ('financial', 'indicator', 'income_ratio',
                        'dupont', 'quote', 'kline', 'shareholder',
                        'dividend')

    def __init__(
        self,
        storage: Optional[StorageManager] = None,
        use_cache: bool = True,
        cache_dir: Optional[str] = None,
    ) -> None:
        """初始化东方财富采集器

        Args:
            storage: 可选的 StorageManager 实例。
                提供时，fetch() 会自动将原始数据保存到 raw 层；
                不提供时行为与旧版完全一致。
            use_cache: 是否启用文件缓存，默认 True
            cache_dir: 缓存目录路径
        """
        super().__init__()
        self._storage = storage
        self.cache = CacheManager(use_cache, cache_dir)

    # ------------------------------------------------------------------
    # DataCollector 抽象方法实现
    # ------------------------------------------------------------------

    def fetch(self, symbol: str, **kwargs: Any) -> RawData:
        """获取单只股票数据（DataCollector 接口）

        通过 kwargs 传递采集参数：
            - data_type (str): 数据类型，默认 ``"financial"``

                - ``"financial"``: 财务报表，需配合 report_type
                - ``"indicator"``: 财务指标
                - ``"income_ratio"``: 利润表占比
                - ``"dupont"``: 杜邦分析
                - ``"quote"``: 实时行情
                - ``"kline"``: K线历史
                - ``"shareholder"``: 股东数据
                - ``"dividend"``: 分红送转

            - report_type (str): 报表类型，仅 financial 有效
                ``"income"`` / ``"balance"`` / ``"cashflow"``
            - date_type (str): 报告期类型
                ``"annual"`` / ``"semi"`` / ``"q1"`` / ``"q3"``
            - count (int): 返回记录数，默认 20
            - period (str): K线周期，仅 kline 有效
                ``"daily"`` / ``"weekly"`` / ``"monthly"``
            - years (int): 分红年数，仅 dividend 有效

        返回 Dict 类型的 RawData，可通过对应模型类的 from_dict() 还原。
        当构造时提供了 storage，会自动保存到 raw 层。

        Args:
            symbol: 股票代码，如 '600028'、'sh600028'
            **kwargs: 采集参数

        Returns:
            字典格式的原始数据

        Raises:
            DataFetchError: 数据获取失败时
            ValueError: data_type 不合法时
        """
        data_type = kwargs.pop('data_type', 'financial')
        if data_type not in self.VALID_DATA_TYPES:
            raise ValueError(
                f"不支持的 data_type: {data_type}，"
                f"可选: {self.VALID_DATA_TYPES}"
            )

        # 根据数据类型调用对应方法
        result = self._fetch_by_type(symbol, data_type, **kwargs)

        # 序列化为 dict
        if hasattr(result, 'to_dict'):
            raw = result.to_dict()
        elif isinstance(result, list):
            raw = {'records': result}
        elif isinstance(result, dict):
            raw = result
        else:
            raw = {'data': result}

        # 保存到存储
        if self._storage is not None:
            self._save_to_storage(symbol, raw, data_type, kwargs)

        return raw

    def fetch_batch(
        self,
        symbols: List[str],
        **kwargs: Any
    ) -> Iterator[RawData]:
        """批量获取多只股票数据（DataCollector 接口）

        以生成器方式返回，单条失败时跳过并记录日志，不中断批次。

        Args:
            symbols: 股票代码列表
            **kwargs: 采集参数，与 fetch() 一致

        Yields:
            字典格式的原始数据
        """
        for symbol in symbols:
            time.sleep(REQUEST_DELAY)
            try:
                yield self.fetch(symbol, **kwargs)
            except DataFetchError as e:
                logging.warning(f"东方财富采集器批量获取跳过 {symbol}: {e}")
                continue
            except ValueError:
                # data_type 不合法时直接抛出，不跳过
                raise

    def validate(self, data: RawData) -> bool:
        """验证数据完整性

        检查返回的数据是否满足基本质量要求：
        - 非空检查
        - dict 类型需有 symbol 字段
        - 至少包含一条有效记录

        Args:
            data: 待验证的数据（dict 或 DataFrame）

        Returns:
            True 表示数据有效，False 表示数据不完整或异常
        """
        if data is None:
            return False
        if isinstance(data, dict):
            # 必须有 symbol 或 records
            if not data.get('symbol') and not data.get('records'):
                return False
            # 检查至少有一个非空内容
            if data.get('records') is not None:
                return bool(data['records'])
            # 无 records 但有 symbol（如 QuoteData）
            return bool(data.get('symbol'))
        if isinstance(data, pd.DataFrame):
            return not data.empty
        return False

    # ------------------------------------------------------------------
    # 核心采集逻辑（原 fetch 实现，无变更）
    # ------------------------------------------------------------------

    def _fetch_by_type(self, symbol: str, data_type: str,
                       **kwargs: Any) -> Any:
        """根据 data_type 调用对应的采集方法（内部方法）

        Args:
            symbol: 股票代码
            data_type: 数据类型
            **kwargs: 采集参数

        Returns:
            对应的数据模型对象

        Raises:
            DataFetchError: 数据获取失败时
        """
        try:
            if data_type == 'financial':
                report_type = kwargs.get('report_type', 'income')
                date_type = kwargs.get('date_type')
                count = kwargs.get('count', 20)
                return self.fetch_financial(symbol, report_type, date_type, count)
            elif data_type == 'indicator':
                count = kwargs.get('count', 20)
                return self.fetch_indicators(symbol, count)
            elif data_type == 'income_ratio':
                count = kwargs.get('count', 12)
                return self.fetch_income_ratio(symbol, count)
            elif data_type == 'dupont':
                count = kwargs.get('count', 12)
                return self.fetch_dupont(symbol, count)
            elif data_type == 'quote':
                return self.fetch_quote(symbol)
            elif data_type == 'kline':
                period = kwargs.get('period', 'daily')
                start = kwargs.get('start', '0')
                end = kwargs.get('end', '20500101')
                fq = kwargs.get('fq', 'before')
                limit = kwargs.get('limit', 0)
                return self.fetch_kline(symbol, period, start, end, fq, limit)
            elif data_type == 'shareholder':
                return self.fetch_shareholders(symbol)
            elif data_type == 'dividend':
                years = kwargs.get('years', 5)
                return self.fetch_dividend(symbol, years)
        except ValueError:
            raise
        except Exception as e:
            raise DataFetchError(
                f"东方财富 {data_type} 数据获取失败 [{symbol}]: {e}"
            ) from e

    # ========== 财务报表 ==========

    def fetch_financial(self, symbol: str, report_type: str = 'income',
                        date_type: str = None, count: int = 20) -> FinancialReport:
        """获取财务报表数据（向后兼容）

        数据来自F10财务分析页面，字段完整，每个值带_YOY同比。

        Args:
            symbol: 股票代码，如 '600028', 'sh600028'
            report_type: 报表类型 'income' / 'balance' / 'cashflow'
            date_type: 报告期类型 'annual'/'semi'/'q1'/'q3'，None=全部
            count: 返回记录数

        Returns:
            FinancialReport 对象

        Raises:
            DataFetchError: 数据获取失败时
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

        # 请求数据（F10 失效时自动回退 datacenter-web v1 开放端点）
        items = request_datacenter_with_fallback(report_type, secucode, sty, page_size=count)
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
        """获取主要财务指标（向后兼容）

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
        items = request_datacenter_with_fallback('indicator', secucode, sty, page_size=count)
        if not items:
            return IndicatorData(symbol=code, name='', records=[])

        name = items[0].get('SECURITY_NAME_ABBR', '') if items else ''
        self.cache.save(cache_key, {'name': name, 'records': items})

        return IndicatorData(symbol=code, name=name, records=items)

    # ========== 利润表占比 ==========

    def fetch_income_ratio(self, symbol: str, count: int = 12) -> FinancialReport:
        """获取利润表各项目占营业总收入比（向后兼容）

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

        items = request_datacenter_with_fallback('income_ratio', secucode, sty, page_size=count)
        if not items:
            return FinancialReport(symbol=code, name='', report_type='income_ratio',
                                   records=[])

        name = items[0].get('SECURITY_NAME_ABBR', '') if items else ''
        self.cache.save(cache_key, {'name': name, 'records': items})

        return FinancialReport(symbol=code, name=name, report_type='income_ratio',
                               records=items)

    # ========== 杜邦分析 ==========

    def fetch_dupont(self, symbol: str, count: int = 12) -> List[Dict]:
        """获取杜邦分析数据（向后兼容）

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

        items = request_datacenter_with_fallback('dupont', secucode, sty, page_size=count)
        if not items:
            return []

        self.cache.save(cache_key, items)
        return items

    # ========== 实时行情 ==========

    def fetch_quote(self, symbol: str) -> QuoteData:
        """获取个股实时行情（向后兼容）"""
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
        """批量获取行情列表（向后兼容）

        注意：此方法与 DataCollector.fetch_batch() 不同，
        它是获取整个市场的行情列表，而非按股票代码批量获取。
        """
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
        """获取K线历史数据（向后兼容）"""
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
        """获取股东综合数据（向后兼容）"""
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
        """获取分红送转数据（向后兼容）"""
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
        """获取行业/概念板块列表（向后兼容）"""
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
        """获取行业板块成分股（向后兼容）"""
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

    # ------------------------------------------------------------------
    # 存储集成
    # ------------------------------------------------------------------

    def _save_to_storage(
        self,
        symbol: str,
        raw_data: Dict[str, Any],
        data_type: str,
        kwargs: Dict[str, Any],
    ) -> None:
        """保存原始数据到存储层

        Args:
            symbol: 股票代码
            raw_data: 序列化后的原始数据
            data_type: 数据类型
            kwargs: 采集参数
        """
        # 构建 key，加入关键参数避免覆盖
        parts = [f"eastmoney_{symbol}_{data_type}"]
        if data_type == 'financial':
            report_type = kwargs.get('report_type', 'income')
            parts.append(report_type)
        elif data_type == 'kline':
            period = kwargs.get('period', 'daily')
            parts.append(period)
        key = '_'.join(parts)

        metadata = {
            "source": "eastmoney",
            "symbol": symbol,
            "data_type": data_type,
        }

        try:
            self._storage.raw.save(key, raw_data, metadata=metadata)
        except Exception as e:
            # 存储失败不中断采集流程，仅记录日志
            logging.warning(
                f"东方财富采集器保存数据到存储失败 [{symbol}/{data_type}]: {e}"
            )
