"""雪球社区评论采集器

采集雪球社区指定股票的讨论帖，支持两轮迭代深挖：
- 第1轮: 采集帖子+评论 → 评分排序 → 取Top N → 供AI分析
- 第2轮: AI返回有价值作者 → 获取作者画像+历史帖子 → AI二次分析

## 采集方式（三级回退）

1. **Node.js Playwright脚本**（推荐，稳定可用）
   - `get_comments_v2.mjs`: 股票帖子+评论采集
   - `get_user_posts.mjs`: 用户画像+历史帖子采集（第2轮）
2. **签名客户端**（stock.xueqiu.com 子域名，WAF较宽松）
3. **MCP Playwright**（页面内fetch，当前对话可用）

## WAF限制说明

雪球 `xueqiu.com` 域名有 Aliyun WAF 保护。
`stock.xueqiu.com` 子域名仍可用旧密钥（WAF规则较宽松）。

## 数据源标注

报告中引用雪球评论时标注为 "雪球社区观点"（Level 4）。
不作为定量数据源，仅摘录市场情绪/投资者观点。
"""
import json
import logging
import re
import math
import time
import subprocess
from pathlib import Path
from typing import Optional, List, Dict
from dataclasses import dataclass

from xueqiu_finance.collectors.xueqiu_signed_client import XueqiuSignedClient

# 复用股吧评分关键词
from xueqiu_finance.collectors.eastmoney.guba_comments import (
    FUNDAMENTAL_KEYWORDS, HYPE_KEYWORDS, RISK_KEYWORDS,
    _log_scale, _parse_author_age, score_comment, credibility_label,
)

logger = logging.getLogger(__name__)


def _strip_html(text: str) -> str:
    """去除HTML标签，保留纯文本"""
    if not text:
        return ''
    text = re.sub(r'<br\s*/?>', '\n', text)
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


# ========== 雪球帖子/评论评分 ==========

def score_xueqiu_post(post: dict) -> float:
    """计算雪球帖子价值评分 (0-100)

    评分维度:
    - 互动量(40%): 点赞+评论+转发+浏览对数缩放
    - 作者可信度(30%): 粉丝数+认证+文章类型
    - 内容质量(30%): 基本面/风险关键词加分
    """
    like_count = int(post.get('like_count', 0) or 0)
    reply_count = int(post.get('reply_count', 0) or 0)
    retweet_count = int(post.get('retweet_count', 0) or 0)
    view_count = int(post.get('view_count', 0) or 0)

    # 互动分
    engagement = (
        _log_scale(like_count, 500) * 0.4 +
        _log_scale(reply_count, 200) * 0.3 +
        _log_scale(retweet_count, 100) * 0.1 +
        _log_scale(view_count, 100000) * 0.2
    )

    # 作者可信度分
    user_info = post.get('user', {}) or {}
    followers = int(user_info.get('followers_count', 0) or 0)
    verified = bool(user_info.get('verified', False))
    is_article = post.get('type') == '3'  # 长文章通常更有深度

    author_cred = 30  # 基线
    author_cred += min(40, _log_scale(followers, 100000) * 0.4)
    author_cred += 15 if verified else 0
    author_cred += 15 if is_article else 0
    author_cred = min(100, author_cred)

    # 内容质量分
    text = _strip_html(post.get('text', '') or post.get('description', ''))
    content = 35  # 基线
    if any(w in text for w in FUNDAMENTAL_KEYWORDS):
        content += 30
    if any(w in text for w in RISK_KEYWORDS):
        content += 25
    if any(w in text for w in HYPE_KEYWORDS):
        content -= 20
    content = max(0, min(100, content))

    return engagement * 0.4 + author_cred * 0.3 + content * 0.3


def score_xueqiu_node_comment(comment: dict) -> float:
    """计算Node.js脚本采集的雪球评论评分

    Node.js评论字段: userName, likes, replies, ip, userId
    没有followers_count和influ_level，用likes和replies代替。
    """
    text = comment.get('text', '')
    likes = int(comment.get('likes', 0) or 0)
    replies = int(comment.get('replies', 0) or 0)

    # 互动分
    engagement = _log_scale(likes, 200) * 0.7 + _log_scale(replies, 50) * 0.3

    # 内容质量分
    content = 30
    if any(w in text for w in FUNDAMENTAL_KEYWORDS):
        content += 30
    if any(w in text for w in RISK_KEYWORDS):
        content += 20
    if re.search(r'\d+\.?\d*%|\d+\.?\d*亿|\d+\.?\d*万', text):
        content += 20
    if any(w in text for w in HYPE_KEYWORDS):
        content -= 15
    content = max(0, min(100, content))

    return engagement * 0.4 + content * 0.3 + 30 * 0.3  # 30=基线可信度(无粉丝数据)


def xq_credibility_label(followers_count: int = 0,
                         verified: bool = False) -> str:
    """雪球可信度标记

    high: 粉丝>=1000 且 认证
    medium: 粉丝>=100 或 认证
    low: 其他
    """
    if followers_count >= 1000 and verified:
        return 'high'
    if followers_count >= 100 or verified:
        return 'medium'
    return 'low'


# ========== 社区信号提取 ==========

def extract_xq_community_signals(comments: List[Dict]) -> Dict:
    """从雪球评论中提取结构化社区信号"""
    # 热门话题
    topic_counts: Dict[str, int] = {}
    for c in comments:
        text = c.get('text', '') or c.get('description', '')
        for kw in FUNDAMENTAL_KEYWORDS:
            if kw in text:
                topic_counts[kw] = topic_counts.get(kw, 0) + 1

    hot_topics = [
        {'topic': k, 'mention_count': topic_counts[k]}
        for k in sorted(topic_counts, key=topic_counts.get, reverse=True)
        if topic_counts[k] >= 1
    ][:5]

    # 风险提及
    risk_counts: Dict[str, int] = {}
    for c in comments:
        text = c.get('text', '') or c.get('description', '')
        for kw in RISK_KEYWORDS:
            if kw in text:
                risk_counts[kw] = risk_counts.get(kw, 0) + 1

    risk_mentions = [
        {'risk': k, 'mention_count': risk_counts[k]}
        for k in sorted(risk_counts, key=risk_counts.get, reverse=True)
    ][:5]

    # 情感
    pos = sum(1 for c in comments
              if any(w in (c.get('text', '') or '') for w in FUNDAMENTAL_KEYWORDS))
    neg = sum(1 for c in comments
              if any(w in (c.get('text', '') or '') for w in RISK_KEYWORDS))
    if pos > neg * 1.5:
        sentiment = 'positive'
    elif neg > pos * 1.5:
        sentiment = 'negative'
    elif pos > 0 and neg > 0:
        sentiment = 'mixed'
    else:
        sentiment = 'neutral'

    return {
        'hot_topics': hot_topics,
        'risk_mentions': risk_mentions,
        'sentiment': sentiment,
    }


class XueqiuCommentCollector:
    """雪球社区评论采集器

    支持两轮迭代:
    1. collect_valuable_posts(): 采集帖子+评论, 评分排序, 供AI分析
    2. collect_author_deep(): 获取有价值作者的画像+历史帖子, 供AI二次分析

    采集方式: 三级回退(Node.js > 签名客户端 > Playwright)

    Args:
        cookie_file: Cookie文件路径
    """

    PLAYWRIGHT_TIMEOUT_MS = 30000
    NODE_SCRIPTS_DIR = Path(r'E:\onedrive\xueqiu_nx\waf_bypass\test_v2')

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

    # ========== Node.js 脚本采集 ==========

    def _fetch_via_node(self, symbol: str, pages: int = 3) -> Optional[dict]:
        """通过Node.js Playwright脚本采集雪球评论

        Args:
            symbol: 雪球格式代码(如 SZ002738)
            pages: 帖子列表翻页数(每页50条)
        """
        script_path = self.NODE_SCRIPTS_DIR / 'get_comments_v2.mjs'
        if not script_path.exists():
            raise FileNotFoundError(f'Node.js脚本不存在: {script_path}')

        result = subprocess.run(
            ['node', str(script_path), '--stock', symbol, '--pages', str(pages)],
            capture_output=True, text=False, timeout=180,
            cwd=str(self.NODE_SCRIPTS_DIR),
        )

        if result.returncode != 0:
            err = result.stderr.decode('utf-8', errors='replace')[:200] if result.stderr else ''
            raise RuntimeError(f'Node.js脚本失败: {err}')

        # 找最新输出的JSON
        output_dir = Path(r'E:\onedrive\xueqiu_nx\xueqiu_spider\data\comments')
        if not output_dir.exists():
            return None

        json_files = sorted(
            output_dir.glob(f'stock_{symbol}*.json'),
            key=lambda f: f.stat().st_mtime, reverse=True,
        )
        if not json_files:
            return None

        latest = json_files[0]
        file_age = time.time() - latest.stat().st_mtime
        if file_age > 60:
            logger.warning(f'最新评论文件超过60秒，可能不是本轮生成')

        with open(latest, encoding='utf-8') as f:
            return json.loads(f.read())

    def _fetch_author_via_node(self, uids: List[str],
                               pages: int = 2) -> Optional[dict]:
        """通过Node.js脚本获取用户画像+历史帖子（第2轮）

        Args:
            uids: 用户ID列表
            pages: 每用户翻页数
        """
        script_path = self.NODE_SCRIPTS_DIR / 'get_user_posts.mjs'
        if not script_path.exists():
            raise FileNotFoundError(f'Node.js脚本不存在: {script_path}')

        uid_str = ','.join(uids)
        result = subprocess.run(
            ['node', str(script_path), '--uid', uid_str, '--pages', str(pages)],
            capture_output=True, text=False, timeout=120,
            cwd=str(self.NODE_SCRIPTS_DIR),
        )

        if result.returncode != 0:
            err = result.stderr.decode('utf-8', errors='replace')[:200] if result.stderr else ''
            raise RuntimeError(f'Node.js用户脚本失败: {err}')

        # 找最新输出的JSON
        output_dir = Path(r'E:\onedrive\xueqiu_nx\xueqiu_spider\data\comments')
        if not output_dir.exists():
            return None

        json_files = sorted(
            output_dir.glob('xq_users_*.json'),
            key=lambda f: f.stat().st_mtime, reverse=True,
        )
        if not json_files:
            return None

        with open(json_files[0], encoding='utf-8') as f:
            return json.loads(f.read())

    # ========== 签名客户端采集 ==========

    def _fetch_via_signed_client(self, symbol: str, count: int = 30,
                                  page: int = 1, sort: str = 'time') -> list:
        """通过签名客户端调用 stock.xueqiu.com 状态 API"""
        client = self._ensure_client()
        url = (
            f'https://xueqiu.com/query/v1/symbol/search/status.json'
            f'?symbol={symbol}&count={count}&page={page}'
            f'&comment=0&hl=0&source=all&sort={sort}&q=&type=11'
        )
        data = client.signed_request(url)
        if data and 'list' in data:
            return data['list']
        return []

    # ========== 第1轮: 采集有价值帖子 ==========

    def collect_valuable_posts(self, symbol: str, max_posts: int = 100,
                               max_comments_per_post: int = 3,
                               min_followers: int = 500) -> Dict:
        """第1轮: 采集帖子+评论, 评分排序, 返回结构化数据供AI分析

        采集约150条帖子(3页×50条/页)，筛选followers>500用户的帖子送AI分析。

        三级回退: Node.js脚本 → 签名客户端 → 空结果

        Args:
            symbol: 股票代码
            max_posts: 返回的最大帖子数
            max_comments_per_post: 每帖返回的高价值评论数
            min_followers: 最低粉丝数，低于此值的帖子不送给AI分析（默认500）

        Returns:
            结构化数据，含帖子、评论、作者汇总、社区信号
        """
        symbol = self._normalize_symbol(symbol)

        # 策略1: Node.js脚本（含评论+帖子列表，翻3页=约150条）
        node_data = None
        try:
            node_data = self._fetch_via_node(symbol, pages=3)
        except Exception as e:
            logger.warning(f'Node.js采集失败: {e}')

        if node_data and (node_data.get('comments') or node_data.get('metadata', {}).get('posts')):
            return self._build_from_node(symbol, node_data, max_posts, max_comments_per_post, min_followers)

        # 策略2: 签名客户端（只有帖子，无评论详情）
        all_posts = []
        try:
            for sort_mode in ['time', 'hot']:
                for page in range(1, 3):
                    posts = self._fetch_via_signed_client(symbol, count=30, page=page, sort=sort_mode)
                    if not posts:
                        break
                    all_posts.extend(posts)
        except Exception as e:
            logger.warning(f'签名客户端采集失败: {e}')

        if all_posts:
            return self._build_from_signed_client(symbol, all_posts, max_posts)

        # 无数据
        return self._empty_result(symbol, 'WAF拦截，暂无法采集雪球社区评论')

    def _build_from_node(self, symbol: str, node_data: dict,
                          max_posts: int, max_comments: int,
                          min_followers: int = 0) -> Dict:
        """从Node.js脚本输出构建第1轮结果

        Args:
            min_followers: 最低粉丝数，低于此值的帖子不送给AI分析。0=不过滤
        """
        comments = node_data.get('comments', [])
        posts_meta = node_data.get('metadata', {}).get('posts', [])

        # 按帖子分组评论，同时记录帖子的作者信息
        posts_map: Dict[str, Dict] = {}
        author_info: Dict[str, dict] = {}  # uid -> {followers_count, verified, screen_name}
        for p in posts_meta:
            pid = str(p.get('id', ''))
            uid = str(p.get('user_id', ''))
            followers = int(p.get('followers_count', 0) or 0)
            verified = bool(p.get('verified', False))
            posts_map[pid] = {
                'post_id': pid,
                'title': p.get('title', ''),
                'reply_count': p.get('replyCount', 0),
                'followers_count': followers,
                'verified': verified,
                'author': p.get('screen_name', ''),
                'author_uid': uid,
                'comments': [],
            }
            if uid:
                author_info[uid] = {
                    'nickname': p.get('screen_name', ''),
                    'followers': followers,
                    'verified': verified,
                }

        for c in comments:
            pid = str(c.get('postId', ''))
            if pid not in posts_map:
                posts_map[pid] = {
                    'post_id': pid,
                    'title': c.get('postTitle', ''),
                    'reply_count': 0,
                    'followers_count': 0,
                    'verified': False,
                    'author': '',
                    'author_uid': '',
                    'comments': [],
                }

            uid = str(c.get('userId', ''))
            c_score = round(score_xueqiu_node_comment(c), 1)
            # 从author_info获取粉丝数判断可信度
            followers = author_info.get(uid, {}).get('followers', 0) if uid else 0
            verified = author_info.get(uid, {}).get('verified', False) if uid else False
            credibility = xq_credibility_label(followers, verified)

            posts_map[pid]['comments'].append({
                'comment_id': str(c.get('commentId', '')),
                'text': c.get('text', ''),
                'author': c.get('userName', ''),
                'author_uid': uid,
                'like_count': int(c.get('likes', 0) or 0),
                'reply_count': int(c.get('replies', 0) or 0),
                'ip_location': c.get('ip', ''),
                'publish_time': c.get('time', ''),
                'comment_score': c_score,
                'credibility': credibility,
                'is_reply': bool(c.get('isReply', False)),
            })

        # 对每个帖子的评论按评分排序
        for p in posts_map.values():
            p['comments'].sort(key=lambda c: c.get('comment_score', 0), reverse=True)
            p['comments'] = p['comments'][:max_comments]

        # 帖子评分（基于评论的总点赞、评论数和作者粉丝）
        for p in posts_map.values():
            total_likes = sum(c.get('like_count', 0) for c in p['comments'])
            reply_count = p.get('reply_count', 0) or len(p['comments'])
            followers = p.get('followers_count', 0)
            # 作者粉丝加分
            follower_bonus = min(20, _log_scale(followers, 100000) * 0.2)
            p['post_score'] = round(
                _log_scale(total_likes, 500) * 0.4 +
                _log_scale(reply_count, 200) * 0.2 +
                follower_bonus +
                (30 if any(w in p.get('title', '') for w in FUNDAMENTAL_KEYWORDS) else 0) * 0.2,
                1,
            )

        # 排序取top N
        sorted_posts = sorted(posts_map.values(), key=lambda p: p.get('post_score', 0), reverse=True)

        # 粉丝数筛选: 低于min_followers的帖子不送给AI分析
        # 但仍在author_info中保留这些作者，供AI参考
        if min_followers > 0:
            passed = [p for p in sorted_posts if p.get('followers_count', 0) >= min_followers]
            filtered = [p for p in sorted_posts if p.get('followers_count', 0) < min_followers]
            logger.info(
                f'粉丝筛选(≥{min_followers}): {len(passed)}条通过, '
                f'{len(filtered)}条过滤'
            )
            # 如果通过数太少(<3)，放宽筛选：保留粉丝数最高的前max_posts条
            if len(passed) < 3:
                logger.warning(f'通过粉丝筛选的帖子不足3条，降级为取Top {max_posts}')
                sorted_posts = sorted_posts[:max_posts]
            else:
                sorted_posts = passed[:max_posts]
        else:
            sorted_posts = sorted_posts[:max_posts]

        # 提取作者汇总
        for c in comments:
            uid = str(c.get('userId', ''))
            if uid and uid not in author_info:
                author_info[uid] = {
                    'nickname': c.get('userName', ''),
                    'followers': 0,
                    'verified': False,
                }

        authors_summary = [
            {'uid': uid, 'nickname': info['nickname'],
             'followers': info['followers'], 'verified': info['verified']}
            for uid, info in author_info.items()
        ]

        # 社区信号
        signals = extract_xq_community_signals(comments)

        hq = len([c for c in comments if int(c.get('likes', 0) or 0) >= 5])

        return {
            'symbol': symbol,
            'round': 1,
            'source': '雪球社区',
            'total_fetched': len(comments),
            'high_quality': hq,
            'posts': sorted_posts,
            'authors_summary': authors_summary[:10],
            'community_signals': signals,
            'sentiment': signals.get('sentiment', 'neutral'),
            'note': '雪球社区讨论（通过Node.js Playwright采集），仅反映部分投资者观点',
        }

    def _build_from_signed_client(self, symbol: str, all_posts: list,
                                   max_posts: int) -> Dict:
        """从签名客户端输出构建第1轮结果"""
        # 去重
        seen_ids = set()
        unique = []
        for p in all_posts:
            pid = p.get('id')
            if pid and pid not in seen_ids:
                seen_ids.add(pid)
                unique.append(p)

        # 评分排序
        scored = []
        for p in unique:
            p_score = round(score_xueqiu_post(p), 1)
            user_info = p.get('user', {}) or {}
            scored.append({
                'post_id': str(p.get('id', '')),
                'title': _strip_html(p.get('title', '') or p.get('text', ''))[:60],
                'text': _strip_html(p.get('description', '') or p.get('text', ''))[:200],
                'author': user_info.get('screen_name', ''),
                'author_uid': str(user_info.get('id', '')),
                'followers_count': int(user_info.get('followers_count', 0) or 0),
                'verified': bool(user_info.get('verified', False)),
                'like_count': int(p.get('like_count', 0) or 0),
                'reply_count': int(p.get('reply_count', 0) or 0),
                'post_score': p_score,
                'credibility': xq_credibility_label(
                    int(user_info.get('followers_count', 0) or 0),
                    bool(user_info.get('verified', False)),
                ),
                'is_article': p.get('type') == '3',
            })

        scored.sort(key=lambda p: p['post_score'], reverse=True)
        scored = scored[:max_posts]

        # 作者汇总
        authors = {}
        for p in scored:
            uid = p.get('author_uid', '')
            if uid and uid not in authors:
                authors[uid] = {
                    'uid': uid,
                    'nickname': p['author'],
                    'followers': p.get('followers_count', 0),
                    'verified': p.get('verified', False),
                }

        hq = len([p for p in scored if p.get('like_count', 0) >= 5])

        return {
            'symbol': symbol,
            'round': 1,
            'source': '雪球社区(签名客户端)',
            'total_fetched': len(unique),
            'high_quality': hq,
            'posts': scored,
            'authors_summary': list(authors.values()),
            'community_signals': {'hot_topics': [], 'risk_mentions': [], 'sentiment': 'neutral'},
            'sentiment': 'neutral',
            'note': '签名客户端采集（仅有帖子，无评论详情）',
        }

    # ========== 第2轮: 作者深挖 ==========

    def collect_author_deep(self, author_uids: List[str],
                            max_posts_per_author: int = 10) -> Dict:
        """第2轮: 获取有价值作者的画像+历史帖子, 供AI二次分析

        通过Node.js Playwright脚本获取用户timeline，包含粉丝数和帖子列表。

        Args:
            author_uids: 有价值作者的uid列表(AI从第1轮结果中选出)
            max_posts_per_author: 每个作者最大帖子数
        """
        authors = []

        # 尝试通过Node.js脚本获取
        try:
            node_data = self._fetch_author_via_node(
                author_uids,
                pages=max(2, max_posts_per_author // 10 + 1),
            )

            if node_data and node_data.get('results'):
                for r in node_data['results']:
                    profile = r.get('profile', {})
                    posts = r.get('posts', [])[:max_posts_per_author]
                    authors.append({
                        'profile': {
                            'uid': str(profile.get('uid', '')),
                            'nickname': profile.get('screen_name', ''),
                            'fans_count': int(profile.get('followers_count', 0) or 0),
                            'friends_count': int(profile.get('friends_count', 0) or 0),
                            'post_count': int(profile.get('statuses_count', 0) or 0),
                            'verified': bool(profile.get('verified', False)),
                            'description': profile.get('description', ''),
                        },
                        'recent_posts': posts,
                    })

                return {
                    'round': 2,
                    'source': '雪球社区',
                    'authors': authors,
                }
        except Exception as e:
            logger.warning(f'Node.js作者深挖失败: {e}')

        # 降级：返回空画像
        for uid in author_uids:
            authors.append({
                'profile': {'uid': str(uid), 'nickname': '', 'fans_count': 0},
                'recent_posts': [],
                'error': 'Node.js脚本不可用，无法获取作者信息',
            })

        return {
            'round': 2,
            'source': '雪球社区',
            'authors': authors,
        }

    # ========== 向后兼容接口 ==========

    def collect_top_comments(self, symbol: str,
                             count_per_page: int = 50,
                             max_pages: int = 2,
                             min_likes: int = 5,
                             max_comments: int = 10,
                             report_context: Optional[dict] = None) -> dict:
        """采集指定股票的高赞评论（向后兼容接口）

        采集流程：
        1. 按时间倒序拉取最近 N 条帖子（多页）
        2. 筛选点赞数 >= min_likes 的帖子
        3. 按点赞数降序排列
        4. 返回 top N 条高质评论
        """
        symbol = self._normalize_symbol(symbol)
        all_posts = []

        # 策略 1: 尝试用 signed_client 采集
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

        if not unique_posts:
            logger.warning(f'雪球评论采集为空（可能是WAF拦截），{symbol} 的评论暂缺')
            return self._empty_result(symbol, 'WAF拦截')

        # 筛选高质量评论
        high_quality = []
        for p in unique_posts:
            likes = p.get('like_count', 0) or 0
            if likes >= min_likes:
                comment = self._format_comment(p)
                high_quality.append(comment)

        high_quality.sort(key=lambda x: x['like_count'], reverse=True)
        top_comments = high_quality[:max_comments]

        total_likes = sum(c['like_count'] for c in top_comments)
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
                'min_likes_threshold': min_likes,
            },
            'sentiment': sentiment,
            'note': '雪球社区讨论摘录（高赞评论），仅反映部分投资者观点',
        }

    @staticmethod
    def _empty_result(symbol: str, note: str) -> Dict:
        """返回空结果"""
        return {
            'symbol': symbol,
            'fetched': 0,
            'high_quality': 0,
            'total_likes': 0,
            'comments': [],
            'posts': [],
            'authors_summary': [],
            'community_signals': {'hot_topics': [], 'risk_mentions': [], 'sentiment': 'neutral'},
            'summary': {'total_fetched': 0, 'high_quality': 0, 'note': note},
            'sentiment': 'neutral',
            'note': note,
        }

    # ------------------------------------------------------------------
    # 情感分析（向后兼容）
    # ------------------------------------------------------------------

    @staticmethod
    def _infer_sentiment(comments: list) -> str:
        """简单判断评论整体情感倾向"""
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
    # 数据格式化（向后兼容）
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
    # 报告用格式化（向后兼容）
    # ------------------------------------------------------------------

    @staticmethod
    def format_for_report(comments: list, max_items: int = 5) -> list:
        """格式化评论供报告展示"""
        result = []
        for c in comments[:max_items]:
            text = c.get('description') or c.get('text') or ''
            if len(text) > 200:
                text = text[:200] + '…'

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


# ========== 便捷函数 ==========

def collect_xueqiu_comments(symbol: str,
                            count_per_page: int = 50,
                            max_pages: int = 2,
                            min_likes: int = 5,
                            max_comments: int = 10,
                            cookie_file: Optional[str] = None) -> dict:
    """采集雪球社区高赞评论（向后兼容便捷函数）"""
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
            'summary': {'total_fetched': 0, 'high_quality': 0, 'error': str(e)},
            'sentiment': 'neutral',
            'note': '雪球评论采集异常',
        }


def collect_valuable_xueqiu_posts(symbol: str, max_posts: int = 100,
                                   max_comments_per_post: int = 3,
                                   min_followers: int = 500) -> Dict:
    """便捷函数：第1轮采集雪球有价值帖子+评论

    采集约150条帖子(3页×50条/页)，筛选followers>500用户的帖子送AI分析。

    Args:
        symbol: 股票代码
        max_posts: 最大帖子数
        max_comments_per_post: 每帖评论数
        min_followers: 最低粉丝数，低于此值的帖子不送给AI分析（默认500）

    Returns:
        结构化数据，含评分、社区信号
    """
    collector = XueqiuCommentCollector()
    return collector.collect_valuable_posts(
        symbol, max_posts=max_posts,
        max_comments_per_post=max_comments_per_post,
        min_followers=min_followers,
    )


def collect_xueqiu_author_deep(author_uids: List[str],
                                max_posts_per_author: int = 10) -> Dict:
    """便捷函数：第2轮获取雪球有价值作者的画像+历史帖子

    Args:
        author_uids: 有价值作者的uid列表
        max_posts_per_author: 每个作者最大帖子数

    Returns:
        作者画像+历史帖子
    """
    collector = XueqiuCommentCollector()
    return collector.collect_author_deep(
        author_uids, max_posts_per_author=max_posts_per_author,
    )
