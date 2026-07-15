"""财务数据分析核心模块

提供纯数据计算函数，不依赖任何格式化逻辑。
供 formatter.py（库路径）和 format_report.py（Skill路径）共用。
"""
import re
from typing import Dict, List, Optional, Any, Tuple


def compute_trend(values: Dict[str, Optional[float]],
                  years: List[str]) -> Dict[str, Any]:
    """计算指标趋势

    Args:
        values: {年份: 值} 字典
        years: 年份列表（升序，最近一年在最后）

    Returns:
        {'latest': 最新值, 'prev': 前一年值, 'change': 变化量,
         'direction': '上升'|'下降'|'持平', 'abs_change': 绝对值}
    """
    latest = values.get(years[-1]) if years else None
    prev = values.get(years[-2]) if len(years) >= 2 else None
    change = (latest - prev) if (latest is not None and prev is not None) else None

    if change is None:
        direction = '未知'
    elif change > 0:
        direction = '上升'
    elif change < 0:
        direction = '下降'
    else:
        direction = '持平'

    return {
        'latest': latest,
        'prev': prev,
        'change': change,
        'direction': direction,
        'abs_change': abs(change) if change is not None else None,
    }


def assess_level(value: Optional[float],
                 thresholds: List[float],
                 labels: List[str]) -> str:
    """评估指标水平

    Example:
        assess_level(12, [15, 10], ['优秀', '良好', '一般']) -> '良好'

    Args:
        value: 指标值
        thresholds: 阈值列表（从高到低），如 [15, 10]
        labels: 标签列表（与阈值对应），如 ['优秀', '良好', '一般']

    Returns:
        水平标签，value为None时返回'数据不足'
    """
    if value is None:
        return '数据不足'
    if len(thresholds) < 1 or len(labels) < 2:
        return '数据不足'
    if value >= thresholds[0]:
        return labels[0]
    if len(thresholds) < 2 or len(labels) < 3:
        return '数据不足'
    if value >= thresholds[1]:
        return labels[1]
    return labels[2]


def compute_cash_flow_quality(ocf: Dict[str, Optional[float]],
                               profit: Dict[str, Optional[float]],
                               fcf: Dict[str, Optional[float]],
                               years: List[str]) -> List[Dict[str, Any]]:
    """计算现金流质量指标（净现比、自由现金流状况）

    Args:
        ocf: 经营活动净现金流 {年份: 值}
        profit: 归母净利润 {年份: 值}
        fcf: 自由现金流 {年份: 值}
        years: 年份列表

    Returns:
        [{'year': '2024', 'net_cash_ratio': 1.2, 'quality': '优秀',
          'fcf': 70.08, 'fcf_status': '充裕'}, ...]
    """
    results = []
    for y in years[-3:]:
        o = ocf.get(y)
        p = profit.get(y)
        f = fcf.get(y)
        item: Dict[str, Any] = {'year': y}

        if o is not None and p is not None and p > 0:
            ratio = o / p
            item['net_cash_ratio'] = round(ratio, 2)
            item['quality'] = '优秀' if ratio >= 1.0 else ('良好' if ratio >= 0.7 else '需关注')

        if f is not None:
            item['fcf'] = f
            item['fcf_status'] = '充裕' if f > 0 else '为负'

        results.append(item)
    return results


def compute_dividend_analysis(dividend_data: List[Dict]) -> Dict[str, Any]:
    """计算分红分析

    Args:
        dividend_data: 分红数据列表，每项包含 '年度', '每10股派息(元)',
                      '每10股送转(股)', '分红总额(亿元)', '股息率(%)'

    Returns:
        {'years': N, 'avg_yield': 2.5, 'latest_yield': 3.0,
         'level': '适中', ...}
    """
    if not dividend_data:
        return {'years': 0}

    yields = [r.get('股息率(%)') for r in dividend_data if r.get('股息率(%)') is not None]
    avg_yield = sum(yields) / len(yields) if yields else 0
    latest_yield = dividend_data[0].get('股息率(%)') if dividend_data else None
    level = '丰厚' if avg_yield >= 3 else ('适中' if avg_yield >= 1 else '偏低')

    return {
        'years': len(dividend_data),
        'avg_yield': round(avg_yield, 2) if yields else None,
        'latest_yield': round(latest_yield, 2) if latest_yield else None,
        'level': level,
    }


def compute_peer_rank(peers: List[Dict], target_symbol: str) -> Dict[str, Any]:
    """计算同行排名

    Args:
        peers: 可比公司列表，每项包含 '公司简称', '股票代码',
               '营业收入(亿元)', '毛利率(%)', '净利润(亿元)', 'ROE(%)'
        target_symbol: 目标公司股票代码，如 '600585'

    Returns:
        {'rank_by_revenue': {'rank': 1, 'total': 8, 'tier': '第一梯队'},
         'rank_by_margin': {...}, 'rank_by_roe': {...},
         'target_name': '海螺水泥', 'total': 8}
    """
    if not peers:
        return {}

    stock_id = re.sub(r'[^0-9]', '', target_symbol)
    target_peer = None
    for p in peers:
        if re.sub(r'[^0-9]', '', p.get('股票代码', '')) == stock_id:
            target_peer = p
            break

    if not target_peer:
        return {}

    name = target_peer.get('公司简称', target_symbol)
    total = len(peers)

    def _calc_rank(items: List[Tuple[str, float]], target_name: str) -> Dict:
        """计算单项排名"""
        sorted_items = sorted(items, key=lambda x: x[1], reverse=True)
        rank = next((i + 1 for i, (n, _) in enumerate(sorted_items) if n == target_name), total)
        if rank <= total // 3:
            tier = '第一梯队'
        elif rank <= total * 2 // 3:
            tier = '中游水平'
        else:
            tier = '下游水平'
        return {'rank': rank, 'total': total, 'tier': tier}

    result: Dict[str, Any] = {
        'target_name': name,
        'total': total,
    }

    # 营业收入排名
    all_revenue = [(p.get('公司简称', ''), p.get('营业收入(亿元)', 0) or 0) for p in peers]
    result['rank_by_revenue'] = _calc_rank(all_revenue, name)

    # 毛利率排名
    all_margin = [(p.get('公司简称', ''), p.get('毛利率(%)', 0) or 0) for p in peers]
    result['rank_by_margin'] = _calc_rank(all_margin, name)

    # ROE排名
    all_roe = [(p.get('公司简称', ''), p.get('ROE(%)', 0) or 0) for p in peers]
    result['rank_by_roe'] = _calc_rank(all_roe, name)

    # 净利润排名
    all_profit = [(p.get('公司简称', ''), p.get('净利润(亿元)', 0) or 0) for p in peers]
    result['rank_by_profit'] = _calc_rank(all_profit, name)

    return result


def compute_overall_assessment(metrics: Dict[str, Dict],
                                years: List[str],
                                dividend_data: List[Dict]) -> List[str]:
    """生成各维度评价列表

    Args:
        metrics: {指标名: {年份: 值}}（支持带/不带单位键名）
        years: 年份列表
        dividend_data: 分红数据列表

    Returns:
        ['盈利能力优秀', '成长性较好', '财务稳健', '现金流健康', ...]
    """
    assessments: List[str] = []
    if not metrics or not years:
        return ['数据不足']

    latest = years[-1]

    # 盈利能力（支持带单位和不带单位的键名）
    roe = _get_metric(metrics, 'ROE(%)', 'ROE').get(latest)
    gross_margin = _get_metric(metrics, '毛利率(%)', '毛利率').get(latest)
    if roe is not None and gross_margin is not None:
        if roe >= 15 and gross_margin >= 30:
            assessments.append('盈利能力优秀')
        elif roe >= 10 and gross_margin >= 20:
            assessments.append('盈利能力良好')
        else:
            assessments.append('盈利能力一般')

    # 成长能力
    rev_growth = _get_metric(metrics, '营收增长率(%)', '营收增长率').get(latest)
    if rev_growth is not None:
        if rev_growth > 10:
            assessments.append('成长性较好')
        elif rev_growth > 0:
            assessments.append('增长放缓')
        else:
            assessments.append('营收下滑')

    # 财务健康
    debt = _get_metric(metrics, '资产负债率(%)', '资产负债率').get(latest)
    if debt is not None:
        if debt <= 40:
            assessments.append('财务稳健')
        elif debt <= 60:
            assessments.append('负债适中')
        else:
            assessments.append('负债偏高')

    # 现金流
    ocf = _get_metric(metrics, '经营活动净现金流(亿元)', '经营现金流').get(latest)
    profit = _get_metric(metrics, '归母净利润(亿元)', '归母净利润').get(latest)
    if ocf is not None and profit is not None and profit > 0:
        if ocf / profit >= 1.0:
            assessments.append('现金流健康')
        else:
            assessments.append('现金流需关注')

    # 分红
    if dividend_data:
        yields = [r.get('股息率(%)') for r in dividend_data if r.get('股息率(%)') is not None]
        if yields and sum(yields) / len(yields) >= 2:
            assessments.append('分红回报良好')

    return assessments


def _get_metric(metrics: Dict[str, Dict], *keys: str) -> Dict:
    """从指标字典中查找指标，支持多个候选键名

    metrics 中的键可能是 '营业收入'（无单位）或 '营业收入(亿元)'（含单位）。
    依次尝试每个键，返回第一个有值的。
    """
    for k in keys:
        v = metrics.get(k, {})
        if v:
            return v
    return {}


def compute_dashboard(metrics: Dict[str, Dict],
                      years: List[str],
                      peers: Any,
                      dividend_data: List[Dict],
                      symbol: str) -> Dict[str, Any]:
    """生成完整的分析仪表盘（所有分析一次计算）

    这是顶层函数，结果写入 raw_data.json 的 '_auto_analysis' 字段。
    Claude 阅读此字段后，基于预分析结果写深度解读。

    Args:
        metrics: {指标名: {年份: 值}}（键名可以是 '营业收入' 或 '营业收入(亿元)'）
        years: 年份列表
        peers: 同行数据（支持 dict 含 peers 列表 或 裸列表）
        dividend_data: 分红数据列表
        symbol: 股票代码

    Returns:
        {'trends': {...}, 'cash_flow': [...], 'dividend': {...},
         'peer_rank': {...}, 'assessment': [...], 'business_summary': '',
         'assessment_text': ''}
    """
    # 提取同行列表
    if isinstance(peers, dict):
        peers_list = peers.get('peers', [])
    else:
        peers_list = peers or []

    # 趋势分析 - 关键指标（支持带单位和不带单位的键名）
    key_indicators = [
        ('营业收入(亿元)', '营业收入'),
        ('归母净利润(亿元)', '归母净利润'),
        ('毛利率(%)', '毛利率'),
        ('净利率(%)', '净利率'),
        ('ROE(%)', 'ROE'),
        ('营收增长率(%)', '营收增长率'),
        ('净利润增长率(%)', '净利润增长率'),
        ('经营活动净现金流(亿元)', '经营现金流'),
        ('自由现金流(亿元)', '自由现金流'),
        ('资产负债率(%)', '资产负债率'),
    ]
    trends = {}
    for keys in key_indicators:
        v = _get_metric(metrics, *keys)
        if v and any(v.get(y) is not None for y in years):
            trends[keys[0]] = compute_trend(v, years)

    # 现金流质量
    ocf = _get_metric(metrics, '经营活动净现金流(亿元)', '经营现金流')
    profit = _get_metric(metrics, '归母净利润(亿元)', '归母净利润')
    fcf = _get_metric(metrics, '自由现金流(亿元)', '自由现金流')
    cash_flow = compute_cash_flow_quality(ocf, profit, fcf, years)

    # 分红分析
    dividend = compute_dividend_analysis(dividend_data)

    # 同行排名
    peer_rank = compute_peer_rank(peers_list, symbol)

    # 综合评价
    assessment = compute_overall_assessment(metrics, years, dividend_data)

    # 业务摘要文本（Claude 无数据时的回退提示）
    business_summary = _make_business_summary(metrics, years, trends)

    # 综合评价文本
    assessment_text = _make_assessment_text(assessment, metrics, years)

    return {
        'trends': trends,
        'cash_flow': cash_flow,
        'dividend': dividend,
        'peer_rank': peer_rank,
        'assessment': assessment,
        'business_summary': business_summary,
        'assessment_text': assessment_text,
    }


def _make_business_summary(metrics: Dict[str, Dict],
                            years: List[str],
                            trends: Dict[str, Any]) -> str:
    """生成业务摘要文本"""
    if not metrics or not years:
        return '*数据不足，无法生成业务分析*'

    latest = years[-1]
    rev = metrics.get('营业收入(亿元)', {}).get(latest)
    profit = metrics.get('归母净利润(亿元)', {}).get(latest)
    rev_trend = trends.get('营收增长率(%)', {})

    parts = []
    if rev is not None:
        parts.append(f'最新年度（{latest}）营业收入{rev:.2f}亿元')

    if profit is not None:
        parts.append(f'归母净利润{profit:.2f}亿元')

    rev_growth = rev_trend.get('change') if rev_trend else None
    if rev_growth is not None:
        direction = rev_trend.get('direction', '')
        abs_val = rev_trend.get('abs_change', 0)
        parts.append(f'营收同比{direction}{abs_val:.2f}个百分点')

    text = '，'.join(parts) if parts else '*暂无业务分析数据*'
    return text


def _make_assessment_text(assessment: List[str],
                           metrics: Dict[str, Dict],
                           years: List[str]) -> str:
    """生成综合评价文本"""
    if not assessment or assessment == ['数据不足']:
        return '*暂无综合评价*'

    name = metrics.get('公司名称', '') if metrics else ''
    if name and isinstance(metrics, dict):
        pass

    combined = '；'.join(assessment)
    text = f'整体来看，公司{combined}。'
    return text
