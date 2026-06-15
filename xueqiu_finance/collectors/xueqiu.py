"""雪球财务数据采集器

继承 DataCollector 抽象基类，实现雪球网 API 数据采集。
支持可选的 StorageManager 集成，自动持久化原始数据。
提供 fetch_financial()/fetch_all() 向后兼容方法。
"""
import logging
import time
from http.cookies import SimpleCookie
from typing import Any, Dict, Iterator, List, Optional, Union

import pandas as pd
import requests

from xueqiu_finance.config import API_URLS, HEADERS, DATA_TYPES, REQUEST_DELAY
from xueqiu_finance.models import FinancialData, ReportData, BusinessData
from xueqiu_finance.storage.manager import StorageManager

from .base import DataCollector, DataFetchError, RawData


class XueqiuClient(DataCollector):
    """雪球财务数据采集器

    继承 DataCollector 抽象基类，提供雪球网财务数据的采集能力。

    类属性:
        name: 采集器名称标识，固定为 ``"xueqiu"``
        source_type: 数据源类型，固定为 ``"financial"``

    Args:
        storage: 可选的 StorageManager 实例，提供时 fetch() 会自动持久化原始数据

    Example:
        >>> # 基本用法（无存储）
        >>> client = XueqiuClient()
        >>> data = client.fetch_financial("sh600585")
        >>>
        # DataCollector 接口用法
        >>> raw = client.fetch("sh600585")  # 返回 dict
        >>> client.validate(raw)  # True
        >>>
        # 带存储
        >>> from xueqiu_finance.storage import StorageManager
        >>> mgr = StorageManager("/tmp/data")
        >>> client = XueqiuClient(storage=mgr)
        >>> raw = client.fetch("sh600585")  # 自动保存到 raw 层
    """

    name: str = "xueqiu"
    source_type: str = "financial"

    def __init__(self, storage: Optional[StorageManager] = None) -> None:
        """初始化雪球采集器

        Args:
            storage: 可选的 StorageManager 实例。
                提供时，fetch() 会自动将原始数据保存到 raw 层；
                不提供时行为与旧版完全一致。
        """
        super().__init__()
        self._storage = storage
        self.headers = HEADERS.copy()
        self._cookie_ready = False

    # ------------------------------------------------------------------
    # 内部方法：Cookie 管理和 API 请求
    # ------------------------------------------------------------------

    def _ensure_cookie(self) -> None:
        """确保 Cookie 有效

        首次调用时从雪球网获取 Cookie，后续调用直接复用。
        """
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
        """发送 API 请求

        Args:
            symbol: 股票代码
            report_type: 报表类型
            period_type: 报告期类型
            count: 返回记录数

        Returns:
            API 响应的 JSON 数据

        Raises:
            DataFetchError: 请求失败时
        """
        self._ensure_cookie()
        url = API_URLS[report_type]
        params = {
            'symbol': symbol,
            'type': period_type,
            'is_detail': 'true',
            'count': str(count),
        }
        try:
            resp = requests.get(url, params=params, headers=self.headers)
            resp.raise_for_status()
        except requests.RequestException as e:
            raise DataFetchError(
                f"雪球 API 请求失败 [{symbol}/{report_type}]: {e}"
            ) from e
        return resp.json()

    def reset_cookie(self) -> None:
        """重置 Cookie 缓存

        强制下次请求时重新获取 Cookie，适用于 Cookie 过期场景。
        """
        self._cookie_ready = False

    # ------------------------------------------------------------------
    # 核心采集逻辑（原 fetch 实现，无变更）
    # ------------------------------------------------------------------

    def _fetch_raw(self, symbol: str,
                   report_types: Optional[List[str]] = None,
                   period_type: str = 'all',
                   count: int = 50) -> FinancialData:
        """获取单只股票的财务数据（内部方法）

        原版 fetch() 的完整实现，返回 FinancialData 对象。
        逻辑零修改，保证功能无损。

        Args:
            symbol: 股票代码，如 'sz000001', 'sh600519'
            report_types: 要获取的报表类型，默认全部
            period_type: 报告期类型，默认 'all'
            count: 返回记录数，默认50

        Returns:
            FinancialData 对象，包含所有财务数据

        Raises:
            DataFetchError: API 请求失败时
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

    # ------------------------------------------------------------------
    # DataCollector 抽象方法实现
    # ------------------------------------------------------------------

    def fetch(self, symbol: str, **kwargs: Any) -> RawData:
        """获取单只股票的财务数据（DataCollector 接口）

        通过 kwargs 传递采集参数：
            - report_types (List[str]): 报表类型列表
            - period_type (str): 报告期类型，默认 'all'
            - count (int): 返回记录数，默认 50

        返回 Dict 类型的 RawData，可通过 FinancialData.from_dict() 还原。
        当构造时提供了 storage，会自动保存到 raw 层。

        Args:
            symbol: 股票代码，如 'sh600519'
            **kwargs: 采集参数

        Returns:
            字典格式的原始数据

        Raises:
            DataFetchError: 数据获取失败时
        """
        report_types = kwargs.get('report_types')
        period_type = kwargs.get('period_type', 'all')
        count = kwargs.get('count', 50)

        fin_data = self._fetch_raw(symbol, report_types, period_type, count)
        raw = fin_data.to_dict()

        if self._storage is not None:
            self._save_to_storage(symbol, raw, period_type, count)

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
                logging.warning(f"雪球采集器批量获取跳过 {symbol}: {e}")
                continue

    def validate(self, data: RawData) -> bool:
        """验证数据完整性

        检查返回的数据是否满足基本质量要求：
        - 非空检查
        - 必要字段存在性（symbol）
        - 至少一个报表有数据

        Args:
            data: 待验证的数据（dict 或 DataFrame）

        Returns:
            True 表示数据有效，False 表示数据不完整或异常
        """
        if data is None:
            return False
        if isinstance(data, dict):
            if not data.get('symbol'):
                return False
            # 检查至少一个报表有数据
            report_keys = ('income', 'balance', 'cash_flow',
                           'indicator', 'business', 'special')
            return any(data.get(k) is not None for k in report_keys)
        if isinstance(data, pd.DataFrame):
            return not data.empty
        return False

    # ------------------------------------------------------------------
    # 向后兼容方法
    # ------------------------------------------------------------------

    def fetch_financial(self, symbol: str,
                        report_types: Optional[List[str]] = None,
                        period_type: str = 'all',
                        count: int = 50) -> FinancialData:
        """获取单只股票的财务数据（向后兼容）

        保留原版 fetch() 的完整签名和返回类型，
        供需要直接操作 FinancialData 对象的调用方使用。

        Args:
            symbol: 股票代码，如 'sz000001', 'sh600519'
            report_types: 要获取的报表类型，默认全部
            period_type: 报告期类型，默认 'all'
            count: 返回记录数，默认50

        Returns:
            FinancialData 对象，包含所有财务数据

        Raises:
            DataFetchError: API 请求失败时
        """
        return self._fetch_raw(symbol, report_types, period_type, count)

    def fetch_all(self, symbols: List[str],
                  report_types: Optional[List[str]] = None,
                  period_type: str = 'all',
                  count: int = 50) -> Iterator[FinancialData]:
        """批量获取多只股票数据（向后兼容）

        保留原版 fetch_all() 的完整签名和返回类型。
        注意：单条失败时会直接抛出异常中断批次，
        与 fetch_batch() 的跳过行为不同。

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
            yield self._fetch_raw(symbol, report_types, period_type, count)

    # ------------------------------------------------------------------
    # 存储集成
    # ------------------------------------------------------------------

    def _save_to_storage(
        self,
        symbol: str,
        raw_data: Dict[str, Any],
        period_type: str,
        count: int,
    ) -> None:
        """保存原始数据到存储层

        Args:
            symbol: 股票代码
            raw_data: 序列化后的原始数据
            period_type: 报告期类型
            count: 返回记录数
        """
        key = f"xueqiu_{symbol}_{period_type}_{count}"
        metadata = {
            "source": "xueqiu",
            "symbol": symbol,
            "period_type": period_type,
            "count": count,
        }
        try:
            self._storage.raw.save(key, raw_data, metadata=metadata)
        except Exception as e:
            # 存储失败不中断采集流程，仅记录日志
            logging.warning(
                f"雪球采集器保存数据到存储失败 [{symbol}]: {e}"
            )
