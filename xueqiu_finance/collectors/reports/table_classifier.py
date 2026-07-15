"""统一表格分类器

从 PDFExtractionConfig 读取 YAML 定义的分类规则，
提供统一的表格类型分类接口。

所有调用方（MinerU/MDnA/Web）通过此模块获取一致的中文分类名称。

分类规则定义在 pdf_extraction.yaml 的 table_classification 中，
每条规则包含：
- type: 分类名称（中文，如"主营业务分行业"）
- keywords: 匹配关键词列表（any 匹配，任一命中即匹配）
- required_context: 上下文约束列表（all 匹配，全部命中才匹配）
- column_patterns: 列标题模式（可选，用于进一步验证）
"""

import logging
from typing import Optional

from xueqiu_finance.config.pdf_config import PDFExtractionConfig

logger = logging.getLogger(__name__)


def classify_table(
    text: str,
    title: str = '',
    headers: Optional[list] = None,
    rows: Optional[list] = None,
    report_type: str = 'annual_report',
) -> str:
    """分类表格类型（统一接口）

    依次匹配 YAML 分类规则的 keywords，返回匹配到的 type 值。
    如果都不匹配，返回 "其他"。

    Args:
        text: 表格全文（用于关键词匹配）
        title: 表格标题（可选，增强匹配精度）
        headers: 表头列表（可选，用于 column_patterns 匹配）
        rows: 数据行（可选，前3行参与匹配）
        report_type: 报告类型，'annual_report' 或 'prospectus'

    Returns:
        分类类型字符串（中文），如 "主营业务分行业"、"期间费用"、"其他"
    """
    # 合并所有可用的文本信号
    search_text = title + ' ' + ' '.join(headers or [])
    if rows:
        for r in rows[:3]:
            if isinstance(r, (list, tuple)):
                search_text += ' ' + ' '.join(str(c) for c in r)
            else:
                search_text += ' ' + str(r)
    search_text += ' ' + text

    rules = PDFExtractionConfig.get_table_classification_rules(report_type)

    for rule in rules:
        type_name = rule.get('type', '')
        keywords = rule.get('keywords', [])

        # 检查 required_context（如损益项目需要"项目"上下文）
        required = rule.get('required_context', [])
        if required:
            if not all(ctx in search_text for ctx in required):
                continue

        if any(kw in search_text for kw in keywords):
            return type_name

    return '其他'
