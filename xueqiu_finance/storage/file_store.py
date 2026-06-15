"""基于文件系统的存储实现

FileStore 继承 DataStore 抽象基类，提供基于本地文件系统的数据持久化能力。
支持 JSON、CSV、Parquet 三种数据格式，以及独立的元数据存储。

文件存储结构::

    base_dir/
    ├── data/
    │   ├── {key}.json          # JSON 格式数据
    │   ├── {key}.csv           # CSV 格式数据
    │   └── {key}.parquet       # Parquet 格式数据
    └── meta/
        └── {key}.json          # 元数据文件

Example:
    >>> from pathlib import Path
    >>> store = FileStore(Path("./data"))
    >>> store.save("company_600585", {"name": "海螺水泥", "revenue": 1000})
    Path('data/company_600585.json')
    >>> store.load("company_600585")
    {'name': '海螺水泥', 'revenue': 1000}
"""

import csv
import json
import os
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any, Dict, List, Optional, Set, Union

from .base import DataStore, StorageError


class FileStore(DataStore):
    """基于文件系统的数据存储实现

    支持 JSON、CSV、Parquet 三种格式，根据数据类型自动选择或手动指定。
    元数据以 JSON 格式独立存储，包含创建时间、更新时间、数据格式等信息。

    Attributes:
        store_name: 存储名称，固定为 "file_store"
        store_type: 存储类型，固定为 "file"

    Args:
        base_dir: 存储根目录路径
        default_format: 默认数据格式 ("json" | "csv" | "parquet")
    """

    store_name = "file_store"
    store_type = "file"

    # 支持的格式及其扩展名（只读）
    _FORMAT_EXT = MappingProxyType({
        "json": ".json",
        "csv": ".csv",
        "parquet": ".parquet",
    })

    def __init__(
        self,
        base_dir: Union[str, Path],
        default_format: str = "json",
    ):
        """初始化文件存储

        Args:
            base_dir: 存储根目录路径
            default_format: 默认数据格式，可选 "json"/"csv"/"parquet"

        Raises:
            ValueError: default_format 不在支持列表中
            StorageError: 目录创建失败
        """
        if default_format not in self._FORMAT_EXT:
            raise ValueError(
                f"不支持的格式: {default_format}. "
                f"支持的格式: {list(self._FORMAT_EXT.keys())}"
            )

        self._base_dir = Path(base_dir).resolve()
        self._data_dir = self._base_dir / "data"
        self._meta_dir = self._base_dir / "meta"
        self._default_format = default_format

        try:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            self._meta_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise StorageError(f"创建存储目录失败: {e}") from e

    # ------------------------------------------------------------------
    # 内部辅助方法
    # ------------------------------------------------------------------

    def _validate_key(self, key: str) -> None:
        """校验 key 的安全性和有效性

        防止路径遍历攻击，确保 key 只用于生成安全的文件名。

        Args:
            key: 数据键名

        Raises:
            ValueError: key 为空、类型错误或包含路径分隔符
        """
        if not key or not isinstance(key, str):
            raise ValueError("key 必须为非空字符串")
        # 防止路径遍历：不允许包含路径分隔符或 ".."
        if "/" in key or "\\" in key or ".." in key:
            raise ValueError(f"key 包含非法路径字符: {key}")

    def _get_data_path(self, key: str, fmt: Optional[str] = None) -> Path:
        """获取数据文件的完整路径

        Args:
            key: 数据键名
            fmt: 数据格式，None 则使用默认格式

        Returns:
            数据文件的 Path 对象
        """
        ext = self._FORMAT_EXT.get(fmt or self._default_format, ".json")
        return self._data_dir / f"{key}{ext}"

    def _get_meta_path(self, key: str) -> Path:
        """获取元数据文件的完整路径

        Args:
            key: 数据键名

        Returns:
            元数据文件的 Path 对象
        """
        return self._meta_dir / f"{key}.json"

    def _detect_format(self, key: str) -> Optional[str]:
        """检测 key 对应的数据格式

        按优先级检查各格式文件是否存在。

        Args:
            key: 数据键名

        Returns:
            检测到的格式名，未找到则返回 None
        """
        for fmt, ext in self._FORMAT_EXT.items():
            if (self._data_dir / f"{key}{ext}").exists():
                return fmt
        return None

    def _save_json(self, path: Path, data: Dict[str, Any]) -> None:
        """将数据保存为 JSON 文件

        Args:
            path: 目标文件路径
            data: 要保存的数据字典
        """
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    def _load_json(self, path: Path) -> Dict[str, Any]:
        """从 JSON 文件加载数据

        Args:
            path: 源文件路径

        Returns:
            加载的数据字典

        Raises:
            StorageError: JSON 解析失败
        """
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            raise StorageError(f"JSON 解析失败 [{path.name}]: {e}") from e

    def _save_csv(self, path: Path, data: Dict[str, Any]) -> None:
        """将数据保存为 CSV 文件

        要求 data 包含 "headers" 和 "rows" 键，或值为列表的字典。

        Args:
            path: 目标文件路径
            data: 要保存的数据字典

        Raises:
            StorageError: 数据格式不符合 CSV 要求
        """
        if "headers" in data and "rows" in data:
            headers = data["headers"]
            rows = data["rows"]
        elif all(isinstance(v, list) for v in data.values()):
            if not data:
                raise StorageError("CSV 格式数据不能为空")
            # 值为列表的字典，取第一个作为 headers
            headers = list(data.keys())
            rows = [
                {k: data[k][i] for k in headers}
                for i in range(len(data[headers[0]]))
            ]
        else:
            raise StorageError(
                "CSV 格式要求数据包含 'headers' 和 'rows' 键，"
                "或所有值均为列表"
            )

        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)

    def _load_csv(self, path: Path) -> Dict[str, Any]:
        """从 CSV 文件加载数据

        Args:
            path: 源文件路径

        Returns:
            包含 headers 和 rows 的数据字典
        """
        with open(path, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            headers = reader.fieldnames or []
            rows = list(reader)
        return {"headers": headers, "rows": rows}

    def _save_parquet(self, path: Path, data: Dict[str, Any]) -> None:
        """将数据保存为 Parquet 文件

        需要 pandas 和 pyarrow 支持。

        Args:
            path: 目标文件路径
            data: 要保存的数据字典

        Raises:
            StorageError: 依赖缺失或保存失败
        """
        try:
            import pandas as pd
        except ImportError as e:
            raise StorageError(
                "保存 Parquet 需要 pandas，请安装: pip install pandas pyarrow"
            ) from e

        try:
            df = pd.DataFrame(data)
            df.to_parquet(path, engine="pyarrow", index=False)
        except (ValueError, OSError, TypeError) as e:
            raise StorageError(f"Parquet 保存失败: {e}") from e

    def _load_parquet(self, path: Path) -> Dict[str, Any]:
        """从 Parquet 文件加载数据

        Args:
            path: 源文件路径

        Returns:
            数据字典

        Raises:
            StorageError: 依赖缺失或加载失败
        """
        try:
            import pandas as pd
        except ImportError as e:
            raise StorageError(
                "加载 Parquet 需要 pandas，请安装: pip install pandas pyarrow"
            ) from e

        try:
            df = pd.read_parquet(path, engine="pyarrow")
            return df.to_dict(orient="list")
        except (ValueError, OSError, TypeError) as e:
            raise StorageError(f"Parquet 加载失败: {e}") from e

    def _save_meta(self, key: str, meta: Dict[str, Any], fmt: str) -> None:
        """保存元数据文件

        保留首次创建时间，仅更新 updated_at。

        Args:
            key: 数据键名
            meta: 用户提供的元数据
            fmt: 数据存储格式
        """
        meta_path = self._get_meta_path(key)
        # 保留首次创建时间
        existing_meta = self._load_meta(key)
        created_at = (
            existing_meta["created_at"]
            if existing_meta and "created_at" in existing_meta
            else datetime.now().isoformat()
        )
        full_meta = {
            "key": key,
            "format": fmt,
            "created_at": created_at,
            "updated_at": datetime.now().isoformat(),
            **(meta or {}),
        }
        # 原子写入：先写临时文件，再替换，避免崩溃导致元数据损坏
        tmp_path = meta_path.with_suffix(".tmp")
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(full_meta, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, meta_path)
        except OSError:
            # 清理临时文件
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    def _load_meta(self, key: str) -> Optional[Dict[str, Any]]:
        """加载元数据文件

        Args:
            key: 数据键名

        Returns:
            元数据字典，不存在或损坏则返回 None
        """
        meta_path = self._get_meta_path(key)
        if not meta_path.exists():
            return None
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            # 元数据损坏时返回 None，不影响主数据操作
            return None

    # ------------------------------------------------------------------
    # 抽象方法实现
    # ------------------------------------------------------------------

    def save(
        self,
        key: str,
        data: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
        fmt: Optional[str] = None,
    ) -> Path:
        """保存数据到文件系统

        根据格式自动选择存储方式，同时保存元数据。

        Args:
            key: 数据键名，用于唯一标识该数据
            data: 要保存的数据字典
            metadata: 可选的元数据字典
            fmt: 数据格式，None 则使用默认格式

        Returns:
            保存的数据文件路径

        Raises:
            ValueError: key 为空或格式无效
            StorageError: 存储操作失败
        """
        # 校验 key 的有效性和安全性
        self._validate_key(key)

        format_to_use = fmt or self._default_format
        if format_to_use not in self._FORMAT_EXT:
            raise ValueError(
                f"不支持的格式: {format_to_use}. "
                f"支持的格式: {list(self._FORMAT_EXT.keys())}"
            )

        data_path = self._get_data_path(key, format_to_use)

        # 先写入新格式数据
        try:
            if format_to_use == "json":
                self._save_json(data_path, data)
            elif format_to_use == "csv":
                self._save_csv(data_path, data)
            elif format_to_use == "parquet":
                self._save_parquet(data_path, data)
        except StorageError:
            raise
        except Exception as e:
            raise StorageError(f"保存数据失败 [{key}]: {e}") from e

        # 新格式写入成功后，清理旧格式文件
        existing_fmt = self._detect_format(key)
        if existing_fmt is not None and existing_fmt != format_to_use:
            old_path = self._get_data_path(key, existing_fmt)
            if old_path.exists():
                old_path.unlink(missing_ok=True)

        # 保存元数据
        self._save_meta(key, metadata, format_to_use)

        return data_path

    def load(self, key: str) -> Optional[Dict[str, Any]]:
        """从文件系统加载数据

        自动检测数据格式并调用对应的加载方法。

        Args:
            key: 数据键名

        Returns:
            加载的数据字典，如果数据不存在则返回 None

        Raises:
            StorageError: 读取操作失败
        """
        fmt = self._detect_format(key)
        if fmt is None:
            return None

        data_path = self._get_data_path(key, fmt)

        try:
            if fmt == "json":
                return self._load_json(data_path)
            elif fmt == "csv":
                return self._load_csv(data_path)
            else:  # fmt == "parquet"
                return self._load_parquet(data_path)
        except StorageError:
            raise
        except Exception as e:
            raise StorageError(f"加载数据失败 [{key}]: {e}") from e

    def exists(self, key: str) -> bool:
        """检查指定键的数据是否存在

        Args:
            key: 数据键名

        Returns:
            True 表示数据存在，False 表示不存在
        """
        return self._detect_format(key) is not None

    def delete(self, key: str) -> bool:
        """删除指定键的数据

        同时删除数据文件和元数据文件。

        Args:
            key: 数据键名

        Returns:
            True 表示删除成功，False 表示数据不存在

        Raises:
            StorageError: 删除操作失败（如权限不足）
        """
        fmt = self._detect_format(key)
        if fmt is None:
            return False

        data_path = self._get_data_path(key, fmt)
        meta_path = self._get_meta_path(key)

        try:
            if data_path.exists():
                data_path.unlink()
            if meta_path.exists():
                meta_path.unlink()
            return True
        except OSError as e:
            raise StorageError(f"删除数据失败 [{key}]: {e}") from e

    def list(self, pattern: str = "*") -> List[str]:
        """列出存储中匹配指定模式的数据键

        基于文件名匹配，返回不带扩展名的键名列表。

        Args:
            pattern: 匹配模式，支持通配符（如 "company_*"）
                默认为 "*"，表示列出所有键
                不允许包含 ".." 或路径分隔符

        Returns:
            匹配的数据键列表

        Raises:
            ValueError: pattern 包含非法字符
        """
        if ".." in pattern or "/" in pattern or "\\" in pattern:
            raise ValueError(f"pattern 包含非法路径字符: {pattern}")

        keys: Set[str] = set()

        for ext in self._FORMAT_EXT.values():
            for path in self._data_dir.glob(f"{pattern}{ext}"):
                keys.add(path.stem)

        return sorted(keys)

    # ------------------------------------------------------------------
    # FileStore 特有方法
    # ------------------------------------------------------------------

    def get_meta(self, key: str) -> Optional[Dict[str, Any]]:
        """获取指定键的元数据

        Args:
            key: 数据键名

        Returns:
            元数据字典，不存在则返回 None
        """
        return self._load_meta(key)

    def get_format(self, key: str) -> Optional[str]:
        """获取指定键的数据格式

        Args:
            key: 数据键名

        Returns:
            格式名 ("json"/"csv"/"parquet")，不存在则返回 None
        """
        return self._detect_format(key)

    def get_path(self, key: str) -> Optional[Path]:
        """获取指定键的数据文件路径

        Args:
            key: 数据键名

        Returns:
            数据文件路径，不存在则返回 None
        """
        fmt = self._detect_format(key)
        if fmt is None:
            return None
        return self._get_data_path(key, fmt)

    def clear(self) -> int:
        """清空所有数据

        删除 data 和 meta 目录下的所有文件。

        Returns:
            删除的文件数量
        """
        count = 0
        for dir_path in (self._data_dir, self._meta_dir):
            if not dir_path.exists():
                continue
            for path in dir_path.iterdir():
                if path.is_file():
                    path.unlink()
                    count += 1
        return count

    def get_size(self, key: str) -> Optional[int]:
        """获取指定键的数据文件大小（字节）

        Args:
            key: 数据键名

        Returns:
            文件大小（字节），不存在则返回 None
        """
        fmt = self._detect_format(key)
        if fmt is None:
            return None
        data_path = self._get_data_path(key, fmt)
        return data_path.stat().st_size if data_path.exists() else None

    def get_disk_usage(self) -> Dict[str, int]:
        """获取存储磁盘使用情况

        Returns:
            包含 data_size、meta_size、total_size（字节）的字典
        """
        data_size = 0
        meta_size = 0
        if self._data_dir.exists():
            data_size = sum(
                f.stat().st_size for f in self._data_dir.iterdir() if f.is_file()
            )
        if self._meta_dir.exists():
            meta_size = sum(
                f.stat().st_size for f in self._meta_dir.iterdir() if f.is_file()
            )
        return {
            "data_size": data_size,
            "meta_size": meta_size,
            "total_size": data_size + meta_size,
        }
