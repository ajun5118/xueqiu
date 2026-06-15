"""雪球 API 客户端"""
import requests
from http.cookies import SimpleCookie
import time
from typing import Iterator, List, Optional
from xueqiu_finance.config import API_URLS, HEADERS, DATA_TYPES, REQUEST_DELAY
from xueqiu_finance.models import FinancialData, ReportData, BusinessData


class XueqiuClient:
    """雪球财务数据客户端"""

    def __init__(self):
        self.headers = HEADERS.copy()
        self._cookie_ready = False

    def _ensure_cookie(self):
        """确保 Cookie 有效"""
        if self._cookie_ready:
            return

        resp = requests.get(
            'https://xueqiu.com/snowman/S/SH600019/detail',
            headers=self.headers
        )
        cookie = SimpleCookie()
        cookie.load(resp.cookies)
        self.headers['cookie'] = cookie.output(header='', sep=';').strip()
        self._cookie_ready = True

    def _request(self, symbol: str, report_type: str,
                 period_type: str = 'all', count: int = 50) -> dict:
        """发送 API 请求"""
        self._ensure_cookie()
        url = API_URLS[report_type]
        params = {
            'symbol': symbol,
            'type': period_type,
            'is_detail': 'true',
            'count': str(count),
        }
        resp = requests.get(url, params=params, headers=self.headers)
        return resp.json()

    def fetch(self, symbol: str,
              report_types: List[str] = None,
              period_type: str = 'all',
              count: int = 50) -> FinancialData:
        """获取单只股票的财务数据

        Args:
            symbol: 股票代码，如 'sz000001', 'sh600519'
            report_types: 要获取的报表类型，默认全部
            period_type: 报告期类型，默认 'all'
            count: 返回记录数，默认50

        Returns:
            FinancialData 对象，包含所有财务数据
        """
        if report_types is None:
            report_types = DATA_TYPES.copy()

        first_data = self._request(symbol, 'balance', period_type, count)
        data_section = first_data.get('data', {})
        org_type = data_section.get('org_type', 1)
        name = data_section.get('quote_name', '')

        result = FinancialData(symbol=symbol, name=name, org_type=org_type)

        if 'balance' in report_types:
            records = data_section.get('list', [])
            result.balance = ReportData(
                report_type='balance',
                records=records,
                org_type=org_type
            )

        for report_type in report_types:
            if report_type == 'balance':
                continue

            time.sleep(REQUEST_DELAY)
            raw = self._request(symbol, report_type, period_type, count)

            if 'data' not in raw:
                continue

            records = raw['data'].get('list', [])

            if report_type == 'business':
                result.business = BusinessData(
                    records=records,
                    org_type=org_type
                )
            else:
                setattr(result, report_type, ReportData(
                    report_type=report_type,
                    records=records,
                    org_type=org_type
                ))

        return result

    def fetch_all(self, symbols: List[str],
                  report_types: List[str] = None,
                  period_type: str = 'all',
                  count: int = 50) -> Iterator[FinancialData]:
        """批量获取多只股票数据

        Args:
            symbols: 股票代码列表
            report_types: 要获取的报表类型
            period_type: 报告期类型
            count: 返回记录数

        Yields:
            每只股票的 FinancialData 对象
        """
        for symbol in symbols:
            time.sleep(REQUEST_DELAY)
            yield self.fetch(symbol, report_types, period_type, count)
