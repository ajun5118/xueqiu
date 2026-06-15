"""雪球 API 客户端（已弃用）

.. deprecated::
    请使用 :mod:`xueqiu_finance.collectors.xueqiu` 替代。
    本模块仅为向后兼容保留，将在未来版本中移除。
"""
import warnings


def __getattr__(name):
    """延迟触发弃用警告，仅在访问模块属性时触发"""
    if name == "XueqiuClient":
        warnings.warn(
            "xueqiu_finance.client 已弃用，请使用 xueqiu_finance.collectors.xueqiu",
            DeprecationWarning,
            stacklevel=2,
        )
        from xueqiu_finance.collectors.xueqiu import XueqiuClient
        return XueqiuClient
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
