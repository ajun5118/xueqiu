"""SinaCollector 采集器单元测试

测试新浪财经采集器的 DataCollector 接口实现、向后兼容方法、
存储集成、懒加载组件、注册表集成等。
"""
import pytest
from unittest.mock import MagicMock, patch, PropertyMock

import pandas as pd

from xueqiu_finance.collectors.base import DataCollector, DataFetchError, RawData
from xueqiu_finance.collectors.registry import CollectorRegistry
from xueqiu_finance.collectors.sina import SinaCollector
from xueqiu_finance.collectors.reports.web_extractor import (
    SinaBulletinFetcher, SinaReportAnalyzer, Announcement,
)
from xueqiu_finance.collectors.reports.mdna_extractor import MDnAExtractor
from xueqiu_finance.storage.manager import StorageManager


# ---------------------------------------------------------------------------
# 测试辅助工具
# ---------------------------------------------------------------------------

def _make_announcement(
    stock_id: str = "600585",
    ann_id: str = "10804743",
    title: str = "海螺水泥2024年年度报告",
    year: int = 2024,
    report_type: str = "ndbg",
) -> Announcement:
    """构造 Announcement 对象"""
    return Announcement(
        stock_id=stock_id,
        ann_id=ann_id,
        title=title,
        year=year,
        report_type=report_type,
    )


def _make_mdna_result(ann_id: str = "10804743") -> dict:
    """构造 MD&A 提取结果"""
    return {
        'ann_id': ann_id,
        'title': '海螺水泥2024年年度报告',
        'chapter': '管理层讨论与分析',
        'data': {
            '概述': {'text': '2024年公司实现营业收入...', 'tables': [], 'level': 0},
            '行业概况': {'text': '水泥行业...', 'tables': [], 'level': 1},
        },
    }


def _make_product_result() -> dict:
    """构造产品产销提取结果"""
    return {
        'financial': {'营业收入': {2024: 91029615000}},
        'products': [],
        'product_sales': {'产品销量': [{'产品': '水泥', '值': 2.68, '单位': '亿吨'}]},
        'product_revenue': {'水泥': {'营业收入': 50000000000}},
        'chapter_data': {'tables': [], 'text_data': {}},
        'tables': [],
        'pdf_url': None,
    }


# ---------------------------------------------------------------------------
# 1. 初始化与类属性
# ---------------------------------------------------------------------------

class TestSinaCollectorInit:
    """SinaCollector 初始化测试"""

    def test_class_attributes(self):
        """类属性 name 和 source_type 正确"""
        assert SinaCollector.name == "sina"
        assert SinaCollector.source_type == "report"

    def test_is_datacollector_subclass(self):
        """SinaCollector 是 DataCollector 的子类"""
        assert issubclass(SinaCollector, DataCollector)

    def test_default_init(self):
        """默认初始化"""
        collector = SinaCollector()
        assert collector.name == "sina"
        assert collector.source_type == "report"
        assert collector._storage is None
        assert collector._industry is None
        assert collector._use_cache is True
        assert collector._cache_dir is None

    def test_init_with_params(self):
        """带参数初始化"""
        mgr = MagicMock(spec=StorageManager)
        collector = SinaCollector(
            storage=mgr,
            use_cache=False,
            cache_dir="/tmp/test_cache",
            industry="cement",
        )
        assert collector._storage is mgr
        assert collector._industry == "cement"
        assert collector._use_cache is False
        assert collector._cache_dir == "/tmp/test_cache"

    def test_valid_data_types(self):
        """VALID_DATA_TYPES 包含所有支持的数据类型"""
        assert SinaCollector.VALID_DATA_TYPES == ('all', 'mdna', 'product', 'bulletin', 'pdf')


# ---------------------------------------------------------------------------
# 2. 懒加载组件
# ---------------------------------------------------------------------------

class TestLazyComponents:
    """懒加载组件测试"""

    def test_fetcher_lazy_init(self):
        """fetcher 属性懒加载"""
        collector = SinaCollector()
        assert collector._fetcher is None
        fetcher = collector.fetcher
        assert isinstance(fetcher, SinaBulletinFetcher)
        assert collector._fetcher is fetcher  # 缓存

    def test_analyzer_lazy_init(self):
        """analyzer 属性懒加载"""
        collector = SinaCollector(industry='cement')
        assert collector._analyzer is None
        analyzer = collector.analyzer
        assert isinstance(analyzer, SinaReportAnalyzer)
        assert collector._analyzer is analyzer

    def test_mdna_extractor_lazy_init(self):
        """mdna_extractor 属性懒加载"""
        collector = SinaCollector()
        assert collector._mdna_extractor is None
        extractor = collector.mdna_extractor
        assert isinstance(extractor, MDnAExtractor)
        assert collector._mdna_extractor is extractor

    def test_fetcher_respects_cache_settings(self):
        """fetcher 使用缓存设置"""
        collector = SinaCollector(use_cache=False, cache_dir="/tmp/test")
        fetcher = collector.fetcher
        assert fetcher.use_cache is False

    def test_analyzer_respects_industry(self):
        """analyzer 使用行业设置"""
        collector = SinaCollector(industry='steel')
        analyzer = collector.analyzer
        assert analyzer.extractor.industry == 'steel'


# ---------------------------------------------------------------------------
# 3. DataCollector 接口 — validate()
# ---------------------------------------------------------------------------

class TestValidate:
    """validate() 数据校验测试"""

    def setup_method(self):
        self.collector = SinaCollector()

    def test_validate_none(self):
        """None 数据无效"""
        assert self.collector.validate(None) is False

    def test_validate_empty_dict(self):
        """空 dict 无效"""
        assert self.collector.validate({}) is False

    def test_validate_dict_with_symbol_only(self):
        """只有 symbol 的 dict 无效（无实际数据）"""
        assert self.collector.validate({'symbol': '600585'}) is False

    def test_validate_dict_with_symbol_and_data(self):
        """有 symbol 和数据的 dict 有效"""
        data = {'symbol': '600585', 'mdna': {'chapter': 'test'}}
        assert self.collector.validate(data) is True

    def test_validate_dict_with_announcements(self):
        """公告列表数据有效"""
        data = {'symbol': '600585', 'announcements': [{'ann_id': '123'}]}
        assert self.collector.validate(data) is True

    def test_validate_dataframe_not_empty(self):
        """非空 DataFrame 有效"""
        df = pd.DataFrame({'a': [1, 2]})
        assert self.collector.validate(df) is True

    def test_validate_dataframe_empty(self):
        """空 DataFrame 无效"""
        df = pd.DataFrame()
        assert self.collector.validate(df) is False

    def test_validate_invalid_type(self):
        """非 dict/DataFrame 类型无效"""
        assert self.collector.validate("string") is False
        assert self.collector.validate(42) is False
        assert self.collector.validate([]) is False


# ---------------------------------------------------------------------------
# 4. DataCollector 接口 — fetch()
# ---------------------------------------------------------------------------

class TestFetch:
    """fetch() 数据获取测试"""

    def setup_method(self):
        self.collector = SinaCollector()

    def test_fetch_invalid_data_type(self):
        """不支持的 data_type 抛出 ValueError"""
        with pytest.raises(ValueError, match="不支持的 data_type"):
            self.collector.fetch("600585", data_type="invalid")

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_bulletin(self, mock_list):
        """fetch bulletin 类型返回公告列表"""
        mock_list.return_value = [
            _make_announcement(ann_id="1", year=2024),
            _make_announcement(ann_id="2", year=2023),
        ]
        result = self.collector.fetch("600585", data_type="bulletin")
        assert result['symbol'] == '600585'
        assert len(result['announcements']) == 2
        assert result['announcements'][0]['ann_id'] == '1'
        assert result['announcements'][0]['year'] == 2024

    @patch.object(MDnAExtractor, 'extract')
    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_mdna_auto_ann_id(self, mock_list, mock_extract):
        """fetch mdna 自动获取最新公告 ID"""
        mock_list.return_value = [_make_announcement(ann_id="10804743")]
        mock_extract.return_value = _make_mdna_result()

        result = self.collector.fetch("600585", data_type="mdna")
        assert result['symbol'] == '600585'
        assert result['mdna']['chapter'] == '管理层讨论与分析'
        mock_list.assert_called_once()
        mock_extract.assert_called_once()

    @patch.object(MDnAExtractor, 'extract')
    def test_fetch_mdna_explicit_ann_id(self, mock_extract):
        """fetch mdna 显式指定公告 ID"""
        mock_extract.return_value = _make_mdna_result()
        result = self.collector.fetch("600585", data_type="mdna", ann_id="10804743")
        assert result['mdna']['chapter'] == '管理层讨论与分析'

    @patch.object(SinaReportAnalyzer, 'extract_from_announcement')
    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_product(self, mock_list, mock_extract):
        """fetch product 类型返回产品数据"""
        mock_list.return_value = [_make_announcement()]
        mock_extract.return_value = _make_product_result()

        result = self.collector.fetch("600585", data_type="product")
        assert result['symbol'] == '600585'
        assert 'product_sales' in result
        assert 'product_revenue' in result

    @patch.object(MDnAExtractor, 'extract')
    @patch.object(SinaReportAnalyzer, 'extract_from_announcement')
    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_all(self, mock_list, mock_product, mock_mdna):
        """fetch all 类型返回完整数据"""
        mock_list.return_value = [_make_announcement()]
        mock_mdna.return_value = _make_mdna_result()
        mock_product.return_value = _make_product_result()

        result = self.collector.fetch("600585", data_type="all")
        assert result['symbol'] == '600585'
        assert 'mdna' in result
        assert 'product_sales' in result
        assert 'product_revenue' in result

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_bulletin_empty(self, mock_list):
        """无公告时返回空列表"""
        mock_list.return_value = []
        result = self.collector.fetch("600585", data_type="bulletin")
        assert result['announcements'] == []

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_mdna_no_announcements(self, mock_list):
        """无公告时 MD&A 返回 None"""
        mock_list.return_value = []
        result = self.collector.fetch("600585", data_type="mdna")
        assert result['mdna'] is None

    def test_fetch_normalizes_stock_id(self):
        """fetch 标准化股票代码"""
        with patch.object(SinaBulletinFetcher, 'get_announcement_list') as mock_list:
            mock_list.return_value = []
            result = self.collector.fetch("sh600585", data_type="bulletin")
            assert result['symbol'] == '600585'
            # 验证传给 fetcher 的是纯数字
            call_args = mock_list.call_args
            assert call_args[0][0] == '600585'

    @patch.object(SinaReportAnalyzer, 'extract_from_pdf')
    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_pdf(self, mock_list, mock_pdf):
        """fetch pdf 类型返回 PDF 提取数据"""
        mock_list.return_value = [_make_announcement()]
        mock_pdf.return_value = {
            'financial': {'营业收入': {2024: 91029615000}},
            'product_sales': {},
            'product_revenue': None,
            'cost_analysis': None,
            'tables': [],
            'pdf_path': '/tmp/test.pdf',
        }
        result = self.collector.fetch("600585", data_type="pdf")
        assert result['symbol'] == '600585'
        assert 'financial' in result
        assert result['pdf_path'] == '/tmp/test.pdf'

    @patch.object(SinaReportAnalyzer, 'extract_from_pdf')
    def test_fetch_pdf_explicit_ann_id(self, mock_pdf):
        """fetch pdf 显式指定公告 ID"""
        mock_pdf.return_value = {
            'financial': {},
            'product_sales': {},
            'product_revenue': None,
            'cost_analysis': None,
            'tables': [],
            'pdf_path': None,
        }
        result = self.collector.fetch("600585", data_type="pdf", ann_id="10804743")
        assert result['symbol'] == '600585'
        mock_pdf.assert_called_once()


# ---------------------------------------------------------------------------
# 5. DataCollector 接口 — fetch_batch()
# ---------------------------------------------------------------------------

class TestFetchBatch:
    """fetch_batch() 批量获取测试"""

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_batch_yields_results(self, mock_list):
        """批量获取生成结果"""
        mock_list.return_value = [_make_announcement()]
        collector = SinaCollector()
        results = list(collector.fetch_batch(["600585", "000001"], data_type="bulletin"))
        assert len(results) == 2
        assert results[0]['symbol'] == '600585'
        assert results[1]['symbol'] == '000001'

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_batch_skips_on_error(self, mock_list):
        """单条失败时跳过继续"""
        mock_list.side_effect = [
            [_make_announcement()],  # 第一次成功
            Exception("网络错误"),   # 第二次失败
        ]
        collector = SinaCollector()
        results = list(collector.fetch_batch(["600585", "000001"], data_type="bulletin"))
        # 第二个应该被跳过（因为异常被包装为 DataFetchError）
        assert len(results) >= 1

    def test_fetch_batch_raises_on_invalid_data_type(self):
        """data_type 不合法时直接抛出 ValueError"""
        collector = SinaCollector()
        with pytest.raises(ValueError):
            list(collector.fetch_batch(["600585"], data_type="invalid"))


# ---------------------------------------------------------------------------
# 6. 向后兼容方法
# ---------------------------------------------------------------------------

class TestBackwardCompat:
    """向后兼容方法测试"""

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_get_announcement_list(self, mock_list):
        """get_announcement_list 委托到 fetcher"""
        mock_list.return_value = [_make_announcement()]
        collector = SinaCollector()
        result = collector.get_announcement_list("600585", report_type="ndbg")
        assert len(result) == 1
        mock_list.assert_called_once_with("600585", report_type="ndbg")

    @patch.object(SinaBulletinFetcher, 'fetch_page')
    def test_fetch_page(self, mock_page):
        """fetch_page 委托到 fetcher"""
        mock_page.return_value = "<html>test</html>"
        collector = SinaCollector()
        result = collector.fetch_page("10804743")
        assert result == "<html>test</html>"
        mock_page.assert_called_once_with("10804743")

    @patch.object(MDnAExtractor, 'extract')
    def test_extract_mdna(self, mock_extract):
        """extract_mdna 委托到 mdna_extractor"""
        mock_extract.return_value = _make_mdna_result()
        collector = SinaCollector()
        result = collector.extract_mdna("10804743", industry="cement")
        assert result['chapter'] == '管理层讨论与分析'
        mock_extract.assert_called_once_with("10804743", industry="cement")

    @patch.object(SinaReportAnalyzer, 'extract_from_announcement')
    def test_extract_product(self, mock_extract):
        """extract_product 委托到 analyzer"""
        mock_extract.return_value = _make_product_result()
        collector = SinaCollector()
        result = collector.extract_product("10804743")
        assert 'product_sales' in result
        mock_extract.assert_called_once_with("10804743")


# ---------------------------------------------------------------------------
# 7. StorageManager 集成
# ---------------------------------------------------------------------------

class TestStorageIntegration:
    """StorageManager 集成测试"""

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_saves_to_storage(self, mock_list):
        """fetch 自动保存到存储"""
        mock_list.return_value = [_make_announcement()]
        mock_storage = MagicMock(spec=StorageManager)
        mock_storage.raw = MagicMock()

        collector = SinaCollector(storage=mock_storage)
        result = collector.fetch("600585", data_type="bulletin")

        # 验证 storage.raw.save 被调用
        mock_storage.raw.save.assert_called_once()
        call_args = mock_storage.raw.save.call_args
        key = call_args[0][0]
        data = call_args[0][1]
        metadata = call_args[1]['metadata']

        assert 'sina_600585_bulletin' in key
        assert data['symbol'] == '600585'
        assert metadata['source'] == 'sina'

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_storage_failure_does_not_interrupt(self, mock_list):
        """存储失败不中断采集"""
        mock_list.return_value = [_make_announcement()]
        mock_storage = MagicMock(spec=StorageManager)
        mock_storage.raw = MagicMock()
        mock_storage.raw.save.side_effect = Exception("存储写入失败")

        collector = SinaCollector(storage=mock_storage)
        # 不应抛出异常
        result = collector.fetch("600585", data_type="bulletin")
        assert result['symbol'] == '600585'

    def test_no_storage_no_save(self):
        """无 storage 时不尝试保存"""
        collector = SinaCollector()
        with patch.object(SinaBulletinFetcher, 'get_announcement_list') as mock_list:
            mock_list.return_value = [_make_announcement()]
            result = collector.fetch("600585", data_type="bulletin")
            # 正常返回，无存储调用
            assert result['symbol'] == '600585'


# ---------------------------------------------------------------------------
# 8. 辅助方法
# ---------------------------------------------------------------------------

class TestHelperMethods:
    """辅助方法测试"""

    def test_normalize_stock_id_pure(self):
        """纯数字不变"""
        assert SinaCollector._normalize_stock_id("600585") == "600585"

    def test_normalize_stock_id_with_prefix(self):
        """带前缀去除前缀"""
        assert SinaCollector._normalize_stock_id("sh600585") == "600585"
        assert SinaCollector._normalize_stock_id("sz000001") == "000001"

    def test_normalize_stock_id_uppercase(self):
        """大写前缀"""
        assert SinaCollector._normalize_stock_id("SH600585") == "600585"

    def test_get_info(self):
        """get_info 返回采集器元信息"""
        collector = SinaCollector()
        info = collector.get_info()
        assert info['name'] == 'sina'
        assert info['source_type'] == 'report'
        assert info['class_name'] == 'SinaCollector'

    def test_repr(self):
        """__repr__ 格式正确"""
        collector = SinaCollector()
        assert repr(collector) == "<SinaCollector(name=sina, source_type=report)>"


# ---------------------------------------------------------------------------
# 9. CollectorRegistry 集成
# ---------------------------------------------------------------------------

class TestRegistryIntegration:
    """注册表集成测试"""

    def test_sina_registered(self):
        """sina 可以注册到 CollectorRegistry"""
        # 先确保注册
        if 'sina' not in CollectorRegistry.list():
            CollectorRegistry.register('sina', SinaCollector)
        assert 'sina' in CollectorRegistry.list()

    def test_registry_get_sina(self):
        """通过注册表获取 SinaCollector 类"""
        if 'sina' not in CollectorRegistry.list():
            CollectorRegistry.register('sina', SinaCollector)
        cls = CollectorRegistry.get('sina')
        assert cls is SinaCollector

    def test_registry_create_instance(self):
        """通过注册表创建 SinaCollector 实例"""
        if 'sina' not in CollectorRegistry.list():
            CollectorRegistry.register('sina', SinaCollector)
        instance = CollectorRegistry.create('sina')
        assert isinstance(instance, SinaCollector)
        assert instance.name == 'sina'


# ---------------------------------------------------------------------------
# 10. DataFetchError 处理
# ---------------------------------------------------------------------------

class TestErrorHandling:
    """错误处理测试"""

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_wraps_exception_as_datafetch_error(self, mock_list):
        """fetch 将内部异常包装为 DataFetchError"""
        mock_list.side_effect = Exception("网络超时")
        collector = SinaCollector()
        with pytest.raises(DataFetchError, match="新浪 bulletin 数据获取失败"):
            collector.fetch("600585", data_type="bulletin")

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_with_validate_returns_none_on_error(self, mock_list):
        """fetch_with_validate 在失败时返回 None"""
        mock_list.side_effect = Exception("网络超时")
        collector = SinaCollector()
        result = collector.fetch_with_validate("600585", data_type="bulletin")
        assert result is None

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_fetch_with_validate_returns_data_on_success(self, mock_list):
        """fetch_with_validate 在成功时返回数据"""
        mock_list.return_value = [_make_announcement()]
        collector = SinaCollector()
        result = collector.fetch_with_validate("600585", data_type="bulletin")
        assert result is not None
        assert result['symbol'] == '600585'


# ---------------------------------------------------------------------------
# 11. 存储键构建
# ---------------------------------------------------------------------------

class TestStorageKeyBuilding:
    """存储键构建测试"""

    @patch.object(SinaBulletinFetcher, 'get_announcement_list')
    def test_bulletin_key_includes_report_type(self, mock_list):
        """bulletin 类型 key 包含 report_type"""
        mock_list.return_value = [_make_announcement()]
        mock_storage = MagicMock(spec=StorageManager)
        mock_storage.raw = MagicMock()

        collector = SinaCollector(storage=mock_storage)
        collector.fetch("600585", data_type="bulletin", report_type="zqbg")

        key = mock_storage.raw.save.call_args[0][0]
        assert 'zqbg' in key

    @patch.object(MDnAExtractor, 'extract')
    def test_mdna_key_includes_ann_id(self, mock_extract):
        """mdna 类型 key 包含 ann_id"""
        mock_extract.return_value = _make_mdna_result()
        mock_storage = MagicMock(spec=StorageManager)
        mock_storage.raw = MagicMock()

        collector = SinaCollector(storage=mock_storage)
        collector.fetch("600585", data_type="mdna", ann_id="10804743")

        key = mock_storage.raw.save.call_args[0][0]
        assert '10804743' in key
