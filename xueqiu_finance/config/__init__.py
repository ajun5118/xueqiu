"""配置管理模块

提供全局配置、字段映射、指标配置、PDF提取配置等功能。
"""

from .settings import (
    API_URLS, HEADERS, ORG_TYPE_NAMES, ORG_TYPE_DISPLAY,
    DATA_TYPES, REQUEST_DELAY, get_data_dir,
)
from .mappings import Mappings
from .pdf_config import PDFExtractionConfig

__all__ = [
    'API_URLS',
    'HEADERS',
    'ORG_TYPE_NAMES',
    'ORG_TYPE_DISPLAY',
    'DATA_TYPES',
    'REQUEST_DELAY',
    'get_data_dir',
    'Mappings',
    'PDFExtractionConfig',
]
