"""XueqiuClient 采集器单元测试

测试雪球采集器的 DataCollector 接口实现、向后兼容方法、
存储集成、Cookie 管理、注册表集成等。
"""
import pytest
from unittest.mock import MagicMock, patch, PropertyMock

import pandas as pd

from xueqiu_finance.collectors.base import DataCollector, DataFetchError, RawData
from xueqiu_finance.collectors.registry import CollectorRegistry
from xueqiu_finance.collectors.xueqiu import XueqiuClient
from xueqiu_finance.models.financial import (
    FinancialData, ReportData, BusinessData,
)
from xueqiu_finance.storage.manager import StorageManager


# ---------------------------------------------------------------------------
# 测试辅助工具
# ---------------------------------------------------------------------------

def _make_api_response(
    org_type: int = 1,
    quote_name: str = "测试公司",
    report_types: list = None,
) -> dict:
    """构造雪球 API 的 mock 响应数据

    Args:
        org_type: 组织类型
        quote_name: 公司名称
        report_types: 要包含的报表类型列表

    Returns:
        模拟 API 响应的字典，key 为 report_type
    """
    if report_types is None:
        report_types = ['balance', 'income', 'cash_flow', 'indicator', 'business', 'special']

    responses = {}
    for rt in report_types:
        if rt == 'balance':
            # balance 请求同时返回 org_type 和 quote_name
            responses[rt] = {
                'data': {
                    'org_type': org_type,
                    'quote_name': quote_name,
                    'list': [
                        {
                            'report_name': '2024年报',
                            'total_assets': [100000000, 0.1],
                            'total_liability': [50000000, 0.05],
                        },
                        {
                            'report_name': '2023年报',
                            'total_assets': [90000000, 0.08],
                            'total_liability': [45000000, 0.03],
                        },
                    ]
                }
            }
        elif rt == 'business':
            responses[rt] = {
                'data': {
                    'list': [
                        {
                            'report_name': '2024年报',
                            'class_list': [
                                {
                                    'class_standard': '行业分类',
                                    'business_list': [
                                        {
                                            'project_announced_name': '产品A',
                                            'prime_operating_income': [50000000, 0.1],
                                            'income_ratio': [0.5, 0.0],
                                            'gross_profit_rate': [0.3, 0.0],
                                        }
                                    ]
                                }
                            ]
                        }
                    ]
                }
            }
        else:
            responses[rt] = {
                'data': {
                    'list': [
                        {
                            'report_name': '2024年报',
                            f'field_{rt}': [12345, 0.1],
                        },
                        {
                            'report_name': '2023年报',
                            f'field_{rt}': [10000, 0.05],
                        },
                    ]
                }
            }
    return responses


def _mock_request(responses: dict):
    """创建 _request 方法的 mock

    Args:
        responses: {report_type: response_dict} 映射

    Returns:
        适用于 patch.object 的 side_effect 函数
    """
    def _side_effect(self, symbol, report_type, period_type='all', count=50):
        if report_type in responses:
            return responses[report_type]
        return {'data': {}}
    return _side_effect


@pytest.fixture
def mock_responses():
    """提供标准的 mock API 响应"""
    return _make_api_response()


@pytest.fixture
def client():
    """无存储的 XueqiuClient 实例"""
    return XueqiuClient()


@pytest.fixture
def client_with_storage(tmp_path):
    """带存储的 XueqiuClient 实例"""
    mgr = StorageManager(str(tmp_path))
    return XueqiuClient(storage=mgr), mgr


# ===========================================================================
# TestXueqiuClientInheritance - 继承关系和基本属性
# ===========================================================================

class TestXueqiuClientInheritance:
    """测试 XueqiuClient 的 DataCollector 继承"""

    def test_is_datacollector_subclass(self):
        """XueqiuClient 是 DataCollector 的子类"""
        assert issubclass(XueqiuClient, DataCollector)

    def test_instance_check(self, client):
        """实例是 DataCollector 类型"""
        assert isinstance(client, DataCollector)

    def test_name_attribute(self, client):
        """name 属性为 'xueqiu'"""
        assert client.name == "xueqiu"

    def test_source_type_attribute(self, client):
        """source_type 属性为 'financial'"""
        assert client.source_type == "financial"

    def test_init_without_storage(self):
        """无存储参数时正常初始化"""
        client = XueqiuClient()
        assert client._storage is None
        assert client._cookie_ready is False

    def test_init_with_storage(self, tmp_path):
        """有存储参数时正常初始化"""
        mgr = StorageManager(str(tmp_path))
        client = XueqiuClient(storage=mgr)
        assert client._storage is mgr

    def test_headers_initialized(self, client):
        """headers 正确初始化"""
        assert 'user-agent' in client.headers
        assert 'accept' in client.headers

    def test_repr(self, client):
        """repr 包含类名和属性"""
        r = repr(client)
        assert 'XueqiuClient' in r
        assert 'xueqiu' in r
        assert 'financial' in r


# ===========================================================================
# TestXueqiuClientFetch - fetch() DataCollector 接口
# ===========================================================================

class TestXueqiuClientFetch:
    """测试 fetch() 的 DataCollector 接口实现"""

    def test_fetch_returns_dict(self, client, mock_responses):
        """fetch() 返回字典（RawData 类型）"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch("sh600585")
        assert isinstance(result, dict)

    def test_fetch_dict_structure(self, client, mock_responses):
        """返回的字典包含必要字段"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch("sh600585")
        assert 'symbol' in result
        assert 'name' in result
        assert 'org_type' in result
        assert result['symbol'] == 'sh600585'
        assert result['name'] == '测试公司'
        assert result['org_type'] == 1

    def test_fetch_dict_has_reports(self, client, mock_responses):
        """返回的字典包含报表数据"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch("sh600585")
        assert result.get('balance') is not None
        assert result.get('income') is not None

    def test_fetch_passes_kwargs(self, client, mock_responses):
        """fetch() 通过 kwargs 传递参数"""
        with patch.object(XueqiuClient, '_fetch_raw') as mock_raw:
            mock_raw.return_value = FinancialData(
                symbol="sh600585", name="测试", org_type=1
            )
            client.fetch("sh600585", report_types=['balance'],
                         period_type='Q4', count=10)
            mock_raw.assert_called_once_with(
                "sh600585", ['balance'], 'Q4', 10
            )

    def test_fetch_raises_data_fetch_error_on_network_failure(self, client):
        """网络异常时抛出 DataFetchError"""
        with patch.object(XueqiuClient, '_fetch_raw') as mock_raw:
            mock_raw.side_effect = DataFetchError("网络错误")
            with pytest.raises(DataFetchError, match="网络错误"):
                client.fetch("sh600585")

    def test_fetch_no_storage_no_save(self, client, mock_responses):
        """无 storage 时不保存数据"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                # 不应调用 _save_to_storage
                with patch.object(XueqiuClient, '_save_to_storage') as mock_save:
                    client.fetch("sh600585")
                    mock_save.assert_not_called()


# ===========================================================================
# TestXueqiuClientFetchFinancial - 向后兼容方法
# ===========================================================================

class TestXueqiuClientFetchFinancial:
    """测试 fetch_financial() 向后兼容方法"""

    def test_fetch_financial_returns_financial_data(self, client, mock_responses):
        """fetch_financial() 返回 FinancialData 对象"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch_financial("sh600585")
        assert isinstance(result, FinancialData)

    def test_fetch_financial_has_symbol(self, client, mock_responses):
        """返回结果包含正确的 symbol"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch_financial("sh600585")
        assert result.symbol == "sh600585"

    def test_fetch_financial_has_name(self, client, mock_responses):
        """返回结果包含公司名称"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch_financial("sh600585")
        assert result.name == "测试公司"

    def test_fetch_financial_has_org_type(self, client, mock_responses):
        """返回结果包含组织类型"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch_financial("sh600585")
        assert result.org_type == 1

    def test_fetch_financial_has_balance(self, client, mock_responses):
        """返回结果包含资产负债表"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch_financial("sh600585")
        assert result.balance is not None
        assert isinstance(result.balance, ReportData)
        assert result.balance.report_type == 'balance'

    def test_fetch_financial_has_business(self, client, mock_responses):
        """返回结果包含经营业绩数据"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch_financial("sh600585")
        assert result.business is not None
        assert isinstance(result.business, BusinessData)

    def test_fetch_financial_backward_compat_args(self, client, mock_responses):
        """fetch_financial 支持原版参数签名"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch_financial(
                    "sh600585",
                    report_types=['balance'],
                    period_type='Q4',
                    count=10
                )
        assert isinstance(result, FinancialData)
        assert result.balance is not None

    def test_fetch_financial_partial_types(self, client):
        """fetch_financial 仅获取指定报表类型"""
        partial_responses = _make_api_response(report_types=['balance'])
        with patch.object(XueqiuClient, '_request', _mock_request(partial_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch_financial(
                    "sh600585", report_types=['balance']
                )
        assert result.balance is not None
        assert result.income is None
        assert result.cash_flow is None


# ===========================================================================
# TestXueqiuClientFetchBatch - 批量操作
# ===========================================================================

class TestXueqiuClientFetchBatch:
    """测试 fetch_batch() 和 fetch_all() 批量操作"""

    def test_fetch_batch_returns_iterator(self, client, mock_responses):
        """fetch_batch() 返回迭代器"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                results = list(client.fetch_batch(["sh600585", "sz000001"]))
        assert len(results) == 2
        for r in results:
            assert isinstance(r, dict)

    def test_fetch_batch_skips_errors(self, client):
        """fetch_batch() 单条失败时跳过，不中断批次"""
        call_count = 0

        def mock_fetch(self, symbol, **kwargs):
            nonlocal call_count
            call_count += 1
            if symbol == "FAIL":
                raise DataFetchError(f"获取 {symbol} 失败")
            return {"symbol": symbol, "name": "测试", "org_type": 1}

        with patch.object(XueqiuClient, 'fetch', mock_fetch):
            results = list(client.fetch_batch(["sh600585", "FAIL", "sz000001"]))
        assert len(results) == 2
        assert results[0]['symbol'] == 'sh600585'
        assert results[1]['symbol'] == 'sz000001'

    def test_fetch_all_returns_financial_data(self, client, mock_responses):
        """fetch_all() 返回 FinancialData 迭代器（向后兼容）"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                results = list(client.fetch_all(["sh600585"]))
        assert len(results) == 1
        assert isinstance(results[0], FinancialData)

    def test_fetch_batch_empty_list(self, client):
        """fetch_batch() 空列表返回空迭代器"""
        results = list(client.fetch_batch([]))
        assert results == []


# ===========================================================================
# TestXueqiuClientValidate - 数据验证
# ===========================================================================

class TestXueqiuClientValidate:
    """测试 validate() 数据验证方法"""

    def test_validate_valid_dict(self, client):
        """有效字典通过验证"""
        data = {
            "symbol": "sh600585",
            "name": "测试",
            "org_type": 1,
            "balance": {"report_type": "balance", "records": [], "org_type": 1},
            "income": None,
        }
        assert client.validate(data) is True

    def test_validate_empty_dict(self, client):
        """空字典验证失败"""
        assert client.validate({}) is False

    def test_validate_no_symbol(self, client):
        """缺少 symbol 的字典验证失败"""
        data = {"name": "测试", "org_type": 1, "balance": {"report_type": "balance"}}
        assert client.validate(data) is False

    def test_validate_no_reports(self, client):
        """所有报表为 None 的数据验证失败"""
        data = {
            "symbol": "sh600585",
            "name": "测试",
            "org_type": 1,
            "income": None,
            "balance": None,
            "cash_flow": None,
            "indicator": None,
            "business": None,
            "special": None,
        }
        assert client.validate(data) is False

    def test_validate_dataframe(self, client):
        """非空 DataFrame 通过验证"""
        df = pd.DataFrame({"a": [1, 2]})
        assert client.validate(df) is True

    def test_validate_empty_dataframe(self, client):
        """空 DataFrame 验证失败"""
        df = pd.DataFrame()
        assert client.validate(df) is False

    def test_validate_none(self, client):
        """None 验证失败"""
        assert client.validate(None) is False

    def test_validate_string(self, client):
        """字符串类型验证失败"""
        assert client.validate("some data") is False

    def test_validate_business_only(self, client):
        """仅 business 有数据时通过验证"""
        data = {
            "symbol": "sh600585",
            "name": "测试",
            "org_type": 1,
            "business": {"records": [], "org_type": 1},
        }
        assert client.validate(data) is True


# ===========================================================================
# TestXueqiuClientFetchWithValidate - fetch_with_validate 组合方法
# ===========================================================================

class TestXueqiuClientFetchWithValidate:
    """测试 fetch_with_validate() 组合方法"""

    def test_fetch_with_validate_returns_data_on_success(self, client, mock_responses):
        """获取成功且验证通过时返回数据"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch_with_validate("sh600585")
        assert result is not None
        assert isinstance(result, dict)
        assert result['symbol'] == 'sh600585'

    def test_fetch_with_validate_returns_none_on_fetch_error(self, client):
        """fetch 抛出 DataFetchError 时返回 None"""
        with patch.object(XueqiuClient, 'fetch', side_effect=DataFetchError("网络错误")):
            result = client.fetch_with_validate("sh600585")
        assert result is None

    def test_fetch_with_validate_returns_none_on_validation_failure(self, client):
        """验证失败时返回 None"""
        empty_data = {"symbol": "sh600585", "org_type": 1,
                      "income": None, "balance": None}
        with patch.object(XueqiuClient, 'fetch', return_value=empty_data):
            # 验证空数据不会通过 validate
            result = client.fetch_with_validate("sh600585")
        assert result is None


# ===========================================================================
# TestXueqiuClientStorage - 存储集成
# ===========================================================================

class TestXueqiuClientStorage:
    """测试 StorageManager 存储集成"""

    def test_with_storage_saves_data(self, client_with_storage, mock_responses):
        """有 storage 时 fetch() 自动保存数据"""
        client, mgr = client_with_storage
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch("sh600585")
        # 验证存储中有数据
        key = "xueqiu_sh600585_all_50"
        assert mgr.raw.exists(key)

    def test_storage_key_format(self, client_with_storage, mock_responses):
        """存储 key 格式正确"""
        client, mgr = client_with_storage
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                client.fetch("sh600585", period_type='Q4', count=10)
        key = "xueqiu_sh600585_Q4_10"
        assert mgr.raw.exists(key)

    def test_storage_saved_data_matches(self, client_with_storage, mock_responses):
        """存储的数据与 fetch 返回的数据一致"""
        client, mgr = client_with_storage
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                result = client.fetch("sh600585")
        key = "xueqiu_sh600585_all_50"
        loaded = mgr.raw.load(key)
        assert loaded is not None
        assert loaded['symbol'] == 'sh600585'
        assert loaded['name'] == '测试公司'

    def test_storage_metadata(self, client_with_storage, mock_responses):
        """存储的 metadata 包含 source、symbol 等信息"""
        client, mgr = client_with_storage
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                client.fetch("sh600585")
        key = "xueqiu_sh600585_all_50"
        meta = mgr.raw.get_meta(key)
        assert meta is not None
        assert meta.get('source') == 'xueqiu'
        assert meta.get('symbol') == 'sh600585'

    def test_storage_failure_does_not_raise(self, client_with_storage, mock_responses):
        """存储失败时不抛出异常（仅记录日志）"""
        client, mgr = client_with_storage
        # 让 save 方法抛出异常
        with patch.object(mgr.raw, 'save', side_effect=Exception("存储失败")):
            with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
                with patch.object(XueqiuClient, '_ensure_cookie'):
                    # 不应抛出异常
                    result = client.fetch("sh600585")
        assert result is not None

    def test_fetch_financial_no_storage(self, client, mock_responses):
        """fetch_financial() 不触发存储（即使有 storage）"""
        # client 没有 storage
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                with patch.object(XueqiuClient, '_save_to_storage') as mock_save:
                    client.fetch_financial("sh600585")
                    mock_save.assert_not_called()


# ===========================================================================
# TestXueqiuClientCookie - Cookie 管理
# ===========================================================================

class TestXueqiuClientCookie:
    """测试 Cookie 管理机制"""

    def test_ensure_cookie_called_on_request(self, client):
        """首次请求时调用 _ensure_cookie"""
        with patch.object(XueqiuClient, '_ensure_cookie') as mock_cookie:
            # 直接调用 _request 触发 _ensure_cookie
            with patch('requests.get') as mock_get:
                mock_resp = MagicMock()
                mock_resp.json.return_value = {'data': {}}
                mock_resp.raise_for_status.return_value = None
                mock_get.return_value = mock_resp
                try:
                    client._request("sh600585", "balance")
                except Exception:
                    pass  # 忽略后续错误，只验证 cookie 调用
                mock_cookie.assert_called()

    def test_reset_cookie(self, client):
        """reset_cookie() 清除 cookie 缓存"""
        client._cookie_ready = True
        client.reset_cookie()
        assert client._cookie_ready is False

    def test_cookie_not_reset_after_init(self, client):
        """初始化后 cookie 未就绪"""
        assert client._cookie_ready is False


# ===========================================================================
# TestXueqiuClientRegistry - 注册表集成
# ===========================================================================

class TestXueqiuClientRegistry:
    """测试 CollectorRegistry 集成"""

    def setup_method(self):
        """每个测试前确保 XueqiuClient 已注册"""
        if "xueqiu" not in CollectorRegistry.list():
            CollectorRegistry.register("xueqiu", XueqiuClient)

    def test_registered_in_registry(self):
        """XueqiuClient 已注册到 CollectorRegistry"""
        cls = CollectorRegistry.get("xueqiu")
        assert cls is XueqiuClient

    def test_create_from_registry(self):
        """通过 Registry 创建无存储的实例"""
        instance = CollectorRegistry.create("xueqiu")
        assert instance is not None
        assert isinstance(instance, XueqiuClient)
        assert instance._storage is None

    def test_create_with_storage_from_registry(self, tmp_path):
        """通过 Registry 创建带存储的实例"""
        mgr = StorageManager(str(tmp_path))
        instance = CollectorRegistry.create("xueqiu", storage=mgr)
        assert instance is not None
        assert instance._storage is mgr

    def test_registry_list_contains_xueqiu(self):
        """Registry 列表包含 'xueqiu'"""
        assert "xueqiu" in CollectorRegistry.list()


# ===========================================================================
# TestXueqiuClientRoundTrip - 序列化往返测试
# ===========================================================================

class TestXueqiuClientRoundTrip:
    """测试 to_dict()/from_dict() 序列化往返"""

    def test_financial_data_round_trip(self, client, mock_responses):
        """fetch_financial → to_dict → from_dict 往返一致"""
        with patch.object(XueqiuClient, '_request', _mock_request(mock_responses)):
            with patch.object(XueqiuClient, '_ensure_cookie'):
                original = client.fetch_financial("sh600585")

        # 转换为 dict 再转回
        data_dict = original.to_dict()
        restored = FinancialData.from_dict(data_dict)

        assert restored.symbol == original.symbol
        assert restored.name == original.name
        assert restored.org_type == original.org_type

        # 检查各报表
        for attr in ('income', 'balance', 'cash_flow', 'indicator', 'special'):
            orig = getattr(original, attr)
            rest = getattr(restored, attr)
            if orig is None:
                assert rest is None
            else:
                assert rest is not None
                assert rest.report_type == orig.report_type
                assert rest.org_type == orig.org_type
                assert rest.records == orig.records

        # business 单独检查
        if original.business:
            assert restored.business is not None
            assert restored.business.org_type == original.business.org_type
            assert restored.business.records == original.business.records

    def test_report_data_to_dict_and_back(self):
        """ReportData 的 to_dict/from_dict 往返"""
        original = ReportData(
            report_type='income',
            records=[{'field1': [100, 0.1], 'report_name': '2024年报'}],
            org_type=1,
        )
        restored = ReportData.from_dict(original.to_dict())
        assert restored.report_type == original.report_type
        assert restored.records == original.records
        assert restored.org_type == original.org_type

    def test_business_data_to_dict_and_back(self):
        """BusinessData 的 to_dict/from_dict 往返"""
        original = BusinessData(
            records=[{'report_name': '2024年报', 'class_list': []}],
            org_type=2,
        )
        restored = BusinessData.from_dict(original.to_dict())
        assert restored.records == original.records
        assert restored.org_type == original.org_type

    def test_empty_financial_data_round_trip(self):
        """仅有基本字段的 FinancialData 往返"""
        original = FinancialData(symbol="sh600585", name="测试", org_type=1)
        restored = FinancialData.from_dict(original.to_dict())
        assert restored.symbol == original.symbol
        assert restored.income is None
        assert restored.balance is None
        assert restored.business is None
