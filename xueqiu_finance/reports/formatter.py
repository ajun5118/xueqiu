"""报告格式化模块（精简版）

该文件现只保留被 skill 采集流程借用的模块级函数 `format_shareholder_section`。

原模板报告管线（`ReportFormatter` / `data_collector.CompanyDataAggregator` /
`company.CompanyReport`）已于 2026-08-31 退役——它们仅彼此与包的 __init__ 自引用、
无任何外部消费者。全量代码已移送备份（未删除）：
`_archive/dead_pipeline_2026-08-31/xueqiu_finance_reports/`。
"""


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