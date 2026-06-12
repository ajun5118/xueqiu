"""MD&A 行业配置加载器

按行业加载 MD&A 章节标题映射和数据提取器配置。
"""
import yaml
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# 配置文件目录
CONFIG_DIR = Path(__file__).parent


class MDnAConfig:
    """MD&A 行业配置管理"""

    _cache: Dict[str, dict] = {}

    @classmethod
    def load(cls, industry: str) -> dict:
        """加载指定行业的 MD&A 配置"""
        if industry not in cls._cache:
            config_file = CONFIG_DIR / f'mdna_{industry}.yaml'
            if config_file.exists():
                with open(config_file, 'r', encoding='utf-8') as f:
                    cls._cache[industry] = yaml.safe_load(f) or {}
            else:
                cls._cache[industry] = {}
        return cls._cache[industry]

    @classmethod
    def get_section_mappings(cls, industry: str) -> List[dict]:
        """获取章节标题映射规则"""
        config = cls.load(industry)
        return config.get('section_mappings', [])

    @classmethod
    def get_extractors(cls, industry: str) -> dict:
        """获取数据提取器配置"""
        config = cls.load(industry)
        return config.get('extractors', {})

    @classmethod
    def map_title(cls, raw_title: str, industry: str) -> Optional[Tuple[int, str]]:
        """将原始标题映射到规范名称

        Args:
            raw_title: 原始标题文本（含编号和标题名）
            industry: 行业标识

        Returns:
            (level, canonical_name) 或 None
        """
        # 去除编号前缀，提取纯标题文本
        # L1: （一）xxx → xxx
        # L2: 1、xxx → xxx
        # L3: （1）xxx → xxx
        clean_title = re.sub(r'^[（(][一二三四五六七八九十]+[）)]\s*', '', raw_title)
        clean_title = re.sub(r'^\d+[、．.]\s*', '', clean_title)
        clean_title = re.sub(r'^[（(]\d+[）)]\s*', '', clean_title)
        clean_title = clean_title.strip()

        mappings = cls.get_section_mappings(industry)
        for mapping in mappings:
            pattern = mapping.get('pattern', '')
            canonical = mapping.get('canonical', '')
            level = mapping.get('level', 1)
            if re.search(pattern, clean_title):
                return (level, canonical)

        return None

    @classmethod
    def clear_cache(cls):
        """清空配置缓存"""
        cls._cache.clear()