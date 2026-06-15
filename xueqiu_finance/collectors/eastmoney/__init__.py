"""东方财富数据获取模块

提供A股上市公司多维度数据获取：
- 财务报表（利润表、资产负债表、现金流量表）
- 财务指标（ROE、毛利率、净利率等）
- 实时行情与K线历史
- 股东数据（十大股东、股东户数、机构持仓）
- 分红送转
- 行业板块与成分股
"""

from xueqiu_finance.collectors.registry import CollectorRegistry
from .client import EastMoneyClient
from .models import (
    FinancialReport, IndicatorData, QuoteData,
    KlineData, ShareholderData, DividendData,
)

# 自动注册 EastMoneyClient 到采集器注册表
if "eastmoney" not in CollectorRegistry.list():
    CollectorRegistry.register("eastmoney", EastMoneyClient)

__all__ = [
    'EastMoneyClient',
    'FinancialReport',
    'IndicatorData',
    'QuoteData',
    'KlineData',
    'ShareholderData',
    'DividendData',
]
