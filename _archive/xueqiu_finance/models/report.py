"""报告数据模型

定义公司报告文档（ReportDocument）和提取后的报告数据（ExtractedReport）的数据模型。
这两个模型是公司报告采集和提取流程的核心数据结构。
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd


@dataclass
class ReportDocument:
    """报告文档模型

    表示一份公司报告文档（年报、招股说明书等），独立于其来源或格式。

    Attributes:
        symbol: 股票代码（如 'sh600585'）
        year: 报告年份
        title: 报告标题
        report_type: 报告类型 ('annual' | 'semiannual' | 'prospectus')
        source: 数据来源 ('sina' | 'juchao' | 'local')
        format: 文档格式 ('pdf' | 'html')
        file_path: 本地文件路径，None 表示尚未下载
        url: 原始 URL
        ann_id: 新浪公告 ID（source='sina' 时使用）
        metadata: 额外元数据
    """
    symbol: str
    year: int
    title: str
    report_type: str = 'annual'
    source: str = 'sina'
    format: str = 'html'
    file_path: Optional[Path] = None
    url: Optional[str] = None
    ann_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def is_local(self) -> bool:
        """检查报告文件是否已下载到本地

        Returns:
            True 如果 file_path 存在且文件存在
        """
        return self.file_path is not None and self.file_path.exists()

    def get_extractor(self) -> Any:
        """获取与文档格式对应的提取器

        Returns:
            PDF 格式返回 AnnualReportExtractor 实例，
            HTML 格式返回 MDnAExtractor 实例

        Raises:
            ValueError: 不支持的格式
        """
        if self.format == 'pdf':
            from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor
            if self.file_path is None:
                raise ValueError("PDF 格式需要 file_path")
            return AnnualReportExtractor(str(self.file_path))
        elif self.format == 'html':
            from xueqiu_finance.collectors.reports.mdna_extractor import MDnAExtractor
            return MDnAExtractor()
        else:
            raise ValueError(f"不支持的报告格式: {self.format}")

    def to_dict(self) -> Dict[str, Any]:
        """序列化为字典

        Returns:
            可 JSON 序列化的字典
        """
        return {
            'symbol': self.symbol,
            'year': self.year,
            'title': self.title,
            'report_type': self.report_type,
            'source': self.source,
            'format': self.format,
            'file_path': str(self.file_path) if self.file_path else None,
            'url': self.url,
            'ann_id': self.ann_id,
            'metadata': self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ReportDocument':
        """从字典反序列化

        Args:
            data: to_dict() 生成的字典

        Returns:
            ReportDocument 实例
        """
        file_path = data.get('file_path')
        return cls(
            symbol=data['symbol'],
            year=data['year'],
            title=data['title'],
            report_type=data.get('report_type', 'annual'),
            source=data.get('source', 'sina'),
            format=data.get('format', 'html'),
            file_path=Path(file_path) if file_path else None,
            url=data.get('url'),
            ann_id=data.get('ann_id'),
            metadata=data.get('metadata', {}),
        )


@dataclass
class ExtractedReport:
    """提取后的报告数据

    从 ReportDocument 提取出的结构化数据，包含财务报表、MD&A 章节、
    业务数据表格和产品数据。

    Attributes:
        symbol: 股票代码
        year: 报告年份
        report_type: 报告类型
        financial_statements: 财务报表数据 {报表名: DataFrame}
        mdna: MD&A 章节内容 {章节名: 文本}
        business_tables: 业务数据表格列表
        product_data: 产品产销数据
        raw_text: 原始全文（用于全文搜索）
    """
    symbol: str
    year: int
    report_type: str = 'annual'
    financial_statements: Dict[str, pd.DataFrame] = field(default_factory=dict)
    mdna: Dict[str, str] = field(default_factory=dict)
    business_tables: List[Dict[str, Any]] = field(default_factory=list)
    product_data: Dict[str, Any] = field(default_factory=dict)
    raw_text: str = ''

    def get_section(self, name: str) -> Optional[str]:
        """从 MD&A 数据中获取指定章节

        Args:
            name: 章节名称

        Returns:
            章节文本内容，未找到返回 None
        """
        return self.mdna.get(name)

    def search_tables(self, keywords: List[str]) -> List[Dict[str, Any]]:
        """搜索包含关键词的表格（大小写不敏感）

        Args:
            keywords: 关键词列表，表格标题或表头中包含任一关键词即匹配

        Returns:
            匹配的表格列表
        """
        results = []
        for table in self.business_tables:
            title = table.get('title', '').lower()
            headers = [str(h).lower() for h in table.get('headers', [])]
            all_text = title + ' ' + ' '.join(headers)
            if any(kw.lower() in all_text for kw in keywords):
                results.append(table)
        return results

    def to_dict(self) -> Dict[str, Any]:
        """序列化为字典

        DataFrame 会被转换为 dict 格式以便 JSON 序列化。

        Returns:
            可 JSON 序列化的字典
        """
        return {
            'symbol': self.symbol,
            'year': self.year,
            'report_type': self.report_type,
            'financial_statements': {
                name: df.to_dict(orient='records') if not df.empty else []
                for name, df in self.financial_statements.items()
            },
            'mdna': self.mdna,
            'business_tables': self.business_tables,
            'product_data': self.product_data,
            'raw_text': self.raw_text,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ExtractedReport':
        """从字典反序列化

        Args:
            data: to_dict() 生成的字典

        Returns:
            ExtractedReport 实例
        """
        financial_statements = {}
        fs_data = data.get('financial_statements', {})
        for name, records in fs_data.items():
            if records:
                financial_statements[name] = pd.DataFrame(records)
            else:
                financial_statements[name] = pd.DataFrame()

        return cls(
            symbol=data['symbol'],
            year=data['year'],
            report_type=data.get('report_type', 'annual'),
            financial_statements=financial_statements,
            mdna=data.get('mdna', {}),
            business_tables=data.get('business_tables', []),
            product_data=data.get('product_data', {}),
            raw_text=data.get('raw_text', ''),
        )
