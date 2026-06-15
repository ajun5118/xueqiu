"""字段映射加载器"""
import json
from pathlib import Path
from xueqiu_finance.config.settings import MAPPINGS_DIR, ORG_TYPE_NAMES


class Mappings:
    _cache = {}

    @classmethod
    def load(cls, org_type: int, report_type: str = None) -> dict:
        """根据 org_type 加载对应的字段映射

        Args:
            org_type: 行业类型 (1-4)
            report_type: 报表类型，如 'income', 'balance' 等。如果为 None，返回全部映射

        Returns:
            字段映射字典
        """
        industry = ORG_TYPE_NAMES.get(org_type, 'general')
        if industry not in cls._cache:
            path = MAPPINGS_DIR / f'{industry}.json'
            with open(path, encoding='utf-8') as f:
                cls._cache[industry] = json.load(f)

        mapping = cls._cache[industry]
        if report_type:
            return mapping.get(report_type, {})
        return mapping

    @classmethod
    def get_field_name(cls, org_type: int, report_type: str, field_key: str) -> str:
        """获取字段的中文名称"""
        mapping = cls.load(org_type, report_type)
        if field_key in mapping:
            return mapping[field_key][0]
        return field_key

    @classmethod
    def get_field_type(cls, org_type: int, report_type: str, field_key: str) -> str:
        """获取字段的数据类型（standard/pct/currency/day等）"""
        mapping = cls.load(org_type, report_type)
        if field_key in mapping:
            return mapping[field_key][1]
        return 'standard'

    @classmethod
    def get_industry_name(cls, org_type: int) -> str:
        """获取行业名称"""
        return ORG_TYPE_NAMES.get(org_type, 'general')
