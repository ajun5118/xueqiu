"""公司报告采集器抽象基类

定义公司报告（年报、招股说明书等）采集的统一接口。
与 collectors/base.py 的 DataCollector 是并列的基类：
- DataCollector: 结构化 API 数据（雪球、东方财富）
- ReportCollector: 公司报告文档（PDF、网页）
"""
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from xueqiu_finance.models.report import ReportDocument


class ReportCollector(ABC):
    """公司报告采集器基类

    定义获取、提取和查询公司报告文档的接口。
    支持两种来源：PDF 文件和网页版（HTML）。

    子类必须实现：
    - get_report_list: 获取可用报告列表
    - fetch_report: 获取单份报告
    - extract_tables: 从报告中提取表格
    - extract_text: 从报告中提取文本

    Attributes:
        name: 采集器名称标识
        supported_formats: 支持的文档格式元组，如 ("pdf", "html")
    """

    name: str = ""
    supported_formats: Tuple[str, ...] = ()

    def __init__(self) -> None:
        """初始化，验证子类定义了必要的类属性"""
        if not self.name or not self.name.strip():
            raise TypeError(
                f"ReportCollector 子类 {self.__class__.__name__} 必须定义非空的 name 类属性"
            )

    @abstractmethod
    def get_report_list(self, symbol: str,
                        report_type: str = "annual") -> List[Dict[str, Any]]:
        """获取指定股票可用的报告列表

        Args:
            symbol: 股票代码（如 'sh600585' 或 '600585'）
            report_type: 报告类型 ('annual' | 'semiannual' | 'prospectus')

        Returns:
            报告信息字典列表，每个字典包含：
            - year: 报告年份
            - title: 报告标题
            - ann_id: 公告 ID（如适用）
            - url: 报告 URL
            - format: 文档格式 ('pdf' | 'html')
        """
        pass

    @abstractmethod
    def fetch_report(self, report_info: Dict[str, Any]) -> ReportDocument:
        """获取单份报告（下载 + 本地缓存）

        Args:
            report_info: 来自 get_report_list 的报告信息字典

        Returns:
            ReportDocument 实例
        """
        pass

    @abstractmethod
    def extract_tables(self, doc: ReportDocument,
                       keywords: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """从报告中提取表格

        Args:
            doc: 报告文档
            keywords: 表格关键词过滤，None 则返回所有表格

        Returns:
            表格字典列表，每个包含：
            - headers: 表头列表
            - rows: 数据行列表
            - title: 表格标题
            - type: 表格类型
        """
        pass

    @abstractmethod
    def extract_text(self, doc: ReportDocument,
                     section: str = None) -> str:
        """从报告中提取文本

        Args:
            doc: 报告文档
            section: 章节名称（如 "MD&A"），None 则返回全文

        Returns:
            文本内容
        """
        pass

    def get_info(self) -> Dict[str, str]:
        """获取采集器信息

        Returns:
            包含 name, supported_formats, class_name 的字典
        """
        return {
            'name': self.name,
            'supported_formats': list(self.supported_formats),
            'class_name': self.__class__.__name__,
        }

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name='{self.name}')"
