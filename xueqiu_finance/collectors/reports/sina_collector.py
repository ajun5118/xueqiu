"""新浪财经报告采集器

将现有的 SinaBulletinFetcher、SinaReportAnalyzer 和 MDnAExtractor
适配到 ReportCollector 抽象基类接口。
"""
import re
from typing import Any, Dict, List, Optional

from xueqiu_finance.collectors.reports.base import ReportCollector
from xueqiu_finance.collectors.reports.web_extractor import (
    SinaBulletinFetcher,
    SinaReportAnalyzer,
)
from xueqiu_finance.collectors.reports.mdna_extractor import MDnAExtractor
from xueqiu_finance.models.report import ReportDocument


class SinaReportCollector(ReportCollector):
    """新浪财经报告采集器

    通过新浪财经平台获取公司年报列表，并从网页版或 PDF 版年报中
    提取表格和文本数据。

    适配器模式：将现有的 SinaBulletinFetcher、SinaReportAnalyzer
    和 MDnAExtractor 封装在 ReportCollector 接口下。

    Attributes:
        use_cache: 是否使用文件缓存
        cache_dir: 缓存目录路径
        industry: 行业标识（如 'cement'），用于关键词匹配
    """

    name = "sina_report"
    supported_formats = ("html", "pdf")

    def __init__(self, use_cache: bool = True,
                 cache_dir: Optional[str] = None,
                 industry: Optional[str] = None) -> None:
        """初始化

        Args:
            use_cache: 是否使用文件缓存
            cache_dir: 缓存目录路径
            industry: 行业标识
        """
        super().__init__()
        self.use_cache = use_cache
        self.cache_dir = cache_dir
        self.industry = industry
        self._fetcher: Optional[SinaBulletinFetcher] = None
        self._analyzer: Optional[SinaReportAnalyzer] = None
        self._mdna_extractor: Optional[MDnAExtractor] = None

    @property
    def fetcher(self) -> SinaBulletinFetcher:
        """懒加载 SinaBulletinFetcher"""
        if self._fetcher is None:
            self._fetcher = SinaBulletinFetcher(
                use_cache=self.use_cache,
                cache_dir=self.cache_dir,
            )
        return self._fetcher

    @property
    def analyzer(self) -> SinaReportAnalyzer:
        """懒加载 SinaReportAnalyzer"""
        if self._analyzer is None:
            self._analyzer = SinaReportAnalyzer(
                industry=self.industry or 'default',
            )
        return self._analyzer

    @property
    def mdna_extractor(self) -> MDnAExtractor:
        """懒加载 MDnAExtractor"""
        if self._mdna_extractor is None:
            self._mdna_extractor = MDnAExtractor()
        return self._mdna_extractor

    def get_report_list(self, symbol: str,
                        report_type: str = "annual") -> List[Dict[str, Any]]:
        """获取新浪财经可用的年报列表

        Args:
            symbol: 股票代码（纯数字，如 '600585'）
            report_type: 报告类型

        Returns:
            报告信息字典列表
        """
        stock_id = re.sub(r'[^0-9]', '', symbol)
        # 新浪 API 使用 page_type 参数
        page_type = 'ndbg' if report_type == 'annual' else 'yjbg'
        announcements = self.fetcher.get_announcement_list(
            stock_id, report_type=page_type
        )

        result = []
        for ann in announcements:
            result.append({
                'year': ann.year,
                'title': ann.title,
                'ann_id': ann.ann_id,
                'url': ann.pdf_url,
                'format': 'html',  # 新浪默认提供网页版
                'stock_id': ann.stock_id,
            })
        return result

    def fetch_report(self, report_info: Dict[str, Any]) -> ReportDocument:
        """获取单份报告

        Args:
            report_info: 来自 get_report_list 的字典

        Returns:
            ReportDocument 实例
        """
        ann_id = report_info.get('ann_id', '')
        stock_id = report_info.get('stock_id', '')

        # 获取网页版内容
        html_content = self.fetcher.fetch_page(ann_id)

        # 获取 PDF URL
        pdf_url = self.fetcher.get_pdf_url(ann_id) if ann_id else None

        return ReportDocument(
            symbol=report_info.get('symbol', f'sh{stock_id}' if stock_id.startswith('6') else f'sz{stock_id}'),
            year=report_info.get('year', 0),
            title=report_info.get('title', ''),
            report_type='annual',
            source='sina',
            format='html',
            url=pdf_url,
            ann_id=ann_id,
            metadata={
                'html_content': html_content,
                'stock_id': stock_id,
            },
        )

    def extract_tables(self, doc: ReportDocument,
                       keywords: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """从新浪年报中提取表格

        Args:
            doc: 报告文档
            keywords: 表格关键词过滤

        Returns:
            表格字典列表
        """
        ann_id = doc.ann_id
        if not ann_id:
            return []

        data = self.analyzer.extract_from_announcement(ann_id)

        # 收集所有表格
        all_tables = []
        for key in ('product_sales', 'product_revenue', 'cost_analysis'):
            table_data = data.get(key)
            if table_data:
                if isinstance(table_data, dict):
                    all_tables.append({
                        'title': key,
                        'type': key,
                        'data': table_data,
                    })
                elif isinstance(table_data, list):
                    for item in table_data:
                        if isinstance(item, dict):
                            all_tables.append({
                                'title': item.get('title', key),
                                'type': key,
                                'headers': item.get('headers', []),
                                'rows': item.get('rows', []),
                            })

        # 按关键词过滤
        if keywords:
            filtered = []
            for table in all_tables:
                title = table.get('title', '').lower()
                if any(kw.lower() in title for kw in keywords):
                    filtered.append(table)
            return filtered

        return all_tables

    def extract_text(self, doc: ReportDocument,
                     section: Optional[str] = None) -> str:
        """从新浪年报中提取文本（MD&A 章节）

        Args:
            doc: 报告文档
            section: 章节名称，None 则返回全部 MD&A 文本

        Returns:
            文本内容
        """
        ann_id = doc.ann_id
        if not ann_id:
            return ''

        result = self.mdna_extractor.extract(ann_id, industry=self.industry)
        if result.get('error'):
            return ''

        data = result.get('data', {})
        if not data:
            return ''

        if section:
            section_data = data.get(section, {})
            return section_data.get('text', '') if isinstance(section_data, dict) else str(section_data)

        # 返回全部 MD&A 文本
        all_text = []
        for name, content in data.items():
            if isinstance(content, dict):
                text = content.get('text', '')
                if text:
                    all_text.append(f'## {name}\n{text}')
            elif isinstance(content, str):
                all_text.append(f'## {name}\n{content}')

        return '\n\n'.join(all_text)
