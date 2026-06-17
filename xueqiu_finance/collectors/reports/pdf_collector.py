"""PDF 报告采集器

将现有的 AnnualReportExtractor 适配到 ReportCollector 抽象基类接口，
用于从本地 PDF 文件直接提取数据。
"""
from pathlib import Path
from typing import Any, Dict, List, Optional

from xueqiu_finance.collectors.reports.base import ReportCollector
from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor
from xueqiu_finance.models.report import ReportDocument


class PdfReportCollector(ReportCollector):
    """PDF 报告采集器

    从本地 PDF 年报文件中提取表格和文本数据。
    适配器模式：将 AnnualReportExtractor 封装在 ReportCollector 接口下。

    Attributes:
        data_dir: 数据根目录，用于查找本地 PDF 文件
    """

    name = "pdf_report"
    supported_formats = ("pdf",)

    def __init__(self, data_dir: Optional[str] = None) -> None:
        """初始化

        Args:
            data_dir: 数据根目录，默认为 'data'
        """
        super().__init__()
        self.data_dir = Path(data_dir) if data_dir else Path('data')

    def get_report_list(self, symbol: str,
                        report_type: str = "annual") -> List[Dict[str, Any]]:
        """获取本地可用的 PDF 报告列表

        扫描 data/raw/companies/{symbol}/reports/pdf/ 目录下的 PDF 文件。

        Args:
            symbol: 股票代码
            report_type: 报告类型

        Returns:
            报告信息字典列表
        """
        stock_id = symbol.lstrip('shszSHSZ')
        pdf_dir = self.data_dir / 'raw' / 'companies' / stock_id / 'reports' / 'pdf'

        if not pdf_dir.exists():
            return []

        result = []
        for pdf_file in sorted(pdf_dir.glob('*.pdf')):
            # 从文件名解析年份
            filename = pdf_file.stem
            year = self._parse_year_from_filename(filename)
            if year:
                result.append({
                    'year': year,
                    'title': f'{year}年年度报告',
                    'file_path': str(pdf_file),
                    'format': 'pdf',
                    'source': 'local',
                })

        return sorted(result, key=lambda x: x.get('year', 0), reverse=True)

    def fetch_report(self, report_info: Dict[str, Any]) -> ReportDocument:
        """获取本地 PDF 报告

        Args:
            report_info: 来自 get_report_list 的字典

        Returns:
            ReportDocument 实例
        """
        file_path = report_info.get('file_path', '')
        year = report_info.get('year', 0)

        return ReportDocument(
            symbol=report_info.get('symbol', ''),
            year=year,
            title=report_info.get('title', f'{year}年年度报告'),
            report_type='annual',
            source='local',
            format='pdf',
            file_path=Path(file_path) if file_path else None,
            metadata=report_info,
        )

    def extract_tables(self, doc: ReportDocument,
                       keywords: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """从 PDF 报告中提取表格

        Args:
            doc: 报告文档（file_path 必须指向有效的 PDF 文件）
            keywords: 表格关键词，用于定位相关页面

        Returns:
            表格字典列表
        """
        if not doc.is_local():
            return []

        tables = []
        with AnnualReportExtractor(str(doc.file_path)) as extractor:
            if keywords:
                # 按关键词搜索页面并智能提取（含word坐标法回退）
                pages = extractor.find_table_pages(keywords, match_all=False)
                if pages:
                    dfs = extractor.extract_tables_smart(pages)
                    for i, df in enumerate(dfs):
                        # 找到表格所在页码
                        page_num = pages[0] if pages else 0
                        tables.append({
                            'title': f'第{page_num}页-表格{i+1}',
                            'headers': list(df.columns),
                            'rows': df.values.tolist(),
                            'page': page_num,
                        })
            else:
                # 提取主营业务表格
                main_tables = extractor.extract_main_business_tables()
                for i, df in enumerate(main_tables):
                    tables.append({
                        'title': f'主营业务表格{i+1}',
                        'headers': list(df.columns),
                        'rows': df.values.tolist(),
                    })

        return tables

    def extract_text(self, doc: ReportDocument,
                     section: Optional[str] = None) -> str:
        """从 PDF 报告中提取文本

        Args:
            doc: 报告文档
            section: 章节关键词，如 '管理层讨论'、'风险因素'

        Returns:
            文本内容
        """
        if not doc.is_local():
            return ''

        import pdfplumber

        with pdfplumber.open(str(doc.file_path)) as pdf:
            if section:
                # 按关键词搜索页面并提取文本
                pages = self._find_text_pages(pdf, [section])
                texts = []
                for page_num in pages:
                    if 1 <= page_num <= len(pdf.pages):
                        page = pdf.pages[page_num - 1]
                        text = page.extract_text() or ''
                        if text.strip():
                            texts.append(text.strip())
                return '\n\n'.join(texts)
            else:
                # 返回全文
                texts = []
                for page in pdf.pages:
                    text = page.extract_text() or ''
                    if text.strip():
                        texts.append(text.strip())
                return '\n\n'.join(texts)

    @staticmethod
    def _find_text_pages(pdf, keywords: List[str]) -> List[int]:
        """在 PDF 中搜索包含关键词的页面

        Args:
            pdf: pdfplumber 打开的 PDF 对象
            keywords: 关键词列表

        Returns:
            匹配的页码列表（1-based）
        """
        matched = []
        for i, page in enumerate(pdf.pages):
            text = page.extract_text() or ''
            if any(kw in text for kw in keywords):
                matched.append(i + 1)
        return matched

    @staticmethod
    def _parse_year_from_filename(filename: str) -> Optional[int]:
        """从文件名中解析年份

        支持格式：600585_2024_年报, 2024_annual, 2024年报 等

        Args:
            filename: 文件名（不含扩展名）

        Returns:
            年份整数，无法解析返回 None
        """
        import re
        # 查找所有4位数字，取最后一个在合理范围内的（避免股票代码误匹配）
        matches = re.findall(r'(\d{4})', filename)
        for match in reversed(matches):
            year = int(match)
            if 1990 <= year <= 2100:
                return year
        return None
