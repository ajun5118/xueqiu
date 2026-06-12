"""报告生成模块

提供公司财务分析报告的生成功能。
"""

from xueqiu_finance.report.generator import CompanyReport
from xueqiu_finance.report.data_collector import DataCollector, CompanyReportData
from xueqiu_finance.report.dividend_fetcher import DividendFetcher
from xueqiu_finance.report.industry_peers import IndustryPeers

__all__ = ['CompanyReport', 'DataCollector', 'CompanyReportData',
           'DividendFetcher', 'IndustryPeers']
