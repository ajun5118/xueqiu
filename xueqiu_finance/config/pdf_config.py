"""PDF提取配置加载器

加载YAML驱动的配置，管理PDF表格提取、章节定位、
表格分类和引擎选择等参数。

遵循 MDnAConfig / IndicatorConfig 的模式：
- 类级别 _cache 字典，懒加载
- YAML加载 + 默认值回退
- 便捷访问器方法
"""

import copy
import logging
from pathlib import Path
from typing import Dict, List, Optional

import yaml

logger = logging.getLogger(__name__)

# 配置文件目录 — 与本模块同目录
CONFIG_DIR = Path(__file__).parent

# 默认值，与 pdf_extractor.py 当前硬编码值完全一致
# YAML文件缺失或部分缺失时使用这些默认值
_DEFAULTS: dict = {
    'keywords': {
        'header_detection': [
            '项目', '金额', '单位', '同比', '比重', '占比', '合计', '小计',
            '营业收入', '营业成本', '毛利率', '净利润', '资产', '负债',
            '现金', '流量', '利润', '费用', '收入', '成本', '本年', '上年',
            '期末', '期初', '年初', '年末', '增减', '变动',
            '主要', '分产品', '分地区', '分行业', '分类',
            '调整后', '调整前',
        ],
        'sub_table_boundary': [
            '主营业务分行业', '主营业务分品种', '主营业务分地区',
            '主营业务分产品', '分销售模式', '按产品分类',
            '按地区分类', '按行业分类',
        ],
        'financial_statement': [
            '合并利润表', '合并资产负债表', '合并现金流量表',
            '母公司利润表', '母公司资产负债表', '母公司现金流量表',
        ],
        'table_complete': ['合计', '小计', '总计', '净额', '合计数'],
        'new_table_start': ['项目', '类别', '类别/项目', '报告分部', '主要客户'],
        'table_footer': ['刊载于', '财务报表附注为', '为本财务报表'],
    },
    'patterns': {
        'percentage_point': r'(上升|下降)\s*([\d.]+)\s*个百分点',
    },
    'thresholds': {
        'header_similarity': 0.85,
        'duplicate_header_similarity': 0.9,
        'max_empty_cells_fill': 2,
        'search_start_ratio': 0.3,
        'max_header_rows': 3,
    },
    'engines': {
        'pdfplumber': {
            'strategies': ['lines', 'text', 'mixed'],
            'quality_threshold': {'min_rows': 3, 'min_cols': 3},
            'cross_page': {
                'header_similarity': 0.85,
                'edge_proximity_ratio': 0.12,
            },
            'word_coord': {
                'y_tolerance': 5,
                'x_tolerance': 3,
                'min_gap_ratio': 0.02,
                'cluster_tolerance': 15,
                'min_cluster_ratio': 0.15,
                'header_top_ratio': 0.12,
                'footer_bottom_ratio': 0.05,
                'min_cols_financial': 4,
            },
        },
        'mineru': {
            'api_base': 'https://mineru.net',
            # API版本: 'auto'自动选择(v4优先), 'v4'精准解析, 'v1'Agent轻量
            'api_version': 'auto',
            # v4 Token: 优先级 = 此明文 > 环境变量MINERU_API_TOKEN > token_file路径
            'token': '',
            'token_file': '',
            'model': 'vlm',
            'layout_model': 'doclayout_yolo',
            'enable_table': True,
            'enable_formula': False,
            'is_ocr': False,
            'language': 'ch',
            'timeout': 300,
            'poll_interval': 10,
            # v1 Agent API限制
            'max_file_size_mb': 10,
            'max_pages_per_batch': 20,
            # v4 精准解析API限制
            'v4_max_file_size_mb': 200,
            'v4_max_pages_per_batch': 200,
        },
    },
}


class PDFExtractionConfig:
    """PDF提取配置管理器

    遵循 MDnAConfig / IndicatorConfig 模式：
    - 类级别 _cache 字典实现懒加载和缓存
    - YAML文件缺失时回退到默认值
    - 便捷访问器方法映射到硬编码常量名称

    使用方式::

        from xueqiu_finance.config.pdf_config import PDFExtractionConfig

        keywords = PDFExtractionConfig.get_header_keywords()
        threshold = PDFExtractionConfig.get_threshold('header_similarity', 0.85)
        chapters = PDFExtractionConfig.get_chapters('annual_report')
    """

    _cache: Dict[str, dict] = {}

    @classmethod
    def load(cls) -> dict:
        """加载完整PDF提取配置

        Returns:
            完整配置字典。YAML缺失时返回默认值。
        """
        if 'config' not in cls._cache:
            config_file = CONFIG_DIR / 'pdf_extraction.yaml'
            if config_file.exists():
                try:
                    with open(config_file, 'r', encoding='utf-8') as f:
                        loaded = yaml.safe_load(f) or {}
                    cls._cache['config'] = cls._deep_merge(
                        cls._get_defaults(), loaded
                    )
                except Exception as e:
                    logger.warning(f"加载PDF配置文件失败，使用默认值: {e}")
                    cls._cache['config'] = cls._get_defaults()
            else:
                cls._cache['config'] = cls._get_defaults()
        return cls._cache['config']

    @classmethod
    def _get_defaults(cls) -> dict:
        """返回默认配置（与当前硬编码值一致）"""
        return copy.deepcopy(_DEFAULTS)

    @classmethod
    def _deep_merge(cls, base: dict, override: dict) -> dict:
        """深度合并两个字典，override 优先

        字典类型递归合并，列表/标量直接替换。
        返回全新字典，不共享对输入的引用。
        """
        result = copy.deepcopy(base)
        for key, value in override.items():
            if (key in result
                    and isinstance(result[key], dict)
                    and isinstance(value, dict)):
                result[key] = cls._deep_merge(result[key], value)
            else:
                result[key] = copy.deepcopy(value) if isinstance(value, (dict, list)) else value
        return result

    # ── 关键词访问器 ──

    @classmethod
    def get_keywords(cls, category: str) -> List[str]:
        """按类别获取关键词列表

        Args:
            category: 关键词类别名，如 'header_detection',
                      'sub_table_boundary', 'financial_statement',
                      'table_complete', 'new_table_start'

        Returns:
            关键词字符串列表
        """
        config = cls.load()
        return config.get('keywords', {}).get(category, [])

    @classmethod
    def get_header_keywords(cls) -> List[str]:
        """表头行检测关键词"""
        return cls.get_keywords('header_detection')

    @classmethod
    def get_sub_table_keywords(cls) -> List[str]:
        """子表格边界检测关键词"""
        return cls.get_keywords('sub_table_boundary')

    @classmethod
    def get_financial_statement_keywords(cls) -> List[str]:
        """财务报表页面识别关键词"""
        return cls.get_keywords('financial_statement')

    @classmethod
    def get_table_complete_keywords(cls) -> List[str]:
        """表格完整标记关键词（末行出现表示表格结束）"""
        return cls.get_keywords('table_complete')

    @classmethod
    def get_new_table_start_keywords(cls) -> List[str]:
        """新表格起始标记关键词"""
        return cls.get_keywords('new_table_start')

    @classmethod
    def get_table_footer_keywords(cls) -> List[str]:
        """表格脚注关键词（末行出现需过滤）"""
        return cls.get_keywords('table_footer')

    # ── 正则模式访问器 ──

    @classmethod
    def get_pattern(cls, name: str) -> str:
        """按名称获取正则表达式模式（原始字符串，未编译）

        Args:
            name: 模式名称，如 'percentage_point'

        Returns:
            正则表达式原始字符串
        """
        config = cls.load()
        return config.get('patterns', {}).get(name, '')

    @classmethod
    def get_percentage_point_pattern(cls) -> str:
        """百分点描述正则模式"""
        return cls.get_pattern('percentage_point')

    # ── 阈值访问器 ──

    @classmethod
    def get_threshold(cls, name: str, default: Optional[float] = None) -> float:
        """按名称获取数值阈值

        Args:
            name: 阈值名称
            default: 默认值（配置和默认字典中都找不到时使用）

        Returns:
            阈值数值

        Raises:
            KeyError: 阈值未找到且未提供默认值
        """
        config = cls.load()
        value = config.get('thresholds', {}).get(name)
        if value is not None:
            return value
        if default is not None:
            return default
        raise KeyError(f"阈值 '{name}' 在配置和默认值中均未找到")

    # ── 章节配置访问器（Step 2+ 使用） ──

    @classmethod
    def get_chapters(cls, report_type: str = 'annual_report') -> List[dict]:
        """获取文档类型的章节定义

        Args:
            report_type: 'annual_report' 或 'prospectus'

        Returns:
            章节定义字典列表
        """
        config = cls.load()
        return config.get(report_type, {}).get('chapters', [])

    @classmethod
    def get_chapter_config(
        cls, report_type: str, chapter_name: str
    ) -> Optional[dict]:
        """获取指定章节的配置

        Args:
            report_type: 'annual_report' 或 'prospectus'
            chapter_name: 章节名称或关键词

        Returns:
            章节配置字典，未找到返回 None
        """
        chapters = cls.get_chapters(report_type)
        for chapter in chapters:
            if chapter.get('name') == chapter_name:
                return chapter
            if chapter_name in chapter.get('keywords', []):
                return chapter
        return None

    # ── 表格分类访问器（Step 3+ 使用） ──

    @classmethod
    def get_table_classification_rules(
        cls, report_type: str = 'annual_report'
    ) -> List[dict]:
        """获取文档类型的表格分类规则

        Args:
            report_type: 'annual_report' 或 'prospectus'

        Returns:
            表格分类规则字典列表，每项含 type, keywords, column_patterns
        """
        config = cls.load()
        return config.get(report_type, {}).get('table_classification', [])

    # ── 引擎配置访问器（Step 4+ 使用） ──

    @classmethod
    def get_engine_config(cls, engine_name: str) -> dict:
        """获取引擎配置

        Args:
            engine_name: 'pdfplumber' 或 'mineru'

        Returns:
            引擎配置字典
        """
        config = cls.load()
        return config.get('engines', {}).get(engine_name, {})

    @classmethod
    def get_mineru_config(cls) -> dict:
        """获取MinerU引擎完整配置（便捷方法）"""
        return cls.get_engine_config('mineru')

    @classmethod
    def get_business_extraction_config(cls) -> dict:
        """获取PDF业务数据提取配置

        Returns:
            配置字典，含 text_quality_threshold, default_chapter 等
        """
        pdfplumber_config = cls.get_engine_config('pdfplumber')
        return pdfplumber_config.get('business_extraction', {})

    @classmethod
    def get_word_coord_config(cls) -> dict:
        """获取word坐标法配置

        Returns:
            word坐标法配置字典，包含 y_tolerance, x_tolerance 等参数
        """
        pdfplumber_config = cls.get_engine_config('pdfplumber')
        return pdfplumber_config.get('word_coord', {})

    @classmethod
    def clear_cache(cls):
        """清除配置缓存（测试用）"""
        cls._cache.clear()
