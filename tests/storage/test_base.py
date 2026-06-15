"""DataStore 抽象基类单元测试

测试内容：
- DataStore 不能被直接实例化（抽象类）
- 子类必须实现所有抽象方法
- 子类可以正常使用所有方法
- get_info 返回正确的元信息
"""

import pytest
from pathlib import Path
from typing import Any, Dict, List, Optional

from xueqiu_finance.storage.base import DataStore


class MockStore(DataStore):
    """模拟存储实现，用于测试"""

    store_name = "mock_store"
    store_type = "memory"

    def __init__(self):
        self._data: Dict[str, Dict[str, Any]] = {}
        self._metadata: Dict[str, Dict[str, Any]] = {}

    def save(
        self,
        key: str,
        data: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Path:
        self._data[key] = data.copy()
        if metadata:
            self._metadata[key] = metadata.copy()
        return Path(f"/mock/{key}")

    def load(self, key: str) -> Optional[Dict[str, Any]]:
        return self._data.get(key)

    def exists(self, key: str) -> bool:
        return key in self._data

    def delete(self, key: str) -> bool:
        if key in self._data:
            del self._data[key]
            self._metadata.pop(key, None)
            return True
        return False

    def list(self, pattern: str = "*") -> List[str]:
        if pattern == "*":
            return list(self._data.keys())
        # 简单前缀匹配
        prefix = pattern.rstrip("*")
        return [k for k in self._data.keys() if k.startswith(prefix)]


class TestDataStoreAbstract:
    """测试 DataStore 抽象类特性"""

    def test_cannot_instantiate_directly(self):
        """DataStore 不能被直接实例化"""
        with pytest.raises(TypeError):
            DataStore()

    def test_subclass_must_implement_all_methods(self):
        """子类必须实现所有抽象方法"""
        with pytest.raises(TypeError):
            class IncompleteStore(DataStore):
                pass

            IncompleteStore()

    def test_subclass_with_partial_methods_fails(self):
        """只实现部分抽象方法的子类不能实例化"""
        with pytest.raises(TypeError):
            class PartialStore(DataStore):
                def save(self, key, data, metadata=None):
                    pass

                def load(self, key):
                    pass

            PartialStore()


class TestDataStoreOperations:
    """测试 DataStore 核心操作"""

    @pytest.fixture
    def store(self):
        """创建 MockStore 实例"""
        return MockStore()

    def test_save_and_load(self, store):
        """测试保存和加载数据"""
        data = {"company": "600585", "revenue": 1000.5}
        path = store.save("test_key", data)

        assert isinstance(path, Path)
        assert path.as_posix() == "/mock/test_key"

        loaded = store.load("test_key")
        assert loaded == data

    def test_save_with_metadata(self, store):
        """测试保存时附带元数据"""
        data = {"value": 42}
        metadata = {"source": "xueqiu", "timestamp": "2024-01-01"}
        store.save("meta_key", data, metadata)

        loaded = store.load("meta_key")
        assert loaded == data

    def test_load_nonexistent(self, store):
        """加载不存在的数据返回 None"""
        result = store.load("nonexistent")
        assert result is None

    def test_exists(self, store):
        """测试数据存在性检查"""
        store.save("exists_key", {"test": True})

        assert store.exists("exists_key") is True
        assert store.exists("not_exists") is False

    def test_delete_existing(self, store):
        """删除已存在的数据"""
        store.save("del_key", {"test": True})
        assert store.delete("del_key") is True
        assert store.exists("del_key") is False

    def test_delete_nonexistent(self, store):
        """删除不存在的数据返回 False"""
        assert store.delete("nonexistent") is False

    def test_list_all(self, store):
        """列出所有数据键"""
        store.save("key1", {"a": 1})
        store.save("key2", {"b": 2})
        store.save("key3", {"c": 3})

        keys = store.list()
        assert sorted(keys) == ["key1", "key2", "key3"]

    def test_list_with_pattern(self, store):
        """使用模式匹配列出数据键"""
        store.save("company_600585", {"a": 1})
        store.save("company_000001", {"b": 2})
        store.save("industry_cement", {"c": 3})

        keys = store.list("company_*")
        assert sorted(keys) == ["company_000001", "company_600585"]

    def test_list_empty_store(self, store):
        """空存储返回空列表"""
        assert store.list() == []


class TestDataStoreInfo:
    """测试 DataStore 信息方法"""

    def test_get_info(self):
        """get_info 返回正确的元信息"""
        store = MockStore()
        info = store.get_info()

        assert info["store_name"] == "mock_store"
        assert info["store_type"] == "memory"
        assert info["class_name"] == "MockStore"

    def test_class_attributes(self):
        """类属性设置正确"""
        assert MockStore.store_name == "mock_store"
        assert MockStore.store_type == "memory"
