"""报告生成层

提供公司财务分析报告的生成和格式化功能。
"""

from .company import CompanyReport
from .data_collector import DataCollector, CompanyReportData
from .dividend_fetcher import DividendFetcher
from .industry_peers import IndustryPeers
from .formatter import ReportFormatter

__all__ = [
    'CompanyReport',
    'DataCollector',
    'CompanyReportData',
    'DividendFetcher',
    'IndustryPeers',
    'ReportFormatter',
]
