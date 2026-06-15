"""新浪财经数据采集器

继承 DataCollector 抽象基类，实现新浪财经年报数据的统一采集。
内部组合 SinaBulletinFetcher、SinaReportAnalyzer、MDnAExtractor，
提供从公告获取到数据提取的完整链路。

数据类型:
- all: 完整数据（MD&A + 产品产销）
- mdna: 管理层讨论与分析章节
- product: 产品产销数据
- bulletin: 公告列表
- pdf: 下载 PDF 并提取数据
"""
import logging
import re
import time
from typing import Any, Dict, Iterator, List, Optional

import pandas as pd

from xueqiu_finance.storage.manager import StorageManager

from .base import DataCollector, DataFetchError, RawData
from .reports.web_extractor import SinaBulletinFetcher, SinaReportAnalyzer
from .reports.mdna_extractor import MDnAExtractor

# 批量请求间隔（秒）
REQUEST_DELAY = 0.5


class SinaCollector(DataCollector):
    """新浪财经数据采集器

    继承 DataCollector 抽象基类，提供新浪财经年报数据的统一采集能力。

    类属性:
        name: 采集器名称标识，固定为 ``"sina"``
        source_type: 数据源类型，固定为 ``"report"``

    Args:
        storage: 可选的 StorageManager 实例，提供时 fetch() 会自动持久化原始数据
        use_cache: 是否启用文件缓存，默认 True
        cache_dir: 缓存目录路径
        industry: 行业标识（如 'cement'），用于产品关键词和标题映射

    Example:
        >>> # 基本用法（无存储）
        >>> collector = SinaCollector()
        >>> raw = collector.fetch("600585", data_type="mdna")
        >>>
        >>> # 带行业配置
        >>> collector = SinaCollector(industry='cement')
        >>> raw = collector.fetch("600585", data_type="product")
        >>>
        >>> # 带存储
        >>> from xueqiu_finance.storage import StorageManager
        >>> mgr = StorageManager("/tmp/data")
        >>> collector = SinaCollector(storage=mgr)
        >>> raw = collector.fetch("600585")  # 自动保存到 raw 层
    """

    name: str = "sina"
    source_type: str = "report"

    # 支持的 data_type 值
    VALID_DATA_TYPES = ('all', 'mdna', 'product', 'bulletin', 'pdf')

    def __init__(
        self,
        storage: Optional[StorageManager] = None,
        use_cache: bool = True,
        cache_dir: Optional[str] = None,
        industry: Optional[str] = None,
    ) -> None:
        """初始化新浪财经采集器

        Args:
            storage: 可选的 StorageManager 实例。
                提供时，fetch() 会自动将原始数据保存到 raw 层；
                不提供时行为与旧版完全一致。
            use_cache: 是否启用文件缓存，默认 True
            cache_dir: 缓存目录路径
            industry: 行业标识（如 'cement'），用于产品关键词和标题映射
        """
        super().__init__()
        self._storage = storage
        self._industry = industry

        # 内部组件（懒加载，首次使用时创建）
        self._fetcher: Optional[SinaBulletinFetcher] = None
        self._analyzer: Optional[SinaReportAnalyzer] = None
        self._mdna_extractor: Optional[MDnAExtractor] = None

        self._use_cache = use_cache
        self._cache_dir = cache_dir

    # ------------------------------------------------------------------
    # 内部组件（懒加载）
    # ------------------------------------------------------------------

    @property
    def fetcher(self) -> SinaBulletinFetcher:
        """公告获取器（懒加载）"""
        if self._fetcher is None:
            self._fetcher = SinaBulletinFetcher(
                use_cache=self._use_cache,
                cache_dir=self._cache_dir,
            )
        return self._fetcher

    @property
    def analyzer(self) -> SinaReportAnalyzer:
        """报告分析器（懒加载）"""
        if self._analyzer is None:
            self._analyzer = SinaReportAnalyzer(
                industry=self._industry or 'default',
                use_cache=self._use_cache,
            )
        return self._analyzer

    @property
    def mdna_extractor(self) -> MDnAExtractor:
        """MD&A 提取器（懒加载）"""
        if self._mdna_extractor is None:
            self._mdna_extractor = MDnAExtractor(
                use_cache=self._use_cache,
                cache_dir=self._cache_dir,
            )
        return self._mdna_extractor

    # ------------------------------------------------------------------
    # DataCollector 抽象方法实现
    # ------------------------------------------------------------------

    def fetch(self, symbol: str, **kwargs: Any) -> RawData:
        """获取单只股票的新浪财经数据（DataCollector 接口）

        通过 kwargs 传递采集参数：
            - data_type (str): 数据类型，默认 ``"all"``

                - ``"all"``: 完整数据（MD&A + 产品产销）
                - ``"mdna"``: 管理层讨论与分析章节
                - ``"product"``: 产品产销数据
                - ``"bulletin"``: 公告列表
                - ``"pdf"``: 下载 PDF 并提取数据

            - industry (str): 行业标识，覆盖构造时的设置
            - report_type (str): 公告类型，默认 ``"ndbg"``（年报）
            - years (int): 获取年数，默认 5
            - save_dir (str): PDF 保存目录，仅 pdf 类型有效

        Args:
            symbol: 股票代码，如 '600585'、'sh600585'
            **kwargs: 采集参数

        Returns:
            字典格式的原始数据

        Raises:
            DataFetchError: 数据获取失败时
            ValueError: data_type 不合法时
        """
        data_type = kwargs.pop('data_type', 'all')
        if data_type not in self.VALID_DATA_TYPES:
            raise ValueError(
                f"不支持的 data_type: {data_type}，"
                f"可选: {self.VALID_DATA_TYPES}"
            )

        stock_id = self._normalize_stock_id(symbol)
        result = self._fetch_by_type(stock_id, data_type, **kwargs)

        # 统一包装为带 symbol 的 dict
        raw = result if isinstance(result, dict) else {'data': result}
        raw['symbol'] = stock_id

        # 保存到存储
        if self._storage is not None:
            self._save_to_storage(stock_id, raw, data_type, kwargs)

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
                logging.warning(f"新浪采集器批量获取跳过 {symbol}: {e}")
                continue
            except ValueError:
                # data_type 不合法时直接抛出，不跳过
                raise

    def validate(self, data: RawData) -> bool:
        """验证数据完整性

        检查返回的数据是否满足基本质量要求：
        - 非空检查
        - dict 类型需有 symbol 字段
        - 至少包含一个有效数据段

        Args:
            data: 待验证的数据（dict 或 DataFrame）

        Returns:
            True 表示数据有效，False 表示数据不完整或异常
        """
        if data is None:
            return False
        if isinstance(data, dict):
            # 必须有 symbol
            if not data.get('symbol'):
                return False
            # 检查至少有一个非空数据段
            data_keys = {'symbol'}  # 排除元数据字段
            has_content = any(
                v for k, v in data.items()
                if k not in data_keys and v is not None
            )
            return has_content
        if isinstance(data, pd.DataFrame):
            return not data.empty
        return False

    # ------------------------------------------------------------------
    # 核心采集逻辑
    # ------------------------------------------------------------------

    def _fetch_by_type(self, stock_id: str, data_type: str,
                       **kwargs: Any) -> Any:
        """根据 data_type 调用对应的采集方法（内部方法）

        Args:
            stock_id: 纯数字股票代码
            data_type: 数据类型
            **kwargs: 采集参数

        Returns:
            对应的数据

        Raises:
            DataFetchError: 数据获取失败时
        """
        try:
            if data_type == 'bulletin':
                report_type = kwargs.get('report_type', 'ndbg')
                announcements = self.fetcher.get_announcement_list(
                    stock_id, report_type=report_type
                )
                return {
                    'announcements': [
                        {
                            'ann_id': a.ann_id,
                            'title': a.title,
                            'year': a.year,
                            'stock_id': a.stock_id,
                            'report_type': a.report_type,
                            'pdf_url': a.pdf_url,
                        }
                        for a in announcements
                    ]
                }

            elif data_type == 'mdna':
                industry = kwargs.get('industry', self._industry)
                ann_id = kwargs.get('ann_id')
                if not ann_id:
                    # 自动获取最新年报公告 ID
                    ann_id = self._get_latest_ann_id(stock_id, kwargs)
                    if not ann_id:
                        return {'mdna': None}
                return {'mdna': self.mdna_extractor.extract(ann_id, industry=industry)}

            elif data_type == 'product':
                industry = kwargs.get('industry', self._industry)
                ann_id = kwargs.get('ann_id')
                if not ann_id:
                    ann_id = self._get_latest_ann_id(stock_id, kwargs)
                    if not ann_id:
                        return {'product': None}
                data = self.analyzer.extract_from_announcement(ann_id)
                return {
                    'product_sales': data.get('product_sales', {}),
                    'product_revenue': data.get('product_revenue'),
                    'cost_analysis': None,  # 从 HTML 提取无此数据
                }

            elif data_type == 'pdf':
                industry = kwargs.get('industry', self._industry)
                save_dir = kwargs.get('save_dir')
                ann_id = kwargs.get('ann_id')
                if not ann_id:
                    ann_id = self._get_latest_ann_id(stock_id, kwargs)
                    if not ann_id:
                        return {'pdf': None}
                data = self.analyzer.extract_from_pdf(ann_id, save_dir=save_dir)
                return {
                    'financial': data.get('financial', {}),
                    'product_sales': data.get('product_sales', {}),
                    'product_revenue': data.get('product_revenue'),
                    'cost_analysis': data.get('cost_analysis'),
                    'pdf_path': data.get('pdf_path'),
                }

            else:  # data_type == 'all'
                industry = kwargs.get('industry', self._industry)
                ann_id = kwargs.get('ann_id')
                if not ann_id:
                    ann_id = self._get_latest_ann_id(stock_id, kwargs)

                result = {}

                if ann_id:
                    # MD&A 提取
                    mdna_result = self.mdna_extractor.extract(
                        ann_id, industry=industry
                    )
                    result['mdna'] = mdna_result

                    # 产品产销提取
                    product_data = self.analyzer.extract_from_announcement(ann_id)
                    result['product_sales'] = product_data.get('product_sales', {})
                    result['product_revenue'] = product_data.get('product_revenue')
                    result['cost_analysis'] = None
                else:
                    result['mdna'] = None
                    result['product_sales'] = {}
                    result['product_revenue'] = None
                    result['cost_analysis'] = None

                return result

        except ValueError:
            raise
        except Exception as e:
            raise DataFetchError(
                f"新浪 {data_type} 数据获取失败 [{stock_id}]: {e}"
            ) from e

    def _get_latest_ann_id(self, stock_id: str,
                           kwargs: dict = None) -> Optional[str]:
        """自动获取最新年报的公告 ID

        Args:
            stock_id: 纯数字股票代码
            kwargs: 采集参数（可含 report_type）

        Returns:
            公告 ID 或 None
        """
        kwargs = kwargs or {}
        report_type = kwargs.get('report_type', 'ndbg')
        announcements = self.fetcher.get_announcement_list(
            stock_id, report_type=report_type
        )
        if not announcements:
            return None
        return announcements[0].ann_id

    # ------------------------------------------------------------------
    # 向后兼容方法（保持原版签名）
    # ------------------------------------------------------------------

    def get_announcement_list(self, stock_id: str,
                              report_type: str = 'ndbg') -> list:
        """获取公告列表（向后兼容）

        Args:
            stock_id: 股票代码（6位数字）
            report_type: 报告类型 (ndbg/zqbg/yjdbg/sjdbg)

        Returns:
            公告列表（Announcement 对象列表）
        """
        return self.fetcher.get_announcement_list(stock_id, report_type=report_type)

    def fetch_page(self, ann_id: str) -> str:
        """获取公告页面 HTML（向后兼容）

        Args:
            ann_id: 公告ID

        Returns:
            HTML 内容
        """
        return self.fetcher.fetch_page(ann_id)

    def extract_mdna(self, ann_id: str, industry: str = None) -> dict:
        """提取 MD&A 章节数据（向后兼容）

        Args:
            ann_id: 公告ID
            industry: 行业标识

        Returns:
            MD&A 结构化数据
        """
        return self.mdna_extractor.extract(ann_id, industry=industry)

    def extract_product(self, ann_id: str, industry: str = None) -> dict:
        """提取产品产销数据（向后兼容）

        Args:
            ann_id: 公告ID
            industry: 行业标识

        Returns:
            产品产销数据
        """
        if industry and industry != (self._industry or 'default'):
            analyzer = SinaReportAnalyzer(industry=industry, use_cache=self._use_cache)
        else:
            analyzer = self.analyzer
        return analyzer.extract_from_announcement(ann_id)

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_stock_id(symbol: str) -> str:
        """标准化股票代码为纯数字

        支持: sh600585 → 600585, 600585 → 600585

        Args:
            symbol: 股票代码

        Returns:
            纯数字股票代码
        """
        return re.sub(r'[^0-9]', '', symbol)

    # ------------------------------------------------------------------
    # 存储集成
    # ------------------------------------------------------------------

    def _save_to_storage(
        self,
        stock_id: str,
        raw_data: Dict[str, Any],
        data_type: str,
        kwargs: Dict[str, Any],
    ) -> None:
        """保存原始数据到存储层

        Args:
            stock_id: 纯数字股票代码
            raw_data: 序列化后的原始数据
            data_type: 数据类型
            kwargs: 采集参数
        """
        # 构建 key，加入关键参数避免覆盖
        parts = [f"sina_{stock_id}_{data_type}"]
        if data_type in ('mdna', 'product', 'pdf'):
            ann_id = kwargs.get('ann_id', 'latest')
            parts.append(str(ann_id))
        elif data_type == 'bulletin':
            report_type = kwargs.get('report_type', 'ndbg')
            parts.append(report_type)
        key = '_'.join(parts)

        metadata = {
            "source": "sina",
            "symbol": stock_id,
            "data_type": data_type,
        }

        try:
            self._storage.raw.save(key, raw_data, metadata=metadata)
        except Exception as e:
            # 存储失败不中断采集流程，仅记录日志
            logging.warning(
                f"新浪采集器保存数据到存储失败 [{stock_id}/{data_type}]: {e}"
            )
