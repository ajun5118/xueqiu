"""财务数据分析工具

xueqiu_finance - 多数据源A股上市公司财务数据获取与分析工具。

本包采用模块化架构：
  - collectors: 数据采集层（雪球、东方财富、新浪财经等）
  - storage: 数据存储层
  - processing: 数据处理层
  - analysis: 分析引擎层
  - reports: 报告生成层
  - api: 数据接口层
  - config: 配置管理
  - models: 数据模型
  - utils: 通用工具
  - skills: Claude Code Skills
"""

# 根包导出（兼容旧版API，逐步迁移到新架构）
from .collectors.base import DataCollector, DataFetchError, RawData
from .collectors.registry import CollectorRegistry
from .storage.base import DataStore, StorageError
from .storage.file_store import FileStore
from .storage.manager import StorageManager
from .collectors.xueqiu import XueqiuClient
from .models.financial import FinancialData, ReportData, BusinessData
from .config.mappings import Mappings
from .config.settings import get_data_dir, ORG_TYPE_NAMES, ORG_TYPE_DISPLAY
from .analysis.indicators_calculator import IndicatorCalculator
from .analysis.indicators_config import IndicatorConfig
from .analysis.mdna_config import MDnAConfig
from .collectors.reports.web_extractor import SinaReportAnalyzer, SinaBulletinFetcher, TableExtractor
from .collectors.reports.pdf_extractor import AnnualReportExtractor
from .collectors.reports.mdna_extractor import MDnAExtractor
from .collectors.sina import SinaCollector
from .reports.company import CompanyReport
from .reports.data_collector import CompanyDataAggregator, CompanyReportData
from .reports.dividend_fetcher import DividendFetcher
from .reports.industry_peers import IndustryPeers
from .collectors.eastmoney import EastMoneyClient

__version__ = '2.10.0'
__all__ = [
    # 抽象基类
    'DataCollector',
    'DataFetchError',
    'RawData',
    'CollectorRegistry',
    'DataStore',
    'StorageError',
    'FileStore',
    'StorageManager',
    # 采集器
    'XueqiuClient',
    'EastMoneyClient',
    'SinaCollector',
    # 数据模型
    'FinancialData',
    'ReportData',
    'BusinessData',
    # 配置
    'Mappings',
    'get_data_dir',
    'ORG_TYPE_NAMES',
    'ORG_TYPE_DISPLAY',
    # 分析
    'IndicatorCalculator',
    'IndicatorConfig',
    'MDnAConfig',
    # 报告采集
    'SinaBulletinFetcher',
    'SinaReportAnalyzer',
    'TableExtractor',
    'AnnualReportExtractor',
    'MDnAExtractor',
    # 报告生成
    'CompanyReport',
    'CompanyDataAggregator',
    'CompanyReportData',
    'DividendFetcher',
    'IndustryPeers',
]
