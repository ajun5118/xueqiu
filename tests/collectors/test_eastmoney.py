"""EastMoneyClient 采集器单元测试

测试东方财富采集器的 DataCollector 接口实现、向后兼容方法、
存储集成、缓存管理、注册表集成等。
"""
import pytest
from unittest.mock import MagicMock, patch

import pandas as pd

from xueqiu_finance.collectors.base import DataCollector, DataFetchError, RawData
from xueqiu_finance.collectors.registry import CollectorRegistry
from xueqiu_finance.collectors.eastmoney import EastMoneyClient
from xueqiu_finance.collectors.eastmoney.models import (
    FinancialReport, IndicatorData, QuoteData,
    KlineData, ShareholderData, DividendData,
)
from xueqiu_finance.storage.manager import StorageManager


# ---------------------------------------------------------------------------
# 测试辅助工具
# ---------------------------------------------------------------------------

def _make_financial_response(
    symbol: str = "600028",
    name: str = "测试公司",
    report_type: str = "income",
) -> list:
    """构造 datacenter-sec API 的 mock 响应"""
    return [
        {
            'SECUCODE': f'{symbol}.SH' if symbol.startswith('6') else f'{symbol}.SZ',
            'SECURITY_CODE': symbol,
            'SECURITY_NAME_ABBR': name,
            'REPORT_DATE': '2024-12-31 00:00:00',
            'REPORT_TYPE': '年报',
            'TOTAL_OPERATE_INCOME': 1000000000,
            'OPERATE_INCOME': 950000000,
            'NETPROFIT': 200000000,
            'PARENT_NETPROFIT': 180000000,
            'TOTAL_OPERATE_INCOME_YOY': 10.5,
            'NETPROFIT_YOY': 8.3,
        },
        {
            'SECUCODE': f'{symbol}.SH' if symbol.startswith('6') else f'{symbol}.SZ',
            'SECURITY_CODE': symbol,
            'SECURITY_NAME_ABBR': name,
            'REPORT_DATE': '2023-12-31 00:00:00',
            'REPORT_TYPE': '年报',
            'TOTAL_OPERATE_INCOME': 900000000,
            'OPERATE_INCOME': 860000000,
            'NETPROFIT': 185000000,
            'PARENT_NETPROFIT': 165000000,
            'TOTAL_OPERATE_INCOME_YOY': 5.2,
            'NETPROFIT_YOY': 3.1,
        },
    ]


def _make_indicator_response(
    symbol: str = "600028",
    name: str = "测试公司",
) -> list:
    """构造财务指标 API 的 mock 响应"""
    return [
        {
            'SECURITY_NAME_ABBR': name,
            'REPORT_DATE': '2024-12-31 00:00:00',
            'BASIC_EPS': 1.5,
            'ROEJQ': 12.5,
            'XSMLL': 25.3,
            'XSJLL': 10.8,
            'ZCFZL': 45.2,
        },
    ]


def _make_quote_response() -> dict:
    """构造 push2 个股详情 API 的 mock 响应"""
    return {
        'data': {
            'f43': 10.5,
            'f44': 10.8,
            'f45': 10.2,
            'f46': 10.3,
            'f47': 50000,
            'f48': 5250000,
            'f57': '600028',
            'f58': '测试公司',
            'f60': 10.4,
            'f116': 10000000000,
            'f117': 8000000000,
            'f162': 15.3,
            'f167': 1.8,
            'f168': 2.5,
            'f169': 0.1,
            'f170': 0.96,
            'f171': 5.77,
        }
    }


def _make_shareholder_response() -> dict:
    """构造股东数据 API 的 mock 响应"""
    return {
        'gdrs': [
            {
                'END_DATE': '2024-06-30 00:00:00',
                'HOLDER_TOTAL_NUM': 50000,
                'TOTAL_NUM_RATIO': -2.5,
            },
        ],
        'sdgd': [
            {
                'HOLDER_RANK': 1,
                'HOLDER_NAME': '大股东A',
                'HOLD_NUM': 500000000,
                'HOLD_NUM_RATIO': 50.0,
                'HOLD_NUM_CHANGE': '不变',
                'SHARES_TYPE': '流通A股',
            },
        ],
        'sdltgd': [
            {
                'HOLDER_RANK': 1,
                'HOLDER_NAME': '流通股东B',
                'HOLD_NUM': 100000000,
                'FREE_HOLDNUM_RATIO': 10.0,
                'HOLDER_TYPE': '基金',
                'HOLD_NUM_CHANGE': '增持',
                'CHANGE_RATIO': 5.0,
            },
        ],
        'jgcc': [
            {
                'ORG_TYPE': '01',
                'TOTAL_ORG_NUM': 50,
                'TOTAL_FREE_SHARES': 200000000,
                'TOTAL_SHARES_RATIO': 20.0,
                'ALL_SHARES_RATIO': 15.0,
            },
        ],
        'sjkzr': [
            {
                'HOLDER_NAME': '实际控制人C',
            },
        ],
    }


def _make_dividend_response() -> dict:
    """构造分红数据 API 的 mock 响应"""
    return {
        'fhyx': [
            {
                'IMPL_PLAN_PROFILE': '10派6.1元',
                'ASSIGN_PROGRESS': '实施方案',
                'NOTICE_DATE': '2024-06-15 00:00:00',
                'EX_DIVIDEND_DATE': '2024-07-01 00:00:00',
            },
            {
                'IMPL_PLAN_PROFILE': '不分配不转增',
                'ASSIGN_PROGRESS': '实施方案',
                'NOTICE_DATE': '2023-06-15 00:00:00',
            },
            {
                'IMPL_PLAN_PROFILE': '10派5.5元',
                'ASSIGN_PROGRESS': '实施方案',
                'NOTICE_DATE': '2023-06-10 00:00:00',
                'EX_DIVIDEND_DATE': '2023-07-01 00:00:00',
            },
        ],
        'lnfhrz': [
            {
                'STATISTICS_YEAR': 2024,
                'TOTAL_DIVIDEND': 610000000,
            },
            {
                'STATISTICS_YEAR': 2023,
                'TOTAL_DIVIDEND': 550000000,
            },
        ],
    }


def _make_kline_response() -> dict:
    """构造 K线数据 API 的 mock 响应"""
    return {
        'data': {
            'name': '测试公司',
            'klines': [
                '2024-01-02,10.00,10.50,10.80,9.90,50000,5250000,8.50,5.00,0.50,2.50',
                '2024-01-03,10.50,10.30,10.60,10.20,30000,3150000,3.80,-1.90,-0.20,1.50',
            ],
        }
    }


@pytest.fixture
def client():
    """无存储的 EastMoneyClient 实例"""
    return EastMoneyClient(use_cache=False)


@pytest.fixture
def client_with_storage(tmp_path):
    """带存储的 EastMoneyClient 实例"""
    mgr = StorageManager(str(tmp_path))
    return EastMoneyClient(storage=mgr, use_cache=False), mgr


# ===========================================================================
# TestEastMoneyClientInheritance - 继承关系和基本属性
# ===========================================================================

class TestEastMoneyClientInheritance:
    """测试 EastMoneyClient 的 DataCollector 继承"""

    def test_is_datacollector_subclass(self):
        """EastMoneyClient 是 DataCollector 的子类"""
        assert issubclass(EastMoneyClient, DataCollector)

    def test_instance_check(self, client):
        """实例是 DataCollector 类型"""
        assert isinstance(client, DataCollector)

    def test_name_attribute(self, client):
        """name 属性为 'eastmoney'"""
        assert client.name == "eastmoney"

    def test_source_type_attribute(self, client):
        """source_type 属性为 'financial'"""
        assert client.source_type == "financial"

    def test_init_without_storage(self):
        """无存储参数时正常初始化"""
        c = EastMoneyClient(use_cache=False)
        assert c._storage is None
        assert c.cache is not None

    def test_init_with_storage(self, tmp_path):
        """有存储参数时正常初始化"""
        mgr = StorageManager(str(tmp_path))
        c = EastMoneyClient(storage=mgr, use_cache=False)
        assert c._storage is mgr

    def test_init_with_cache(self, tmp_path):
        """启用缓存时正常初始化"""
        c = EastMoneyClient(use_cache=True, cache_dir=str(tmp_path / "cache"))
        assert c.cache.use_cache is True

    def test_repr(self, client):
        """repr 包含类名和属性"""
        r = repr(client)
        assert 'EastMoneyClient' in r
        assert 'eastmoney' in r
        assert 'financial' in r

    def test_valid_data_types(self, client):
        """VALID_DATA_TYPES 包含所有支持的数据类型"""
        expected = ('financial', 'indicator', 'income_ratio',
                    'dupont', 'quote', 'kline', 'shareholder', 'dividend')
        assert client.VALID_DATA_TYPES == expected


# ===========================================================================
# TestEastMoneyClientFetch - fetch() DataCollector 接口
# ===========================================================================

class TestEastMoneyClientFetch:
    """测试 fetch() 的 DataCollector 接口实现"""

    def test_fetch_returns_dict(self, client):
        """fetch() 返回字典（RawData 类型）"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='测试公司',
                report_type='income', records=[{'a': 1}],
            )
            result = client.fetch("600028")
        assert isinstance(result, dict)

    def test_fetch_dict_structure(self, client):
        """返回的字典包含必要字段"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='测试公司',
                report_type='income', records=[{'a': 1}],
            )
            result = client.fetch("600028")
        assert 'symbol' in result
        assert 'name' in result
        assert 'report_type' in result
        assert result['symbol'] == '600028'
        assert result['name'] == '测试公司'

    def test_fetch_default_data_type_is_financial(self, client):
        """默认 data_type 为 financial"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='', report_type='income', records=[],
            )
            client.fetch("600028")
            mock.assert_called_once_with("600028", 'income', None, 20)

    def test_fetch_with_report_type_kwarg(self, client):
        """fetch() 通过 kwargs 传递 report_type"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='', report_type='balance', records=[],
            )
            client.fetch("600028", report_type='balance')
            mock.assert_called_once_with("600028", 'balance', None, 20)

    def test_fetch_indicator_data_type(self, client):
        """fetch() 支持 indicator 数据类型"""
        with patch.object(client, 'fetch_indicators') as mock:
            mock.return_value = IndicatorData(
                symbol='600028', name='测试', records=[],
            )
            result = client.fetch("600028", data_type='indicator')
        assert isinstance(result, dict)
        assert result['symbol'] == '600028'

    def test_fetch_quote_data_type(self, client):
        """fetch() 支持 quote 数据类型"""
        with patch.object(client, 'fetch_quote') as mock:
            mock.return_value = QuoteData(symbol='600028', name='测试', price=10.5)
            result = client.fetch("600028", data_type='quote')
        assert isinstance(result, dict)
        # QuoteData.to_dict() 使用英文 key（与其他模型一致）
        assert result.get('symbol') == '600028'
        assert result.get('price') == 10.5

    def test_fetch_kline_data_type(self, client):
        """fetch() 支持 kline 数据类型"""
        with patch.object(client, 'fetch_kline') as mock:
            mock.return_value = KlineData(
                symbol='600028', name='测试', period='daily', records=[],
            )
            result = client.fetch("600028", data_type='kline')
        assert isinstance(result, dict)

    def test_fetch_shareholder_data_type(self, client):
        """fetch() 支持 shareholder 数据类型"""
        with patch.object(client, 'fetch_shareholders') as mock:
            mock.return_value = ShareholderData(symbol='600028', name='测试')
            result = client.fetch("600028", data_type='shareholder')
        assert isinstance(result, dict)

    def test_fetch_dividend_data_type(self, client):
        """fetch() 支持 dividend 数据类型"""
        with patch.object(client, 'fetch_dividend') as mock:
            mock.return_value = DividendData(symbol='600028', name='测试', records=[])
            result = client.fetch("600028", data_type='dividend')
        assert isinstance(result, dict)

    def test_fetch_dupont_data_type(self, client):
        """fetch() 支持 dupont 数据类型"""
        with patch.object(client, 'fetch_dupont') as mock:
            mock.return_value = [{'item': 'value'}]
            result = client.fetch("600028", data_type='dupont')
        assert isinstance(result, dict)
        assert 'records' in result

    def test_fetch_invalid_data_type_raises(self, client):
        """无效的 data_type 抛出 ValueError"""
        with pytest.raises(ValueError, match="不支持的 data_type"):
            client.fetch("600028", data_type='invalid')

    def test_fetch_propagates_data_fetch_error(self, client):
        """底层异常转换为 DataFetchError"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.side_effect = Exception("网络错误")
            with pytest.raises(DataFetchError, match="东方财富 financial 数据获取失败"):
                client.fetch("600028")

    def test_fetch_no_storage_no_save(self, client):
        """无 storage 时不保存数据"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='', report_type='income', records=[],
            )
            with patch.object(client, '_save_to_storage') as mock_save:
                client.fetch("600028")
                mock_save.assert_not_called()


# ===========================================================================
# TestEastMoneyClientFetchBatch - 批量操作
# ===========================================================================

class TestEastMoneyClientFetchBatch:
    """测试 fetch_batch() 批量操作"""

    def test_fetch_batch_returns_iterator(self, client):
        """fetch_batch() 返回迭代器"""
        with patch.object(client, 'fetch') as mock:
            mock.side_effect = [
                {'symbol': '600028', 'records': [{'a': 1}]},
                {'symbol': '000001', 'records': [{'b': 2}]},
            ]
            results = list(client.fetch_batch(["600028", "000001"]))
        assert len(results) == 2
        for r in results:
            assert isinstance(r, dict)

    def test_fetch_batch_skips_data_fetch_errors(self, client):
        """fetch_batch() 单条 DataFetchError 时跳过"""
        call_count = 0

        def mock_fetch(symbol, **kwargs):
            nonlocal call_count
            call_count += 1
            if symbol == "FAIL":
                raise DataFetchError(f"获取 {symbol} 失败")
            return {'symbol': symbol, 'records': [{'a': 1}]}

        with patch.object(client, 'fetch', mock_fetch):
            results = list(client.fetch_batch(["600028", "FAIL", "000001"]))
        assert len(results) == 2
        assert results[0]['symbol'] == '600028'
        assert results[1]['symbol'] == '000001'

    def test_fetch_batch_raises_value_error(self, client):
        """fetch_batch() ValueError 不跳过，直接抛出"""
        with patch.object(client, 'fetch') as mock:
            mock.side_effect = ValueError("不支持的 data_type: bad")
            with pytest.raises(ValueError, match="不支持的 data_type"):
                list(client.fetch_batch(["600028"]))

    def test_fetch_batch_empty_list(self, client):
        """fetch_batch() 空列表返回空迭代器"""
        results = list(client.fetch_batch([]))
        assert results == []


# ===========================================================================
# TestEastMoneyClientValidate - 数据验证
# ===========================================================================

class TestEastMoneyClientValidate:
    """测试 validate() 数据验证方法"""

    def test_validate_valid_dict_with_symbol_and_records(self, client):
        """有 symbol 和 records 的字典通过验证"""
        data = {"symbol": "600028", "records": [{"a": 1}]}
        assert client.validate(data) is True

    def test_validate_valid_dict_with_symbol_only(self, client):
        """有 symbol 但无 records 的字典通过验证（QuoteData 风格）"""
        data = {"symbol": "600028", "price": 10.5}
        assert client.validate(data) is True

    def test_validate_valid_dict_with_records_only(self, client):
        """有 records 但无 symbol 的字典通过验证"""
        data = {"records": [{"a": 1}]}
        assert client.validate(data) is True

    def test_validate_empty_dict(self, client):
        """空字典验证失败"""
        assert client.validate({}) is False

    def test_validate_empty_records(self, client):
        """空 records 验证失败"""
        data = {"symbol": "600028", "records": []}
        assert client.validate(data) is False

    def test_validate_none(self, client):
        """None 验证失败"""
        assert client.validate(None) is False

    def test_validate_dataframe(self, client):
        """非空 DataFrame 通过验证"""
        df = pd.DataFrame({"a": [1, 2]})
        assert client.validate(df) is True

    def test_validate_empty_dataframe(self, client):
        """空 DataFrame 验证失败"""
        df = pd.DataFrame()
        assert client.validate(df) is False

    def test_validate_string(self, client):
        """字符串类型验证失败"""
        assert client.validate("some data") is False


# ===========================================================================
# TestEastMoneyClientFetchFinancial - 向后兼容方法
# ===========================================================================

class TestEastMoneyClientFetchFinancial:
    """测试 fetch_financial() 向后兼容方法"""

    def test_fetch_financial_returns_financial_report(self, client):
        """fetch_financial() 返回 FinancialReport 对象"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_datacenter_sec') as mock:
            mock.return_value = _make_financial_response()
            result = client.fetch_financial("600028", "income")
        assert isinstance(result, FinancialReport)

    def test_fetch_financial_has_symbol(self, client):
        """返回结果包含正确的 symbol"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_datacenter_sec') as mock:
            mock.return_value = _make_financial_response()
            result = client.fetch_financial("600028", "income")
        assert result.symbol == "600028"

    def test_fetch_financial_has_name(self, client):
        """返回结果包含公司名称"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_datacenter_sec') as mock:
            mock.return_value = _make_financial_response()
            result = client.fetch_financial("600028", "income")
        assert result.name == "测试公司"

    def test_fetch_financial_has_records(self, client):
        """返回结果包含报表记录"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_datacenter_sec') as mock:
            mock.return_value = _make_financial_response()
            result = client.fetch_financial("600028", "income")
        assert len(result.records) == 2

    def test_fetch_financial_invalid_report_type(self, client):
        """不支持的报表类型抛出 ValueError"""
        with pytest.raises(ValueError, match="不支持的报表类型"):
            client.fetch_financial("600028", "invalid_type")

    def test_fetch_financial_empty_response(self, client):
        """API 返回空数据时返回空 FinancialReport"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_datacenter_sec') as mock:
            mock.return_value = None
            result = client.fetch_financial("600028", "income")
        assert result.records == []
        assert result.symbol == "600028"


# ===========================================================================
# TestEastMoneyClientFetchIndicators - 财务指标
# ===========================================================================

class TestEastMoneyClientFetchIndicators:
    """测试 fetch_indicators() 向后兼容方法"""

    def test_fetch_indicators_returns_indicator_data(self, client):
        """fetch_indicators() 返回 IndicatorData 对象"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_datacenter_sec') as mock:
            mock.return_value = _make_indicator_response()
            result = client.fetch_indicators("600028")
        assert isinstance(result, IndicatorData)

    def test_fetch_indicators_empty_response(self, client):
        """API 返回空数据时返回空 IndicatorData"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_datacenter_sec') as mock:
            mock.return_value = None
            result = client.fetch_indicators("600028")
        assert result.records == []


# ===========================================================================
# TestEastMoneyClientFetchQuote - 实时行情
# ===========================================================================

class TestEastMoneyClientFetchQuote:
    """测试 fetch_quote() 实时行情"""

    def test_fetch_quote_returns_quote_data(self, client):
        """fetch_quote() 返回 QuoteData 对象"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_push2_stock') as mock:
            mock.return_value = _make_quote_response()
            result = client.fetch_quote("600028")
        assert isinstance(result, QuoteData)
        assert result.symbol == "600028"
        assert result.price == 10.5

    def test_fetch_quote_empty_response(self, client):
        """API 返回空数据时返回空 QuoteData"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_push2_stock') as mock:
            mock.return_value = None
            result = client.fetch_quote("600028")
        assert result.symbol == "600028"
        assert result.price == 0.0


# ===========================================================================
# TestEastMoneyClientFetchKline - K线历史
# ===========================================================================

class TestEastMoneyClientFetchKline:
    """测试 fetch_kline() K线历史"""

    def test_fetch_kline_returns_kline_data(self, client):
        """fetch_kline() 返回 KlineData 对象"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_kline') as mock:
            mock.return_value = _make_kline_response()
            result = client.fetch_kline("600028")
        assert isinstance(result, KlineData)
        assert result.symbol == "600028"
        assert result.period == "daily"
        assert len(result.records) == 2

    def test_fetch_kline_empty_response(self, client):
        """API 返回空数据时返回空 KlineData"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_kline') as mock:
            mock.return_value = None
            result = client.fetch_kline("600028")
        assert result.records == []


# ===========================================================================
# TestEastMoneyClientFetchShareholders - 股东数据
# ===========================================================================

class TestEastMoneyClientFetchShareholders:
    """测试 fetch_shareholders() 股东数据"""

    def test_fetch_shareholders_returns_shareholder_data(self, client):
        """fetch_shareholders() 返回 ShareholderData 对象"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_emweb') as mock:
            mock.return_value = _make_shareholder_response()
            result = client.fetch_shareholders("600028")
        assert isinstance(result, ShareholderData)
        assert result.symbol == "600028"
        assert len(result.top10) == 1
        assert result.top10[0]['股东名称'] == '大股东A'
        assert result.actual_controller == '实际控制人C'

    def test_fetch_shareholders_empty_response(self, client):
        """API 返回空数据时返回空 ShareholderData"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_emweb') as mock:
            mock.return_value = None
            result = client.fetch_shareholders("600028")
        assert result.symbol == "600028"
        assert result.top10 == []


# ===========================================================================
# TestEastMoneyClientFetchDividend - 分红送转
# ===========================================================================

class TestEastMoneyClientFetchDividend:
    """测试 fetch_dividend() 分红送转"""

    def test_fetch_dividend_returns_dividend_data(self, client):
        """fetch_dividend() 返回 DividendData 对象"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_emweb') as mock:
            mock.return_value = _make_dividend_response()
            result = client.fetch_dividend("600028")
        assert isinstance(result, DividendData)
        assert result.symbol == "600028"
        # 有两条有效的分红记录（2024和2023），跳过不分配
        assert len(result.records) >= 1

    def test_fetch_dividend_empty_response(self, client):
        """API 返回空数据时返回空 DividendData"""
        with patch('xueqiu_finance.collectors.eastmoney.client.request_emweb') as mock:
            mock.return_value = None
            result = client.fetch_dividend("600028")
        assert result.records == []


# ===========================================================================
# TestEastMoneyClientFetchWithValidate - fetch_with_validate 组合方法
# ===========================================================================

class TestEastMoneyClientFetchWithValidate:
    """测试 fetch_with_validate() 组合方法"""

    def test_fetch_with_validate_returns_data_on_success(self, client):
        """获取成功且验证通过时返回数据"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='测试',
                report_type='income', records=[{'a': 1}],
            )
            result = client.fetch_with_validate("600028")
        assert result is not None
        assert isinstance(result, dict)
        assert result['symbol'] == '600028'

    def test_fetch_with_validate_returns_none_on_fetch_error(self, client):
        """fetch 抛出 DataFetchError 时返回 None"""
        with patch.object(client, 'fetch', side_effect=DataFetchError("网络错误")):
            result = client.fetch_with_validate("600028")
        assert result is None

    def test_fetch_with_validate_returns_none_on_validation_failure(self, client):
        """验证失败时返回 None"""
        empty_data = {"records": []}  # 空 records，validate 应失败
        with patch.object(client, 'fetch', return_value=empty_data):
            result = client.fetch_with_validate("600028")
        assert result is None


# ===========================================================================
# TestEastMoneyClientStorage - 存储集成
# ===========================================================================

class TestEastMoneyClientStorage:
    """测试 StorageManager 存储集成"""

    def test_with_storage_saves_data(self, client_with_storage):
        """有 storage 时 fetch() 自动保存数据"""
        client, mgr = client_with_storage
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='测试',
                report_type='income', records=[{'a': 1}],
            )
            result = client.fetch("600028")
        # 验证存储中有数据
        key = "eastmoney_600028_financial_income"
        assert mgr.raw.exists(key)

    def test_storage_key_format_with_report_type(self, client_with_storage):
        """financial 类型的 key 包含 report_type"""
        client, mgr = client_with_storage
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='', report_type='balance', records=[],
            )
            client.fetch("600028", report_type='balance')
        key = "eastmoney_600028_financial_balance"
        assert mgr.raw.exists(key)

    def test_storage_key_format_with_kline(self, client_with_storage):
        """kline 类型的 key 包含 period"""
        client, mgr = client_with_storage
        with patch.object(client, 'fetch_kline') as mock:
            mock.return_value = KlineData(
                symbol='600028', name='', period='weekly', records=[],
            )
            client.fetch("600028", data_type='kline', period='weekly')
        key = "eastmoney_600028_kline_weekly"
        assert mgr.raw.exists(key)

    def test_storage_saved_data_matches(self, client_with_storage):
        """存储的数据与 fetch 返回的数据一致"""
        client, mgr = client_with_storage
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='测试公司',
                report_type='income', records=[{'a': 1}],
            )
            result = client.fetch("600028")
        key = "eastmoney_600028_financial_income"
        loaded = mgr.raw.load(key)
        assert loaded is not None
        assert loaded['symbol'] == '600028'
        assert loaded['name'] == '测试公司'

    def test_storage_metadata(self, client_with_storage):
        """存储的 metadata 包含 source、symbol 等信息"""
        client, mgr = client_with_storage
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='', report_type='income', records=[],
            )
            client.fetch("600028")
        key = "eastmoney_600028_financial_income"
        meta = mgr.raw.get_meta(key)
        assert meta is not None
        assert meta.get('source') == 'eastmoney'
        assert meta.get('symbol') == '600028'
        assert meta.get('data_type') == 'financial'

    def test_storage_failure_does_not_raise(self, client_with_storage):
        """存储失败时不抛出异常（仅记录日志）"""
        client, mgr = client_with_storage
        with patch.object(mgr.raw, 'save', side_effect=Exception("存储失败")):
            with patch.object(client, 'fetch_financial') as mock:
                mock.return_value = FinancialReport(
                    symbol='600028', name='', report_type='income', records=[],
                )
                # 不应抛出异常
                result = client.fetch("600028")
        assert result is not None

    def test_fetch_financial_no_storage(self, client):
        """fetch_financial() 不触发存储（即使有 storage）"""
        # client 没有 storage
        with patch('xueqiu_finance.collectors.eastmoney.client.request_datacenter_sec') as mock:
            mock.return_value = _make_financial_response()
            with patch.object(client, '_save_to_storage') as mock_save:
                client.fetch_financial("600028", "income")
                mock_save.assert_not_called()


# ===========================================================================
# TestEastMoneyClientRegistry - 注册表集成
# ===========================================================================

class TestEastMoneyClientRegistry:
    """测试 CollectorRegistry 集成"""

    def setup_method(self):
        """每个测试前确保 EastMoneyClient 已注册"""
        if "eastmoney" not in CollectorRegistry.list():
            CollectorRegistry.register("eastmoney", EastMoneyClient)

    def test_registered_in_registry(self):
        """EastMoneyClient 已注册到 CollectorRegistry"""
        cls = CollectorRegistry.get("eastmoney")
        assert cls is EastMoneyClient

    def test_create_from_registry(self):
        """通过 Registry 创建无存储的实例"""
        instance = CollectorRegistry.create("eastmoney", use_cache=False)
        assert instance is not None
        assert isinstance(instance, EastMoneyClient)
        assert instance._storage is None

    def test_create_with_storage_from_registry(self, tmp_path):
        """通过 Registry 创建带存储的实例"""
        mgr = StorageManager(str(tmp_path))
        instance = CollectorRegistry.create("eastmoney", storage=mgr, use_cache=False)
        assert instance is not None
        assert instance._storage is mgr

    def test_registry_list_contains_eastmoney(self):
        """Registry 列表包含 'eastmoney'"""
        assert "eastmoney" in CollectorRegistry.list()


# ===========================================================================
# TestEastMoneyClientModels - 模型序列化
# ===========================================================================

class TestEastMoneyClientModels:
    """测试数据模型的 to_dict()/from_dict() 序列化"""

    def test_financial_report_round_trip(self):
        """FinancialReport to_dict/from_dict 往返一致"""
        original = FinancialReport(
            symbol='600028', name='测试公司',
            report_type='income', records=[{'a': 1}],
            date_type='001',
        )
        data = original.to_dict()
        restored = FinancialReport.from_dict(data)
        assert restored.symbol == original.symbol
        assert restored.name == original.name
        assert restored.report_type == original.report_type
        assert restored.records == original.records
        assert restored.date_type == original.date_type

    def test_indicator_data_round_trip(self):
        """IndicatorData to_dict/from_dict 往返一致"""
        original = IndicatorData(
            symbol='600028', name='测试',
            records=[{'BASIC_EPS': 1.5}],
        )
        data = original.to_dict()
        restored = IndicatorData.from_dict(data)
        assert restored.symbol == original.symbol
        assert restored.records == original.records

    def test_shareholder_data_round_trip(self):
        """ShareholderData to_dict/from_dict 往返一致"""
        original = ShareholderData(
            symbol='600028', name='测试',
            holder_count=[{'日期': '2024-06-30', '股东户数': 50000}],
            top10=[{'股东名称': '大股东A'}],
            actual_controller='实际控制人C',
        )
        data = original.to_dict()
        restored = ShareholderData.from_dict(data)
        assert restored.symbol == original.symbol
        assert restored.holder_count == original.holder_count
        assert restored.top10 == original.top10
        assert restored.actual_controller == original.actual_controller

    def test_dividend_data_round_trip(self):
        """DividendData to_dict/from_dict 往返一致"""
        original = DividendData(
            symbol='600028', name='测试',
            records=[{'年度': 2024, '每10股派息(元)': 6.1}],
        )
        data = original.to_dict()
        restored = DividendData.from_dict(data)
        assert restored.symbol == original.symbol
        assert restored.records == original.records

    def test_quote_data_to_dict(self):
        """QuoteData to_dict 包含所有字段（英文 key）"""
        q = QuoteData(
            symbol='600028', name='测试', price=10.5,
            change_pct=0.96, pb=1.8, market_cap=10000000000,
        )
        data = q.to_dict()
        assert data['symbol'] == '600028'
        assert data['price'] == 10.5
        assert data['change_pct'] == 0.96

    def test_quote_data_from_dict_round_trip(self):
        """QuoteData to_dict/from_dict 往返一致"""
        original = QuoteData(
            symbol='600028', name='测试', price=10.5,
            change_pct=0.96, pb=1.8, market_cap=10000000000,
        )
        data = original.to_dict()
        restored = QuoteData.from_dict(data)
        assert restored.symbol == original.symbol
        assert restored.price == original.price
        assert restored.change_pct == original.change_pct
        assert restored.pb == original.pb

    def test_kline_data_round_trip(self):
        """KlineData to_dict/from_dict 往返一致"""
        original = KlineData(
            symbol='600028', name='测试', period='daily',
            records=[{'日期': '2024-01-02', '开盘': 10.0}],
        )
        data = original.to_dict()
        restored = KlineData.from_dict(data)
        assert restored.symbol == original.symbol
        assert restored.period == original.period
        assert restored.records == original.records

    def test_empty_financial_report_round_trip(self):
        """空 FinancialReport 往返"""
        original = FinancialReport(
            symbol='600028', name='', report_type='income', records=[],
        )
        data = original.to_dict()
        restored = FinancialReport.from_dict(data)
        assert restored.symbol == original.symbol
        assert restored.records == []

    def test_from_dict_missing_fields_use_defaults(self):
        """from_dict 缺失字段使用默认值"""
        data = {'symbol': '600028'}
        restored = FinancialReport.from_dict(data)
        assert restored.symbol == '600028'
        assert restored.name == ''
        assert restored.report_type == ''
        assert restored.records == []
        assert restored.date_type == ''


# ===========================================================================
# TestEastMoneyClientParseHelpers - 解析辅助方法
# ===========================================================================

class TestEastMoneyClientParseHelpers:
    """测试静态解析方法"""

    def test_parse_holder_count(self):
        """_parse_holder_count 正确解析股东户数数据"""
        items = [{'END_DATE': '2024-06-30 00:00:00',
                  'HOLDER_TOTAL_NUM': 50000, 'TOTAL_NUM_RATIO': -2.5}]
        result = EastMoneyClient._parse_holder_count(items)
        assert len(result) == 1
        assert result[0]['报告期'] == '2024-06-30'
        assert result[0]['股东户数'] == 50000.0

    def test_parse_top10(self):
        """_parse_top10 正确解析十大股东数据"""
        items = [{'HOLDER_RANK': 1, 'HOLDER_NAME': '股东A',
                  'HOLD_NUM': 500000000, 'HOLD_NUM_RATIO': 50.0,
                  'HOLD_NUM_CHANGE': '不变', 'SHARES_TYPE': '流通A股'}]
        result = EastMoneyClient._parse_top10(items)
        assert len(result) == 1
        assert result[0]['股东名称'] == '股东A'
        assert result[0]['持股数(万股)'] == 50000.0  # 500000000 / 1e4

    def test_parse_top10_circulate(self):
        """_parse_top10_circulate 正确解析十大流通股东"""
        items = [{'HOLDER_RANK': 1, 'HOLDER_NAME': '流通股东B',
                  'HOLD_NUM': 100000000, 'FREE_HOLDNUM_RATIO': 10.0,
                  'HOLDER_TYPE': '基金', 'HOLD_NUM_CHANGE': '增持',
                  'CHANGE_RATIO': 5.0}]
        result = EastMoneyClient._parse_top10_circulate(items)
        assert len(result) == 1
        assert result[0]['股东类型'] == '基金'

    def test_parse_institutional(self):
        """_parse_institutional 正确解析机构持仓"""
        items = [{'ORG_TYPE': '01', 'TOTAL_ORG_NUM': 50,
                  'TOTAL_FREE_SHARES': 200000000,
                  'TOTAL_SHARES_RATIO': 20.0, 'ALL_SHARES_RATIO': 15.0}]
        result = EastMoneyClient._parse_institutional(items)
        assert len(result) == 1
        assert result[0]['机构类型'] == '基金'

    def test_parse_empty_lists(self):
        """空列表解析返回空列表"""
        assert EastMoneyClient._parse_holder_count([]) == []
        assert EastMoneyClient._parse_top10([]) == []
        assert EastMoneyClient._parse_top10_circulate([]) == []
        assert EastMoneyClient._parse_institutional([]) == []


# ===========================================================================
# TestEastMoneyClientCodeNormalization - 代码标准化
# ===========================================================================

class TestEastMoneyClientCodeNormalization:
    """测试股票代码标准化在 fetch 中的使用"""

    def test_fetch_normalizes_sh_prefix(self, client):
        """sh600028 格式的代码被正确处理"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='', report_type='income', records=[],
            )
            result = client.fetch("sh600028", data_type='financial')
        assert result['symbol'] == '600028'

    def test_fetch_normalizes_sz_prefix(self, client):
        """sz000001 格式的代码被正确处理"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='000001', name='', report_type='income', records=[],
            )
            result = client.fetch("sz000001", data_type='financial')
        assert result['symbol'] == '000001'

    def test_fetch_normalizes_pure_digits(self, client):
        """纯数字格式的代码被正确处理"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='', report_type='income', records=[],
            )
            result = client.fetch("600028", data_type='financial')
        assert result['symbol'] == '600028'


# ===========================================================================
# TestEastMoneyClientFetchValidateE2E - fetch + validate 端到端组合
# ===========================================================================

class TestEastMoneyClientFetchValidateE2E:
    """测试 fetch() + validate() 端到端组合"""

    def test_fetch_financial_then_validate(self, client):
        """financial 类型 fetch + validate 端到端"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='测试',
                report_type='income', records=[{'a': 1}],
            )
            data = client.fetch("600028", data_type='financial')
        assert client.validate(data) is True

    def test_fetch_quote_then_validate(self, client):
        """quote 类型 fetch + validate 端到端"""
        with patch.object(client, 'fetch_quote') as mock:
            mock.return_value = QuoteData(symbol='600028', name='测试', price=10.5)
            data = client.fetch("600028", data_type='quote')
        assert client.validate(data) is True

    def test_fetch_kline_then_validate(self, client):
        """kline 类型 fetch + validate 端到端"""
        with patch.object(client, 'fetch_kline') as mock:
            mock.return_value = KlineData(
                symbol='600028', name='测试', period='daily',
                records=[{'日期': '2024-01-02'}],
            )
            data = client.fetch("600028", data_type='kline')
        assert client.validate(data) is True

    def test_fetch_shareholder_then_validate(self, client):
        """shareholder 类型 fetch + validate 端到端"""
        with patch.object(client, 'fetch_shareholders') as mock:
            mock.return_value = ShareholderData(
                symbol='600028', name='测试',
                top10=[{'股东名称': 'A'}],
            )
            data = client.fetch("600028", data_type='shareholder')
        assert client.validate(data) is True

    def test_fetch_dividend_then_validate(self, client):
        """dividend 类型 fetch + validate 端到端"""
        with patch.object(client, 'fetch_dividend') as mock:
            mock.return_value = DividendData(
                symbol='600028', name='测试',
                records=[{'年度': 2024}],
            )
            data = client.fetch("600028", data_type='dividend')
        assert client.validate(data) is True

    def test_fetch_empty_result_fails_validate(self, client):
        """空结果 fetch + validate 端到端"""
        with patch.object(client, 'fetch_financial') as mock:
            mock.return_value = FinancialReport(
                symbol='600028', name='', report_type='income', records=[],
            )
            data = client.fetch("600028", data_type='financial')
        assert client.validate(data) is False
