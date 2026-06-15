"""FileStore 单元测试

测试内容:
- JSON 格式数据的保存和加载
- CSV 格式数据的保存和加载
- Parquet 格式数据的保存和加载（依赖 pandas）
- 元数据存储和读取
- 数据存在性检查
- 数据删除
- 数据键列表
- FileStore 特有方法（get_meta, get_format, get_path, clear, get_size, get_disk_usage）
- 异常处理（无效 key、无效格式、目录创建失败等）
"""

import json
import os
from pathlib import Path

import pytest

from xueqiu_finance.storage.base import StorageError
from xueqiu_finance.storage.file_store import FileStore


@pytest.fixture
def temp_dir(tmp_path):
    """提供临时目录"""
    return tmp_path / "file_store_test"


@pytest.fixture
def store(temp_dir):
    """创建 FileStore 实例"""
    return FileStore(temp_dir)


# ===================================================================
# 基础操作测试
# ===================================================================


class TestFileStoreBasic:
    """测试 FileStore 基础操作"""

    def test_init_creates_directories(self, temp_dir):
        """初始化时自动创建 data 和 meta 目录"""
        store = FileStore(temp_dir)
        assert (temp_dir / "data").exists()
        assert (temp_dir / "meta").exists()

    def test_init_with_str_path(self, temp_dir):
        """支持字符串路径初始化"""
        store = FileStore(str(temp_dir))
        assert store._base_dir == temp_dir.resolve()

    def test_init_invalid_format(self, temp_dir):
        """不支持的默认格式抛出 ValueError"""
        with pytest.raises(ValueError, match="不支持的格式"):
            FileStore(temp_dir, default_format="xml")

    def test_store_attributes(self, store):
        """类属性设置正确"""
        assert store.store_name == "file_store"
        assert store.store_type == "file"

    def test_get_info(self, store):
        """get_info 返回正确的元信息"""
        info = store.get_info()
        assert info["store_name"] == "file_store"
        assert info["store_type"] == "file"
        assert info["class_name"] == "FileStore"


# ===================================================================
# JSON 格式测试
# ===================================================================


class TestFileStoreJSON:
    """测试 JSON 格式数据操作"""

    def test_save_and_load_json(self, store):
        """JSON 数据保存和加载"""
        data = {"company": "600585", "revenue": 1000.5, "name": "海螺水泥"}
        path = store.save("test_key", data)

        assert isinstance(path, Path)
        assert path.exists()
        assert path.suffix == ".json"

        loaded = store.load("test_key")
        assert loaded == data

    def test_save_json_file_content(self, store):
        """JSON 文件内容正确"""
        data = {"value": 42}
        store.save("json_test", data)

        with open(store._data_dir / "json_test.json", "r", encoding="utf-8") as f:
            content = json.load(f)
        assert content == data

    def test_save_with_metadata_json(self, store):
        """JSON 数据附带元数据"""
        data = {"value": 42}
        metadata = {"source": "xueqiu", "timestamp": "2024-01-01"}
        store.save("meta_key", data, metadata)

        loaded = store.load("meta_key")
        assert loaded == data

        meta = store.get_meta("meta_key")
        assert meta["source"] == "xueqiu"
        assert meta["timestamp"] == "2024-01-01"
        assert meta["format"] == "json"
        assert "created_at" in meta
        assert "updated_at" in meta

    def test_metadata_preserves_created_at(self, store):
        """多次保存同一 key 时 created_at 保持不变"""
        import time

        store.save("time_key", {"v": 1})
        meta1 = store.get_meta("time_key")
        created_at_1 = meta1["created_at"]

        # 等待一小段时间确保 updated_at 不同
        time.sleep(0.05)

        store.save("time_key", {"v": 2})
        meta2 = store.get_meta("time_key")

        # created_at 应保持不变
        assert meta2["created_at"] == created_at_1
        # updated_at 应已更新
        assert "updated_at" in meta2

    def test_load_nonexistent(self, store):
        """加载不存在的数据返回 None"""
        result = store.load("nonexistent")
        assert result is None

    def test_exists(self, store):
        """数据存在性检查"""
        store.save("exists_key", {"test": True})

        assert store.exists("exists_key") is True
        assert store.exists("not_exists") is False


# ===================================================================
# CSV 格式测试
# ===================================================================


class TestFileStoreCSV:
    """测试 CSV 格式数据操作"""

    def test_save_and_load_csv(self, store):
        """CSV 数据保存和加载"""
        data = {
            "headers": ["year", "revenue", "profit"],
            "rows": [
                {"year": "2021", "revenue": "100", "profit": "10"},
                {"year": "2022", "revenue": "120", "profit": "15"},
            ],
        }
        path = store.save("csv_key", data, fmt="csv")

        assert path.exists()
        assert path.suffix == ".csv"

        loaded = store.load("csv_key")
        assert loaded["headers"] == ["year", "revenue", "profit"]
        assert len(loaded["rows"]) == 2

    def test_save_csv_from_list_dict(self, store):
        """CSV 从列表字典保存"""
        data = {
            "year": [2021, 2022, 2023],
            "revenue": [100, 120, 150],
        }
        store.save("csv_list", data, fmt="csv")

        loaded = store.load("csv_list")
        assert loaded["headers"] == ["year", "revenue"]
        assert len(loaded["rows"]) == 3

    def test_save_csv_invalid_format(self, store):
        """CSV 格式错误的数据抛出 StorageError"""
        data = {"invalid": "format", "no_rows": True}
        with pytest.raises(StorageError, match="CSV 格式要求"):
            store.save("csv_bad", data, fmt="csv")

    def test_csv_meta(self, store):
        """CSV 元数据包含正确格式"""
        store.save("csv_meta", {"headers": ["a"], "rows": []}, fmt="csv")
        meta = store.get_meta("csv_meta")
        assert meta["format"] == "csv"


# ===================================================================
# Parquet 格式测试（可选，依赖 pandas）
# ===================================================================


class TestFileStoreParquet:
    """测试 Parquet 格式数据操作"""

    @pytest.fixture(autouse=True)
    def skip_if_no_pandas(self):
        """没有 pandas 时跳过测试"""
        pytest.importorskip("pandas")
        pytest.importorskip("pyarrow")

    def test_save_and_load_parquet(self, store):
        """Parquet 数据保存和加载"""
        import pandas as pd

        data = {"year": [2021, 2022, 2023], "revenue": [100, 120, 150]}
        path = store.save("pq_key", data, fmt="parquet")

        assert path.exists()
        assert path.suffix == ".parquet"

        loaded = store.load("pq_key")
        # Parquet 加载后转为 dict，值为列表
        assert loaded["year"] == [2021, 2022, 2023]
        assert loaded["revenue"] == [100, 120, 150]

    def test_parquet_meta(self, store):
        """Parquet 元数据包含正确格式"""
        data = {"a": [1, 2], "b": [3, 4]}
        store.save("pq_meta", data, fmt="parquet")
        meta = store.get_meta("pq_meta")
        assert meta["format"] == "parquet"

    def test_parquet_without_pandas(self, store, monkeypatch):
        """没有 pandas 时保存 Parquet 抛出 StorageError"""
        import sys

        # 临时移除 pandas
        monkeypatch.setitem(sys.modules, "pandas", None)

        data = {"a": [1, 2]}
        with pytest.raises(StorageError, match="需要 pandas"):
            store.save("pq_no_pd", data, fmt="parquet")


# ===================================================================
# 删除操作测试
# ===================================================================


class TestFileStoreDelete:
    """测试删除操作"""

    def test_delete_existing(self, store):
        """删除已存在的数据"""
        store.save("del_key", {"test": True})
        assert store.delete("del_key") is True
        assert store.exists("del_key") is False
        assert store.load("del_key") is None

    def test_delete_nonexistent(self, store):
        """删除不存在的数据返回 False"""
        assert store.delete("nonexistent") is False

    def test_delete_removes_meta(self, store):
        """删除同时删除元数据文件"""
        store.save("del_meta", {"test": True}, {"source": "test"})
        meta_path = store._get_meta_path("del_meta")
        assert meta_path.exists()

        store.delete("del_meta")
        assert not meta_path.exists()


# ===================================================================
# 列表操作测试
# ===================================================================


class TestFileStoreList:
    """测试数据键列表"""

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

    def test_list_multiple_formats(self, store):
        """混合格式时正确列出键"""
        store.save("json_key", {"a": 1}, fmt="json")
        store.save("csv_key", {"headers": ["a"], "rows": []}, fmt="csv")

        keys = store.list()
        assert sorted(keys) == ["csv_key", "json_key"]


# ===================================================================
# 格式检测测试
# ===================================================================


class TestFileStoreFormatDetection:
    """测试格式检测"""

    def test_detect_format_json(self, store):
        """检测 JSON 格式"""
        store.save("fmt_json", {"a": 1}, fmt="json")
        assert store.get_format("fmt_json") == "json"

    def test_detect_format_csv(self, store):
        """检测 CSV 格式"""
        store.save("fmt_csv", {"headers": ["a"], "rows": []}, fmt="csv")
        assert store.get_format("fmt_csv") == "csv"

    def test_detect_format_none(self, store):
        """不存在的键返回 None"""
        assert store.get_format("nonexistent") is None

    def test_get_path(self, store):
        """获取数据文件路径"""
        store.save("path_key", {"a": 1})
        path = store.get_path("path_key")
        assert path is not None
        assert path.name == "path_key.json"

    def test_get_path_nonexistent(self, store):
        """不存在的键返回 None"""
        assert store.get_path("nonexistent") is None


# ===================================================================
# 异常处理测试
# ===================================================================


class TestFileStoreErrors:
    """测试异常处理"""

    def test_save_empty_key(self, store):
        """空 key 抛出 ValueError"""
        with pytest.raises(ValueError, match="key 必须为非空字符串"):
            store.save("", {"a": 1})

    def test_save_none_key(self, store):
        """None key 抛出 ValueError"""
        with pytest.raises(ValueError, match="key 必须为非空字符串"):
            store.save(None, {"a": 1})

    def test_save_invalid_format(self, store):
        """无效格式抛出 ValueError"""
        with pytest.raises(ValueError, match="不支持的格式"):
            store.save("key", {"a": 1}, fmt="xml")

    def test_load_corrupted_json(self, store):
        """损坏的 JSON 文件抛出 StorageError"""
        data_path = store._data_dir / "corrupted.json"
        data_path.write_text("not valid json{", encoding="utf-8")

        with pytest.raises(StorageError, match="JSON 解析失败"):
            store.load("corrupted")

    def test_init_permission_error(self, tmp_path, monkeypatch):
        """目录创建失败抛出 StorageError"""
        # 模拟 mkdir 失败
        def mock_mkdir(*args, **kwargs):
            raise OSError("Permission denied")

        monkeypatch.setattr(Path, "mkdir", mock_mkdir)

        with pytest.raises(StorageError, match="创建存储目录失败"):
            FileStore(tmp_path / "no_perm")

    def test_save_key_with_path_separator(self, store):
        """key 包含路径分隔符抛出 ValueError"""
        with pytest.raises(ValueError, match="非法路径字符"):
            store.save("dir/key", {"a": 1})

    def test_save_key_with_dotdot(self, store):
        """key 包含 .. 抛出 ValueError"""
        with pytest.raises(ValueError, match="非法路径字符"):
            store.save("../secret", {"a": 1})

    def test_save_key_with_backslash(self, store):
        """key 包含反斜杠抛出 ValueError"""
        with pytest.raises(ValueError, match="非法路径字符"):
            store.save("dir\\key", {"a": 1})


# ===================================================================
# 工具方法测试
# ===================================================================


class TestFileStoreUtils:
    """测试 FileStore 工具方法"""

    def test_clear(self, store):
        """清空所有数据"""
        store.save("key1", {"a": 1})
        store.save("key2", {"b": 2})

        count = store.clear()
        assert count == 4  # 2 数据文件 + 2 元数据文件
        assert store.list() == []

    def test_clear_empty_store(self, store):
        """清空空存储返回 0"""
        assert store.clear() == 0

    def test_get_size(self, store):
        """获取数据文件大小"""
        data = {"key": "value" * 100}
        store.save("size_key", data)

        size = store.get_size("size_key")
        assert size is not None
        assert size > 0

    def test_get_size_nonexistent(self, store):
        """不存在的键返回 None"""
        assert store.get_size("nonexistent") is None

    def test_get_disk_usage(self, store):
        """获取磁盘使用情况"""
        store.save("usage_key", {"data": "test"})

        usage = store.get_disk_usage()
        assert "data_size" in usage
        assert "meta_size" in usage
        assert "total_size" in usage
        assert usage["total_size"] == usage["data_size"] + usage["meta_size"]
        assert usage["total_size"] > 0

    def test_get_disk_usage_empty(self, store):
        """空存储返回全 0"""
        usage = store.get_disk_usage()
        assert usage["data_size"] == 0
        assert usage["meta_size"] == 0
        assert usage["total_size"] == 0


# ===================================================================
# 默认格式测试
# ===================================================================


class TestFileStoreDefaultFormat:
    """测试不同默认格式"""

    def test_default_format_json(self, temp_dir):
        """默认 JSON 格式"""
        store = FileStore(temp_dir, default_format="json")
        path = store.save("key", {"a": 1})
        assert path.suffix == ".json"

    def test_default_format_csv(self, temp_dir):
        """默认 CSV 格式"""
        store = FileStore(temp_dir, default_format="csv")
        data = {"headers": ["a"], "rows": [{"a": "1"}]}
        path = store.save("key", data)
        assert path.suffix == ".csv"

    def test_override_default_format(self, store):
        """save 时覆盖默认格式"""
        # store 默认 json
        data = {"headers": ["a"], "rows": []}
        path = store.save("key", data, fmt="csv")
        assert path.suffix == ".csv"


# ===================================================================
# 多格式混合测试
# ===================================================================


class TestFileStoreMixedFormats:
    """测试多格式混合存储"""

    def test_mixed_formats_independent(self, store):
        """不同格式数据互相独立"""
        store.save("mixed_json", {"a": 1}, fmt="json")
        store.save(
            "mixed_csv", {"headers": ["a"], "rows": [{"a": "1"}]}, fmt="csv"
        )

        assert store.get_format("mixed_json") == "json"
        assert store.get_format("mixed_csv") == "csv"

        assert store.load("mixed_json") == {"a": 1}
        loaded_csv = store.load("mixed_csv")
        assert loaded_csv["headers"] == ["a"]

    def test_same_key_different_format(self, store):
        """同一 key 用不同格式覆盖"""
        store.save("same_key", {"a": 1}, fmt="json")
        store.save(
            "same_key", {"headers": ["b"], "rows": [{"b": "2"}]}, fmt="csv"
        )

        # 应该检测到 CSV（后保存的）
        assert store.get_format("same_key") == "csv"
        loaded = store.load("same_key")
        assert loaded["headers"] == ["b"]


# ===================================================================
# 审核修复测试
# ===================================================================


class TestFileStoreAuditFixes:
    """测试子代理审核发现问题的修复"""

    def test_list_pattern_with_dotdot(self, store):
        """list pattern 包含 .. 抛出 ValueError"""
        with pytest.raises(ValueError, match="非法路径字符"):
            store.list("../*")

    def test_list_pattern_with_slash(self, store):
        """list pattern 包含 / 抛出 ValueError"""
        with pytest.raises(ValueError, match="非法路径字符"):
            store.list("dir/*")

    def test_list_pattern_with_backslash(self, store):
        """list pattern 包含 \\ 抛出 ValueError"""
        with pytest.raises(ValueError, match="非法路径字符"):
            store.list("dir\\*")

    def test_save_csv_empty_data(self, store):
        """CSV 格式空数据抛出 StorageError"""
        with pytest.raises(StorageError, match="不能为空"):
            store.save("empty_csv", {}, fmt="csv")

    def test_load_meta_corrupted(self, store):
        """损坏的元数据文件不影响主数据操作"""
        store.save("meta_corrupt", {"a": 1})
        # 手动损坏元数据文件
        meta_path = store._get_meta_path("meta_corrupt")
        meta_path.write_text("invalid json{", encoding="utf-8")
        # load 仍应成功
        data = store.load("meta_corrupt")
        assert data == {"a": 1}
        # get_meta 应返回 None 而非抛异常
        meta = store.get_meta("meta_corrupt")
        assert meta is None

    def test_delete_raises_storage_error_on_oserror(self, store, monkeypatch):
        """delete 在 OSError 时抛出 StorageError"""
        store.save("del_err", {"a": 1})

        def mock_unlink(*args, **kwargs):
            raise OSError("Permission denied")

        monkeypatch.setattr(Path, "unlink", mock_unlink)

        with pytest.raises(StorageError, match="删除数据失败"):
            store.delete("del_err")

    def test_format_ext_immutable(self):
        """_FORMAT_EXT 不可修改"""
        from types import MappingProxyType
        assert isinstance(FileStore._FORMAT_EXT, MappingProxyType)

    def test_clear_handles_missing_dir(self, store):
        """clear 在目录被外部删除时不抛异常"""
        store.save("key1", {"a": 1})
        # 删除 data 目录
        import shutil
        shutil.rmtree(store._data_dir)
        # 不应抛异常
        count = store.clear()
        assert count >= 0

    def test_get_disk_usage_handles_missing_dir(self, store):
        """get_disk_usage 在目录被外部删除时不抛异常"""
        store.save("key1", {"a": 1})
        import shutil
        shutil.rmtree(store._data_dir)
        usage = store.get_disk_usage()
        assert "data_size" in usage
        assert usage["data_size"] == 0
