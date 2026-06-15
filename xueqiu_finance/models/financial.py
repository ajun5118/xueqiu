"""财务数据模型"""
import re
from dataclasses import dataclass, field
from typing import Optional, List
import pandas as pd
from xueqiu_finance.config import Mappings


@dataclass
class ReportData:
    """单张报表数据"""
    report_type: str
    records: list
    org_type: int

    def to_dataframe(self) -> pd.DataFrame:
        """转换为 DataFrame，应用字段映射"""
        records = []
        for item in self.records:
            report_name = item.get('report_name', '')
            year, period = self._parse_report_name(report_name)

            for key, value in item.items():
                if key in ['report_date', 'report_name', 'ctime']:
                    continue

                if isinstance(value, list) and len(value) >= 1:
                    val = value[0]
                    growth = value[1] if len(value) > 1 else None
                else:
                    val = value
                    growth = None

                field_name = Mappings.get_field_name(self.org_type, self.report_type, key)
                field_type = Mappings.get_field_type(self.org_type, self.report_type, key)

                records.append({
                    'report_type': self.report_type,
                    'original_field': key,
                    'field_name': field_name,
                    'field_type': field_type,
                    'year': year,
                    'period': period,
                    'value': val,
                    'growth_rate': growth
                })

        return pd.DataFrame(records)

    def _parse_report_name(self, report_name: str):
        """从报告名称中解析年份和季度"""
        if not report_name:
            return None, None

        year_match = re.match(r'(\d{4})', report_name)
        period_mapping = {
            '一季报': 'Q1',
            '中报': 'Q2',
            '三季报': 'Q3',
            '年报': 'Q4',
            '四季报': 'Q4'
        }

        period_match = re.search(r'(一|二|三|四)季报|中报|年报', report_name)
        period_str = period_match.group() if period_match else None
        period = period_mapping.get(period_str) if period_str else None

        year = year_match.group(1) if year_match else None
        return year, period


@dataclass
class BusinessData:
    """经营业绩数据"""
    records: list
    org_type: int

    def to_dataframe(self) -> pd.DataFrame:
        """转换为 DataFrame"""
        records = []
        field_mapping = {
            'project_announced_name': '业务项目名称',
            'prime_operating_income': '主营业务收入',
            'income_ratio': '收入占比',
            'gross_profit_rate': '毛利率',
            'class_standard': '分类标准'
        }

        for item in self.records:
            report_name = item.get('report_name', '')
            year, period = self._parse_report_name(report_name)

            for class_item in item.get('class_list', []):
                class_standard = class_item.get('class_standard')
                for business in class_item.get('business_list', []):
                    record = {
                        'report_type': 'business',
                        'year': year,
                        'period': period,
                        '分类标准': class_standard
                    }
                    for key, value in business.items():
                        mapped_key = field_mapping.get(key, key)
                        record[mapped_key] = value
                    records.append(record)

        return pd.DataFrame(records)

    def _parse_report_name(self, report_name: str):
        """从报告名称中解析年份和季度"""
        if not report_name:
            return None, None

        year_match = re.match(r'(\d{4})', report_name)
        period_mapping = {
            '一季报': 'Q1',
            '中报': 'Q2',
            '三季报': 'Q3',
            '年报': 'Q4'
        }

        period_match = re.search(r'(一|二|三|四)季报|中报|年报', report_name)
        period_str = period_match.group() if period_match else None
        period = period_mapping.get(period_str) if period_str else None

        year = year_match.group(1) if year_match else None
        return year, period


@dataclass
class FinancialData:
    """公司完整财务数据"""
    symbol: str
    name: str
    org_type: int
    income: Optional[ReportData] = None
    balance: Optional[ReportData] = None
    cash_flow: Optional[ReportData] = None
    indicator: Optional[ReportData] = None
    business: Optional[BusinessData] = None
    special: Optional[ReportData] = None

    def to_dataframe(self, report_types: List[str] = None) -> pd.DataFrame:
        """合并所有报表为单一 DataFrame"""
        dfs = []

        report_attrs = {
            'income': self.income,
            'balance': self.balance,
            'cash_flow': self.cash_flow,
            'indicator': self.indicator,
            'special': self.special
        }

        if report_types is None:
            report_types = list(report_attrs.keys())

        for report_type in report_types:
            report_data = report_attrs.get(report_type)
            if report_data and report_data.records:
                df = report_data.to_dataframe()
                dfs.append(df)

        if self.business and 'business' in (report_types or ['business']):
            df = self.business.to_dataframe()
            dfs.append(df)

        if not dfs:
            return pd.DataFrame()

        result = pd.concat(dfs, ignore_index=True)
        result.insert(0, 'symbol', self.symbol)
        result.insert(1, 'name', self.name)
        result.insert(2, 'org_type', self.org_type)

        return result

    def to_csv(self, path: str, report_types: List[str] = None):
        """保存为 CSV 文件"""
        df = self.to_dataframe(report_types)
        df.to_csv(path, index=False, encoding='utf-8-sig')

    def extract(self, year=None, period=None, report_type=None, field=None) -> pd.DataFrame:
        """按条件提取数据"""
        df = self.to_dataframe()

        if df.empty:
            return df

        if year is not None:
            if isinstance(year, str) and '-' in year:
                start_year, end_year = map(int, year.split('-'))
                df = df[(df['year'].astype(int) >= start_year) &
                        (df['year'].astype(int) <= end_year)]
            elif isinstance(year, list):
                df = df[df['year'].astype(int).isin(year)]
            else:
                df = df[df['year'].astype(int) == year]

        if period is not None:
            if isinstance(period, list):
                df = df[df['period'].isin(period)]
            else:
                df = df[df['period'] == period]

        if report_type is not None:
            if isinstance(report_type, list):
                df = df[df['report_type'].isin(report_type)]
            else:
                df = df[df['report_type'] == report_type]

        if field is not None:
            if isinstance(field, list):
                df = df[df['original_field'].isin(field) | df['field_name'].isin(field)]
            else:
                df = df[(df['original_field'] == field) | (df['field_name'] == field)]

        return df
