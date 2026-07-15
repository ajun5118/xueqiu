"""存储管理器

统一管理三层存储（raw/intermediate/reports）的协调器，提供路径生成、
目录自动创建、存储实例获取等能力。各采集器和处理模块通过
StorageManager 获取对应的存储路径和 FileStore 实例。

三层存储结构::

    base_dir/
    ├── raw/                    # 原始数据（API返回、PDF原文、HTML缓存）
    ├── intermediate/           # 中间数据（清洗后结构化数据、MD&A提取结果）
    └── reports/                # 报告数据（生成的最终分析报告）

旧名称 "processed" 已被 "intermediate" 替代。传入 "processed" 作为 layer
参数会被自动映射到 intermediate（通过 _validate_layer 兼容转换）。

Example:
    >>> from xueqiu_finance.storage import StorageManager
    >>> mgr = StorageManager()
    >>> mgr.get_company_path("600585", "raw")
    PosixPath('data/raw/companies/600585')
    >>> mgr.raw.save("company_600585", {"name": "海螺水泥"})
    PosixPath('data/raw/data/company_600585.json')
"""

from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from .base import DataStore, StorageError
from .file_store import FileStore

# 支持的存储层级
VALID_LAYERS = ("raw", "intermediate", "reports")

# 支持的实体类型
VALID_ENTITIES = ("companies", "industries")

# 公司报告子目录
REPORT_SUBDIRS = ("pdf", "html")


class StorageManager:
    """存储管理器

    统一管理三层存储（raw/intermediate/reports），提供路径生成、
    目录自动创建以及各层 FileStore 实例的访问。

    Attributes:
        raw: 原始数据层的 FileStore 实例
        intermediate: 中间数据层的 FileStore 实例
        processed: （已废弃，请使用 intermediate）兼容属性别名
        reports: 报告数据层的 FileStore 实例

    Args:
        base_dir: 存储根目录，默认为 ``"data"``
            base_dir=None 时自动从 ``config.settings.get_data_dir()`` 获取
            （该函数支持 ``XUEQIU_DATA_DIR`` 环境变量）
        default_format: 各层 FileStore 的默认数据格式

    Raises:
        ValueError: base_dir 为空字符串或 default_format 不合法
        StorageError: 目录创建失败

    Example:
        >>> mgr = StorageManager("/tmp/finance_data")
        >>> path = mgr.get_company_path("600585", "raw")
        >>> mgr.raw.save("test", {"value": 1})
    """

    def __init__(
        self,
        base_dir: Optional[Union[str, Path]] = None,
        default_format: str = "json",
    ):
        """初始化存储管理器

        Args:
            base_dir: 存储根目录路径。
                None 时自动从 ``config.settings.get_data_dir()`` 获取；
                字符串或 Path 时直接使用。
            default_format: 各层 FileStore 的默认数据格式
                可选 ``"json"`` / ``"csv"`` / ``"parquet"``

        Raises:
            ValueError: base_dir 为空字符串或 default_format 不合法
            StorageError: 目录创建失败
        """
        if default_format not in FileStore._FORMAT_EXT:
            raise ValueError(
                f"不支持的格式: {default_format}. "
                f"支持的格式: {list(FileStore._FORMAT_EXT.keys())}"
            )

        # 确定 base_dir
        if base_dir is not None:
            if isinstance(base_dir, str) and not base_dir.strip():
                raise ValueError("base_dir 不能为空字符串")
            self._base_dir = Path(base_dir).resolve()
        else:
            from ..config.settings import get_data_dir
            self._base_dir = get_data_dir()

        # 创建三层 FileStore 实例
        self._stores: Dict[str, FileStore] = {}
        for layer in VALID_LAYERS:
            layer_dir = self._base_dir / layer
            try:
                self._stores[layer] = FileStore(layer_dir, default_format)
            except StorageError:
                raise
            except Exception as e:
                raise StorageError(
                    f"创建 {layer} 层 FileStore 失败: {e}"
                ) from e

    # ------------------------------------------------------------------
    # 属性
    # ------------------------------------------------------------------

    @property
    def base_dir(self) -> Path:
        """存储根目录路径（只读）"""
        return self._base_dir

    @property
    def raw(self) -> FileStore:
        """原始数据层 FileStore 实例"""
        return self._stores["raw"]

    @property
    def intermediate(self) -> FileStore:
        """中间数据层 FileStore 实例"""
        return self._stores["intermediate"]

    @property
    def processed(self) -> FileStore:
        """已废弃，请使用 intermediate（兼容别名）"""
        return self._stores["intermediate"]

    @property
    def reports(self) -> FileStore:
        """报告数据层 FileStore 实例"""
        return self._stores["reports"]

    # ------------------------------------------------------------------
    # 路径生成方法
    # ------------------------------------------------------------------

    def _validate_layer(self, layer: str) -> str:
        """校验并归一化存储层级名称

        兼容旧名称：自动将 "processed" 映射到 "intermediate"。

        Args:
            layer: 存储层级名称

        Returns:
            归一化后的层级名称

        Raises:
            ValueError: layer 不在支持列表中
        """
        # 兼容映射：processed → intermediate
        if layer == "processed":
            layer = "intermediate"
        if layer not in VALID_LAYERS:
            raise ValueError(
                f"不支持的存储层级: {layer}. "
                f"支持的层级: {list(VALID_LAYERS)}"
            )
        return layer

    def _validate_entity(self, entity: str) -> None:
        """校验实体类型名称

        Args:
            entity: 实体类型名称

        Raises:
            ValueError: entity 不在支持列表中
        """
        if entity not in VALID_ENTITIES:
            raise ValueError(
                f"不支持的实体类型: {entity}. "
                f"支持的类型: {list(VALID_ENTITIES)}"
            )

    def get_company_path(
        self,
        symbol: str,
        layer: str = "raw",
        create: bool = True,
    ) -> Path:
        """获取公司数据存储路径

        Args:
            symbol: 股票代码，如 ``"600585"``
            layer: 存储层级，可选 ``"raw"`` / ``"intermediate"`` / ``"reports"``（兼容旧名 ``"processed"``）
            create: 是否自动创建目录，默认 True

        Returns:
            公司数据的目录路径

        Raises:
            ValueError: symbol 为空或 layer 不合法
            StorageError: 目录创建失败

        Example:
            >>> mgr = StorageManager("/tmp/data")
            >>> mgr.get_company_path("600585", "raw")
            PosixPath('/tmp/data/raw/companies/600585')
        """
        if not symbol or not isinstance(symbol, str):
            raise ValueError("symbol 必须为非空字符串")
        layer = self._validate_layer(layer)

        path = self._base_dir / layer / "companies" / symbol
        if create:
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise StorageError(
                    f"创建公司目录失败 [{path}]: {e}"
                ) from e
        return path

    def get_industry_path(
        self,
        industry: str,
        layer: str = "raw",
        create: bool = True,
    ) -> Path:
        """获取行业数据存储路径

        Args:
            industry: 行业标识，如 ``"水泥"`` 或行业代码
            layer: 存储层级，可选 ``"raw"`` / ``"intermediate"`` / ``"reports"``（兼容旧名 ``"processed"``）
            create: 是否自动创建目录，默认 True

        Returns:
            行业数据的目录路径

        Raises:
            ValueError: industry 为空或 layer 不合法
            StorageError: 目录创建失败

        Example:
            >>> mgr = StorageManager("/tmp/data")
            >>> mgr.get_industry_path("水泥", "raw")
            PosixPath('/tmp/data/raw/industries/水泥')
        """
        if not industry or not isinstance(industry, str):
            raise ValueError("industry 必须为非空字符串")
        layer = self._validate_layer(layer)

        path = self._base_dir / layer / "industries" / industry
        if create:
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise StorageError(
                    f"创建行业目录失败 [{path}]: {e}"
                ) from e
        return path

    def get_report_path(
        self,
        symbol: str,
        year: int,
        report_type: str = "annual",
        fmt: str = "pdf",
    ) -> Path:
        """获取公司报告存储路径

        生成路径为 ``raw/companies/{symbol}/reports/{fmt}/{year}_{report_type}.{fmt}``

        Args:
            symbol: 股票代码
            year: 报告年份
            report_type: 报告类型，可选 ``"annual"`` / ``"semiannual"`` / ``"prospectus"``
            fmt: 文件格式，可选 ``"pdf"`` / ``"html"``

        Returns:
            报告文件路径

        Raises:
            ValueError: 参数不合法
            StorageError: 目录创建失败

        Example:
            >>> mgr = StorageManager("/tmp/data")
            >>> mgr.get_report_path("600585", 2024, "annual", "pdf")
            PosixPath('/tmp/data/raw/companies/600585/reports/pdf/2024_annual.pdf')
        """
        if not symbol or not isinstance(symbol, str):
            raise ValueError("symbol 必须为非空字符串")
        if not isinstance(year, int) or year < 1990:
            raise ValueError(f"year 必须为 >= 1990 的整数，当前: {year}")
        if not report_type or not isinstance(report_type, str):
            raise ValueError("report_type 必须为非空字符串")
        if fmt not in REPORT_SUBDIRS:
            raise ValueError(
                f"不支持的报告格式: {fmt}. "
                f"支持的格式: {list(REPORT_SUBDIRS)}"
            )

        company_path = self.get_company_path(symbol, "raw")
        report_dir = company_path / "reports" / fmt
        try:
            report_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise StorageError(
                f"创建报告目录失败 [{report_dir}]: {e}"
            ) from e

        return report_dir / f"{year}_{report_type}.{fmt}"

    def get_source_path(
        self,
        symbol: str,
        source: str,
        layer: str = "raw",
        create: bool = True,
    ) -> Path:
        """获取公司指定数据源的存储路径

        用于按数据源（xueqiu/eastmoney/sina 等）组织原始数据。

        Args:
            symbol: 股票代码
            source: 数据源标识，如 ``"xueqiu"`` / ``"eastmoney"`` / ``"sina"``
            layer: 存储层级，默认 ``"raw"``
            create: 是否自动创建目录，默认 True

        Returns:
            数据源目录路径

        Raises:
            ValueError: 参数不合法
            StorageError: 目录创建失败

        Example:
            >>> mgr = StorageManager("/tmp/data")
            >>> mgr.get_source_path("600585", "xueqiu", "raw")
            PosixPath('/tmp/data/raw/companies/600585/xueqiu')
        """
        if not source or not isinstance(source, str):
            raise ValueError("source 必须为非空字符串")
        layer = self._validate_layer(layer)

        company_path = self.get_company_path(symbol, layer, create=False)
        source_path = company_path / source
        if create:
            try:
                source_path.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise StorageError(
                    f"创建数据源目录失败 [{source_path}]: {e}"
                ) from e
        return source_path

    # ------------------------------------------------------------------
    # 便捷方法
    # ------------------------------------------------------------------

    def get_store(self, layer: str) -> FileStore:
        """获取指定层级的 FileStore 实例

        Args:
            layer: 存储层级，可选 ``"raw"`` / ``"intermediate"`` / ``"reports"``（兼容旧名 ``"processed"``）

        Returns:
            对应层级的 FileStore 实例

        Raises:
            ValueError: layer 不在支持列表中
        """
        layer = self._validate_layer(layer)
        return self._stores[layer]

    def get_layer_path(self, layer: str) -> Path:
        """获取指定层级的根路径

        Args:
            layer: 存储层级

        Returns:
            该层级的目录路径

        Raises:
            ValueError: layer 不在支持列表中
        """
        layer = self._validate_layer(layer)
        return self._base_dir / layer

    def list_companies(self, layer: str = "raw") -> List[str]:
        """列出指定层级下所有公司目录名

        Args:
            layer: 存储层级

        Returns:
            公司代码列表（目录名），按字母序排列

        Raises:
            ValueError: layer 不在支持列表中
        """
        layer = self._validate_layer(layer)
        companies_dir = self._base_dir / layer / "companies"
        if not companies_dir.exists():
            return []
        return sorted(
            d.name for d in companies_dir.iterdir() if d.is_dir()
        )

    def list_industries(self, layer: str = "raw") -> List[str]:
        """列出指定层级下所有行业目录名

        Args:
            layer: 存储层级

        Returns:
            行业标识列表（目录名），按字母序排列

        Raises:
            ValueError: layer 不在支持列表中
        """
        layer = self._validate_layer(layer)
        industries_dir = self._base_dir / layer / "industries"
        if not industries_dir.exists():
            return []
        return sorted(
            d.name for d in industries_dir.iterdir() if d.is_dir()
        )

    def get_info(self) -> Dict[str, Any]:
        """获取存储管理器信息

        Returns:
            包含管理器元信息的字典，含 class_name、base_dir、
            layers、entities 等键
        """
        return {
            "class_name": self.__class__.__name__,
            "base_dir": str(self._base_dir),
            "layers": list(VALID_LAYERS),
            "entities": list(VALID_ENTITIES),
        }

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}(base_dir={self._base_dir!r})"
        )
