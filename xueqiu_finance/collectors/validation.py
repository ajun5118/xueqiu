"""数据完整性校验

校验采集数据完整性，生成 _data_quality 报告。
"""

# 关键章节关键词：用于检查MD&A核心内容的年份覆盖
# 格式：(规范名称, [匹配关键词列表])
KEY_SECTION_PATTERNS = [
    ("核心竞争力", ["核心竞争力"]),
    ("主营业务", ["主要业务", "主营业务"]),
    ("经营情况", ["经营情况", "经营分析"]),
    ("收入和成本分析", ["收入和成本分析", "收入分析", "营业收入分析"]),
    ("行业概况", ["行业概况", "行业情况", "所处行业情况"]),
    ("资本支出", ["资本支出", "资本性支出"]),
    ("风险因素", ["风险因素", "可能面对的风险"]),
]


def _match_key_section(section_name: str) -> list:
    """匹配章节名对应的关键章节列表"""
    matched = []
    for canonical, keywords in KEY_SECTION_PATTERNS:
        if any(kw in section_name for kw in keywords):
            matched.append(canonical)
    return matched


def _collect_errors(result: dict) -> dict:
    """从采集结果汇总各步骤的失败原因（供 _data_quality.errors 输出）

    读取 collect_data.py 写入的 result['_errors']，返回 {step: '分类: 消息'} 扁平字典。
    """
    errors = {}
    for step, info in (result.get('_errors') or {}).items():
        if not isinstance(info, dict):
            continue
        category = info.get('category', '')
        msg = info.get('msg', '') or info.get('exception', '')
        errors[step] = f'{category}: {msg}' if category else msg
    return errors


def _validate_financial(fin: dict) -> tuple[dict, list]:
    """校验财务数据，返回 (报告, 警告列表)"""
    warnings = []
    fin_status = 'ok'
    metrics_missing = {}

    if 'error' in fin:
        fin_status = 'missing'
        warnings.append(f"财务数据采集失败: {fin['error']}")
    else:
        metrics = fin.get('metrics', {})
        for name, values in metrics.items():
            missing_years = [y for y, v in values.items() if v is None]
            if missing_years:
                metrics_missing[name] = missing_years
        if metrics_missing:
            fin_status = 'partial'
            for name, ys in metrics_missing.items():
                warnings.append(f"财务指标'{name}'在{','.join(ys)}年数据缺失")

    report = {
        'status': fin_status,
        'years_expected': fin.get('years', []),
        'latest_quarter_available': bool(fin.get('latest_quarter')),
        'metrics_missing_years': metrics_missing if fin_status != 'missing' else {},
    }
    return report, warnings


def _validate_overview(overview: dict | None) -> tuple[dict, list]:
    """校验公司概览，返回 (报告, 警告列表)

    状态级别：
    - missing：overview 为 None 或采集抛异常（无数据）
    - fail：有返回结构但关键字段全 0/空（静默失败——接口返回了残缺数据，
      非真空）。price<=0 或 name=='' 或 market_cap is None 判 fail。
      报告 §1 估值数据将缺失，需补采，但不阻塞流程。
    - partial：有市值但缺估值（pe/pb）
    - ok：市值+估值齐全
    """
    warnings = []
    overview_status = 'ok'

    if overview is None or 'error' in (overview or {}):
        overview_status = 'missing'
        if overview and 'error' in overview:
            warnings.append(f"公司概览采集失败: {overview['error']}")
    elif not overview.get('market_cap'):
        # 有结构但无市值 → 区分"全0静默失败"与"单纯缺市值"
        price = overview.get('price')
        name = overview.get('name', '')
        # 非数字类型（如 "N/A"）同 0/None 视为静默失败；isinstance 短路避免 TypeError
        price_invalid = price is None or not isinstance(price, (int, float)) or price <= 0
        if price_invalid or not name:
            # price=0 / name='' / price非数字 是接口静默失败的典型特征（限流/参数错误返回残缺）
            overview_status = 'fail'
            warnings.append(
                "⚠️ 公司概览静默失败：price=0/name 空/market_cap 缺失，"
                "§1 估值数据将缺失，请补采"
            )
        else:
            overview_status = 'partial'
            warnings.append("公司概览缺少市值数据")
    elif not (overview.get('pe_dynamic') or overview.get('pb')):
        overview_status = 'partial'

    report = {
        'status': overview_status,
        'has_market_cap': bool(overview and overview.get('market_cap')),
        'has_valuation': bool(overview and (overview.get('pe_dynamic') or overview.get('pb'))),
    }
    return report, warnings


def _validate_business(biz: dict, years_expected: list) -> tuple[dict, list]:
    """校验业务数据，返回 (报告, 警告列表)"""
    biz_warnings = []
    biz_status = 'ok'
    key_sections_report = {}
    mdna_years_found = []
    mdna_years_missing = []
    sparse_sections = []

    if 'error' in biz:
        biz_status = 'missing'
        biz_warnings.append(f"业务信息采集失败: {biz['error']}")
    elif not biz.get('sections'):
        biz_status = 'missing'
        # 检查是否为新浪仅PDF附件的情况
        if biz.get('attachment_only_years'):
            biz_warnings.append(
                f"新浪财经对{','.join(biz['attachment_only_years'])}年年报仅提供PDF附件，"
                f"无HTML版MD&A，建议使用--pdf参数补充"
            )
        else:
            biz_warnings.append("MD&A章节数据为空，业务分析将无数据支撑")
    else:
        sections = biz['sections']

        # 年份覆盖
        all_years_in_sections = set()
        for years_data in sections.values():
            all_years_in_sections.update(years_data.keys())
        mdna_years_found = sorted(all_years_in_sections)
        mdna_years_missing = [y for y in years_expected if y not in all_years_in_sections]

        if mdna_years_missing:
            biz_status = 'partial'
            biz_warnings.append(
                f"MD&A数据在{','.join(mdna_years_missing)}年缺失，"
                f"业务分析将缺少这些年度内容"
            )

        # 关键章节覆盖
        key_section_years = {}
        for sec_name, years_data in sections.items():
            matched_keys = _match_key_section(sec_name)
            for key in matched_keys:
                if key not in key_section_years:
                    key_section_years[key] = set()
                key_section_years[key].update(years_data.keys())

        for canonical, _ in KEY_SECTION_PATTERNS:
            covered = sorted(key_section_years.get(canonical, set()))
            missing = [y for y in years_expected if y not in covered]
            if not covered:
                key_sections_report[canonical] = {
                    'years_covered': [],
                    'years_missing': years_expected[:],
                    'status': 'missing',
                }
                biz_warnings.append(f"关键章节'{canonical}'在所有年份均缺失")
            elif missing:
                key_sections_report[canonical] = {
                    'years_covered': covered,
                    'years_missing': missing,
                    'status': 'partial',
                }
                if biz_status == 'ok':
                    biz_status = 'partial'
            else:
                key_sections_report[canonical] = {
                    'years_covered': covered,
                    'years_missing': [],
                    'status': 'ok',
                }

        # 稀疏覆盖检查
        if years_expected:
            threshold = 0.6
            for sec_name, years_data in sections.items():
                if len(sec_name) > 30:
                    continue
                coverage = len(years_data) / len(years_expected)
                if coverage < threshold:
                    missing = [y for y in years_expected if y not in years_data]
                    sparse_sections.append({
                        'section': sec_name,
                        'years_covered': sorted(years_data.keys()),
                        'years_missing': missing,
                        'coverage_ratio': round(coverage, 2),
                    })

    report = {
        'status': biz_status,
        'years_expected': years_expected,
        'mdna_years_found': mdna_years_found if biz_status != 'missing' else [],
        'mdna_years_missing': mdna_years_missing if biz_status != 'missing' else years_expected,
        'key_sections': key_sections_report,
        'sparse_sections': sparse_sections if biz_status != 'missing' else [],
        'attachment_only_years': biz.get('attachment_only_years', []),
        'warnings': biz_warnings,
    }
    return report, biz_warnings


def _validate_dividend(div) -> tuple[dict, list]:
    """校验分红数据，返回 (报告, 警告列表)"""
    warnings = []
    div_status = 'ok'

    if isinstance(div, dict) and 'error' in div:
        div_status = 'missing'
        warnings.append(f"分红数据采集失败: {div['error']}")
        div_count = 0
    else:
        div_count = len(div) if isinstance(div, list) else 0
        if div_count == 0:
            div_status = 'partial'

    report = {
        'status': div_status,
        'records_found': div_count,
        'note': '部分年份可能无分红',
    }
    return report, warnings


def _validate_peers(peers_data) -> tuple[dict, list]:
    """校验可比公司数据，返回 (报告, 警告列表)"""
    warnings = []
    peers_status = 'ok'

    if isinstance(peers_data, dict):
        if 'error' in peers_data:
            peers_status = 'missing'
            warnings.append(f"可比公司数据采集失败: {peers_data['error']}")
        elif not peers_data.get('peers'):
            peers_status = 'missing'
            warnings.append("可比公司数据为空，行业对比分析将缺少")
    elif isinstance(peers_data, list) and not peers_data:
        peers_status = 'missing'
        warnings.append("可比公司数据为空，行业对比分析将缺少")

    report = {
        'status': peers_status,
        'peer_count': len(peers_data.get('peers', [])) if isinstance(peers_data, dict) else 0,
        'industry_name': peers_data.get('industry_name', '') if isinstance(peers_data, dict) else '',
    }
    return report, warnings


def _validate_business_pdf(bp, years_expected: list) -> tuple[dict, list]:
    """校验PDF业务数据，返回 (报告, 警告列表)"""
    bp_status = 'skipped'
    bp_years_found = []
    bp_errors = []

    if bp is not None:
        bp_status = 'ok'
        if isinstance(bp, dict) and 'error' in bp:
            bp_status = 'missing'
            bp_errors.append(bp['error'])
        elif isinstance(bp, dict):
            bp_sections = bp.get('sections', {})
            bp_errors = bp.get('errors', [])
            if not bp_sections:
                bp_status = 'missing'
                bp_errors.append("PDF业务数据为空")
            else:
                all_years = set()
                for years_data in bp_sections.values():
                    all_years.update(years_data.keys())
                bp_years_found = sorted(all_years)
                bp_years_missing = [y for y in years_expected if y not in all_years]
                if bp_errors or bp_years_missing:
                    bp_status = 'partial'

    report = {
        'status': bp_status,
        'years_found': bp_years_found,
        'errors': bp_errors,
    }
    return report, []


def validate_data_quality(result: dict, years_requested: int) -> dict:
    """校验采集数据完整性，生成 _data_quality 报告

    Args:
        result: 采集完成的完整数据字典
        years_requested: 用户请求的分析年数

    Returns:
        _data_quality 字典，包含各数据源的完整性信息和警告
    """
    all_warnings = []

    # 1. 财务数据
    fin_report, fin_warnings = _validate_financial(result.get('financial', {}))
    all_warnings.extend(fin_warnings)

    # 2. 公司概览
    overview_report, overview_warnings = _validate_overview(result.get('overview'))
    all_warnings.extend(overview_warnings)

    # 3. 业务数据
    years_expected = fin_report.get('years_expected', [])
    biz_report, biz_warnings = _validate_business(result.get('business', {}), years_expected)
    all_warnings.extend(biz_warnings)

    # 4. 分红数据
    div_report, div_warnings = _validate_dividend(result.get('dividend', []))
    all_warnings.extend(div_warnings)

    # 5. 可比公司
    peers_report, peers_warnings = _validate_peers(result.get('peers', {}))
    all_warnings.extend(peers_warnings)

    # 6. PDF业务数据
    bp_report, bp_warnings = _validate_business_pdf(result.get('business_pdf'), years_expected)
    all_warnings.extend(bp_warnings)

    # 汇总判定
    fin_status = fin_report['status']
    overview_status = overview_report['status']
    biz_status = biz_report['status']
    div_status = div_report['status']
    peers_status = peers_report['status']
    bp_status = bp_report['status']

    all_statuses = [fin_status, overview_status, biz_status, div_status, peers_status]
    if bp_status not in ('skipped', 'ok'):
        all_statuses.append(bp_status)

    if 'missing' in all_statuses and biz_status == 'missing':
        overall = 'degraded'
    elif 'missing' in [fin_status]:
        overall = 'degraded'
    elif all(s == 'ok' for s in all_statuses):
        overall = 'ok'
    else:
        overall = 'partial'

    summary = {
        'overall_status': overall,
        'financial_ok': fin_status in ('ok', 'partial'),
        'overview_ok': overview_status in ('ok', 'partial'),
        'overview_failed': overview_status == 'fail',
        'business_ok': biz_status in ('ok', 'partial'),
        'business_pdf_ok': bp_status in ('ok', 'partial', 'skipped'),
        'dividend_ok': div_status in ('ok', 'partial'),
        'peers_ok': peers_status in ('ok', 'partial'),
        'errors': _collect_errors(result),
        'warnings': all_warnings,
    }

    return {
        'summary': summary,
        'financial': fin_report,
        'overview': overview_report,
        'business': biz_report,
        'business_pdf': bp_report,
        'dividend': div_report,
        'peers': peers_report,
    }
