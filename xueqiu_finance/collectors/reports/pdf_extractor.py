"""PDF 年报表格提取模块（向后兼容门面）

所有实现已拆分到子模块：
- pdf_extractor_base.py: 通用 PdfExtractor 基类
- pdf_annual_report.py: AnnualReportExtractor（年报特化）
- pdf_table_plumber.py: pdfplumber 表格提取 + 后处理纯函数
- pdf_table_words.py: word 坐标法提取 + 纯函数
- pdf_table_parser.py: TableDataParser 独立类

本文件仅做重导出，保持向后兼容。
"""

import re

from .pdf_annual_report import AnnualReportExtractor
from .pdf_extractor_base import PdfExtractor
from .pdf_table_parser import TableDataParser

from xueqiu_finance.config.pdf_config import PDFExtractionConfig

# 向后兼容别名（已废弃，请使用 PDFExtractionConfig）
# 注意: 这些在导入时求值，clear_cache() 后不会更新
HEADER_KEYWORDS = PDFExtractionConfig.get_header_keywords()
SUB_TABLE_KEYWORDS = PDFExtractionConfig.get_sub_table_keywords()
FINANCIAL_STATEMENT_KEYWORDS = PDFExtractionConfig.get_financial_statement_keywords()
PERCENTAGE_POINT_RE = re.compile(PDFExtractionConfig.get_percentage_point_pattern())
