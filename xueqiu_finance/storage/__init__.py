"""数据存储层

提供数据的分层存储能力，支持原始数据、中间数据和报告数据的持久化。
StorageManager 统一管理三层存储的协调器。
"""

from .base import DataStore, StorageError
from .file_store import FileStore
from .manager import StorageManager

__all__ = ["DataStore", "StorageError", "FileStore", "StorageManager"]
