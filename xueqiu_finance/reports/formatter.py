"""报告格式化模块

将采集的结构化数据格式化为Markdown/PDF/DOCX报告。
"""
import re
from datetime import date
from typing import Optional, List, Dict, Any

from xueqiu_finance.reports.data_collector import CompanyReportData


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
                            yoy_str = f'，同比{yoy:+.2f}%' if yoy is not None else ''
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
                            yoy_str = f'，同比{yoy:+.2f}%' if yoy is not None else ''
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
                            yoy_str = f'，同比变动{yoy_pp:+.2f}个百分点' if yoy_pp is not None else ''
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

        # 找到目标公司在可比公司中的排名
        stock_id = re.sub(r'[^0-9]', '', d.symbol)
        target_peer = None
        for p in peers:
            if re.sub(r'[^0-9]', '', p.get('股票代码', '')) == stock_id:
                target_peer = p
                break

        if not target_peer:
            lines.append(f'{d.symbol} 在可比公司中未找到匹配数据。')
            return

        name = target_peer.get('公司简称', d.symbol)

        # 按营业收入排名
        all_revenue = [(p.get('公司简称', ''), p.get('营业收入(亿元)', 0) or 0) for p in peers]
        all_revenue.sort(key=lambda x: x[1], reverse=True)
        rank = next((i + 1 for i, (n, _) in enumerate(all_revenue) if n == name), len(all_revenue))

        # 按毛利率排名
        all_margin = [(p.get('公司简称', ''), p.get('毛利率(%)', 0) or 0) for p in peers]
        all_margin.sort(key=lambda x: x[1], reverse=True)
        margin_rank = next((i + 1 for i, (n, _) in enumerate(all_margin) if n == name), len(all_margin))

        total = len(peers)

        lines.append(f'**{name}** 在同行业可比公司中：')
        lines.append(f'- 营业收入排名第 {rank}/{total}，')
        if rank <= total // 3:
            lines[-1] += '处于行业第一梯队'
        elif rank <= total * 2 // 3:
            lines[-1] += '处于行业中游水平'
        else:
            lines[-1] += '处于行业下游水平'

        lines.append(f'- 毛利率排名第 {margin_rank}/{total}，')
        target_margin = target_peer.get('毛利率(%)', 0) or 0
        if margin_rank <= total // 3:
            lines[-1] += '盈利能力领先'
        elif target_margin > 0:
            lines[-1] += '盈利能力中等'
        else:
            lines[-1] += '盈利数据待确认'

        # 分析特点
        competitiveness = d.business_info.get('核心竞争力', '') if isinstance(d.business_info, dict) else ''
        if competitiveness:
            lines.append('')
            lines.append('**核心特点**：')
            # 提取前3个要点
            points = [p.strip() for p in competitiveness.split('\n') if p.strip() and len(p.strip()) > 10][:3]
            for point in points:
                lines.append(f'- {point[:100]}')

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
        for y in years[-3:]:
            o = ocf.get(y)
            p = profit.get(y)
            if o is not None and p is not None and p > 0:
                ratio = o / p
                quality = '优秀' if ratio >= 1.0 else ('良好' if ratio >= 0.7 else '需关注')
                lines.append(f'- {y}年净现比（经营现金流/净利润）：{ratio:.2f}，{quality}')

        # 自由现金流
        for y in years[-3:]:
            f = fcf.get(y)
            if f is not None:
                status = '充裕' if f > 0 else '为负'
                lines.append(f'- {y}年自由现金流：{f:.2f}亿元，{status}')
        lines.append('')

        # 6.5 分红回报
        lines.append('### 6.5 分红回报')
        lines.append('')
        if d.dividend_data:
            # 连续分红年数
            div_years = len(d.dividend_data)
            # 平均股息率
            yields = [r.get('股息率(%)') for r in d.dividend_data if r.get('股息率(%)') is not None]
            avg_yield = sum(yields) / len(yields) if yields else 0
            # 最新股息率
            latest_yield = d.dividend_data[0].get('股息率(%)') if d.dividend_data else None

            lines.append(f'- 近{div_years}年分红次数：{div_years}次')
            if avg_yield:
                lines.append(f'- 平均股息率：{avg_yield:.2f}%')
            if latest_yield:
                lines.append(f'- 最新股息率：{latest_yield:.2f}%')
            if avg_yield >= 3:
                lines.append('- 分红回报较为丰厚')
            elif avg_yield >= 1:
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
        if not values:
            return

        latest = values.get(years[-1])
        if latest is None:
            return

        if len(years) >= 2:
            prev = values.get(years[-2])
            if prev is not None:
                change = latest - prev
                direction = '上升' if change > 0 else ('下降' if change < 0 else '持平')
                abs_change = abs(change)
                lines.append(f'- {name}：{latest:.2f}{unit}，同比{direction}{abs_change:.2f}{unit}')
                return

        lines.append(f'- {name}：{latest:.2f}{unit}')

    def _assess_level(self, lines: list, name: str, values: Dict[str, Optional[float]],
                      year: str, unit: str, thresholds: List[float], labels: List[str]):
        """评估指标水平"""
        val = values.get(year)
        if val is None:
            return

        if val >= thresholds[0]:
            level = labels[0]
        elif val >= thresholds[1]:
            level = labels[1]
        else:
            level = labels[2]

        lines.append(f'- {name}：{val:.2f}{unit}，水平{level}')

    def _overall_assessment(self, lines: list, d: CompanyReportData):
        """生成总体评价"""
        metrics = d.financial_metrics
        years = d.years
        if not metrics or not years:
            return

        latest = years[-1]
        name = metrics.get('公司名称', d.symbol)

        # 收集各维度评价
        assessments = []

        # 盈利能力
        roe = metrics.get('ROE(%)', {}).get(latest)
        gross_margin = metrics.get('毛利率(%)', {}).get(latest)
        if roe is not None and gross_margin is not None:
            if roe >= 15 and gross_margin >= 30:
                assessments.append('盈利能力优秀')
            elif roe >= 10 and gross_margin >= 20:
                assessments.append('盈利能力良好')
            else:
                assessments.append('盈利能力一般')

        # 成长能力
        rev_growth = metrics.get('营收增长率(%)', {}).get(latest)
        profit_growth = metrics.get('净利润增长率(%)', {}).get(latest)
        if rev_growth is not None:
            if rev_growth > 10:
                assessments.append('成长性较好')
            elif rev_growth > 0:
                assessments.append('增长放缓')
            else:
                assessments.append('营收下滑')

        # 财务健康
        debt = metrics.get('资产负债率(%)', {}).get(latest)
        if debt is not None:
            if debt <= 40:
                assessments.append('财务稳健')
            elif debt <= 60:
                assessments.append('负债适中')
            else:
                assessments.append('负债偏高')

        # 现金流
        ocf = metrics.get('经营活动净现金流(亿元)', {}).get(latest)
        fcf = metrics.get('自由现金流(亿元)', {}).get(latest)
        profit = metrics.get('归母净利润(亿元)', {}).get(latest)
        if ocf is not None and profit is not None and profit > 0:
            if ocf / profit >= 1.0:
                assessments.append('现金流健康')
            else:
                assessments.append('现金流需关注')

        # 分红
        if d.dividend_data:
            yields = [r.get('股息率(%)') for r in d.dividend_data if r.get('股息率(%)') is not None]
            if yields and sum(yields) / len(yields) >= 2:
                assessments.append('分红回报良好')

        # 汇总
        if assessments:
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
