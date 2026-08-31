"""报告生成层

提供公司财务分析相关的可复用模块。模板报告管线（company/data_collector/ReportFormatter）
已于 2026-08-31 退役并移送备份（_archive/dead_pipeline_2026-08-31/），此处仅保留活模块。
"""

from .dividend_fetcher import DividendFetcher
from .industry_peers import IndustryPeers

__all__ = [
    'DividendFetcher',
    'IndustryPeers',
]