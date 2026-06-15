"""指标计算器"""
import pandas as pd
from typing import Dict, List, Optional
from .indicators_config import IndicatorConfig


class IndicatorCalculator:
    """根据配置计算财务指标"""

    def __init__(self, financial_data):
        """
        Args:
            financial_data: FinancialData 对象
        """
        self.data = financial_data
        self.org_type = financial_data.org_type
        self.config = IndicatorConfig.load(financial_data.org_type)
        self._results: Dict[str, pd.DataFrame] = {}

    def calculate(self, years: List[str] = None, period: str = 'Q4') -> Dict[str, Dict]:
        """计算所有指标

        Args:
            years: 年份列表，如 ['2020', '2021', '2022']
            period: 报告期，默认年报 Q4

        Returns:
            {类别: {指标名: {年份: 值}}}
        """
        results = {}

        for category, indicators in self.config.items():
            category_results = {}

            for indicator in indicators:
                name = indicator['name']
                values = self._extract_indicator(indicator, years, period)
                category_results[name] = values

            results[category] = category_results

        return results

    def _extract_indicator(self, indicator: dict, years: List[str], period: str) -> Dict[str, Optional[float]]:
        """提取单个指标数据"""
        field = indicator.get('field')
        source = indicator.get('source')
        unit = indicator.get('unit', '')

        # 获取对应报表
        report = getattr(self.data, source, None)
        if report is None:
            return {}

        df = report.to_dataframe()
        if df.empty:
            return {}

        # 筛选年份和报告期
        if years:
            df = df[df['year'].isin(years)]
        if period:
            df = df[df['period'] == period]

        # 提取字段值
        field_df = df[df['original_field'] == field]
        if field_df.empty:
            return {}

        # 构建结果
        result = {}
        for _, row in field_df.iterrows():
            year = row['year']
            value = row['value']
            if value is not None:
                # 单位转换
                if unit == '亿元':
                    value = float(value) / 1e8
                else:
                    value = float(value)
                result[year] = round(value, 2)

        return result

    def get_category(self, category: str, years: List[str] = None, period: str = 'Q4') -> pd.DataFrame:
        """获取指定类别的指标数据

        Returns:
            DataFrame，行=指标名，列=年份
        """
        indicators = self.config.get(category, [])
        if not indicators:
            return pd.DataFrame()

        data = {}
        for indicator in indicators:
            name = indicator['name']
            values = self._extract_indicator(indicator, years, period)
            data[name] = values

        # 转换为 DataFrame
        df = pd.DataFrame(data).T
        df.columns.name = '年份'
        df.index.name = '指标'

        return df

    def to_dataframe(self, years: List[str] = None, period: str = 'Q4') -> pd.DataFrame:
        """获取所有指标数据

        Returns:
            DataFrame，包含类别、指标名、年份值
        """
        all_data = []

        for category in self.config.keys():
            df = self.get_category(category, years, period)
            if not df.empty:
                for idx, row in df.iterrows():
                    record = {'类别': category, '指标': idx}
                    for year, value in row.items():
                        record[year] = value
                    all_data.append(record)

        return pd.DataFrame(all_data)