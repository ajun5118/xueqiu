"""数据采集层

提供多数据源采集的统一入口。
"""

from .base import DataCollector, DataFetchError, RawData
from .registry import CollectorRegistry
from .xueqiu import XueqiuClient
from .eastmoney import EastMoneyClient
from .sina import SinaCollector
from .reports.web_extractor import SinaBulletinFetcher, SinaReportAnalyzer, TableExtractor
from .reports.pdf_extractor import AnnualReportExtractor
from .reports.mdna_extractor import MDnAExtractor

# 自动注册 XueqiuClient 到采集器注册表
if "xueqiu" not in CollectorRegistry.list():
    CollectorRegistry.register("xueqiu", XueqiuClient)
# EastMoneyClient 在 eastmoney/__init__.py 中自动注册
# SinaCollector 自动注册
if "sina" not in CollectorRegistry.list():
    CollectorRegistry.register("sina", SinaCollector)

__all__ = [
    'DataCollector',
    'DataFetchError',
    'RawData',
    'CollectorRegistry',
    'XueqiuClient',
    'EastMoneyClient',
    'SinaCollector',
    'SinaBulletinFetcher',
    'SinaReportAnalyzer',
    'TableExtractor',
    'AnnualReportExtractor',
    'MDnAExtractor',
]
