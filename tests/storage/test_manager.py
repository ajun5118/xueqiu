"""StorageManager 单元测试

覆盖 StorageManager 的所有公共方法：
- 初始化与属性
- get_company_path / get_industry_path / get_report_path / get_source_path
- get_store / get_layer_path
- list_companies / list_industries
- get_info / __repr__
- 参数校验与异常
"""

import os
import shutil
from pathlib import Path

import pytest

from xueqiu_finance.storage.base import StorageError
from xueqiu_finance.storage.manager import StorageManager


@pytest.fixture
def tmp_base(tmp_path):
    """创建临时存储根目录"""
    base = tmp_path / "test_data"
    base.mkdir()
    return base


@pytest.fixture
def manager(tmp_base):
    """创建 StorageManager 实例"""
    return StorageManager(tmp_base)


# ==================================================================
# 初始化测试
# ==================================================================


class TestInit:
    """初始化与属性"""

    def test_init_with_path(self, tmp_base):
        """使用 Path 对象初始化"""
        mgr = StorageManager(tmp_base)
        assert mgr.base_dir == tmp_base

    def test_init_with_str(self, tmp_base):
        """使用字符串初始化"""
        mgr = StorageManager(str(tmp_base))
        assert mgr.base_dir == tmp_base

    def test_init_default_format(self, tmp_base):
        """默认格式为 json"""
        mgr = StorageManager(tmp_base)
        assert mgr.raw._default_format == "json"
        assert mgr.processed._default_format == "json"
        assert mgr.reports._default_format == "json"

    def test_init_custom_format(self, tmp_base):
        """指定默认格式"""
        mgr = StorageManager(tmp_base, default_format="csv")
        assert mgr.raw._default_format == "csv"

    def test_init_invalid_format(self, tmp_base):
        """不支持的格式"""
        with pytest.raises(ValueError, match="不支持的格式"):
            StorageManager(tmp_base, default_format="xml")

    def test_init_empty_base_dir(self):
        """base_dir 为空字符串"""
        with pytest.raises(ValueError, match="base_dir 不能为空字符串"):
            StorageManager("  ")

    def test_init_none_base_dir_uses_config(self, tmp_path, monkeypatch):
        """base_dir 为 None 时从配置获取"""
        from xueqiu_finance.config import settings
        monkeypatch.setattr(settings, "get_data_dir", lambda: tmp_path / "auto_data")
        mgr = StorageManager()
        assert mgr.base_dir == (tmp_path / "auto_data").resolve()

    def test_three_stores_created(self, manager):
        """三层 FileStore 实例已创建"""
        assert manager.raw is not None
        assert manager.processed is not None
        assert manager.reports is not None

    def test_stores_are_filestore(self, manager):
        """各层实例类型正确"""
        from xueqiu_finance.storage.file_store import FileStore
        assert isinstance(manager.raw, FileStore)
        assert isinstance(manager.processed, FileStore)
        assert isinstance(manager.reports, FileStore)

    def test_layer_dirs_created(self, tmp_base, manager):
        """各层级目录已创建"""
        for layer in ("raw", "intermediate", "reports"):
            layer_dir = tmp_base / layer
            assert layer_dir.exists()


# ==================================================================
# get_company_path 测试
# ==================================================================


class TestGetCompanyPath:
    """get_company_path 方法"""

    def test_returns_correct_path(self, manager, tmp_base):
        """返回正确路径"""
        path = manager.get_company_path("600585", "raw")
        assert path == tmp_base / "raw" / "companies" / "600585"

    def test_creates_directory(self, manager, tmp_base):
        """自动创建目录"""
        path = manager.get_company_path("600585", "raw")
        assert path.exists()
        assert path.is_dir()

    def test_no_create_when_disabled(self, manager, tmp_base):
        """create=False 时不创建目录"""
        path = manager.get_company_path("600585", "raw", create=False)
        assert not path.exists()

    def test_different_layers(self, manager, tmp_base):
        """不同层级路径不同"""
        raw = manager.get_company_path("600585", "raw")
        intermediate = manager.get_company_path("600585", "intermediate")
        reports = manager.get_company_path("600585", "reports")
        assert raw != intermediate != reports
        assert "raw" in str(raw)
        assert "intermediate" in str(intermediate)
        assert "reports" in str(reports)

    def test_idempotent(self, manager):
        """重复调用不会报错"""
        manager.get_company_path("600585", "raw")
        manager.get_company_path("600585", "raw")  # 不应报错

    def test_invalid_symbol_empty(self, manager):
        """symbol 为空"""
        with pytest.raises(ValueError, match="symbol 必须为非空字符串"):
            manager.get_company_path("", "raw")

    def test_invalid_symbol_none(self, manager):
        """symbol 为 None"""
        with pytest.raises(ValueError, match="symbol 必须为非空字符串"):
            manager.get_company_path(None, "raw")  # type: ignore

    def test_invalid_layer(self, manager):
        """不支持的层级"""
        with pytest.raises(ValueError, match="不支持的存储层级"):
            manager.get_company_path("600585", "invalid")

    def test_chinese_symbol(self, manager, tmp_base):
        """中文 symbol"""
        path = manager.get_company_path("平安银行", "raw")
        assert path.exists()
        assert path.name == "平安银行"


# ==================================================================
# get_industry_path 测试
# ==================================================================


class TestGetIndustryPath:
    """get_industry_path 方法"""

    def test_returns_correct_path(self, manager, tmp_base):
        """返回正确路径"""
        path = manager.get_industry_path("水泥", "raw")
        assert path == tmp_base / "raw" / "industries" / "水泥"

    def test_creates_directory(self, manager):
        """自动创建目录"""
        path = manager.get_industry_path("水泥", "raw")
        assert path.exists()

    def test_no_create_when_disabled(self, manager, tmp_base):
        """create=False 时不创建目录"""
        path = manager.get_industry_path("水泥", "raw", create=False)
        assert not path.exists()

    def test_invalid_industry_empty(self, manager):
        """industry 为空"""
        with pytest.raises(ValueError, match="industry 必须为非空字符串"):
            manager.get_industry_path("", "raw")

    def test_invalid_layer(self, manager):
        """不支持的层级"""
        with pytest.raises(ValueError, match="不支持的存储层级"):
            manager.get_industry_path("水泥", "invalid")


# ==================================================================
# get_report_path 测试
# ==================================================================


class TestGetReportPath:
    """get_report_path 方法"""

    def test_pdf_report_path(self, manager, tmp_base):
        """PDF 报告路径"""
        path = manager.get_report_path("600585", 2024, "annual", "pdf")
        expected = tmp_base / "raw" / "companies" / "600585" / "reports" / "pdf" / "2024_annual.pdf"
        assert path == expected

    def test_html_report_path(self, manager, tmp_base):
        """HTML 报告路径"""
        path = manager.get_report_path("600585", 2024, "semiannual", "html")
        expected = tmp_base / "raw" / "companies" / "600585" / "reports" / "html" / "2024_semiannual.html"
        assert path == expected

    def test_creates_parent_directory(self, manager):
        """自动创建父目录"""
        path = manager.get_report_path("600585", 2024, "annual", "pdf")
        assert path.parent.exists()

    def test_invalid_symbol(self, manager):
        """symbol 无效"""
        with pytest.raises(ValueError, match="symbol 必须为非空字符串"):
            manager.get_report_path("", 2024)

    def test_invalid_year_type(self, manager):
        """year 类型错误"""
        with pytest.raises(ValueError, match="year 必须为"):
            manager.get_report_path("600585", "2024")  # type: ignore

    def test_invalid_year_too_old(self, manager):
        """year 太小"""
        with pytest.raises(ValueError, match="year 必须为"):
            manager.get_report_path("600585", 1980)

    def test_invalid_report_type(self, manager):
        """report_type 无效"""
        with pytest.raises(ValueError, match="report_type 必须为非空字符串"):
            manager.get_report_path("600585", 2024, "")

    def test_invalid_fmt(self, manager):
        """fmt 不支持"""
        with pytest.raises(ValueError, match="不支持的报告格式"):
            manager.get_report_path("600585", 2024, "annual", "docx")

    def test_boundary_year(self, manager):
        """年份边界 1990"""
        path = manager.get_report_path("600585", 1990, "annual", "pdf")
        assert "1990_annual.pdf" in str(path)

    def test_prospectus_type(self, manager):
        """招股说明书类型"""
        path = manager.get_report_path("600585", 2024, "prospectus", "pdf")
        assert "2024_prospectus.pdf" in str(path)


# ==================================================================
# get_source_path 测试
# ==================================================================


class TestGetSourcePath:
    """get_source_path 方法"""

    def test_xueqiu_source(self, manager, tmp_base):
        """雪球数据源路径"""
        path = manager.get_source_path("600585", "xueqiu", "raw")
        expected = tmp_base / "raw" / "companies" / "600585" / "xueqiu"
        assert path == expected

    def test_eastmoney_source(self, manager, tmp_base):
        """东方财富数据源路径"""
        path = manager.get_source_path("600585", "eastmoney", "raw")
        assert "eastmoney" in str(path)

    def test_creates_directory(self, manager):
        """自动创建目录"""
        path = manager.get_source_path("600585", "xueqiu", "raw")
        assert path.exists()

    def test_no_create_when_disabled(self, manager, tmp_base):
        """create=False 时不创建目录"""
        path = manager.get_source_path("600585", "xueqiu", "raw", create=False)
        assert not path.exists()

    def test_invalid_source_empty(self, manager):
        """source 为空"""
        with pytest.raises(ValueError, match="source 必须为非空字符串"):
            manager.get_source_path("600585", "", "raw")

    def test_invalid_layer(self, manager):
        """不支持的层级"""
        with pytest.raises(ValueError, match="不支持的存储层级"):
            manager.get_source_path("600585", "xueqiu", "invalid")

    def test_invalid_symbol(self, manager):
        """symbol 无效"""
        with pytest.raises(ValueError, match="symbol 必须为非空字符串"):
            manager.get_source_path("", "xueqiu", "raw")


# ==================================================================
# get_store / get_layer_path 测试
# ==================================================================


class TestGetStoreAndLayerPath:
    """get_store 和 get_layer_path"""

    def test_get_store_raw(self, manager):
        """获取 raw 层 FileStore"""
        store = manager.get_store("raw")
        assert store is manager.raw

    def test_get_store_intermediate(self, manager):
        """获取 intermediate 层 FileStore"""
        store = manager.get_store("intermediate")
        assert store is manager.intermediate

    def test_get_store_reports(self, manager):
        """获取 reports 层 FileStore"""
        store = manager.get_store("reports")
        assert store is manager.reports

    def test_get_store_invalid(self, manager):
        """不支持的层级"""
        with pytest.raises(ValueError, match="不支持的存储层级"):
            manager.get_store("cache")

    def test_get_layer_path_raw(self, manager, tmp_base):
        """raw 层路径"""
        path = manager.get_layer_path("raw")
        assert path == tmp_base / "raw"

    def test_get_layer_path_invalid(self, manager):
        """不支持的层级"""
        with pytest.raises(ValueError, match="不支持的存储层级"):
            manager.get_layer_path("invalid")


# ==================================================================
# list_companies / list_industries 测试
# ==================================================================


class TestListEntities:
    """list_companies 和 list_industries"""

    def test_list_companies_empty(self, manager):
        """空目录返回空列表"""
        assert manager.list_companies("raw") == []

    def test_list_companies_with_data(self, manager):
        """有公司目录时返回列表"""
        manager.get_company_path("600585", "raw")
        manager.get_company_path("000001", "raw")
        result = manager.list_companies("raw")
        assert "600585" in result
        assert "000001" in result

    def test_list_companies_sorted(self, manager):
        """公司列表按字母排序"""
        manager.get_company_path("600585", "raw")
        manager.get_company_path("000001", "raw")
        result = manager.list_companies("raw")
        assert result == sorted(result)

    def test_list_companies_only_dirs(self, manager, tmp_base):
        """只返回目录，忽略文件"""
        companies_dir = tmp_base / "raw" / "companies"
        companies_dir.mkdir(parents=True, exist_ok=True)
        (companies_dir / "readme.txt").write_text("test")
        assert manager.list_companies("raw") == []

    def test_list_companies_different_layers(self, manager):
        """不同层级独立"""
        manager.get_company_path("600585", "raw")
        assert manager.list_companies("raw") == ["600585"]
        assert manager.list_companies("intermediate") == []

    def test_list_industries_empty(self, manager):
        """空目录返回空列表"""
        assert manager.list_industries("raw") == []

    def test_list_industries_with_data(self, manager):
        """有行业目录时返回列表"""
        manager.get_industry_path("水泥", "raw")
        manager.get_industry_path("银行", "raw")
        result = manager.list_industries("raw")
        assert "水泥" in result
        assert "银行" in result

    def test_list_invalid_layer(self, manager):
        """不支持的层级"""
        with pytest.raises(ValueError, match="不支持的存储层级"):
            manager.list_companies("invalid")
        with pytest.raises(ValueError, match="不支持的存储层级"):
            manager.list_industries("invalid")


# ==================================================================
# get_info / __repr__ 测试
# ==================================================================


class TestInfoAndRepr:
    """get_info 和 __repr__"""

    def test_get_info_keys(self, manager):
        """get_info 返回正确的键"""
        info = manager.get_info()
        assert "class_name" in info
        assert "base_dir" in info
        assert "layers" in info
        assert "entities" in info

    def test_get_info_class_name(self, manager):
        """class_name 正确"""
        info = manager.get_info()
        assert info["class_name"] == "StorageManager"

    def test_get_info_layers(self, manager):
        """layers 列表正确"""
        info = manager.get_info()
        assert info["layers"] == ["raw", "intermediate", "reports"]

    def test_repr(self, manager, tmp_base):
        """__repr__ 格式正确"""
        r = repr(manager)
        assert "StorageManager" in r
        assert "base_dir" in r


# ==================================================================
# 集成测试：通过 StorageManager 使用 FileStore
# ==================================================================


class TestIntegration:
    """集成测试"""

    def test_save_and_load_via_raw_store(self, manager):
        """通过 raw 层 FileStore 保存和加载数据"""
        manager.raw.save("company_600585", {"name": "海螺水泥", "revenue": 1000})
        data = manager.raw.load("company_600585")
        assert data is not None
        assert data["name"] == "海螺水泥"

    def test_save_to_different_layers(self, manager):
        """不同层独立保存和加载"""
        manager.raw.save("key1", {"layer": "raw"})
        manager.processed.save("key1", {"layer": "processed"})
        assert manager.raw.load("key1")["layer"] == "raw"
        assert manager.processed.load("key1")["layer"] == "processed"

    def test_full_workflow(self, manager, tmp_base):
        """完整工作流：创建路径 → 保存数据 → 加载数据"""
        # 1. 获取公司路径
        company_path = manager.get_company_path("600585", "raw")
        assert company_path.exists()

        # 2. 获取数据源路径
        source_path = manager.get_source_path("600585", "xueqiu", "raw")
        assert source_path.exists()

        # 3. 通过 FileStore 保存数据
        manager.raw.save("600585_income", {"year": 2024, "revenue": 1500000})

        # 4. 加载并验证
        data = manager.raw.load("600585_income")
        assert data["year"] == 2024

        # 5. 报告路径
        report_path = manager.get_report_path("600585", 2024, "annual", "pdf")
        assert report_path.parent.exists()
        assert "2024_annual.pdf" in str(report_path)

    def test_path_hierarchy(self, manager, tmp_base):
        """路径层级正确"""
        company = manager.get_company_path("600585", "raw")
        source = manager.get_source_path("600585", "xueqiu", "raw")
        report_pdf = manager.get_report_path("600585", 2024, "annual", "pdf")

        # source_path 应在 company_path 下
        assert str(source).startswith(str(company))

        # report 应在 company/reports 下
        assert str(report_pdf).startswith(str(company / "reports"))
