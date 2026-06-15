"""财务数据模型

提供雪球 API 返回数据的结构化封装，包括单张报表、经营业绩和公司完整财务数据。
支持 to_dict()/from_dict() 序列化，便于 DataCollector 的 RawData 类型转换。
"""
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import pandas as pd
from xueqiu_finance.config import Mappings


@dataclass
class ReportData:
    """单张报表数据

    Attributes:
        report_type: 报表类型，如 'income'/'balance'/'cash_flow'/'indicator'/'special'
        records: API 原始记录列表
        org_type: 公司组织类型（1=一般, 2=银行, 3=保险, 4=证券）
    """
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

    def to_dict(self) -> Dict[str, Any]:
        """序列化为字典

        Returns:
            包含 report_type、records、org_type 的字典
        """
        return {
            "report_type": self.report_type,
            "records": self.records,
            "org_type": self.org_type,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ReportData":
        """从字典反序列化

        Args:
            data: to_dict() 生成的字典

        Returns:
            ReportData 实例
        """
        return cls(
            report_type=data["report_type"],
            records=data["records"],
            org_type=data["org_type"],
        )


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

    def to_dict(self) -> Dict[str, Any]:
        """序列化为字典

        Returns:
            包含 records、org_type 的字典
        """
        return {
            "records": self.records,
            "org_type": self.org_type,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BusinessData":
        """从字典反序列化

        Args:
            data: to_dict() 生成的字典

        Returns:
            BusinessData 实例
        """
        return cls(
            records=data["records"],
            org_type=data["org_type"],
        )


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

    def to_dict(self) -> Dict[str, Any]:
        """序列化为字典

        将 FinancialData 转换为可 JSON 序列化的字典，
        用于 DataCollector 的 RawData 类型返回值。

        Returns:
            包含 symbol、name、org_type 及各报表数据的字典
        """
        return {
            "symbol": self.symbol,
            "name": self.name,
            "org_type": self.org_type,
            "income": self.income.to_dict() if self.income else None,
            "balance": self.balance.to_dict() if self.balance else None,
            "cash_flow": self.cash_flow.to_dict() if self.cash_flow else None,
            "indicator": self.indicator.to_dict() if self.indicator else None,
            "business": self.business.to_dict() if self.business else None,
            "special": self.special.to_dict() if self.special else None,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FinancialData":
        """从字典反序列化

        Args:
            data: to_dict() 生成的字典

        Returns:
            FinancialData 实例
        """
        def _parse_report(item: Optional[Dict], model_cls):
            """解析单个报表数据"""
            if item is None:
                return None
            return model_cls.from_dict(item)

        return cls(
            symbol=data["symbol"],
            name=data["name"],
            org_type=data["org_type"],
            income=_parse_report(data.get("income"), ReportData),
            balance=_parse_report(data.get("balance"), ReportData),
            cash_flow=_parse_report(data.get("cash_flow"), ReportData),
            indicator=_parse_report(data.get("indicator"), ReportData),
            business=_parse_report(data.get("business"), BusinessData),
            special=_parse_report(data.get("special"), ReportData),
        )
