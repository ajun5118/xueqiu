"""数据采集器抽象基类

定义所有数据采集器的通用接口，确保各数据源采集器遵循一致的契约。
"""
import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, Iterator, List, Optional, Union

import pandas as pd

# 类型别名：原始数据类型
RawData = Union[pd.DataFrame, Dict[str, Any]]
"""采集器返回的原始数据类型，可以是 DataFrame 或 Dict"""


class DataFetchError(Exception):
    """数据获取异常

    当数据采集操作（fetch、fetch_batch）失败时抛出。
    """
    pass


class DataCollector(ABC):
    """数据采集器抽象基类

    所有数据源采集器必须继承此类，并实现以下抽象方法：
    - fetch: 获取单只股票数据
    - fetch_batch: 批量获取数据
    - validate: 验证数据完整性

    类属性:
        name: 采集器名称标识（子类必须设置）
        source_type: 数据源类型标识（子类必须设置）

    Example:
        >>> class XueqiuCollector(DataCollector):
        ...     name = "xueqiu"
        ...     source_type = "financial"
        ...
        ...     def fetch(self, symbol: str, **kwargs) -> pd.DataFrame:
        ...         # 实现数据获取逻辑
        ...         pass
        ...
        ...     def fetch_batch(self, symbols: List[str], **kwargs) -> Iterator[RawData]:
        ...         for symbol in symbols:
        ...             try:
        ...                 yield self.fetch(symbol, **kwargs)
        ...             except DataFetchError:
        ...                 continue  # 单条失败时跳过，不中断批次
        ...
        ...     def validate(self, data: RawData) -> bool:
        ...         if data is None:
        ...             return False
        ...         if isinstance(data, pd.DataFrame):
        ...             return not data.empty
        ...         return bool(data)
    """

    name: str = ""           # 采集器名称
    source_type: str = ""    # 数据源类型

    def __init__(self) -> None:
        """初始化采集器，校验类属性是否已正确设置"""
        if not self.name or not self.name.strip():
            raise TypeError(
                f"{self.__class__.__name__} 必须设置非空的 name 属性"
            )
        if not self.source_type or not self.source_type.strip():
            raise TypeError(
                f"{self.__class__.__name__} 必须设置非空的 source_type 属性"
            )

    @abstractmethod
    def fetch(self, symbol: str, **kwargs: Any) -> RawData:
        """获取单只股票的财务数据

        Args:
            symbol: 股票代码，如 'sh600585' 或 '600585'
            **kwargs: 额外的采集参数，由各子类定义
                - years: 获取年数
                - report_type: 报告类型
                - force_refresh: 是否强制刷新缓存

        Returns:
            采集到的数据，格式为 DataFrame 或 Dict

        Raises:
            DataFetchError: 数据获取失败时抛出
        """
        pass

    @abstractmethod
    def fetch_batch(
        self,
        symbols: List[str],
        **kwargs: Any
    ) -> Iterator[RawData]:
        """批量获取多只股票数据

        以生成器方式返回，避免内存占用过大。
        单条数据获取失败时建议跳过该条并继续，不中断整个批次。

        Args:
            symbols: 股票代码列表
            **kwargs: 额外的采集参数，与 fetch 一致

        Yields:
            单只股票的采集结果

        Example:
            >>> collector = MyCollector()
            >>> for data in collector.fetch_batch(['600585', '000001']):
            ...     process(data)
        """
        pass

    @abstractmethod
    def validate(self, data: RawData) -> bool:
        """验证数据完整性

        检查返回的数据是否满足基本质量要求：
        - 非空检查
        - 必要字段存在性检查
        - 数据类型检查

        Args:
            data: 待验证的数据

        Returns:
            True 表示数据有效，False 表示数据不完整或异常
        """
        pass

    def fetch_with_validate(
        self,
        symbol: str,
        **kwargs: Any
    ) -> Optional[RawData]:
        """获取数据并自动验证

        先调用 fetch 获取数据，再调用 validate 验证。
        如果 fetch 抛出 DataFetchError 或验证失败，返回 None。
        其他异常也会被捕获并记录日志。

        Args:
            symbol: 股票代码
            **kwargs: 额外的采集参数

        Returns:
            验证通过的数据，或 None（获取失败或验证失败）
        """
        try:
            data = self.fetch(symbol, **kwargs)
        except DataFetchError as e:
            logging.warning(f"采集器 {self.name} 获取 {symbol} 失败: {e}")
            return None
        except Exception as e:
            logging.warning(f"采集器 {self.name} 获取 {symbol} 异常: {e}")
            return None
        if self.validate(data):
            return data
        logging.warning(f"采集器 {self.name} 验证 {symbol} 数据不通过")
        return None

    def get_info(self) -> Dict[str, str]:
        """获取采集器信息

        Returns:
            包含采集器元信息的字典
        """
        return {
            "name": self.name,
            "source_type": self.source_type,
            "class_name": self.__class__.__name__,
        }

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}(name={self.name}, source_type={self.source_type})>"
