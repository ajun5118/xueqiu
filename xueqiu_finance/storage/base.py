"""数据存储抽象基类

定义所有数据存储实现的通用接口，支持原始数据、中间数据和报告数据的
分层存储。各存储层（FileStore、DatabaseStore 等）必须继承此类并实现
抽象方法。
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional


class StorageError(Exception):
    """存储操作异常

    当存储操作（save/load/delete 等）失败时抛出。
    """
    pass


class DataStore(ABC):
    """数据存储抽象基类

    所有数据存储实现必须继承此类，并提供以下核心操作：
    - save: 保存数据到存储
    - load: 从存储加载数据
    - exists: 检查数据是否存在
    - delete: 删除数据
    - list: 列出存储中的数据键

    类属性:
        store_name: 存储名称标识
        store_type: 存储类型标识 (file/db/cache 等)

    Example:
        >>> class FileStore(DataStore):
        ...     store_name = "file_store"
        ...     store_type = "file"
        ...
        ...     def save(self, key: str, data: dict, metadata: dict = None) -> Path:
        ...         # 实现文件保存逻辑
        ...         pass
    """

    store_name: str = ""       # 存储名称
    store_type: str = ""       # 存储类型

    @abstractmethod
    def save(
        self,
        key: str,
        data: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
        fmt: Optional[str] = None,
    ) -> Path:
        """保存数据到存储

        Args:
            key: 数据键名，用于唯一标识该数据
            data: 要保存的数据字典
            metadata: 可选的元数据字典，用于存储额外信息
                如：创建时间、数据来源、版本号等
            fmt: 可选的数据格式标识，如 "json"/"csv"/"parquet"
                None 表示使用默认格式，具体取值由各存储实现定义

        Returns:
            存储路径或标识符

        Raises:
            ValueError: key 为空或格式无效
            StorageError: 存储操作失败时抛出
        """
        pass

    @abstractmethod
    def load(self, key: str) -> Optional[Dict[str, Any]]:
        """从存储加载数据

        Args:
            key: 数据键名

        Returns:
            加载的数据字典，如果数据不存在则返回 None

        Raises:
            StorageError: 读取操作失败时抛出
        """
        pass

    @abstractmethod
    def exists(self, key: str) -> bool:
        """检查指定键的数据是否存在

        Args:
            key: 数据键名

        Returns:
            True 表示数据存在，False 表示不存在

        Raises:
            StorageError: 存储访问失败时抛出（子类实现可能抛出）
        """
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除指定键的数据

        Args:
            key: 数据键名

        Returns:
            True 表示删除成功，False 表示数据不存在

        Raises:
            StorageError: 删除操作失败时抛出（如权限不足、IO 错误）
        """
        pass

    @abstractmethod
    def list(self, pattern: str = "*") -> List[str]:
        """列出存储中匹配指定模式的数据键

        Args:
            pattern: 匹配模式，支持通配符（如 "company_*"）
                默认为 "*"，表示列出所有键

        Returns:
            匹配的数据键列表

        Raises:
            StorageError: 存储访问失败时抛出（子类实现可能抛出）
            ValueError: pattern 包含非法字符（子类实现可能抛出）
        """
        pass

    def get_info(self) -> Dict[str, str]:
        """获取存储器信息

        Returns:
            包含存储器元信息的字典
        """
        return {
            "store_name": self.store_name,
            "store_type": self.store_type,
            "class_name": self.__class__.__name__,
        }
