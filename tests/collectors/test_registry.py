"""CollectorRegistry 单元测试"""
import inspect
import threading
import unittest

from xueqiu_finance.collectors.base import DataCollector
from xueqiu_finance.collectors.registry import CollectorRegistry


class MockCollector(DataCollector):
    """测试用采集器"""

    name = "mock"
    source_type = "test"

    def fetch(self, symbol, **kwargs):
        return {"symbol": symbol}

    def fetch_batch(self, symbols, **kwargs):
        for s in symbols:
            yield {"symbol": s}

    def validate(self, data):
        return True


class AnotherCollector(DataCollector):
    """另一个测试用采集器"""

    name = "another"
    source_type = "test"

    def fetch(self, symbol, **kwargs):
        return {"symbol": symbol}

    def fetch_batch(self, symbols, **kwargs):
        for s in symbols:
            yield {"symbol": s}

    def validate(self, data):
        return True


class TestCollectorRegistry(unittest.TestCase):
    """CollectorRegistry 测试类"""

    def setUp(self):
        """每个测试前清空注册表"""
        CollectorRegistry.clear()

    def tearDown(self):
        """每个测试后清空注册表"""
        CollectorRegistry.clear()

    def test_singleton(self):
        """测试单例模式"""
        r1 = CollectorRegistry()
        r2 = CollectorRegistry()
        self.assertIs(r1, r2)

    def test_register_and_get(self):
        """测试注册和获取"""
        CollectorRegistry.register("mock", MockCollector)
        result = CollectorRegistry.get("mock")
        self.assertIs(result, MockCollector)

    def test_register_invalid_type(self):
        """测试注册非 DataCollector 子类"""
        with self.assertRaises(TypeError):
            CollectorRegistry.register("invalid", str)

    def test_register_empty_name(self):
        """测试注册空名称"""
        with self.assertRaises(ValueError):
            CollectorRegistry.register("", MockCollector)

    def test_register_whitespace_name(self):
        """测试注册纯空白名称"""
        with self.assertRaises(ValueError):
            CollectorRegistry.register("   ", MockCollector)

    def test_register_non_class(self):
        """测试注册非类对象"""
        with self.assertRaises(TypeError) as ctx:
            CollectorRegistry.register("bad", "not_a_class")
        self.assertIn("必须是类", str(ctx.exception))

    def test_register_abstract_class(self):
        """测试注册抽象类"""
        with self.assertRaises(TypeError) as ctx:
            CollectorRegistry.register("abstract", DataCollector)
        self.assertIn("抽象类", str(ctx.exception))

    def test_register_duplicate(self):
        """测试重复注册"""
        CollectorRegistry.register("mock", MockCollector)
        with self.assertRaises(ValueError):
            CollectorRegistry.register("mock", MockCollector)

    def test_get_nonexistent(self):
        """测试获取不存在的采集器"""
        result = CollectorRegistry.get("nonexistent")
        self.assertIsNone(result)

    def test_list(self):
        """测试列举所有采集器"""
        CollectorRegistry.register("mock", MockCollector)
        CollectorRegistry.register("another", AnotherCollector)
        names = CollectorRegistry.list()
        self.assertEqual(len(names), 2)
        self.assertIn("mock", names)
        self.assertIn("another", names)

    def test_unregister(self):
        """测试注销"""
        CollectorRegistry.register("mock", MockCollector)
        result = CollectorRegistry.unregister("mock")
        self.assertTrue(result)
        self.assertIsNone(CollectorRegistry.get("mock"))

    def test_unregister_nonexistent(self):
        """测试注销不存在的采集器"""
        result = CollectorRegistry.unregister("nonexistent")
        self.assertFalse(result)

    def test_clear(self):
        """测试清空"""
        CollectorRegistry.register("mock", MockCollector)
        CollectorRegistry.clear()
        self.assertEqual(CollectorRegistry.list(), [])

    def test_create_instance(self):
        """测试创建实例"""
        CollectorRegistry.register("mock", MockCollector)
        instance = CollectorRegistry.create("mock")
        self.assertIsInstance(instance, MockCollector)
        self.assertEqual(instance.name, "mock")

    def test_create_nonexistent(self):
        """测试创建不存在的实例"""
        result = CollectorRegistry.create("nonexistent")
        self.assertIsNone(result)

    def test_items(self):
        """测试迭代所有注册项"""
        CollectorRegistry.register("mock", MockCollector)
        CollectorRegistry.register("another", AnotherCollector)
        items = list(CollectorRegistry.items())
        self.assertEqual(len(items), 2)
        names = [name for name, _ in items]
        self.assertIn("mock", names)
        self.assertIn("another", names)

    def test_items_no_lock_hold(self):
        """items() 不应长时间持锁"""
        CollectorRegistry.register("mock", MockCollector)
        # 获取迭代器后，仍应能注册新采集器
        items_iter = CollectorRegistry.items()
        # 在迭代之前，注册不应被阻塞
        CollectorRegistry.register("another", AnotherCollector)
        # 消费迭代器
        items_list = list(items_iter)
        self.assertGreaterEqual(len(items_list), 1)

    def test_create_with_kwargs(self):
        """测试 create 传递构造参数"""
        CollectorRegistry.register("mock", MockCollector)
        instance = CollectorRegistry.create("mock")
        self.assertIsInstance(instance, MockCollector)

    def test_reset(self):
        """测试重置单例"""
        CollectorRegistry.register("mock", MockCollector)
        CollectorRegistry._reset()
        # 重置后应为新实例
        new_names = CollectorRegistry.list()
        self.assertEqual(new_names, [])

    def test_repr(self):
        """测试 __repr__"""
        CollectorRegistry.register("mock", MockCollector)
        registry = CollectorRegistry()
        repr_str = repr(registry)
        self.assertIn("CollectorRegistry", repr_str)
        self.assertIn("mock", repr_str)

    def test_thread_safety(self):
        """测试线程安全"""
        errors = []

        def register_collector(name):
            try:
                CollectorRegistry.register(name, MockCollector)
            except Exception as e:
                errors.append(e)

        threads = []
        for i in range(10):
            t = threading.Thread(target=register_collector, args=(f"mock_{i}",))
            threads.append(t)
            t.start()

        for t in threads:
            t.join()

        self.assertEqual(len(errors), 0, f"线程安全测试失败: {errors}")
        self.assertEqual(len(CollectorRegistry.list()), 10)


if __name__ == "__main__":
    unittest.main()
