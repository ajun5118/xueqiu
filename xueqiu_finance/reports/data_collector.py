"""数据采集整合模块

从多个数据源采集公司财务数据，整合为结构化数据供报告生成使用。
数据源：雪球网（财务指标、现金流）、新浪财经（MD&A业务信息、产品产销）、分红送转、行业可比公司。

注意：本模块是"库路径"的采集层，适用于非交互式程序化调用。
主要的用户交互入口是 /company-report Skill（.claude/skills/company-report/），
Skill 的采集脚本 (collect_data.py) 委托到 xueqiu_finance.collectors 下的模块函数。
"""
import re
import time
from datetime import date
from typing import List, Dict, Optional, Any
from dataclasses import dataclass, field

from xueqiu_finance.collectors.xueqiu import XueqiuClient
from xueqiu_finance.models.financial import FinancialData as XueqiuFinancialData
from xueqiu_finance.models.financial import ReportData as XueqiuReportData
from xueqiu_finance.models.financial import BusinessData
from xueqiu_finance.analysis.indicators_calculator import IndicatorCalculator
from xueqiu_finance.config.settings import ORG_TYPE_NAMES
from xueqiu_finance.reports.dividend_fetcher import DividendFetcher
from xueqiu_finance.reports.industry_peers import IndustryPeers


@dataclass
class CompanyReportData:
    """报告所需的全部数据"""
    # 公司基本信息
    symbol: str = ''
    name: str = ''
    org_type: int = 1
    industry_name: str = ''

    # 核心财务指标: {指标名: {年份: 值}}
    financial_metrics: Dict[str, Dict[str, Optional[float]]] = field(default_factory=dict)

    # 最近一季指标: {指标名: 值}
    latest_quarter: Dict[str, Optional[float]] = field(default_factory=dict)

    # MD&A业务信息
    business_info: Dict[str, Any] = field(default_factory=dict)

    # 产品产销数据
    product_data: Dict[str, Any] = field(default_factory=dict)

    # 分红送转数据
    dividend_data: List[Dict] = field(default_factory=list)

    # 行业可比公司
    peer_data: List[Dict] = field(default_factory=list)

    # 股东数据（东方财富）
    shareholder_data: Optional[Dict] = field(default_factory=dict)

    # 数据来源记录
    sources: Dict[str, str] = field(default_factory=dict)

    # 错误信息
    errors: List[str] = field(default_factory=list)

    # 年份列表
    years: List[str] = field(default_factory=list)


class CompanyDataAggregator:
    """多数据源数据采集整合器

    从雪球网、新浪财经、东方财富等多个数据源采集公司财务数据，
    整合为 CompanyReportData 结构供报告生成使用。

    与 collectors/base.py 的 DataCollector 是不同的类：
    - DataCollector: 单一数据源的抽象基类（雪球/东方财富/新浪各自实现）
    - CompanyDataAggregator: 多数据源的编排器（组合多个 DataCollector 实例）
    """

    # 默认核心财务指标
    DEFAULT_INDICATORS = {
        '盈利能力': [
            ('total_revenue', 'income', '营业收入(亿元)'),
            ('net_profit_atsopc', 'income', '归母净利润(亿元)'),
            ('gross_selling_rate', 'indicator', '毛利率(%)'),
            ('net_selling_rate', 'indicator', '净利率(%)'),
            ('avg_roe', 'indicator', 'ROE(%)'),
        ],
        '偿债能力': [
            ('asset_liab_ratio', 'indicator', '资产负债率(%)'),
        ],
        '现金流': [
            ('ncf_from_oa', 'cash_flow', '经营活动净现金流(亿元)'),
            ('cash_paid_for_assets', 'cash_flow', '资本支出(亿元)'),
        ],
    }

    def __init__(self, symbol: str, years: int = 5, industry: str = None,
                 custom_indicators: List[str] = None):
        """初始化

        Args:
            symbol: 股票代码，如 'sh600585' 或 '600585'
            years: 分析年数，默认5年
            industry: 行业标识（如 'cement'），None则自动识别
            custom_indicators: 自定义指标列表
        """
        self.symbol = self._normalize_symbol(symbol)
        self.years = years
        self.industry = industry
        self.custom_indicators = custom_indicators

    @staticmethod
    def _normalize_symbol(symbol: str) -> str:
        """标准化股票代码格式

        支持: 600585 → sh600585, 000001 → sz000001
        """
        # 去除空格
        symbol = symbol.strip()

        # 已有前缀则直接返回
        if symbol.startswith(('sh', 'sz', 'SH', 'SZ')):
            return symbol.lower()

        # 纯数字：6开头为上海，0/3开头为深圳
        code = re.sub(r'[^0-9]', '', symbol)
        if code.startswith('6'):
            return f'sh{code}'
        elif code.startswith(('0', '3')):
            return f'sz{code}'
        else:
            return f'sh{code}'  # 默认上海

    def collect_all(self) -> CompanyReportData:
        """采集全部数据"""
        result = CompanyReportData(symbol=self.symbol, years=[])

        # 1. 雪球财务指标
        try:
            fin_data, year_list = self.collect_financial()
            result.financial_metrics = fin_data
            result.years = year_list
            result.sources['financial'] = '雪球网财务数据API'
        except Exception as e:
            result.errors.append(f'财务指标采集失败: {e}')

        # 2. 最近一季数据
        try:
            result.latest_quarter = self.collect_latest_quarter()
            result.sources['latest_quarter'] = '雪球网财务数据API'
        except Exception as e:
            result.errors.append(f'最近一季数据采集失败: {e}')

        # 3. 新浪MD&A业务信息
        try:
            result.business_info = self.collect_business()
            result.sources['business'] = '新浪财经年报MD&A章节'
        except Exception as e:
            result.errors.append(f'业务信息采集失败: {e}')

        # 4. 新浪产品产销数据
        try:
            result.product_data = self.collect_product()
            result.sources['product'] = '新浪财经年报产品产销数据'
        except Exception as e:
            result.errors.append(f'产品数据采集失败: {e}')

        # 5. 分红送转数据
        try:
            result.dividend_data = self.collect_dividend()
            result.sources['dividend'] = '东方财富分红送转API'
        except Exception as e:
            result.errors.append(f'分红数据采集失败: {e}')

        # 6. 股东数据
        try:
            result.shareholder_data = self._collect_shareholders()
            result.sources['shareholder'] = '东方财富股东研究API'
        except Exception as e:
            result.errors.append(f'股东数据采集失败: {e}')

        # 7. 行业可比公司
        try:
            result.peer_data = self.collect_peers()
            result.sources['peers'] = '雪球网/新浪财经行业数据'
        except Exception as e:
            result.errors.append(f'可比公司数据采集失败: {e}')

        # 填充基本信息
        if result.financial_metrics:
            # 从financial_metrics中获取公司名等
            pass

        return result

    def collect_financial(self) -> tuple:
        """采集雪球财务指标

        Returns:
            ({指标名: {年份: 值}}, 年份列表)
        """
        client = XueqiuClient()
        data = client.fetch_financial(self.symbol, period_type='Q4', count=self.years + 2)

        result = {}
        result['公司名称'] = data.name
        result['行业类型'] = ORG_TYPE_NAMES.get(data.org_type, 'general')
        self._org_type = data.org_type

        # 获取年份列表
        years = []
        if data.income and data.income.records:
            for item in data.income.records:
                report_name = item.get('report_name', '')
                year_match = re.match(r'(\d{4})', report_name)
                if year_match:
                    years.append(year_match.group(1))
        years = sorted(set(years), reverse=True)[:self.years]
        years.sort()  # 升序排列方便报告显示

        # 提取各指标
        for category, indicators in self.DEFAULT_INDICATORS.items():
            for field_key, source, display_name in indicators:
                values = self._extract_indicator(data, field_key, source, years)
                # 单位转换
                if '亿元' in display_name:
                    values = {y: round(v / 1e8, 2) if v else None for y, v in values.items()}
                elif '%' in display_name:
                    values = {y: round(v, 2) if v else None for y, v in values.items()}
                else:
                    values = {y: round(v, 2) if v else None for y, v in values.items()}
                result[display_name] = values

        # 计算自由现金流（API不直接提供，需手动计算）
        ocf = result.get('经营活动净现金流(亿元)', {})
        capex = result.get('资本支出(亿元)', {})
        fcf = {}
        for y in years:
            o = ocf.get(y)
            c = capex.get(y)
            if o is not None and c is not None:
                fcf[y] = round(o - c, 2)
            else:
                fcf[y] = None
        result['自由现金流(亿元)'] = fcf

        # 使用雪球API直接返回的增长率（不再手动计算）
        # 营收增长率
        revenue_growth = self._extract_indicator(data, 'operating_income_yoy', 'indicator', years)
        result['营收增长率(%)'] = {y: round(v, 2) if v else None for y, v in revenue_growth.items()}

        # 净利润增长率
        profit_growth = self._extract_indicator(data, 'net_profit_atsopc_yoy', 'indicator', years)
        result['净利润增长率(%)'] = {y: round(v, 2) if v else None for y, v in profit_growth.items()}

        # 清除临时指标（资本支出不单独显示在报告中）
        # 保留经营活动净现金流

        return result, years

    def _extract_indicator(self, data: XueqiuFinancialData, field_key: str,
                           source: str, years: List[str]) -> Dict[str, Optional[float]]:
        """从FinancialData中提取指定指标"""
        report = getattr(data, source, None)
        if report is None:
            return {y: None for y in years}

        df = report.to_dataframe() if hasattr(report, 'to_dataframe') else None
        if df is None or df.empty:
            return {y: None for y in years}

        # 筛选年报 + 指定年份
        year_df = df[(df['period'] == 'Q4') & (df['year'].isin(years))]
        field_df = year_df[year_df['original_field'] == field_key]

        values = {}
        for y in years:
            y_data = field_df[field_df['year'] == y]['value']
            if not y_data.empty:
                try:
                    values[y] = float(y_data.values[0])
                except (ValueError, TypeError):
                    values[y] = None
            else:
                values[y] = None

        return values

    def collect_latest_quarter(self) -> Dict[str, Optional[float]]:
        """采集最近一个季度的核心指标"""
        client = XueqiuClient()
        data = client.fetch_financial(self.symbol, period_type='all', count=4)

        result = {}

        # 找到最近非年报的报告期
        if data.income and data.income.records:
            for item in data.income.records:
                report_name = item.get('report_name', '')
                if '年报' not in report_name:
                    year_match = re.match(r'(\d{4})', report_name)
                    period = ''
                    if '一季报' in report_name:
                        period = 'Q1'
                    elif '中报' in report_name or '半年报' in report_name:
                        period = 'Q2'
                    elif '三季报' in report_name:
                        period = 'Q3'
                    if year_match and period:
                        result['最近一季'] = f'{year_match.group(1)}年{period}'
                        # 提取该季度数据
                        revenue = item.get('total_revenue')
                        if revenue:
                            result['营业收入(亿元)'] = round(float(revenue[0] if isinstance(revenue, list) else revenue) / 1e8, 2)
                        break

        # 指标
        if data.indicator and data.indicator.records:
            for item in data.indicator.records:
                report_name = item.get('report_name', '')
                if '年报' not in report_name:
                    result['毛利率(%)'] = round(float(item.get('gross_selling_rate', [0])[0] if isinstance(item.get('gross_selling_rate'), list) else item.get('gross_selling_rate', 0)), 2) if item.get('gross_selling_rate') else None
                    result['净利率(%)'] = round(float(item.get('net_selling_rate', [0])[0] if isinstance(item.get('net_selling_rate'), list) else item.get('net_selling_rate', 0)), 2) if item.get('net_selling_rate') else None
                    break

        return result

    def collect_business(self) -> Dict[str, Any]:
        """采集新浪MD&A业务信息

        Returns:
            {行业概况, 主营业务介绍, 核心竞争力, 经营情况, 资本支出}
        """
        from xueqiu_finance.collectors.reports.mdna_extractor import MDnAExtractor
        from xueqiu_finance.collectors.reports.web_extractor import SinaBulletinFetcher

        stock_id = re.sub(r'[^0-9]', '', self.symbol)
        fetcher = SinaBulletinFetcher()

        # 获取年报列表
        announcements = fetcher.get_announcement_list(stock_id, report_type='ndbg')
        if not announcements:
            return {}

        # 取最近N年年报
        current_year = date.today().year
        target_years = list(range(current_year - self.years + 1, current_year + 1))
        target_anns = [a for a in announcements if a.year in target_years]
        if not target_anns:
            # 取最近的年报
            target_anns = announcements[:1]

        # 提取最新年报的MD&A
        extractor = MDnAExtractor()
        latest_ann = target_anns[0]
        ann_id = latest_ann.ann_id
        if not ann_id:
            return {}

        result = extractor.extract(ann_id)
        if result.get('error'):
            return {}

        return result.get('data', {})

    def collect_product(self) -> Dict[str, Any]:
        """采集新浪产品产销数据"""
        from xueqiu_finance.collectors.reports.web_extractor import SinaReportAnalyzer

        # 确定行业关键词
        industry = self.industry or 'default'
        analyzer = SinaReportAnalyzer(industry=industry)

        stock_id = re.sub(r'[^0-9]', '', self.symbol)
        reports = analyzer.get_available_reports(stock_id)
        if not reports:
            return {}

        # 取最近年报
        latest = reports[0]
        data = analyzer.extract_from_announcement(latest.ann_id)

        return {
            'product_sales': data.get('product_sales', {}),
            'product_revenue': data.get('product_revenue', {}),
            'cost_analysis': data.get('cost_analysis', {}),
        }

    def collect_dividend(self) -> List[Dict]:
        """采集分红送转数据"""
        fetcher = DividendFetcher()
        records = fetcher.fetch(self.symbol, years=self.years)
        return fetcher.to_dict_list()

    def collect_peers(self) -> List[Dict]:
        """采集行业可比公司数据"""
        peers = IndustryPeers()
        peer_list = peers.fetch(self.symbol, top_n=5, industry_key=self.industry)
        return peers.to_dict_list()

    def _collect_shareholders(self) -> Dict:
        """采集股东数据（实际控制人、前十大股东、机构持仓等）

        Returns:
            字典格式的股东数据，失败返回空字典
        """
        from xueqiu_finance.collectors.eastmoney.client import EastMoneyClient
        client = EastMoneyClient()
        data = client.fetch_shareholders(self.symbol)
        if data and data.symbol:
            return data.to_dict()
        return {}