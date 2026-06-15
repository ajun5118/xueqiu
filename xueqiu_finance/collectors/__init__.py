"""数据采集层

提供多数据源采集的统一入口。
"""

from .xueqiu import XueqiuClient
from .reports.sina_bulletin import SinaBulletinFetcher
from .reports.web_extractor import SinaReportAnalyzer, TableExtractor
from .reports.pdf_extractor import AnnualReportExtractor
from .reports.mdna_extractor import MDnAExtractor

try:
    from .eastmoney import EastMoneyClient
except ImportError:
    EastMoneyClient = None  # type: ignore

__all__ = [
    'XueqiuClient',
    'SinaBulletinFetcher',
    'SinaReportAnalyzer',
    'TableExtractor',
    'AnnualReportExtractor',
    'MDnAExtractor',
    'EastMoneyClient',
]
