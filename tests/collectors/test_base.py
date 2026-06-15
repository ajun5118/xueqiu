"""DataCollector 抽象基类单元测试"""
import unittest

from xueqiu_finance.collectors.base import DataCollector, DataFetchError, RawData


class ValidCollector(DataCollector):
    """测试用合法采集器"""

    name = "valid"
    source_type = "test"

    def fetch(self, symbol, **kwargs):
        return {"symbol": symbol}

    def fetch_batch(self, symbols, **kwargs):
        for s in symbols:
            yield {"symbol": s}

    def validate(self, data):
        return data is not None and bool(data)


class MissingNameCollector(DataCollector):
    """缺少 name 属性的采集器"""

    name = ""  # 空名称
    source_type = "test"

    def fetch(self, symbol, **kwargs):
        pass

    def fetch_batch(self, symbols, **kwargs):
        pass

    def validate(self, data):
        return False


class MissingSourceTypeCollector(DataCollector):
    """缺少 source_type 属性的采集器"""

    name = "test"
    source_type = ""  # 空类型

    def fetch(self, symbol, **kwargs):
        pass

    def fetch_batch(self, symbols, **kwargs):
        pass

    def validate(self, data):
        return False


class BlankNameCollector(DataCollector):
    """纯空白名称的采集器"""

    name = "   "  # 纯空白
    source_type = "test"

    def fetch(self, symbol, **kwargs):
        pass

    def fetch_batch(self, symbols, **kwargs):
        pass

    def validate(self, data):
        return False


class ErrorCollector(DataCollector):
    """测试用错误采集器"""

    name = "error"
    source_type = "test"

    def fetch(self, symbol, **kwargs):
        raise DataFetchError(f"获取 {symbol} 数据失败")

    def fetch_batch(self, symbols, **kwargs):
        for s in symbols:
            try:
                yield self.fetch(s, **kwargs)
            except DataFetchError:
                continue  # 单条失败时跳过

    def validate(self, data):
        return False


class TestDataCollectorAbstract(unittest.TestCase):
    """DataCollector 抽象基类测试"""

    def test_cannot_instantiate_directly(self):
        """不能直接实例化抽象类"""
        with self.assertRaises(TypeError):
            DataCollector()

    def test_subclass_must_implement_all_methods(self):
        """子类必须实现所有抽象方法"""
        # ValidCollector 可以实例化
        collector = ValidCollector()
        self.assertIsInstance(collector, DataCollector)

    def test_init_subclass_rejects_empty_name(self):
        """__init_subclass__ 拒绝空 name"""
        with self.assertRaises(TypeError):
            MissingNameCollector()

    def test_init_subclass_rejects_empty_source_type(self):
        """__init_subclass__ 拒绝空 source_type"""
        with self.assertRaises(TypeError):
            MissingSourceTypeCollector()

    def test_init_subclass_rejects_blank_name(self):
        """__init_subclass__ 拒绝纯空白 name"""
        with self.assertRaises(TypeError):
            BlankNameCollector()


class TestDataFetchError(unittest.TestCase):
    """DataFetchError 异常测试"""

    def test_data_fetch_error_is_exception(self):
        """DataFetchError 是 Exception 的子类"""
        self.assertTrue(issubclass(DataFetchError, Exception))

    def test_data_fetch_error_message(self):
        """DataFetchError 保留错误信息"""
        error = DataFetchError("test error")
        self.assertEqual(str(error), "test error")


class TestFetchWithValidate(unittest.TestCase):
    """fetch_with_validate 方法测试"""

    def setUp(self):
        self.collector = ValidCollector()

    def test_fetch_with_validate_success(self):
        """获取并验证成功"""
        result = self.collector.fetch_with_validate("600585")
        self.assertIsNotNone(result)
        self.assertEqual(result["symbol"], "600585")

    def test_fetch_with_validate_on_fetch_error(self):
        """DataFetchError 时返回 None"""
        error_collector = ErrorCollector()
        result = error_collector.fetch_with_validate("600585")
        self.assertIsNone(result)

    def test_fetch_with_validate_on_validate_failure(self):
        """验证失败时返回 None"""
        # 创建一个 fetch 成功但 validate 失败的采集器
        class FailValidateCollector(DataCollector):
            name = "fail_validate"
            source_type = "test"

            def fetch(self, symbol, **kwargs):
                return {"symbol": symbol}

            def fetch_batch(self, symbols, **kwargs):
                for s in symbols:
                    yield self.fetch(s, **kwargs)

            def validate(self, data):
                return False  # 始终验证失败

        collector = FailValidateCollector()
        result = collector.fetch_with_validate("600585")
        self.assertIsNone(result)


class TestGetInfo(unittest.TestCase):
    """get_info 方法测试"""

    def test_get_info_returns_class_name(self):
        """get_info 返回 class_name 而非 class"""
        collector = ValidCollector()
        info = collector.get_info()
        self.assertIn("class_name", info)
        self.assertNotIn("class", info)
        self.assertEqual(info["class_name"], "ValidCollector")

    def test_get_info_returns_name_and_source_type(self):
        """get_info 返回 name 和 source_type"""
        collector = ValidCollector()
        info = collector.get_info()
        self.assertEqual(info["name"], "valid")
        self.assertEqual(info["source_type"], "test")


class TestRepr(unittest.TestCase):
    """__repr__ 测试"""

    def test_repr_format(self):
        """__repr__ 格式正确"""
        collector = ValidCollector()
        repr_str = repr(collector)
        self.assertIn("ValidCollector", repr_str)
        self.assertIn("valid", repr_str)
        self.assertIn("test", repr_str)


if __name__ == "__main__":
    unittest.main()
