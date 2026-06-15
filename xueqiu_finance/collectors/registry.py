"""采集器注册表

提供采集器的统一注册和管理机制，支持按名称注册、获取和列举采集器。
线程安全，支持并发访问。
"""
import inspect
import threading
from typing import Any, Dict, Iterator, List, Optional, Tuple, Type

from .base import DataCollector


class CollectorRegistry:
    """采集器注册表

    管理所有 DataCollector 子类的注册和获取，支持线程安全的并发访问。

    注意：不支持子类化，CollectorRegistry 设计为全局唯一的注册表。

    Example:
        >>> from xueqiu_finance.collectors.base import DataCollector
        >>> from xueqiu_finance.collectors.registry import CollectorRegistry
        >>>
        >>> class MyCollector(DataCollector):
        ...     name = "my_source"
        ...     source_type = "financial"
        ...
        ...     def fetch(self, symbol, **kwargs):
        ...         pass
        ...
        ...     def fetch_batch(self, symbols, **kwargs):
        ...         pass
        ...
        ...     def validate(self, data):
        ...         return True
        ...
        >>> CollectorRegistry.register("my_source", MyCollector)
        >>> collector_class = CollectorRegistry.get("my_source")
        >>> collector = CollectorRegistry.create("my_source")
        >>> names = CollectorRegistry.list()
    """

    _instance: Optional["CollectorRegistry"] = None
    _lock: threading.Lock = threading.Lock()

    def __new__(cls) -> "CollectorRegistry":
        """单例模式，确保全局只有一个注册表实例"""
        with cls._lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                instance._collectors: Dict[str, Type[DataCollector]] = {}
                instance._registry_lock = threading.Lock()
                cls._instance = instance
        return cls._instance

    @classmethod
    def _get_registry(cls) -> "CollectorRegistry":
        """获取注册表单例实例"""
        return cls.__new__(cls)

    @classmethod
    def register(cls, name: str, collector_class: Type[DataCollector]) -> None:
        """注册采集器

        Args:
            name: 采集器名称标识
            collector_class: DataCollector 子类

        Raises:
            TypeError: 如果 collector_class 不是类、不是 DataCollector 的子类、或是抽象类
            ValueError: 如果 name 为空或已注册
        """
        if not name or not isinstance(name, str) or not name.strip():
            raise ValueError("采集器名称不能为空")

        if not isinstance(collector_class, type):
            raise TypeError(
                f"采集器必须是类，got {type(collector_class).__name__}"
            )

        if not issubclass(collector_class, DataCollector):
            raise TypeError(
                f"采集器必须是 DataCollector 的子类，got {collector_class.__name__}"
            )

        if inspect.isabstract(collector_class):
            raise TypeError(
                f"不能注册抽象类 {collector_class.__name__}，必须注册具体子类"
            )

        registry = cls._get_registry()
        with registry._registry_lock:
            if name in registry._collectors:
                raise ValueError(f"采集器 '{name}' 已注册")
            registry._collectors[name] = collector_class

    @classmethod
    def get(cls, name: str) -> Optional[Type[DataCollector]]:
        """获取采集器类

        Args:
            name: 采集器名称

        Returns:
            DataCollector 子类，如果不存在返回 None
        """
        registry = cls._get_registry()
        with registry._registry_lock:
            return registry._collectors.get(name)

    @classmethod
    def list(cls) -> List[str]:
        """获取所有已注册的采集器名称

        Returns:
            采集器名称列表
        """
        registry = cls._get_registry()
        with registry._registry_lock:
            return list(registry._collectors.keys())

    @classmethod
    def unregister(cls, name: str) -> bool:
        """注销采集器

        Args:
            name: 采集器名称

        Returns:
            True 表示成功注销，False 表示不存在
        """
        registry = cls._get_registry()
        with registry._registry_lock:
            if name in registry._collectors:
                del registry._collectors[name]
                return True
            return False

    @classmethod
    def clear(cls) -> None:
        """清空所有注册项（主要用于测试）"""
        registry = cls._get_registry()
        with registry._registry_lock:
            registry._collectors.clear()

    @classmethod
    def create(cls, name: str, **kwargs: Any) -> Optional[DataCollector]:
        """创建采集器实例

        Args:
            name: 采集器名称
            **kwargs: 传递给采集器构造函数的参数

        Returns:
            采集器实例，如果不存在返回 None
        """
        collector_class = cls.get(name)
        if collector_class is not None:
            return collector_class(**kwargs)
        return None

    @classmethod
    def items(cls) -> Iterator[Tuple[str, Type[DataCollector]]]:
        """获取所有注册项的迭代器

        Yields:
            (name, collector_class) 元组
        """
        registry = cls._get_registry()
        with registry._registry_lock:
            # 在锁内复制数据，锁外迭代，避免长时间持锁
            snapshot = list(registry._collectors.items())
        return iter(snapshot)

    @classmethod
    def _reset(cls) -> None:
        """重置单例（仅供测试使用）"""
        with cls._lock:
            cls._instance = None

    def __repr__(self) -> str:
        return f"CollectorRegistry(registered={list(self._collectors.keys())})"
