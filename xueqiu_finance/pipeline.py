"""唯一采集编排模块（company-report skill 采集编排上收）

承载 10+1 框架报告的**唯一采集编排**：步骤表 + 通用执行器(_run_step) + 社区三级回退
(collect_comments_with_fallback) + 校验触发 + 摘要打印(print_summary)。skill 的
collect_data.py 薄委托本模块，不再内嵌编排逻辑。

设计原则（见 skill-arch-decision）：skill 只做交互与流程编排的薄壳；可复用采集/编排/校验逻辑
一律在 xueqiu_finance 包。本模块即"response to 网站变化"的落点——某源端点/字段/鉴权变 → 改
collectors/<源>.py 一处；某源挂/回调回退顺序 → 本模块回退链配置。

用法（代码）:
    from xueqiu_finance.pipeline import collect, collect_to, print_summary
    result = collect('sh600585', years=5)        # 纯编排，返回 dict
    path = collect_to('data/reports_v2/raw', '600585')  # 缓存感知：保存 raw_data.json + 摘要

用法（CLI）:
    python -m xueqiu_finance.pipeline <symbol> [--years 5] [--skip-peers] ...
"""
import sys
import re
import json
import time
import argparse
from pathlib import Path
from datetime import date

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

from xueqiu_finance.collectors.utils import is_cache_valid
from xueqiu_finance.collectors.financial import (
    collect_financial_metrics,
    collect_company_overview,
    collect_dividend,
    collect_peers,
    resolve_symbol,
)
from xueqiu_finance.collectors.business import (
    collect_business_info,
    collect_pdf_business_data,
)
from xueqiu_finance.collectors.validation import validate_data_quality
from xueqiu_finance.collectors.xueqiu_comments import (
    collect_xueqiu_comments,
    XueqiuCommentCollector,
)
from xueqiu_finance.reports.analysis_core import compute_dashboard


# --------------------------------------------------------------------------- #
# 通用采集执行器
# --------------------------------------------------------------------------- #
def _classify_exc(exc: Exception) -> str:
    """归类异常，供 _errors 记录，区分"数据真空"与"接口失败"。"""
    import requests
    name = type(exc).__name__
    if isinstance(exc, (requests.ConnectionError, requests.Timeout)):
        return '网络/限流'
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        sc = exc.response.status_code
        return f'限流({sc})' if sc == 429 else f'HTTP({sc})'
    if 'cookie' in str(exc).lower() or 'auth' in str(exc).lower() or '登录' in str(exc):
        return '认证'
    return name


def _record_error(result: dict, step: str, exc: Exception) -> None:
    """记录采集步骤的失败原因到 result['_errors']。"""
    if '_errors' not in result:
        result['_errors'] = {}
    result['_errors'][step] = {
        'exception': type(exc).__name__,
        'msg': str(exc)[:200],
        'category': _classify_exc(exc),
    }


def _run_step(result: dict, step_no: int, total_steps: int, name: str,
              collector, *args, **kwargs) -> None:
    """通用执行器：打印进度 → 调用 collector → 成功写入 result[name]，失败记 _error。

    取代原本 6+ 段重复的 try/except + _record_error。
    """
    symbol = result.get('symbol', '')
    print(f'[{step_no}/{total_steps}] 采集 {symbol} {name}...')
    try:
        result[name] = collector(*args, **kwargs)
    except Exception as e:
        result[name] = {'error': str(e)}
        _record_error(result, name, e)


def _check_xueqiu_cookie() -> bool:
    """检测雪球 cookie 可用性（文件存在 + JWT 未过期 + 真实 API 探测）。

    雪球签名客户端依赖 cookie 文件，缺失/过期时签名请求会静默失败。
    启动时检测并明确提示，而非运行时逐个接口报错。

    JWT exp 检查是快速初筛；通过后再做一次轻量 API 探测（quote 大盘指数），
    因 cookie 可能 JWT 未过期但 WAF session 已失效（返回 400016）。
    """
    cookie_file = Path('E:/onedrive/xueqiu_nx/md5__1038_generator/.xueqiu_cookies.txt')
    if not cookie_file.exists():
        print('⚠️ 雪球 cookie 文件缺失：', cookie_file)
        print('   雪球数据源不可用，将跳过 peers/评论/雪球行情。')
        print('   刷新：cd E:/onedrive/xueqiu_nx/md5__1038_generator && node auto_login_v2.js')
        return False

    content = cookie_file.read_text(encoding='utf-8').strip()
    if not content:
        print('⚠️ 雪球 cookie 文件为空')
        return False

    # 快速初筛：JWT exp
    try:
        import base64, json as _json, time as _time, re as _re
        m = _re.search(r'xq_id_token=([^\;]+)', content)
        if m:
            parts = m.group(1).split('.')
            if len(parts) >= 2:
                payload = parts[1] + '=' * (4 - len(parts[1]) % 4)
                payload = _json.loads(base64.b64decode(payload))
                exp = payload.get('exp', 0)
                if exp and _time.time() > exp:
                    print('⚠️ 雪球 cookie 已过期（JWT exp）')
                    print('   雪球数据源不可用，将跳过 peers/评论/雪球行情。')
                    print('   刷新：cd E:/onedrive/xueqiu_nx/md5__1038_generator && node auto_login_v2.js')
                    return False
    except Exception:
        pass  # 解析失败不阻断，交给真实探测

    # 真实 API 探测：轻量 quote 调用，400016 表示 session 失效
    try:
        import requests
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Cookie': content,
        }
        resp = requests.get(
            'https://stock.xueqiu.com/v5/stock/quote.json?symbol=SH000001',
            headers=headers, timeout=10,
        )
        data = resp.json()
        if data.get('error_code', 0) == 400016:
            print('⚠️ 雪球 cookie session 已失效（400016），需重新登录')
            print('   雪球数据源不可用，将跳过 peers/评论/雪球行情。')
            print('   刷新：cd E:/onedrive/xueqiu_nx/md5__1038_generator && node auto_login_v2.js')
            return False
    except Exception:
        pass  # 探测网络异常不阻断，让采集自行处理

    return True


# --------------------------------------------------------------------------- #
# 社区评论三级回退
# --------------------------------------------------------------------------- #
def collect_comments_with_fallback(symbol: str) -> dict:
    """社区评论三级回退：雪球Node.js → 东方财富股吧 → 雪球签名客户端。

    返回最终评论 dict（无数据时返回空结构，与 xueqiu_comments 约定一致）。
    """
    comments = None

    # 第1级：雪球 Node.js 脚本（Playwright浏览器，两轮迭代）
    try:
        from xueqiu_finance.collectors.xueqiu_comments import collect_valuable_xueqiu_posts
        xq = collect_valuable_xueqiu_posts(symbol, max_posts=100,
                                           max_comments_per_post=3, min_followers=500)
        if xq and xq.get('posts'):
            comments = xq
            hq = xq.get('high_quality', 0)
            signals = xq.get('community_signals', {})
            sentiment = xq.get('sentiment', 'neutral')
            topics = [t['topic'] for t in signals.get('hot_topics', [])[:3]]
            print(f'  雪球Node.js: {len(xq.get("posts", []))} 条帖子(粉丝≥500), '
                  f'{hq} 条高质量, 情感={sentiment}')
            if topics:
                print(f'    热门话题: {", ".join(topics)}')
        elif xq and xq.get('total_fetched', 0) > 0:
            comments = xq
            print(f'  雪球Node.js: {xq.get("total_fetched")} 条，但无高质量评论')
    except Exception as e:
        print(f'  雪球Node.js: {e}')

    # 第2级：东方财富股吧（价值评分+社区信号）
    if not comments or (comments.get('high_quality') or 0) == 0:
        try:
            from xueqiu_finance.collectors.eastmoney.guba_comments import collect_valuable_posts
            guba = collect_valuable_posts(symbol, max_posts=15, replies_per_post=3)
            if guba.get('posts'):
                comments = guba
                hq = guba.get('high_quality', 0)
                signals = guba.get('community_signals', {})
                sentiment = guba.get('sentiment', 'neutral')
                topics = [t['topic'] for t in signals.get('hot_topics', [])[:3]]
                print(f'  东方财富股吧: {len(guba.get("posts", []))} 条帖子, '
                      f'{hq} 条高质量, 情感={sentiment}')
                if topics:
                    print(f'    热门话题: {", ".join(topics)}')
        except Exception as e:
            print(f'  东方财富股吧: {e}')

    # 第3级：雪球签名客户端（WAF拦截时静默跳过）
    if not comments or ((comments.get('high_quality') or 0) == 0
                        and comments.get('source', '') != '东方财富股吧'):
        try:
            comments = collect_xueqiu_comments(symbol)
            hq_count = comments.get('high_quality', 0) or 0
            if hq_count > 0:
                s = XueqiuCommentCollector.format_sentiment_text(
                    comments.get('sentiment', 'neutral'))
                print(f'  雪球签名客户端: {hq_count} 条高赞评论（{s}）')
            else:
                note_v = (comments.get('summary') or {}).get('note', '未采集到评论数据')
                print(f'  雪球签名客户端: {note_v}')
        except Exception as e:
            print(f'  雪球签名客户端: {e}')

    return comments or {
        'comments': [], 'posts': [],
        'summary': {'total_fetched': 0, 'high_quality': 0},
        'sentiment': 'neutral',
    }


def _collect_shareholder(symbol: str) -> dict:
    """通过东方财富获取股东数据（东财 F10 深度）。"""
    from xueqiu_finance.collectors.eastmoney.client import EastMoneyClient
    em_client = EastMoneyClient()
    sh_data = em_client.fetch_shareholders(symbol)
    return sh_data.to_dict() if sh_data else None


# --------------------------------------------------------------------------- #
# 核心编排
# --------------------------------------------------------------------------- #
def collect(symbol, *, years: int = 5, industry: str = None,
            skip_peers: bool = False, skip_comments: bool = False,
            pdf: str = None, pdf_chapters: str = None,
            pdf_mineru: bool = False, no_pdf_fallback: bool = False) -> dict:
    """采集一家公司并返回规范化 result dict（纯编排，不含文件 IO）。

    Args:
        symbol: 股票代码或公司名称，内部经 resolve_symbol 归一化。
        years: 分析年数。
        industry: 行业标识（如 cement）。
        skip_peers / skip_comments: 跳过可比公司 / 社区评论采集。
        pdf: 本地 PDF 年报目录，启用 PDF 业务数据补充采集。
        pdf_chapters: PDF 提取章节（逗号分隔），默认从配置读取。
        pdf_mineru: PDF 提取时启用 MinerU API 回退。
        no_pdf_fallback: 禁止微博下载+MinerU 自动回退（默认启用）。

    Returns:
        含 overview/financial/business/dividend/shareholder/peers/xueqiu_comments/
        _auto_analysis/_data_quality 的 dict，可直接序列化为 raw_data.json。
    """
    symbol = resolve_symbol(symbol)
    if not symbol:
        raise ValueError(f'无法解析股票代码或名称')
    return _collect_resolved(
        symbol, years=years, industry=industry, skip_peers=skip_peers,
        skip_comments=skip_comments, pdf=pdf, pdf_chapters=pdf_chapters,
        pdf_mineru=pdf_mineru, no_pdf_fallback=no_pdf_fallback,
    )


def _collect_resolved(symbol: str, *, years: int = 5, industry: str = None,
                      skip_peers: bool = False, skip_comments: bool = False,
                      pdf: str = None, pdf_chapters: str = None,
                      pdf_mineru: bool = False, no_pdf_fallback: bool = False) -> dict:
    """编排主体：步骤表 + 通用执行器 + 校验触发。symbol 须已归一化。"""
    stock_id = re.sub(r'[^0-9]', '', symbol)
    result = {
        'symbol': symbol,
        'stock_id': stock_id,
        'report_date': date.today().strftime('%Y-%m-%d'),
        'years_requested': years,
    }

    # 雪球 cookie 可用性检测（P2-7）：缺失/过期时明确提示，避免运行时静默失败
    result['_xueqiu_cookie_ok'] = _check_xueqiu_cookie()

    # 动态计算总步骤数
    total_steps = 7  # 基础6步 + 评论
    if pdf:
        total_steps += 1

    # 1. 公司概览
    _run_step(result, 1, total_steps, 'overview', collect_company_overview, symbol)

    # 2. 财务指标
    _run_step(result, 2, total_steps, 'financial', collect_financial_metrics, symbol, years)

    # 3. 业务信息（多年MD&A），支持MinerU自动回退+PDF自动下载
    business_kwargs = {'symbol': symbol, 'years': years, 'industry': industry}
    if no_pdf_fallback:
        # 禁用自动回退
        business_kwargs['use_mineru_fallback'] = False
        if pdf:
            business_kwargs['pdf_dir'] = pdf
    elif pdf:
        # 默认启用MinerU自动回退+PDF自动下载（use_mineru_fallback 默认为 True）
        business_kwargs['pdf_dir'] = pdf
    _run_step(result, 3, total_steps, 'business', collect_business_info, **business_kwargs)

    # 4. 分红送转
    _run_step(result, 4, total_steps, 'dividend', collect_dividend, symbol, years)

    # 5. 股东数据
    _run_step(result, 5, total_steps, 'shareholder', _collect_shareholder, symbol)

    # 6. 行业可比公司
    if not skip_peers:
        _run_step(result, 6, total_steps, 'peers', collect_peers, symbol, industry)
    else:
        result['peers'] = []

    # 7. 社区评论（三级回退）
    if not skip_comments:
        result['xueqiu_comments'] = collect_comments_with_fallback(symbol)

    # 8. PDF业务数据补充（可选）
    if pdf:
        pdf_chapters_list = None
        if pdf_chapters:
            pdf_chapters_list = [c.strip() for c in pdf_chapters.split(',') if c.strip()]
        _run_step(result, 8, total_steps, 'business_pdf',
                  collect_pdf_business_data, symbol, years, pdf,
                  chapters=pdf_chapters_list, use_mineru=pdf_mineru)

    # 自动分析（在所有数据采集之后，为Claude提供预计算分析数据）
    if 'error' not in result.get('financial', {}):
        try:
            fin = result.get('financial', {})
            result['_auto_analysis'] = compute_dashboard(
                metrics=fin.get('metrics', {}),
                years=fin.get('years', []),
                peers=result.get('peers', {}),
                dividend_data=result.get('dividend', []),
                symbol=symbol,
            )
        except Exception as e:
            print(f'  自动分析生成失败: {e}')
            result['_auto_analysis'] = {'error': str(e)}

    # 数据完整性校验
    result['_data_quality'] = validate_data_quality(result, years)

    return result


# --------------------------------------------------------------------------- #
# 存储路径辅助（reports_v2/raw/<code>_<公司> 命名与缓存）
# --------------------------------------------------------------------------- #
def _company_name(result: dict, stock_id: str) -> str:
    """从采集结果取公司名（financial 优先，回退 overview），失败回退股票代码。"""
    for k in ('financial', 'overview'):
        v = result.get(k) or {}
        if isinstance(v, dict) and v.get('name'):
            return str(v['name'])
    return stock_id


def _sanitize(name: str) -> str:
    """清理文件系统非法字符（Windows），对应 reports_v2 迁移脚本的命名规则。"""
    return re.sub(r'[\\/:*?"<>|]', '', name).strip()


def _existing_named_dir(base_dir: Path, stock_id: str) -> Path:
    """返回已存在且含 raw_data.json 的 <code>_<公司> 目录，多个时取 mtime 最新。

    缓存读取与写入统一复用该目录，避免公司名漂移产生多目录导致读取不确定；
    仅选含 raw_data.json 的目录，规避空壳/手动备份残留目录被误选为写入目标。
    """
    if not base_dir.is_dir():
        return None
    dirs = [d for d in base_dir.glob(f'{stock_id}_*')
            if d.is_dir() and (d / 'raw_data.json').exists()]
    if not dirs:
        return None
    return max(dirs, key=lambda d: d.stat().st_mtime)


def _company_dir(base_dir: Path, stock_id: str, result: dict) -> Path:
    """采集输出目录：优先复用已存在 <code>_<公司>，否则按 result 公司名新建。"""
    existing = _existing_named_dir(base_dir, stock_id)
    if existing is not None:
        return existing
    return base_dir / f'{stock_id}_{_sanitize(_company_name(result, stock_id))}'


def _resolve_cache_path(base_dir: Path, stock_id: str) -> Path:
    """缓存文件路径解析：优先已命名 <code>_<公司> 目录，回退 <code>。"""
    existing = _existing_named_dir(base_dir, stock_id)
    if existing is not None:
        return existing / 'raw_data.json'
    return base_dir / stock_id / 'raw_data.json'


def print_summary(result: dict) -> None:
    """打印数据质量摘要（供 skill 的 collect_data.py / pipeline CLI 调用）。"""
    dq = result['_data_quality']
    summary = dq.get('summary', {})
    status_map = {'ok': '完整', 'partial': '部分缺失', 'degraded': '严重缺失'}
    overall = summary.get('overall_status', 'unknown')
    print(f'\n数据质量: {status_map.get(overall, overall)}')

    # 数据源失败汇总（P1-1）：区分"数据真空"与"接口失败"，提示 Claude 需补采
    errors = summary.get('errors', {})
    if errors:
        print(f'\n⚠️ 数据源失败 ({len(errors)}项):')
        for step_name, err in errors.items():
            print(f'  - {step_name}: {err}')
        print('  → 上述数据需补采或人工核实，报告对应章节将标注缺失')

    # overview 静默失败告警（P1-3）
    if summary.get('overview_failed'):
        print('\n⚠️ 公司概览静默失败：§1 市值/PE/PB 数据将缺失，请补采（雪球cookie过期或东财限流）')

    biz_q = dq.get('business', {})
    if biz_q.get('status') != 'ok':
        if biz_q.get('mdna_years_missing'):
            print(f'  MD&A缺失年份: {", ".join(biz_q["mdna_years_missing"])}')
        for ks, info in biz_q.get('key_sections', {}).items():
            if info.get('status') != 'ok':
                missing = ', '.join(info.get('years_missing', []))
                print(f'  关键章节[{ks}]缺失: {missing}')

    if summary.get('warnings'):
        print(f'警告 ({len(summary["warnings"])}条):')
        for w in summary['warnings'][:5]:
            print(f'  - {w}')

    # 打印MD&A章节汇总
    if 'business' in result and 'sections' in result['business']:
        years_expected = result.get('financial', {}).get('years', [])
        print(f'\nMD&A章节汇总:')
        for section_name, years_data in result['business']['sections'].items():
            year_list = sorted(years_data.keys(), reverse=True)
            missing = [y for y in years_expected if y not in years_data]
            missing_str = f" [缺{','.join(missing)}]" if missing else ''
            print(f'  {section_name}: {", ".join(year_list)}{missing_str}')

    # 打印MinerU自动回退信息
    biz_data = result.get('business', {})
    if biz_data.get('mineru_fallback'):
        fallback_years = sorted(biz_data['mineru_fallback'].keys())
        print(f'\nMinerU自动回退: {", ".join(fallback_years)}年MD&A')
        fallback_notes = biz_data.get('notes', [])
        for note in fallback_notes:
            print(f'  - {note}')

    # 打印雪球评论汇总
    xq_comments = result.get('xueqiu_comments', {})
    if xq_comments and 'error' not in xq_comments:
        hq = xq_comments.get('high_quality', 0) or 0
        if hq > 0:
            se = XueqiuCommentCollector.format_sentiment_text(
                xq_comments.get('sentiment', 'neutral'))
            print(f'\n雪球社区评论: {hq} 条高赞评论（情感: {se}）')
            for c in XueqiuCommentCollector.format_for_report(
                    xq_comments.get('comments', []), max_items=3):
                print(f'  [{c["likes"]}赞] {c["user"]}: {c["text"][:80]}...')


def collect_to(base_dir: str, symbol: str, *, cache_hours: int = 24, **opts) -> str:
    """缓存感知的采集+保存+打印摘要，返回保存的 raw_data.json 路径。

    供 skill 的 collect_data.py 与 `python -m xueqiu_finance.pipeline` CLI 共用。
    结果写入 <base_dir>/<code>_<公司>/raw_data.json。

    Args:
        base_dir: 报告原始数据基目录（默认 data/reports_v2/raw）。
        symbol: 股票代码或公司名称。
        cache_hours: 缓存有效小时数，<=0 禁用缓存。
        opts: 透传给 collect() 的采集参数（years/industry/skip_peers 等）。
    """
    symbol = resolve_symbol(symbol)
    if not symbol:
        raise ValueError(f'无法解析股票代码或名称')
    stock_id = re.sub(r'[^0-9]', '', symbol)
    base = Path(base_dir)
    base.mkdir(parents=True, exist_ok=True)

    # 检查缓存：优先复用已命名的 <code>_<公司> 目录，回退 <code>
    cpath = _resolve_cache_path(base, stock_id)
    if is_cache_valid(cpath, cache_hours):
        age_hours = (time.time() - cpath.stat().st_mtime) / 3600
        print(f'使用缓存数据（{age_hours:.1f}小时前采集）: {cpath}')
        return str(cpath)

    result = _collect_resolved(symbol, **opts)

    # 保存：写入 <base>/<code>_<公司名>/raw_data.json
    out_dir = _company_dir(base, stock_id, result)
    out_dir.mkdir(parents=True, exist_ok=True)
    output_path = out_dir / 'raw_data.json'
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                           encoding='utf-8')
    print_summary(result)
    return str(output_path)


# --------------------------------------------------------------------------- #
# CLI：python -m xueqiu_finance.pipeline <symbol> [...]
# --------------------------------------------------------------------------- #
def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='公司财务数据采集（唯一编排）')
    parser.add_argument('symbol', help='股票代码（如600585）或公司名称（如海螺水泥）')
    parser.add_argument('--years', type=int, default=5, help='分析年数')
    parser.add_argument('--output-dir', default='data/reports_v2/raw',
                        help='报告原始数据输出基目录')
    parser.add_argument('--skip-peers', action='store_true', help='跳过可比公司采集')
    parser.add_argument('--industry', default=None, help='行业标识（如 cement）')
    parser.add_argument('--cache-hours', type=int, default=24,
                        help='缓存有效小时数，0禁用缓存（默认24）')
    parser.add_argument('--pdf', default=None, help='PDF年报目录，启用PDF业务数据补充采集')
    parser.add_argument('--pdf-chapters', default=None,
                        help='PDF提取章节（逗号分隔），默认从配置读取')
    parser.add_argument('--pdf-mineru', action='store_true',
                        help='PDF提取时启用MinerU API回退')
    parser.add_argument('--skip-comments', action='store_true', help='跳过雪球社区评论采集')
    parser.add_argument('--no-pdf-fallback', action='store_true',
                        help='禁用PDF自动下载+MinerU回退（默认启用）')
    return parser


def main() -> None:
    args = _build_parser().parse_args()
    path = collect_to(
        args.output_dir, args.symbol,
        years=args.years, industry=args.industry,
        skip_peers=args.skip_peers, skip_comments=args.skip_comments,
        pdf=args.pdf, pdf_chapters=args.pdf_chapters,
        pdf_mineru=args.pdf_mineru, no_pdf_fallback=args.no_pdf_fallback,
        cache_hours=args.cache_hours,
    )
    print(f'\n数据已保存: {path}')


if __name__ == '__main__':
    main()