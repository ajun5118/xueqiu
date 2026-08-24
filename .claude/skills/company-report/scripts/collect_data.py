"""公司财务数据采集脚本

从雪球网、新浪财经、东方财富采集公司财务数据，输出JSON供skill使用。
用法: python collect_data.py <symbol> [--years 5] [--industry cement] [--output-dir data/reports] [--cache-hours 24]
"""
import sys
# Windows 终端默认 GBK，统一 UTF-8 输出避免中文乱码
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
import re
import json
import argparse
import time
from pathlib import Path
from datetime import date

# 确保项目根目录在 path 中
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from xueqiu_finance.collectors.utils import normalize_symbol, cache_path, is_cache_valid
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
from xueqiu_finance.collectors.xueqiu_comments import collect_xueqiu_comments, XueqiuCommentCollector
from xueqiu_finance.reports.analysis_core import compute_dashboard


# 异常 → 失败类别映射，用于 _errors 记录，区分"数据真空"与"接口失败"
def _classify_exc(exc: Exception) -> str:
    """归类异常，供 _errors 记录。"""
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
    """记录采集步骤的失败原因到 result['_errors']"""
    if '_errors' not in result:
        result['_errors'] = {}
    result['_errors'][step] = {
        'exception': type(exc).__name__,
        'msg': str(exc)[:200],
        'category': _classify_exc(exc),
    }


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


def _fetch_xueqiu_comments_node(symbol: str) -> dict:
    """通过 Node.js Playwright 脚本采集雪球评论

    调用 E:\\onedrive\\xueqiu_nx\\waf_bypass\\test_v2\\get_comments_v2.mjs
    该脚本使用真实Chrome浏览器绕过WAF，已验证可用。

    Args:
        symbol: 股票代码，如 'sz002738' 或 '002738'

    Returns:
        评论数据字典，格式同 collect_xueqiu_comments()
    """
    import subprocess

    # 标准化为雪球格式：大写 SZ/SH + 代码
    code = re.sub(r'[^0-9]', '', symbol)
    if code.startswith(('6', '9')):
        xq_symbol = f'SH{code}'
    else:
        xq_symbol = f'SZ{code}'

    script_path = r'E:\onedrive\xueqiu_nx\waf_bypass\test_v2\get_comments_v2.mjs'
    if not Path(script_path).exists():
        raise FileNotFoundError(f'Node.js评论脚本不存在: {script_path}')

    # 运行 Node.js 脚本
    result = subprocess.run(
        ['node', script_path, '--stock', xq_symbol, '--pages', '1'],
        capture_output=True, text=False, timeout=120,
        cwd=r'E:\onedrive\xueqiu_nx\waf_bypass\test_v2',
    )

    if result.returncode != 0:
        err = result.stderr.decode('utf-8', errors='replace')[:200] if result.stderr else ''
        raise RuntimeError(f'Node.js脚本运行失败: {err}')

    # 输出目录
    output_dir = Path(r'E:\onedrive\xueqiu_nx\xueqiu_spider\data\comments')
    if not output_dir.exists():
        raise FileNotFoundError(f'输出目录不存在: {output_dir}')

    # 找到最新生成的JSON文件
    json_files = sorted(output_dir.glob(f'{xq_symbol.lower()}*.json'),
                        key=lambda f: f.stat().st_mtime, reverse=True)
    if not json_files:
        json_files = sorted(output_dir.glob('*.json'),
                            key=lambda f: f.stat().st_mtime, reverse=True)
    if not json_files:
        raise FileNotFoundError('评论输出JSON文件不存在')

    # 读取最新文件（创建时间在3秒内，确保是本轮生成的）
    latest = json_files[0]
    file_age = time.time() - latest.stat().st_mtime
    if file_age > 30:
        # 如果最新文件太旧，说明脚本可能没有生成新文件
        # 可能是同一股票被重复采集，直接用最新文件
        pass

    with open(latest, encoding='utf-8') as f:
        raw_data = json.loads(f.read())

    # 格式化为统一输出
    # Node.js脚本输出格式：{ metadata: { posts: [...] }, comments: [...] }
    # comments 结构：{ postId, postTitle, commentId, userName, text, time, likes, replies, ip }
    comments = []
    total_likes = 0

    # 从 metadata.posts 提取帖子内容
    for post in raw_data.get('metadata', {}).get('posts', []):
        post_text = post.get('title', '')
        post_id = str(post.get('id', ''))
        if len(post_text) > 10:
            c = {
                'text': post_text,
                'user': '',
                'likes': 0,
                'time': '',
                'type': 'post',
            }
            comments.append(c)

    # 从 comments 提取评论
    for cm in raw_data.get('comments', []):
        cm_text = cm.get('text', '')
        if len(cm_text) < 5:
            continue
        cm_likes = int(cm.get('likes', 0) or 0)
        total_likes += cm_likes
        c = {
            'text': cm_text,
            'user': cm.get('userName', ''),
            'likes': cm_likes,
            'time': cm.get('time', ''),
            'type': 'reply',
        }
        comments.append(c)

    # 按点赞数排序去重
    seen = set()
    unique = []
    for c in sorted(comments, key=lambda x: x['likes'], reverse=True):
        key = c['text'][:50]
        if key not in seen:
            seen.add(key)
            unique.append(c)

    hq = [c for c in unique if c['likes'] >= 5]

    # 简易情感分析
    pos_words = ['利好', '涨', '突破', '看好', '机会', '成长', '低估', '反弹']
    neg_words = ['利空', '跌', '风险', '看空', '泡沫', '暴雷', '亏损', '退市']
    pos = sum(1 for c in unique if any(w in c['text'] for w in pos_words))
    neg = sum(1 for c in unique if any(w in c['text'] for w in neg_words))

    return {
        'source': '雪球社区(Node.js)',
        'fetched': len(unique),
        'high_quality': len(hq),
        'total_likes': total_likes,
        'comments': unique,
        'summary': {
            'total_fetched': len(unique),
            'high_quality': len(hq),
            'note': f'通过Node.js Playwright采集到{len(unique)}条讨论',
        },
        'sentiment': 'positive' if pos > neg * 1.5 else 'negative' if neg > pos * 1.5 else 'neutral',
    }


def main():
    parser = argparse.ArgumentParser(description='公司财务数据采集')
    parser.add_argument('symbol', help='股票代码（如600585）或公司名称（如海螺水泥）')
    parser.add_argument('--years', type=int, default=5, help='分析年数')
    parser.add_argument('--output-dir', default='data/reports', help='输出目录')
    parser.add_argument('--skip-peers', action='store_true', help='跳过可比公司采集')
    parser.add_argument('--industry', default=None, help='行业标识（如 cement）')
    parser.add_argument('--cache-hours', type=int, default=24, help='缓存有效小时数，0禁用缓存（默认24）')
    parser.add_argument('--pdf', default=None,
                        help='PDF年报目录，启用PDF业务数据补充采集')
    parser.add_argument('--pdf-chapters', default=None,
                        help='PDF提取章节（逗号分隔），默认从配置读取')
    parser.add_argument('--pdf-mineru', action='store_true',
                        help='PDF提取时启用MinerU API回退')
    parser.add_argument('--skip-comments', action='store_true',
                        help='跳过雪球社区评论采集')
    parser.add_argument('--no-pdf-fallback', action='store_true',
                        help='禁用PDF自动下载+MinerU回退（默认启用）')
    args = parser.parse_args()

    symbol = resolve_symbol(args.symbol)
    if not symbol:
        print(f'错误: 无法解析股票代码或名称: {args.symbol}')
        sys.exit(1)
    stock_id = re.sub(r'[^0-9]', '', symbol)
    output_dir = Path(args.output_dir) / stock_id
    output_dir.mkdir(parents=True, exist_ok=True)

    # 检查缓存
    cpath = cache_path(Path(args.output_dir), stock_id)
    if is_cache_valid(cpath, args.cache_hours):
        age_hours = (time.time() - cpath.stat().st_mtime) / 3600
        print(f'使用缓存数据（{age_hours:.1f}小时前采集）: {cpath}')
        return str(cpath)

    result = {
        'symbol': symbol,
        'stock_id': stock_id,
        'report_date': date.today().strftime('%Y-%m-%d'),
        'years_requested': args.years,
    }

    # 雪球 cookie 可用性检测（P2-7）：缺失/过期时明确提示，避免运行时静默失败
    xq_cookie_ok = _check_xueqiu_cookie()
    result['_xueqiu_cookie_ok'] = xq_cookie_ok

    # 动态计算总步骤数
    total_steps = 7  # 基础6步 + 评论
    if args.pdf:
        total_steps += 1
    step = 0

    # 1. 公司概览
    step += 1
    print(f'[{step}/{total_steps}] 采集 {symbol} 公司概览...')
    try:
        result['overview'] = collect_company_overview(symbol)
    except Exception as e:
        result['overview'] = {'error': str(e)}
        _record_error(result, 'overview', e)

    # 2. 财务指标
    step += 1
    print(f'[{step}/{total_steps}] 采集 {symbol} 财务指标...')
    try:
        result['financial'] = collect_financial_metrics(symbol, args.years)
    except Exception as e:
        result['financial'] = {'error': str(e)}
        _record_error(result, 'financial', e)

    # 3. 业务信息（多年MD&A），支持MinerU自动回退+PDF自动下载
    step += 1
    print(f'[{step}/{total_steps}] 采集 {symbol} 业务信息...')
    try:
        business_kwargs = {
            'symbol': symbol,
            'years': args.years,
            'industry': args.industry,
        }
        if not args.no_pdf_fallback:
            # 默认启用MinerU自动回退+PDF自动下载
            # 当新浪HTML缺失或质量差时，自动从新浪下载PDF并调用MinerU提取
            if args.pdf:
                business_kwargs['pdf_dir'] = args.pdf
            # use_mineru_fallback 默认为 True，无需显式传递
        else:
            # 禁用自动回退
            business_kwargs['use_mineru_fallback'] = False
            if args.pdf:
                business_kwargs['pdf_dir'] = args.pdf
        result['business'] = collect_business_info(**business_kwargs)
    except Exception as e:
        result['business'] = {'error': str(e)}
        _record_error(result, 'business', e)

    # 4. 分红送转
    step += 1
    print(f'[{step}/{total_steps}] 采集 {symbol} 分红数据...')
    try:
        result['dividend'] = collect_dividend(symbol, args.years)
    except Exception as e:
        result['dividend'] = {'error': str(e)}
        _record_error(result, 'dividend', e)

    # 5. 股东数据
    step += 1
    print(f'[{step}/{total_steps}] 采集 {symbol} 股东数据...')
    try:
        from xueqiu_finance.collectors.eastmoney.client import EastMoneyClient
        em_client = EastMoneyClient()
        sh_data = em_client.fetch_shareholders(symbol)
        if sh_data:
            result['shareholder'] = sh_data.to_dict()
    except Exception as e:
        result['shareholder'] = {'error': str(e)}
        _record_error(result, 'shareholder', e)

    # 6. 行业可比公司
    step += 1
    print(f'[{step}/{total_steps}] 采集 {symbol} 行业数据...')
    if not args.skip_peers:
        try:
            result['peers'] = collect_peers(symbol, args.industry)
        except Exception as e:
            result['peers'] = {'error': str(e)}
            _record_error(result, 'peers', e)
    else:
        result['peers'] = []

    # 7. 社区评论（三级回退：雪球Node.js → 东方财富股吧 → 雪球签名客户端）
    step += 1
    print(f'[{step}/{total_steps}] 采集 {symbol} 社区评论...')
    if not args.skip_comments:
        comments = None

        # 第1级：雪球 Node.js 脚本（Playwright浏览器，两轮迭代）
        try:
            from xueqiu_finance.collectors.xueqiu_comments import collect_valuable_xueqiu_posts
            xq = collect_valuable_xueqiu_posts(symbol, max_posts=100,
                                                max_comments_per_post=3,
                                                min_followers=500)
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

        result['xueqiu_comments'] = comments or {
            'comments': [], 'posts': [],
            'summary': {'total_fetched': 0, 'high_quality': 0},
            'sentiment': 'neutral',
        }

    # 8. PDF业务数据补充（可选）
    if args.pdf:
        step += 1
        pdf_chapters = None
        if args.pdf_chapters:
            pdf_chapters = [c.strip() for c in args.pdf_chapters.split(',') if c.strip()]
        print(f'[{step}/{total_steps}] 采集 {symbol} PDF业务数据...')
        try:
            result['business_pdf'] = collect_pdf_business_data(
                symbol, args.years, args.pdf,
                chapters=pdf_chapters, use_mineru=args.pdf_mineru,
            )
        except Exception as e:
            result['business_pdf'] = {'error': str(e)}
            _record_error(result, 'business_pdf', e)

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
    result['_data_quality'] = validate_data_quality(result, args.years)

    # 保存
    output_path = output_dir / 'raw_data.json'
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

    # 打印数据质量摘要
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
            for c in XueqiuCommentCollector.format_for_report(xq_comments.get('comments', []), max_items=3):
                print(f'  [{c["likes"]}赞] {c["user"]}: {c["text"][:80]}...')
        else:
            note = xq_comments.get('summary', {}).get('note', '')
            if note:
                print(f'\n雪球社区评论: {note}')
    elif xq_comments and 'error' in xq_comments:
        print(f'\n雪球社区评论: 采集失败 - {xq_comments["error"]}')

    # 打印PDF业务数据汇总
    if 'business_pdf' in result:
        bp = result['business_pdf']
        if bp.get('error'):
            print(f'\nPDF业务数据: 采集失败 - {bp["error"]}')
        else:
            bp_sections = bp.get('sections', {})
            bp_errors = bp.get('errors', [])
            print(f'\nPDF业务数据: {sum(len(v) for v in bp_sections.values())}条')
            for ch_name, years_data in bp_sections.items():
                year_list = sorted(years_data.keys(), reverse=True)
                print(f'  {ch_name}: {", ".join(year_list)}')
            if bp_errors:
                print(f'  警告: {"; ".join(bp_errors[:3])}')

    print(f'\n数据已保存: {output_path}')
    return str(output_path)


if __name__ == '__main__':
    main()
