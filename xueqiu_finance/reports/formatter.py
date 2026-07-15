"""报告格式化模块

将采集的结构化数据格式化为Markdown/PDF/DOCX报告。
"""
import re
from datetime import date
from typing import Optional, List, Dict, Any

from xueqiu_finance.reports.data_collector import CompanyReportData
from xueqiu_finance.reports.analysis_core import (
    compute_trend,
    assess_level,
    compute_cash_flow_quality,
    compute_dividend_analysis,
    compute_peer_rank,
    compute_overall_assessment,
)


def format_shareholder_section(sh: dict) -> str:
    """格式化控股股东章节（模块级函数，供库路径和Skill路径共用）

    Args:
        sh: 股东数据字典（ShareholderData.to_dict() 输出）

    Returns:
        Markdown 格式的控股股东章节文本，无数据时返回 '*暂无股东数据*'
    """
    if not sh or 'error' in sh:
        return '*暂无股东数据*'

    lines = []

    # 7.1 实际控制人
    actual_controller = sh.get('actual_controller', '')
    if actual_controller:
        lines.append('### 7.1 实际控制人')
        lines.append(f'- **实际控制人**：{actual_controller}')
        lines.append('')

    # 7.2 前十大股东
    top10 = sh.get('top10', [])
    if top10:
        lines.append('### 7.2 前十大股东')
        lines.append('')
        lines.append('| 排名 | 股东名称 | 持股数(万股) | 占总股本比(%) | 增减 | 股份类型 |')
        lines.append('|------|----------|-------------|---------------|------|----------|')
        for h in top10[:10]:
            rank = h.get('排名', '')
            name = h.get('股东名称', '')
            shares = h.get('持股数(万股)')
            ratio = h.get('占总股本比(%)')
            change = h.get('增减', '')
            stype = h.get('股份类型', '')
            shares_str = f'{shares:,.2f}' if isinstance(shares, (int, float)) else '-'
            ratio_str = f'{ratio:.2f}' if isinstance(ratio, (int, float)) else '-'
            change_str = str(change) if change else '-'
            lines.append(f'| {rank} | {name} | {shares_str} | {ratio_str} | {change_str} | {stype} |')
        lines.append('')

    # 7.3 机构持仓
    institutional = sh.get('institutional', [])
    if institutional:
        lines.append('### 7.3 机构持仓')
        lines.append('')
        lines.append('| 机构类型 | 机构数量 | 持有流通股(万股) | 占流通股比(%) | 占总股本比(%) |')
        lines.append('|----------|----------|-----------------|---------------|---------------|')
        for inst in institutional:
            org_type = inst.get('机构类型', '')
            count = inst.get('机构数量')
            shares = inst.get('持有流通股(万股)')
            free_ratio = inst.get('占流通股比(%)')
            total_ratio = inst.get('占总股本比(%)')
            count_str = f'{count:.0f}' if isinstance(count, (int, float)) else '-'
            shares_str = f'{shares:,.2f}' if isinstance(shares, (int, float)) else '-'
            free_str = f'{free_ratio:.2f}' if isinstance(free_ratio, (int, float)) else '-'
            total_str = f'{total_ratio:.2f}' if isinstance(total_ratio, (int, float)) else '-'
            lines.append(f'| {org_type} | {count_str} | {shares_str} | {free_str} | {total_str} |')
        lines.append('')

    # 7.4 股东户数变化
    holder_count = sh.get('holder_count', [])
    if holder_count:
        lines.append('### 7.4 股东户数变化')
        lines.append('')
        lines.append('| 报告期 | 股东户数 | 户数增减比(%) | 户均持股数 | 户均持股市值 | 筹码集中度 |')
        lines.append('|--------|----------|---------------|------------|--------------|------------|')
        for hc in holder_count:
            period = hc.get('报告期', '')
            total = hc.get('股东户数')
            ratio = hc.get('户数增减比(%)')
            avg_shares = hc.get('户均持股数')
            avg_amt = hc.get('户均持股市值')
            focus = hc.get('筹码集中度', '')
            total_str = f'{total:.0f}' if isinstance(total, (int, float)) else '-'
            ratio_str = f'{ratio:.2f}' if isinstance(ratio, (int, float)) else '-'
            avg_shares_str = f'{avg_shares:,.2f}' if isinstance(avg_shares, (int, float)) else '-'
            avg_amt_str = f'{avg_amt:,.2f}' if isinstance(avg_amt, (int, float)) else '-'
            lines.append(f'| {period} | {total_str} | {ratio_str} | {avg_shares_str} | {avg_amt_str} | {focus} |')
        lines.append('')

    return '\n'.join(lines)


class ReportFormatter:
    """报告格式化器"""

    def __init__(self, data: CompanyReportData):
        self.data = data

    def format_markdown(self) -> str:
        """生成Markdown格式报告"""
        d = self.data
        lines = []

        # 标题
        name = d.financial_metrics.get('公司名称', d.symbol) if d.financial_metrics else d.symbol
        lines.append(f'# {name}({d.symbol}) 财务分析报告')
        lines.append('')
        lines.append(f'> 报告日期：{date.today().strftime("%Y-%m-%d")} | '
                      f'数据来源：雪球网、新浪财经')
        lines.append('')

        # 一、公司概况
        lines.append('## 一、公司概况')
        lines.append('')
        industry = d.industry_name or (d.financial_metrics.get('行业类型', '') if d.financial_metrics else '')
        if industry:
            industry_cn = {'general': '一般行业', 'bank': '银行', 'insurance': '保险', 'securities': '证券'}.get(industry, industry)
            lines.append(f'- **行业**：{industry_cn}')
        lines.append(f'- **股票代码**：{d.symbol}')

        # 主营业务摘要
        business_info = d.business_info
        if business_info and isinstance(business_info, dict):
            main_biz = business_info.get('主营业务介绍', '')
            if main_biz:
                # 截取前200字
                summary = main_biz.strip().replace('\n', ' ')[:200]
                lines.append(f'- **主营业务**：{summary}...')
        lines.append('')

        # 二、核心财务指标
        lines.append('## 二、核心财务指标')
        lines.append('')
        self._format_financial_table(lines, d)
        lines.append('')
        self._format_source(lines, d, 'financial')
        lines.append('')

        # 三、业务分析
        lines.append('## 三、业务分析')
        lines.append('')
        self._format_business(lines, d)
        lines.append('')

        # 四、分红送转
        lines.append('## 四、分红送转')
        lines.append('')
        self._format_dividend(lines, d)
        lines.append('')

        # 五、行业地位与可比公司
        lines.append('## 五、行业地位与可比公司')
        lines.append('')
        self._format_peers(lines, d)
        lines.append('')

        # 六、综合评价
        lines.append('## 六、综合评价')
        lines.append('')
        self._format_assessment(lines, d)
        lines.append('')

        # 七、控股股东
        lines.append('## 七、控股股东')
        lines.append('')
        self._format_shareholder(lines, d)
        lines.append('')

        # 附录：数据来源
        lines.append('---')
        lines.append('')
        lines.append('**数据来源汇总**：')
        for key, source in d.sources.items():
            label_map = {
                'financial': '财务指标',
                'latest_quarter': '最近一季',
                'business': '业务信息',
                'product': '产品数据',
                'dividend': '分红数据',
                'shareholder': '股东数据',
                'peers': '可比公司',
            }
            label = label_map.get(key, key)
            lines.append(f'- {label}：{source}')

        if d.errors:
            lines.append('')
            lines.append('**数据获取异常**：')
            for err in d.errors:
                lines.append(f'- {err}')

        return '\n'.join(lines)

    def _format_financial_table(self, lines: list, d: CompanyReportData):
        """格式化核心财务指标表格"""
        metrics = d.financial_metrics
        if not metrics or not d.years:
            lines.append('*暂无财务指标数据*')
            return

        # 确定显示的指标
        display_indicators = [
            '营业收入(亿元)',
            '归母净利润(亿元)',
            '毛利率(%)',
            '净利率(%)',
            'ROE(%)',
            '营收增长率(%)',
            '净利润增长率(%)',
            '经营活动净现金流(亿元)',
            '自由现金流(亿元)',
            '资产负债率(%)',
        ]

        # 表头
        year_headers = '| 指标 | ' + ' | '.join(d.years) + ' |'
        separator = '|------|' + '|'.join(['------' for _ in d.years]) + ' |'
        lines.append(year_headers)
        lines.append(separator)

        # 数据行
        for indicator in display_indicators:
            values = metrics.get(indicator, {})
            if not values:
                continue
            row_parts = [f'| {indicator} |']
            for y in d.years:
                val = values.get(y)
                if val is not None:
                    if '(%)' in indicator:
                        row_parts.append(f' {val:.2f} |')
                    else:
                        row_parts.append(f' {val:.2f} |')
                else:
                    row_parts.append(' - |')
            lines.append(''.join(row_parts))

        # 最近一季
        if d.latest_quarter:
            quarter_label = d.latest_quarter.get('最近一季', '')
            if quarter_label:
                lines.append('')
                lines.append(f'**最近一季（{quarter_label}）**：')
                for key, val in d.latest_quarter.items():
                    if key == '最近一季':
                        continue
                    if val is not None:
                        lines.append(f'- {key}：{val:.2f}')

    def _format_business(self, lines: list, d: CompanyReportData):
        """格式化业务分析章节"""
        info = d.business_info
        if not info or not isinstance(info, dict):
            lines.append('*暂无业务信息数据*')
            return

        # 3.1 行业概况
        industry_overview = info.get('行业概况', '')
        lines.append('### 3.1 行业概况')
        lines.append('')
        if industry_overview:
            lines.append(industry_overview.strip())
        else:
            lines.append('*暂无数据*')
        lines.append('')

        # 3.2 主营业务
        main_business = info.get('主营业务介绍', '')
        lines.append('### 3.2 主营业务')
        lines.append('')
        if main_business:
            lines.append(main_business.strip())
        else:
            lines.append('*暂无数据*')
        lines.append('')

        # 3.3 核心竞争力
        competitiveness = info.get('核心竞争力', '')
        lines.append('### 3.3 核心竞争力')
        lines.append('')
        if competitiveness:
            lines.append(competitiveness.strip())
        else:
            lines.append('*暂无数据*')
        lines.append('')

        # 3.4 经营情况
        operating = info.get('经营情况', {})
        lines.append('### 3.4 经营情况')
        lines.append('')
        if isinstance(operating, dict):
            # 经营发展概述
            overview = operating.get('经营发展概述', '')
            if overview:
                lines.append('**经营发展概述**：')
                lines.append(overview.strip())
                lines.append('')

            # 主要经营情况 - 收入和成本分析
            main_ops = operating.get('主要经营情况', {})
            if isinstance(main_ops, dict):
                # 收入和成本分析
                revenue_cost = main_ops.get('收入和成本分析', {})
                if isinstance(revenue_cost, dict):
                    # 销量数据
                    sales_data = revenue_cost.get('sales_data', [])
                    if sales_data:
                        lines.append('**产品销量数据**：')
                        for s in sales_data:
                            product = s.get('产品', '')
                            value = s.get('值', '')
                            unit = s.get('单位', '')
                            yoy = s.get('同比%', '')
                            yoy_str = f'，同比{yoy:+.2f}%' if isinstance(yoy, (int, float)) else ''
                            lines.append(f'- {product}：{value}{unit}{yoy_str}')
                        lines.append('')

                    # 收入数据
                    revenue_data = revenue_cost.get('revenue_data', [])
                    if revenue_data:
                        lines.append('**收入数据**：')
                        for r in revenue_data:
                            indicator = r.get('指标', '')
                            value = r.get('值', '')
                            unit = r.get('单位', '')
                            yoy = r.get('同比%', '')
                            yoy_str = f'，同比{yoy:+.2f}%' if isinstance(yoy, (int, float)) else ''
                            lines.append(f'- {indicator}：{value}{unit}{yoy_str}')
                        lines.append('')

                    # 毛利率数据
                    margin_data = revenue_cost.get('margin_data', [])
                    if margin_data:
                        lines.append('**毛利率数据**：')
                        for m in margin_data:
                            product = m.get('产品', '')
                            margin = m.get('毛利率', '')
                            yoy_pp = m.get('同比变动百分点', '')
                            yoy_str = f'，同比变动{yoy_pp:+.2f}个百分点' if isinstance(yoy_pp, (int, float)) else ''
                            lines.append(f'- {product}：{margin}%{yoy_str}')
                        lines.append('')

                    # 产品收入成本表格
                    tables = revenue_cost.get('tables', [])
                    for table in tables:
                        self._format_mdna_table(lines, table)

            # 盈利状况分析
            profit_analysis = main_ops.get('盈利状况分析', {}) if isinstance(main_ops, dict) else {}
            if isinstance(profit_analysis, dict):
                text = profit_analysis.get('text', '')
                if text:
                    lines.append('**盈利状况**：')
                    lines.append(text.strip()[:500])
                    lines.append('')

            # 成本费用分析
            cost_analysis = main_ops.get('成本费用分析', {}) if isinstance(main_ops, dict) else {}
            if isinstance(cost_analysis, dict):
                text = cost_analysis.get('text', '')
                tables = cost_analysis.get('tables', [])
                if text:
                    lines.append('**成本费用分析**：')
                    lines.append(text.strip()[:500])
                    lines.append('')
                for table in tables:
                    self._format_mdna_table(lines, table)

        # 3.5 资本支出
        capex = ''
        if isinstance(operating, dict):
            capex = operating.get('资本性支出', '')
        lines.append('### 3.5 资本支出')
        lines.append('')
        if capex:
            lines.append(capex.strip())
        else:
            lines.append('*暂无数据*')
        lines.append('')

        # 产品产销数据（来自SinaReportAnalyzer）
        if d.product_data:
            product_revenue = d.product_data.get('product_revenue')
            if product_revenue and isinstance(product_revenue, dict):
                lines.append('### 产品收入成本明细')
                lines.append('')
                lines.append('| 产品 | 营业收入(千元) | 营业成本(千元) | 毛利率(%) |')
                lines.append('|------|--------------|--------------|----------|')
                for product, pdata in product_revenue.items():
                    rev = pdata.get('营业收入', '-')
                    cost = pdata.get('营业成本', '-')
                    margin = pdata.get('毛利率', '-')
                    rev_str = f'{rev:,.0f}' if isinstance(rev, (int, float)) else str(rev)
                    cost_str = f'{cost:,.0f}' if isinstance(cost, (int, float)) else str(cost)
                    margin_str = f'{margin:.2f}' if isinstance(margin, (int, float)) else str(margin)
                    lines.append(f'| {product} | {rev_str} | {cost_str} | {margin_str} |')
                lines.append('')

        self._format_source(lines, d, 'business')

    def _format_mdna_table(self, lines: list, table: dict):
        """格式化MD&A中的表格"""
        if not table or not isinstance(table, dict):
            return
        headers = table.get('headers', [])
        rows = table.get('rows', [])
        title = table.get('title', '')
        ttype = table.get('type', '')

        if not headers or not rows:
            return

        # 只显示特定类型的表格
        important_types = ['主营业务分品种', '主营业务分行业', '成本分析', '产品收入成本']
        if ttype not in important_types:
            return

        if title:
            lines.append(f'**{title}**')
            lines.append('')

        # 表头
        lines.append('| ' + ' | '.join(str(h) for h in headers[:8]) + ' |')
        lines.append('|' + '|'.join(['------' for _ in headers[:8]]) + '|')

        # 数据行（最多15行）
        for row in rows[:15]:
            cells = [str(c).replace('|', '/') for c in row[:8]]
            lines.append('| ' + ' | '.join(cells) + ' |')
        lines.append('')

    def _format_dividend(self, lines: list, d: CompanyReportData):
        """格式化分红送转章节"""
        if not d.dividend_data:
            lines.append('*暂无分红数据*')
            return

        # 表格
        lines.append('| 年度 | 每10股派息(元) | 每10股送转(股) | 分红总额(亿元) | 股息率(%) |')
        lines.append('|------|---------------|---------------|---------------|-----------|')

        for r in d.dividend_data:
            year = r.get('年度', '-')
            cash = r.get('每10股派息(元)')
            stock = r.get('每10股送转(股)')
            total = r.get('分红总额(亿元)')
            yrate = r.get('股息率(%)')

            cash_str = f'{cash:.2f}' if cash is not None else '-'
            stock_str = f'{stock:.2f}' if stock is not None else '-'
            total_str = f'{total:.2f}' if total is not None else '-'
            yrate_str = f'{yrate:.2f}' if yrate is not None else '-'

            lines.append(f'| {year} | {cash_str} | {stock_str} | {total_str} | {yrate_str} |')

        lines.append('')
        self._format_source(lines, d, 'dividend')

    def _format_peers(self, lines: list, d: CompanyReportData):
        """格式化行业可比公司章节"""
        if not d.peer_data:
            lines.append('*暂无可比公司数据*')
            return

        # 5.1 可比公司对比表
        lines.append('### 5.1 可比公司财务指标对比')
        lines.append('')

        # 表头
        cols = ['公司简称', '营业收入(亿元)', '净利润(亿元)', '毛利率(%)', 'ROE(%)']
        lines.append('| ' + ' | '.join(cols) + ' |')
        lines.append('|' + '|'.join(['------' for _ in cols]) + '|')

        for p in d.peer_data:
            name = p.get('公司简称', '-')
            rev = p.get('营业收入(亿元)')
            profit = p.get('净利润(亿元)')
            margin = p.get('毛利率(%)')
            roe = p.get('ROE(%)')

            rev_str = f'{rev:.2f}' if rev else '-'
            profit_str = f'{profit:.2f}' if profit else '-'
            margin_str = f'{margin:.2f}' if margin else '-'
            roe_str = f'{roe:.2f}' if roe else '-'

            # 标注目标公司
            name_display = f'**{name}**' if p.get('股票代码', '').replace('sh', '').replace('sz', '') == re.sub(r'[^0-9]', '', d.symbol) else name
            lines.append(f'| {name_display} | {rev_str} | {profit_str} | {margin_str} | {roe_str} |')

        lines.append('')

        # 5.2 公司地位分析
        lines.append('### 5.2 公司地位与特点')
        lines.append('')
        self._format_position_analysis(lines, d)
        lines.append('')
        self._format_source(lines, d, 'peers')

    def _format_position_analysis(self, lines: list, d: CompanyReportData):
        """基于数据分析公司在行业中的地位与特点"""
        metrics = d.financial_metrics
        peers = d.peer_data

        if not metrics or not peers:
            lines.append('*数据不足，无法分析*')
            return

        rank_info = compute_peer_rank(peers, d.symbol)
        if not rank_info:
            lines.append(f'{d.symbol} 在可比公司中未找到匹配数据。')
            return

        name = rank_info.get('target_name', d.symbol)
        total = rank_info.get('total', 0)
        rev_rank = rank_info.get('rank_by_revenue', {})
        margin_rank = rank_info.get('rank_by_margin', {})

        lines.append(f'**{name}** 在同行业可比公司中：')

        if rev_rank:
            r = rev_rank.get('rank', '?')
            lines.append(f'- 营业收入排名第 {r}/{total}，{rev_rank.get("tier", "")}')

        if margin_rank:
            r = margin_rank.get('rank', '?')
            tier = margin_rank.get('tier', '')
            lines.append(f'- 毛利率排名第 {r}/{total}，{tier}')

        # 分析特点
        competitiveness = d.business_info.get('核心竞争力', '') if isinstance(d.business_info, dict) else ''
        if competitiveness:
            lines.append('')
            lines.append('**核心特点**：')
            # 提取前3个要点
            points = [p.strip() for p in competitiveness.split('\n') if p.strip() and len(p.strip()) > 10][:3]
            for point in points:
                lines.append(f'- {point[:100]}')

    def _format_shareholder(self, lines: list, d: CompanyReportData):
        """格式化控股股东章节（委托到共享模块函数）"""
        sh = d.shareholder_data if d.shareholder_data else {}
        text = format_shareholder_section(sh)
        lines.append(text)

    def _format_assessment(self, lines: list, d: CompanyReportData):
        """格式化综合评价章节"""
        metrics = d.financial_metrics
        if not metrics:
            lines.append('*数据不足，无法评价*')
            return

        years = d.years
        if not years:
            return

        latest_year = years[-1]
        prev_year = years[-2] if len(years) >= 2 else None

        # 6.1 盈利能力
        lines.append('### 6.1 盈利能力')
        lines.append('')
        gross_margin = metrics.get('毛利率(%)', {})
        net_margin = metrics.get('净利率(%)', {})
        roe = metrics.get('ROE(%)', {})

        self._assess_trend(lines, '毛利率', gross_margin, years, '%', higher_better=True)
        self._assess_trend(lines, '净利率', net_margin, years, '%', higher_better=True)
        self._assess_level(lines, 'ROE', roe, latest_year, '%', [15, 10], ['优秀', '良好', '一般'])
        lines.append('')

        # 6.2 成长能力
        lines.append('### 6.2 成长能力')
        lines.append('')
        rev_growth = metrics.get('营收增长率(%)', {})
        profit_growth = metrics.get('净利润增长率(%)', {})
        self._assess_trend(lines, '营收增长率', rev_growth, years, '%', higher_better=True)
        self._assess_trend(lines, '净利润增长率', profit_growth, years, '%', higher_better=True)
        lines.append('')

        # 6.3 财务健康度
        lines.append('### 6.3 财务健康度')
        lines.append('')
        debt_ratio = metrics.get('资产负债率(%)', {})
        self._assess_trend(lines, '资产负债率', debt_ratio, years, '%', higher_better=False)
        self._assess_level(lines, '资产负债率', debt_ratio, latest_year, '%',
                          [60, 50], ['偏高', '适中', '稳健'])
        lines.append('')

        # 6.4 现金流质量
        lines.append('### 6.4 现金流质量')
        lines.append('')
        ocf = metrics.get('经营活动净现金流(亿元)', {})
        fcf = metrics.get('自由现金流(亿元)', {})
        profit = metrics.get('归母净利润(亿元)', {})

        # 净现比分析
        cash_flow_results = compute_cash_flow_quality(ocf, profit, fcf, years)
        for item in cash_flow_results:
            y = item['year']
            if 'net_cash_ratio' in item:
                lines.append(f'- {y}年净现比（经营现金流/净利润）：{item["net_cash_ratio"]:.2f}，{item["quality"]}')
            if 'fcf' in item:
                lines.append(f'- {y}年自由现金流：{item["fcf"]:.2f}亿元，{item["fcf_status"]}')
        lines.append('')

        # 6.5 分红回报
        lines.append('### 6.5 分红回报')
        lines.append('')
        div = compute_dividend_analysis(d.dividend_data)
        if div.get('years', 0) > 0:
            lines.append(f'- 近{div["years"]}年分红次数：{div["years"]}次')
            if div.get('avg_yield'):
                lines.append(f'- 平均股息率：{div["avg_yield"]:.2f}%')
            if div.get('latest_yield'):
                lines.append(f'- 最新股息率：{div["latest_yield"]:.2f}%')
            level = div.get('level', '')
            if level == '丰厚':
                lines.append('- 分红回报较为丰厚')
            elif level == '适中':
                lines.append('- 分红回报适中')
            else:
                lines.append('- 分红回报偏低')
        else:
            lines.append('*暂无分红数据*')
        lines.append('')

        # 6.6 总体评价
        lines.append('### 6.6 总体评价')
        lines.append('')
        self._overall_assessment(lines, d)

    def _assess_trend(self, lines: list, name: str, values: Dict[str, Optional[float]],
                      years: List[str], unit: str, higher_better: bool = True):
        """评估指标趋势"""
        trend = compute_trend(values, years)
        if trend.get('latest') is None:
            return

        latest = trend['latest']
        change = trend.get('change')
        if change is not None:
            direction = trend['direction']
            abs_change = trend['abs_change']
            lines.append(f'- {name}：{latest:.2f}{unit}，同比{direction}{abs_change:.2f}{unit}')
        else:
            lines.append(f'- {name}：{latest:.2f}{unit}')

    def _assess_level(self, lines: list, name: str, values: Dict[str, Optional[float]],
                      year: str, unit: str, thresholds: List[float], labels: List[str]):
        """评估指标水平"""
        val = values.get(year)
        if val is None:
            return

        level = assess_level(val, thresholds, labels)
        lines.append(f'- {name}：{val:.2f}{unit}，水平{level}')

    def _overall_assessment(self, lines: list, d: CompanyReportData):
        """生成总体评价"""
        metrics = d.financial_metrics
        years = d.years
        if not metrics or not years:
            return

        name = metrics.get('公司名称', d.symbol)

        assessments = compute_overall_assessment(metrics, years, d.dividend_data)

        # 汇总
        if assessments and assessments != ['数据不足']:
            lines.append(f'**{name}** 综合评价：' + '，'.join(assessments) + '。')
        else:
            lines.append(f'**{name}** 数据不足，无法做出综合评价。')

        # 风险提示
        lines.append('')
        lines.append('**风险提示**：本报告基于公开财务数据生成，仅供参考，不构成投资建议。')

    @staticmethod
    def _format_source(lines: list, d: CompanyReportData, key: str):
        """添加数据来源标注"""
        source = d.sources.get(key, '')
        if source:
            lines.append(f'> 数据来源：{source}')
