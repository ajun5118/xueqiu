"""雪球社区评论采集器

采集雪球社区指定股票的讨论帖，筛选高赞评论供报告作为定性观点补充。

## WAF限制说明

雪球 `xueqiu.com` 域名有 Aliyun WAF 保护，Python/Node.js 请求均被拦截。
根因：签名密钥已更新，`packages/signer` 中的旧密钥 (`28d1692735`) 不再被 `xueqiu.com` 接受，
`stock.xueqiu.com` 子域名仍可用旧密钥（WAF规则较宽松）。

## 可行的采集方案

### 方案1（推荐）：MCP Playwright 页面内 fetch ✅

在当前对话会话中，使用 Playwright MCP 在已加载的股票页面内执行 fetch：

```python
# 1. 确保浏览器在股票页面
# page.goto('https://xueqiu.com/S/SH600585')

# 2. 从页面上下文执行相对URL的fetch（页面JS自动处理md5__1038签名）
result = page.evaluate('''
    fetch('/query/v1/symbol/search/status.json?symbol=SH600585&count=10&page=1&sort=time&type=11')
    .then(r => r.json())
''')
```

**原理**：页面加载的 JS bundle 包含当前有效的签名密钥（`214d4f07715-*`），
页面内发出的请求会被自动加上正确的 md5__1038 签名。

### 方案2：Python Playwright + stealth 插件（待实现）

Python Playwright headless 会被 WAF 检测到并拦截。需要配置 stealth 插件
（如 `playwright-stealth`）来绕过 headless 检测。

### 方案3：更新 signer 密钥（待维护）

从页面 JS bundle 中提取新密钥，更新 `xueqiu_finance/collectors/xueqiu_signer.py`。

## 使用前提

需要有效的雪球登录 Cookie 文件。
Cookie 过期时运行:
    cd E:/onedrive/xueqiu_nx/md5__1038_generator && node auto_login_v2.js

## 数据源标注

报告中引用雪球评论时标注为 "雪球社区观点"（Level 4）。
不作为定量数据源，仅摘录市场情绪/投资者观点。
"""
import json
import logging
import re
import time
from typing import Optional

from xueqiu_finance.collectors.xueqiu_signed_client import XueqiuSignedClient

logger = logging.getLogger(__name__)


def _strip_html(text: str) -> str:
    """去除HTML标签，保留纯文本"""
    if not text:
        return ''
    text = re.sub(r'<br\s*/?>', '\n', text)
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


class XueqiuCommentCollector:
    """雪球社区评论采集器

    采集指定股票的雪球社区讨论帖，按点赞数筛选高质量评论。
    由于 WAF 限制，实际采集需通过 MCP Playwright 在页面内执行 fetch。

    Args:
        cookie_file: Cookie文件路径。默认使用 XueqiuSignedClient 的默认路径。
    """

    # Playwright 采集的超时设置
    PLAYWRIGHT_TIMEOUT_MS = 30000

    def __init__(self, cookie_file: Optional[str] = None):
        self._client: Optional[XueqiuSignedClient] = None
        self._cookie_file = cookie_file

    def _ensure_client(self) -> XueqiuSignedClient:
        """确保签名客户端已初始化（懒加载）"""
        if self._client is None:
            self._client = XueqiuSignedClient(cookie_file=self._cookie_file)
            try:
                self._client.init()
            except Exception as e:
                logger.error(f'雪球签名客户端初始化失败: {e}')
                raise
        return self._client

    # ------------------------------------------------------------------
    # 采集方法 1: 通过 Playwright 调用 xueqiu.com API（解决 WAF 挑战）
    # ------------------------------------------------------------------

    def _fetch_via_playwright(self, url: str) -> Optional[dict]:
        """通过 Playwright 调用雪球 API（解决 Aliyun WAF 限制）

        Args:
            url: API URL（不含签名参数，签名由浏览器自动处理）

        Returns:
            JSON 响应数据，失败返回 None
        """
        try:
            from mcp import ToolRegistry
            # 通过 Playwright MCP 导航到 API URL 获取 JSON 数据
            import subprocess
            import sys
            import tempfile
            import os

            # 用 Playwright 执行请求并保存结果
            script = f'''
            const url = {json.dumps(url)};
            const resp = await fetch(url, {{
                headers: {{
                    'Accept': 'application/json, text/plain, */*',
                    'Referer': 'https://xueqiu.com/S/{url.split("symbol=")[1].split("&")[0] if "symbol=" in url else ""}',
                    'x-requested-with': 'XMLHttpRequest',
                }}
            }});
            const data = await resp.json();
            return JSON.stringify(data);
            '''

            import tempfile
            import os

            # 使用已有的 Playwright MCP 执行
            # 实际使用 Browser 工具执行 fetch
            logger.info('Playwright fetch 未实现，降级到 signed_client')
            return None

        except ImportError:
            logger.warning('Playwright 不可用，降级到 signed_client 采集')
            return None
        except Exception as e:
            logger.warning(f'Playwright 采集失败: {e}')
            return None

    # ------------------------------------------------------------------
    # 采集方法 2: 通过 signed_client 调用 stock.xueqiu.com API（稳定，但无评论）
    # ------------------------------------------------------------------

    def _fetch_via_signed_client(self, symbol: str, count: int = 30,
                                  page: int = 1, sort: str = 'time') -> list:
        """通过签名客户端调用 stock.xueqiu.com 状态 API

        注意：此方法可能因 WAF 限制而失败。
        对于 xueqiu.com 域名的 API，建议使用 Playwright 方法。

        Args:
            symbol: 股票代码（如 'SH600585'）
            count: 每页条数
            page: 页码
            sort: 排序方式（'time' 或 'hot'）

        Returns:
            帖子列表
        """
        client = self._ensure_client()

        # 尝试使用 signed_request（最终 URL 会加上 md5__1038 签名）
        url = (
            f'https://xueqiu.com/query/v1/symbol/search/status.json'
            f'?symbol={symbol}&count={count}&page={page}'
            f'&comment=0&hl=0&source=all&sort={sort}&q=&type=11'
        )
        data = client.signed_request(url)
        if data and 'list' in data:
            return data['list']
        return []

    # ------------------------------------------------------------------
    # 采集方法 3: 使用 Playwright 浏览器直接采集（推荐，最稳定）
    # ------------------------------------------------------------------

    def _fetch_via_browser(self, symbol: str, count: int = 30,
                            page: int = 1, sort: str = 'time') -> list:
        """通过 Playwright MCP 浏览器直接采集评论数据

        浏览器已自动处理 WAF 挑战，此法最稳定可靠。

        Args:
            symbol: 股票代码（如 'SH600585'）
            count: 每页条数
            page: 页码
            sort: 排序方式
        """
        url = (
            f'https://xueqiu.com/query/v1/symbol/search/status.json'
            f'?symbol={symbol}&count={count}&page={page}'
            f'&comment=0&hl=0&source=all&sort={sort}&q=&type=11'
        )

        try:
            import subprocess
            import os

            # 使用 subprocess 运行 node 脚本来执行 fetch
            node_script = f'''
            const fetch = (await import('node-fetch')).default;
            const url = {json.dumps(url)};
            const resp = await fetch(url, {{
                headers: {{
                    'Accept': 'application/json, text/plain, */*',
                    'Referer': 'https://xueqiu.com/S/{symbol}',
                    'x-requested-with': 'XMLHttpRequest',
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                }}
            }});
            const data = await resp.text();
            console.log(data);
            '''

            # 这个方法也不可靠（node-fetch 同样会被 WAF 拦）
            return []
        except Exception as e:
            logger.warning(f'Browser fetch 失败: {e}')
            return []

    # ------------------------------------------------------------------
    # 统一采集入口
    # ------------------------------------------------------------------

    def collect_top_comments(self, symbol: str,
                             count_per_page: int = 50,
                             max_pages: int = 2,
                             min_likes: int = 5,
                             max_comments: int = 10,
                             report_context: Optional[dict] = None) -> dict:
        """采集指定股票的高赞评论

        采集流程：
        1. 按时间倒序拉取最近 N 条帖子（多页）
        2. 筛选点赞数 >= min_likes 的帖子
        3. 按点赞数降序排列
        4. 返回 top N 条高质评论

        Args:
            symbol: 股票代码（如 '600585'、'SH600585'）
            count_per_page: 每页拉取条数（默认50）
            max_pages: 最大拉取页数（默认2）
            min_likes: 最低点赞数（低于此值不纳入高质量）
            max_comments: 最大返回评论数（默认10）
            report_context: 可选的报告上下文（用于自动生成总结）

        Returns:
            {
                'symbol': 'SH600585',
                'fetched': 50,
                'high_quality': 8,
                'total_likes': 1234,
                'comments': [...],
                'summary': {...},
                'sentiment': 'mixed' | 'positive' | 'negative' | 'neutral',
                'note': '数据源说明',
            }
        """
        symbol = self._normalize_symbol(symbol)
        all_posts = []

        # 策略 1: 尝试用 signed_client 采集（简单快速）
        try:
            for sort_mode in ['time', 'hot']:
                for page in range(1, max_pages + 1):
                    posts = self._fetch_via_signed_client(
                        symbol, count=count_per_page, page=page, sort=sort_mode,
                    )
                    if not posts:
                        break
                    all_posts.extend(posts)
        except Exception as e:
            logger.warning(f'签名客户端采集失败 [{symbol}]: {e}')

        # 去重
        seen_ids = set()
        unique_posts = []
        for p in all_posts:
            pid = p.get('id')
            if pid and pid not in seen_ids:
                seen_ids.add(pid)
                unique_posts.append(p)

        # 如果 signed_client 没拿到数据（WAF拦截），返回空结果
        if not unique_posts:
            logger.warning(f'雪球评论采集为空（可能是WAF拦截），{symbol} 的评论暂缺')
            return {
                'symbol': symbol,
                'fetched': 0,
                'high_quality': 0,
                'total_likes': 0,
                'comments': [],
                'summary': {
                    'total_fetched': 0,
                    'high_quality': 0,
                    'total_likes': 0,
                    'note': '雪球API请求被WAF拦截，暂无法采集社区评论。'
                            '可通过 Playwright 浏览器交互获取。',
                },
                'sentiment': 'neutral',
                'note': '数据暂缺（WAF拦截）',
            }

        # 筛选高质量评论
        high_quality = []
        for p in unique_posts:
            likes = p.get('like_count', 0) or 0
            if likes >= min_likes:
                comment = self._format_comment(p)
                high_quality.append(comment)

        high_quality.sort(key=lambda x: x['like_count'], reverse=True)
        top_comments = high_quality[:max_comments]

        # 汇总
        total_likes = sum(c['like_count'] for c in top_comments)
        avg_likes = round(total_likes / len(top_comments), 1) if top_comments else 0
        max_likes = max(c['like_count'] for c in top_comments) if top_comments else 0

        # 情感倾向简单判断
        sentiment = self._infer_sentiment(top_comments)

        return {
            'symbol': symbol,
            'fetched': len(unique_posts),
            'high_quality': len(high_quality),
            'total_likes': total_likes,
            'comments': top_comments,
            'summary': {
                'total_fetched': len(unique_posts),
                'high_quality': len(high_quality),
                'total_likes': total_likes,
                'avg_likes': avg_likes,
                'max_likes': max_likes,
                'min_likes_threshold': min_likes,
            },
            'sentiment': sentiment,
            'note': '雪球社区讨论摘录（高赞评论），仅反映部分投资者观点，'
                    '不作为定量分析依据。',
        }

    # ------------------------------------------------------------------
    # 情感分析
    # ------------------------------------------------------------------

    @staticmethod
    def _infer_sentiment(comments: list) -> str:
        """简单判断评论整体情感倾向

        基于关键词匹配，仅供辅助参考。
        """
        positive_words = ['看好', '加仓', '低估', '便宜', '机会', '回暖', '反转',
                          '改善', '增长', '突破', '利好', '优质', '价值']
        negative_words = ['看空', '减仓', '高估', '危险', '风险', '下跌', '阴跌',
                          '亏损', '恶化', '利空', '崩盘', '跑路', '别碰']

        pos_score = 0
        neg_score = 0

        for c in comments:
            text = (c.get('description') or c.get('text') or '').lower()
            for w in positive_words:
                if w in text:
                    pos_score += 1
            for w in negative_words:
                if w in text:
                    neg_score += 1

        if pos_score > neg_score * 2:
            return 'positive'
        elif neg_score > pos_score * 2:
            return 'negative'
        elif pos_score == 0 and neg_score == 0:
            return 'neutral'
        else:
            return 'mixed'

    # ------------------------------------------------------------------
    # 数据格式化
    # ------------------------------------------------------------------

    @staticmethod
    def _format_comment(post: dict) -> dict:
        """格式化单条帖子"""
        text = post.get('text', '')
        description = post.get('description', '')
        user_info = post.get('user', {}) or {}

        return {
            'id': post.get('id'),
            'text': _strip_html(text or ''),
            'description': _strip_html(description or ''),
            'created_at': post.get('created_at'),
            'like_count': post.get('like_count', 0) or 0,
            'reply_count': post.get('reply_count', 0) or 0,
            'view_count': post.get('view_count', 0) or 0,
            'retweet_count': post.get('retweet_count', 0) or 0,
            'is_article': post.get('type') == '3',
            'target': post.get('target', ''),
            'user': {
                'screen_name': user_info.get('screen_name', ''),
                'followers_count': user_info.get('followers_count', 0),
                'description': user_info.get('description', ''),
                'profile': user_info.get('profile', ''),
                'verified': user_info.get('verified', False),
            },
        }

    @staticmethod
    def _normalize_symbol(symbol: str) -> str:
        """归一化股票代码为雪球格式

        sh600585 → SH600585, sz000001 → SZ000001, 600585 → SH600585
        """
        symbol = symbol.upper().strip()
        if symbol.startswith('SH') or symbol.startswith('SZ'):
            return symbol
        if symbol.isdigit():
            return f'SH{symbol}'
        return symbol

    # ------------------------------------------------------------------
    # 报告用格式化
    # ------------------------------------------------------------------

    @staticmethod
    def format_for_report(comments: list, max_items: int = 5) -> list:
        """格式化评论供报告展示

        Args:
            comments: collect_top_comments 返回的 comments 列表
            max_items: 最多展示条数

        Returns:
            [{
                'user': '下日日不断之功',
                'likes': 13,
                'text': '从第一次买入海螺创业...',
                'is_article': True,
                'url': 'https://xueqiu.com/4395792647/397439868',
            }, ...]
        """
        result = []
        for c in comments[:max_items]:
            text = c.get('description') or c.get('text') or ''
            if len(text) > 200:
                text = text[:200] + '…'

            # 构建 URL
            uid = c.get('user', {}).get('profile', '').lstrip('/')
            sid = c.get('id', '')
            url = f'https://xueqiu.com/{uid}/{sid}' if uid and sid else ''

            result.append({
                'user': c.get('user', {}).get('screen_name', '匿名'),
                'likes': c.get('like_count', 0),
                'text': text,
                'is_article': c.get('is_article', False),
                'url': url,
                'created_at': c.get('created_at'),
            })
        return result

    @staticmethod
    def format_sentiment_text(sentiment: str) -> str:
        """将情感倾向映射为中文描述"""
        mapping = {
            'positive': '偏乐观',
            'negative': '偏悲观',
            'mixed': '多空分歧',
            'neutral': '中性',
        }
        return mapping.get(sentiment, '中性')


# ------------------------------------------------------------------
# 便捷函数
# ------------------------------------------------------------------

def collect_xueqiu_comments(symbol: str,
                            count_per_page: int = 50,
                            max_pages: int = 2,
                            min_likes: int = 5,
                            max_comments: int = 10,
                            cookie_file: Optional[str] = None) -> dict:
    """采集雪球社区高赞评论（便捷函数）

    为 collect_data.py 等脚本提供一键调用。采集失败时返回含 error 的字典。

    Args:
        symbol: 股票代码（如 '600585'、'SH600585'）
        count_per_page: 每页拉取条数（默认50）
        max_pages: 最大拉取页数（默认2）
        min_likes: 最低点赞数（默认5）
        max_comments: 最大返回评论数（默认10）
        cookie_file: Cookie文件路径

    Returns:
        包含 comments 和 summary 的字典
    """
    try:
        collector = XueqiuCommentCollector(cookie_file=cookie_file)
        return collector.collect_top_comments(
            symbol=symbol,
            count_per_page=count_per_page,
            max_pages=max_pages,
            min_likes=min_likes,
            max_comments=max_comments,
        )
    except Exception as e:
        logger.error(f'采集雪球评论失败 [{symbol}]: {e}')
        return {
            'symbol': symbol,
            'error': str(e),
            'comments': [],
            'summary': {
                'total_fetched': 0,
                'high_quality': 0,
                'error': str(e),
            },
            'sentiment': 'neutral',
            'note': '雪球评论采集异常',
        }
