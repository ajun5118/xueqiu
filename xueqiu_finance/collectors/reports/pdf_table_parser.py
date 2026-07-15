"""表格数据解析器

从DataFrame中提取结构化数据，处理：
- 年份列识别（含调整后/调整前）
- 单位提取（千元、元/吨、%）
- 百分点描述解析（"下降X.XX个百分点"）
- 数值标准化
"""

import re
from typing import Optional

import pandas as pd

from xueqiu_finance.config.pdf_config import PDFExtractionConfig


class TableDataParser:
    """表格数据解析器

    从DataFrame中提取结构化数据，处理：
    - 年份列识别（含调整后/调整前）
    - 单位提取（千元、元/吨、%）
    - 百分点描述解析（"下降X.XX个百分点"）
    - 数值标准化
    """

    # 年份正则
    YEAR_RE = re.compile(r'(20\d{2})')
    # 单位正则
    UNIT_RE = re.compile(r'\(([^)]+)\)')
    # 百分点描述（从配置加载，导入时求值，clear_cache() 后不会更新）
    PP_RE = re.compile(PDFExtractionConfig.get_percentage_point_pattern())

    def __init__(self, df: pd.DataFrame):
        self.df = df
        self.columns = list(df.columns)
        self.year_map = self._build_year_map()
        self.unit_map = self._build_unit_map()

    def _build_year_map(self) -> dict[int, dict]:
        """构建年份列映射"""
        year_map = {}
        for i, col in enumerate(self.columns):
            col_str = str(col).replace('\n', ' ')
            match = self.YEAR_RE.search(col_str)
            if match:
                year = int(match.group(1))
                # 判断是否调整前
                is_adjusted = '调整前' not in col_str
                year_map[i] = {
                    'year': year,
                    'adjusted': is_adjusted,
                    'raw': col_str,
                }
        return year_map

    def _build_unit_map(self) -> dict[int, str]:
        """构建单位映射"""
        unit_map = {}
        for i, col in enumerate(self.columns):
            col_str = str(col)
            # 从括号中提取单位
            match = self.UNIT_RE.search(col_str)
            if match:
                unit_map[i] = match.group(1)
            # 检测百分点列
            elif '百分点' in col_str:
                unit_map[i] = '个百分点'
            # 检测百分比列
            elif '%' in col_str or '百分比' in col_str:
                unit_map[i] = '%'
        return unit_map

    @staticmethod
    def parse_number(text: str) -> Optional[float]:
        """解析数字，处理各种格式"""
        if not text or text.strip() in ('', '—', '-', 'None', 'nan'):
            return None

        text = text.strip()

        # 处理"上升/下降X.XX个百分点"
        pp_match = TableDataParser.PP_RE.match(text)
        if pp_match:
            val = float(pp_match.group(2))
            return -val if pp_match.group(1) == '下降' else val

        # 处理普通数字
        text = text.replace(',', '').replace('%', '').strip()
        try:
            return float(text)
        except ValueError:
            return None

    def extract_indicator(self, indicator_name: str) -> dict[int, float]:
        """提取指定指标的数据"""
        result = {}
        for _, row in self.df.iterrows():
            first_col = str(row.iloc[0]).strip()
            if indicator_name not in first_col:
                continue

            for col_idx, meta in self.year_map.items():
                if col_idx < len(row):
                    val = self.parse_number(str(row.iloc[col_idx]))
                    if val is not None:
                        year = meta['year']
                        # 如果有调整前/调整后，用年份+类型作为key
                        if not meta['adjusted']:
                            year = f"{year}_调整前"
                        result[year] = val

        return result

    def extract_all_indicators(self) -> dict[str, dict]:
        """提取所有指标的数据"""
        result = {}
        for _, row in self.df.iterrows():
            indicator = str(row.iloc[0]).strip()
            if not indicator or len(indicator) > 30:
                continue
            if indicator in ('项目', '合计', '小计', ''):
                continue

            values = {}
            for col_idx, meta in self.year_map.items():
                if col_idx < len(row):
                    val = self.parse_number(str(row.iloc[col_idx]))
                    if val is not None:
                        year = meta['year']
                        if not meta['adjusted']:
                            year = f"{year}_调整前"
                        values[year] = val

            if values:
                result[indicator] = values

        return result

    def get_column_info(self, col_idx: int) -> dict:
        """获取列的详细信息"""
        if col_idx >= len(self.columns):
            return {}

        col_name = str(self.columns[col_idx])
        info = {
            'name': col_name,
            'unit': self.unit_map.get(col_idx),
        }

        if col_idx in self.year_map:
            info.update(self.year_map[col_idx])

        return info
