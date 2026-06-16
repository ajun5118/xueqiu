"""公司报告采集模块

提供从PDF和网页版年报中提取数据的功能。
"""

from .base import ReportCollector
from .sina_collector import SinaReportCollector
from .pdf_collector import PdfReportCollector
from .cache import ReportCache
from .web_extractor import SinaBulletinFetcher, SinaReportAnalyzer, TableExtractor
from .pdf_extractor import AnnualReportExtractor
from .mdna_extractor import MDnAExtractor

__all__ = [
    'ReportCollector',
    'SinaReportCollector',
    'PdfReportCollector',
    'ReportCache',
    'SinaBulletinFetcher',
    'SinaReportAnalyzer',
    'TableExtractor',
    'AnnualReportExtractor',
    'MDnAExtractor',
]
