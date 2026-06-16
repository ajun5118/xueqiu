"""报告生成层

提供公司财务分析报告的生成和格式化功能。
"""

from .company import CompanyReport
from .data_collector import CompanyDataAggregator, CompanyReportData
from .dividend_fetcher import DividendFetcher
from .industry_peers import IndustryPeers
from .formatter import ReportFormatter

# 向后兼容别名（DataCollector 名称已迁移为 CompanyDataAggregator 以避免与 collectors/base.py 冲突）
DataCollector = CompanyDataAggregator

__all__ = [
    'CompanyReport',
    'CompanyDataAggregator',
    'DataCollector',  # 向后兼容别名
    'CompanyReportData',
    'DividendFetcher',
    'IndustryPeers',
    'ReportFormatter',
]
