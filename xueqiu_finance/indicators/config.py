"""指标配置加载器"""
import yaml
from pathlib import Path
from typing import Dict, List, Any

# 配置文件目录
CONFIG_DIR = Path(__file__).parent

# 行业类型映射
ORG_TYPE_MAP = {
    1: 'general',
    2: 'bank',
    3: 'insurance',
    4: 'securities',
}


class IndicatorConfig:
    """指标配置管理"""

    _cache: Dict[str, dict] = {}

    @classmethod
    def load(cls, org_type: int) -> dict:
        """加载指定行业的指标配置"""
        industry = ORG_TYPE_MAP.get(org_type, 'general')
        if industry not in cls._cache:
            config_file = CONFIG_DIR / f'{industry}.yaml'
            if config_file.exists():
                with open(config_file, 'r', encoding='utf-8') as f:
                    cls._cache[industry] = yaml.safe_load(f) or {}
            else:
                cls._cache[industry] = {}
        return cls._cache[industry]

    @classmethod
    def get_categories(cls, org_type: int) -> List[str]:
        """获取所有指标类别"""
        config = cls.load(org_type)
        return list(config.keys())

    @classmethod
    def get_indicators(cls, org_type: int, category: str = None) -> List[dict]:
        """获取指标列表"""
        config = cls.load(org_type)
        if category:
            return config.get(category, [])
        result = []
        for cat_indicators in config.values():
            result.extend(cat_indicators)
        return result
