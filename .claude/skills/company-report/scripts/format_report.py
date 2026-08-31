"""报告格式化脚本

将原始数据和Claude生成的分析文本组装成最终Markdown报告。
用法: python format_report.py <raw_data.json> [--output report.md]
"""
import sys
import json
import argparse
from pathlib import Path
from datetime import date

# 确保项目根目录在 path 中
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from xueqiu_finance.reports.formatter import format_shareholder_section


def format_financial_table(metrics: dict, years: list) -> str:
    """格式化核心财务指标表格"""
    # 指标显示顺序
    display_order = [
        ('营业收入', '亿元'), ('营收增长率', '%'),
        ('归母净利润', '亿元'), ('净利润增长率', '%'),
        ('毛利率', '%'), ('净利率', '%'), ('ROE', '%'),
        ('经营现金流', '亿元'), ('自由现金流', '亿元'),
        ('资产负债率', '%'),
    ]

    lines = []
    # 表头
    header = '| 指标 | ' + ' | '.join(years) + ' |'
    sep = '|------|' + '|'.join(['------' for _ in years]) + ' |'
    lines.append(header)
    lines.append(sep)

    for name, unit in display_order:
        values = metrics.get(name, {})
        if not values:
            continue
        label = f'{name}({unit})' if unit else name
        cells = [f'| {label} |']
        for y in years:
            v = values.get(y)
            cells.append(f' {v:.2f} |' if v is not None else ' - |')
        lines.append(''.join(cells))

    return '\n'.join(lines)


def format_dividend_table(dividend_data: list) -> str:
    """格式化分红送转表格"""
    if not dividend_data:
        return '*暂无分红数据*'

    lines = [
        '| 年度 | 每10股派息(元) | 每10股送转(股) | 分红总额(亿元) |',
        '|------|---------------|---------------|---------------|',
    ]
    for r in dividend_data:
        year = r.get('年度', '-')
        cash = r.get('每10股派息(元)')
        stock = r.get('每10股送转(股)')
        total = r.get('分红总额(亿元)')
        c = f'{cash:.2f}' if cash is not None else '-'
        s = f'{stock:.2f}' if stock is not None else '-'
        t = f'{total:.2f}' if total is not None else '-'
        lines.append(f'| {year} | {c} | {s} | {t} |')
    return '\n'.join(lines)


def format_peers_table(peers: list) -> str:
    """格式化可比公司对比表"""
    if not peers:
        return '*暂无可比公司数据*'

    lines = [
        '| 公司 | 营业收入(亿元) | 净利润(亿元) | 毛利率(%) | ROE(%) |',
        '|------|--------------|-------------|----------|--------|',
    ]
    for p in peers:
        name = p.get('公司简称', '-')
        rev = p.get('营业收入(亿元)')
        np_ = p.get('净利润(亿元)')
        gm = p.get('毛利率(%)')
        roe = p.get('ROE(%)')
        r = f'{rev:.2f}' if rev else '-'
        n = f'{np_:.2f}' if np_ else '-'
        g = f'{gm:.2f}' if gm else '-'
        ro = f'{roe:.2f}' if roe else '-'
        lines.append(f'| {name} | {r} | {n} | {g} | {ro} |')
    return '\n'.join(lines)


def build_report(raw: dict, business_analysis: str, assessment: str) -> str:
    """组装最终报告

    Args:
        raw: collect_data.py输出的raw_data.json
        business_analysis: Claude生成的业务分析文本
        assessment: Claude生成的综合评价文本
    """
    fin = raw.get('financial', {})
    symbol = raw.get('symbol', '')
    name = fin.get('name', symbol)
    years = fin.get('years', [])
    metrics = fin.get('metrics', {})
    latest_q = fin.get('latest_quarter', {})
    dividend = raw.get('dividend', [])
    peers_data = raw.get('peers', {})
    # peers_data 可以是 dict（含 industry_name 和 peers）或 list（--skip-peers 时为空列表）
    if isinstance(peers_data, dict):
        industry = peers_data.get('industry_name', '') or fin.get('industry_name', '')
    else:
        industry = fin.get('industry_name', '')
    report_date = raw.get('report_date', date.today().strftime('%Y-%m-%d'))

    # 自动分析数据（由 collect_data.py 中的 compute_dashboard 生成）
    auto = raw.get('_auto_analysis', {})

    lines = []

    # 标题
    lines.append(f'# {name}({symbol}) 财务分析报告')
    lines.append('')

    # 数据不完整提示
    dq = raw.get('_data_quality', {})
    overall = dq.get('summary', {}).get('overall_status', 'ok')
    if overall == 'degraded':
        warnings = dq.get('summary', {}).get('warnings', [])
        warning_text = '；'.join(warnings[:3]) if warnings else '关键数据大量缺失'
        lines.append(f'> ⚠ **数据采集不完整**：{warning_text}。部分章节分析可能受限，缺失数据已标注"数据暂缺"。')
        lines.append('')
    elif overall == 'partial':
        biz_missing = dq.get('business', {}).get('mdna_years_missing', [])
        if biz_missing:
            lines.append(f'> 📋 **数据部分缺失**：MD&A在{",".join(biz_missing)}年数据缺失，对应年份业务分析已标注"数据暂缺"。')
            lines.append('')
    # 新浪财经仅PDF附件提示
    biz_dq = dq.get('business', {})
    att_years = biz_dq.get('attachment_only_years', [])
    if att_years:
        lines.append(f'> 📎 **PDF附件提示**：新浪财经对{",".join(att_years)}年年报仅提供PDF附件，无HTML版MD&A。建议使用 `--pdf` 参数补充提取。')
        lines.append('')

    lines.append(f'> 报告日期：{report_date} | 数据来源：雪球网、新浪财经、东方财富')
    lines.append('')

    # 一、公司概况
    lines.append('## 一、公司概况')
    lines.append('')
    overview = raw.get('overview', {})
    if overview and 'error' not in overview:
        if overview.get('name'):
            lines.append(f'- **公司名称**：{overview["name"]}')
        lines.append(f'- **股票代码**：{symbol}')
        if industry:
            lines.append(f'- **行业**：{industry}')
        if overview.get('market_cap'):
            lines.append(f'- **总市值**：{overview["market_cap"]:.0f}亿元')
        if overview.get('price'):
            change = overview.get('change_pct', 0)
            sign = '+' if change > 0 else ''
            lines.append(f'- **最新价**：{overview["price"]:.2f}元（{sign}{change:.2f}%）')
        if overview.get('pe_dynamic'):
            lines.append(f'- **动态PE**：{overview["pe_dynamic"]:.2f}')
        if overview.get('pb'):
            lines.append(f'- **PB**：{overview["pb"]:.2f}')
        if overview.get('turnover_rate'):
            lines.append(f'- **换手率**：{overview["turnover_rate"]:.2f}%')
    else:
        if industry:
            lines.append(f'- **行业**：{industry}')
        lines.append(f'- **股票代码**：{symbol}')
    lines.append('')

    # 二、核心财务指标
    lines.append('## 二、核心财务指标')
    lines.append('')
    if metrics and years:
        lines.append(format_financial_table(metrics, years))
    else:
        lines.append('*暂无财务指标数据*')
    lines.append('')

    if latest_q:
        label = latest_q.get('label', '')
        if label:
            lines.append(f'**最近一季（{label}）**：')
            for k, v in latest_q.items():
                if k != 'label' and v is not None:
                    lines.append(f'- {k}：{v:.2f}亿元' if '亿元' not in k else f'- {k}：{v:.2f}')
            lines.append('')

    lines.append('> 数据来源：雪球网财务数据API')
    lines.append('')

    # 三、业务分析（Claude生成，自动分析回退）
    lines.append('## 三、业务分析')
    lines.append('')
    if business_analysis:
        lines.append(business_analysis)
    elif auto.get('business_summary'):
        lines.append(auto['business_summary'])
    else:
        lines.append('*暂无业务分析数据*')
    lines.append('')

    # 四、分红送转
    lines.append('## 四、分红送转')
    lines.append('')
    lines.append(format_dividend_table(dividend))
    lines.append('')
    lines.append('> 数据来源：东方财富分红送转API')
    lines.append('')

    # 五、行业地位与可比公司
    lines.append('## 五、行业地位与可比公司')
    lines.append('')
    peers_list = peers_data.get('peers', []) if isinstance(peers_data, dict) else peers_data
    lines.append(format_peers_table(peers_list))
    lines.append('')

    # 六、综合评价（Claude生成，自动分析回退）
    lines.append('## 六、综合评价')
    lines.append('')
    if assessment:
        lines.append(assessment)
    elif auto.get('assessment_text'):
        lines.append(auto['assessment_text'])
    else:
        lines.append('*暂无综合评价*')
    lines.append('')

    # 七、控股股东
    lines.append('## 七、控股股东')
    lines.append('')
    shareholder = raw.get('shareholder', {})
    lines.append(format_shareholder_section(shareholder))
    if shareholder and 'error' not in shareholder:
        lines.append('')
        lines.append('> 数据来源：东方财富股东研究API')
    lines.append('')

    # 风险提示
    lines.append('---')
    lines.append('')
    lines.append('**风险提示**：本报告基于公开财务数据生成，仅供参考，不构成投资建议。')

    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description='格式化报告')
    parser.add_argument('raw_data', help='raw_data.json路径')
    parser.add_argument('--business-analysis', help='业务分析文本文件路径')
    parser.add_argument('--assessment', help='综合评价文本文件路径')
    parser.add_argument('--output', help='输出文件路径')
    args = parser.parse_args()

    with open(args.raw_data, 'r', encoding='utf-8') as f:
        raw = json.load(f)

    business_analysis = ''
    if args.business_analysis and Path(args.business_analysis).exists():
        business_analysis = Path(args.business_analysis).read_text(encoding='utf-8')

    assessment = ''
    if args.assessment and Path(args.assessment).exists():
        assessment = Path(args.assessment).read_text(encoding='utf-8')

    report = build_report(raw, business_analysis, assessment)

    output = args.output
    if not output:
        raw_path = Path(args.raw_data)
        parts = raw_path.parts
        # data/reports_v2/raw/<code>_<公司>/raw_data.json → data/reports_v2/final/<code>_<公司>/report.md
        if 'reports_v2' in parts and 'raw' in parts:
            final_dir = raw_path.parent.parent.parent / 'final' / raw_path.parent.name
            final_dir.mkdir(parents=True, exist_ok=True)
            output = str(final_dir / 'report.md')
        else:
            output = str(raw_path.parent / 'report.md')  # 旧/自定义目录：与 raw_data 同目录
    Path(output).write_text(report, encoding='utf-8')
    print(f'报告已保存: {output}')


if __name__ == '__main__':
    main()
