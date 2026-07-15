"""东方财富股吧评论采集模块

通过东方财富股吧公开API获取股票社区评论，作为雪球评论的替代方案。
API无需登录，无TLS指纹检测，标准requests可用。需要Cookie和BeautifulSoup。

参考：E:\\onedrive\\eastmoney-spider\\guba_api.py
"""
import re
import json
import logging
import hashlib
import time
import requests
from typing import List, Dict, Optional
from dataclasses import dataclass
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

# 延迟导入 BeautifulSoup
try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False


@dataclass
class GubaPost:
    """股吧帖子"""
    post_id: str = ''
    title: str = ''
    author: str = ''
    post_time: str = ''
    read_count: int = 0
    comment_count: int = 0
    url: str = ''


class EastMoneyGubaCollector:
    """东方财富股吧评论采集器

    两步采集：
    1. 获取帖子列表（HTML解析，需要Cookie和BeautifulSoup）
    2. 获取热门评论（POST API，JSON格式）

    反爬说明：
    - guba.eastmoney.com 无TLS指纹检测，标准requests可用
    - 需要Referer和Cookie（qgqp_b_id, st_pvi）
    - 请求间隔建议0.5-1秒
    """

    LIST_URL = 'https://guba.eastmoney.com/list,{code}.html'
    LIST_PAGE_URL = 'https://guba.eastmoney.com/list,{code}_{page}.html'
    REPLY_API = 'https://guba.eastmoney.com/api/getData'

    HEADERS = {
        'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                       'AppleWebKit/537.36 (KHTML, like Gecko) '
                       'Chrome/131.0.0.0 Safari/537.36'),
        'Referer': 'https://guba.eastmoney.com/',
    }

    API_HEADERS = {
        'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                       'AppleWebKit/537.36 (KHTML, like Gecko) '
                       'Chrome/131.0.0.0 Safari/537.36'),
        'Referer': 'https://guba.eastmoney.com/',
        'Content-Type': 'application/x-www-form-urlencoded',
        'Accept': 'application/json',
    }

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)
        # 生成稳定的设备指纹Cookie
        self._init_cookies()

    def _init_cookies(self):
        """初始化必需的Cookie

        qgqp_b_id: 设备指纹ID (MD5生成)
        st_pvi: 页面访问标识
        """
        device_id = hashlib.md5(f'guba_{time.time():.0f}'.encode()).hexdigest()
        st_pvi = hashlib.md5(f'pvi_{time.time():.0f}'.encode()).hexdigest()[:24]
        self.session.cookies.set('qgqp_b_id', device_id, domain='.eastmoney.com')
        self.session.cookies.set('st_pvi', st_pvi, domain='.eastmoney.com')

    @staticmethod
    def _normalize_code(symbol: str) -> str:
        """标准化股票代码"""
        return re.sub(r'[^0-9]', '', symbol)

    @staticmethod
    def _get_guba_code(code: str) -> str:
        """获取股吧代码（6位代码+市场后缀）"""
        if code.startswith(('6', '9')):
            return f'{code}1'  # 上海
        elif code.startswith(('0', '3')):
            return f'{code}2'  # 深圳
        return f'{code}2'

    def collect_comments(
        self,
        symbol: str,
        max_posts: int = 10,
        replies_per_post: int = 5,
    ) -> Dict:
        """采集股吧评论

        Args:
            symbol: 股票代码
            max_posts: 最大帖子数
            replies_per_post: 每帖热门评论数

        Returns:
            包含帖子列表、评论和汇总的字典
        """
        code = self._normalize_code(symbol)
        guba_code = self._get_guba_code(code)
        stock_code = guba_code[:-1]  # 去掉市场后缀

        # 第1步：获取帖子列表
        posts = self._fetch_post_list(guba_code, stock_code, max_pages=2)
        posts = posts[:max_posts]

        if not posts:
            logger.info(f'股吧帖子列表为空: {symbol}，可能需要Cookie或BeautifulSoup')
            return self._build_result(symbol, [], [])

        # 第2步：获取热门评论
        all_replies = []
        for post in posts:
            if post.comment_count > 0:
                try:
                    replies = self._fetch_hot_replies(guba_code, post.post_id, stock_code)
                    all_replies.extend(replies[:replies_per_post])
                    time.sleep(0.3)  # 请求间隔
                except Exception as e:
                    logger.debug(f'帖子{post.post_id}评论获取失败: {e}')
                    continue

        return self._build_result(symbol, posts, all_replies)

    def _fetch_post_list(self, guba_code: str, stock_code: str,
                          max_pages: int = 2) -> List[GubaPost]:
        """获取帖子列表（HTML解析）"""
        if not HAS_BS4:
            logger.warning('BeautifulSoup未安装，无法解析股吧帖子列表。pip install beautifulsoup4')
            return []

        posts = []
        seen_ids = set()

        for page in range(1, max_pages + 1):
            try:
                if page == 1:
                    url = self.LIST_URL.format(code=guba_code)
                else:
                    url = self.LIST_PAGE_URL.format(code=guba_code, page=page)

                headers = self.HEADERS.copy()
                headers['Referer'] = f'https://guba.eastmoney.com/list,{guba_code}.html'

                resp = self.session.get(url, headers=headers, timeout=10)
                if resp.status_code != 200:
                    logger.warning(f'股吧页面请求失败: status={resp.status_code}')
                    break

                resp.encoding = 'utf-8'
                html = resp.text

                # 检查是否返回了有效HTML
                if 'listitem' not in html and 'title' not in html.lower()[:5000]:
                    logger.debug(f'股吧第{page}页无帖子内容')
                    break

                soup = BeautifulSoup(html, 'html.parser')
                items = soup.select('.listitem')

                for item in items:
                    try:
                        # 帖子标题和链接
                        title_el = item.select_one('a.title, .title a, span.title a')
                        if not title_el:
                            continue

                        title = title_el.get_text(strip=True)
                        href = title_el.get('href', '')

                        # 从链接提取post_id
                        match = re.search(r'news,\w+,(\d+)\.html', href)
                        post_id = match.group(1) if match else None
                        if not post_id or post_id in seen_ids:
                            continue
                        seen_ids.add(post_id)

                        # 作者
                        author_el = item.select_one('.author a, .name a')
                        author = author_el.get_text(strip=True) if author_el else ''

                        # 阅读数
                        read_el = item.select_one('.read')
                        read_count = self._parse_count(read_el.get_text(strip=True) if read_el else '0')

                        # 评论数
                        comment_el = item.select_one('.comment')
                        comment_count = self._parse_count(comment_el.get_text(strip=True) if comment_el else '0')

                        # 发帖时间
                        time_el = item.select_one('.update')
                        post_time = time_el.get_text(strip=True) if time_el else ''

                        posts.append(GubaPost(
                            post_id=post_id,
                            title=title,
                            author=author,
                            post_time=post_time,
                            read_count=read_count,
                            comment_count=comment_count,
                            url=f'https://guba.eastmoney.com/news/{stock_code},{post_id}.html',
                        ))
                    except Exception:
                        continue

                if not items:
                    break
                time.sleep(0.3)

            except Exception as e:
                logger.warning(f'股吧第{page}页获取失败: {e}')
                break

        # 按阅读数排序
        posts.sort(key=lambda p: p.read_count, reverse=True)
        return posts

    def _fetch_hot_replies(self, guba_code: str, post_id: str,
                            stock_code: str) -> List[Dict]:
        """获取帖子热门评论"""
        path = 'reply/api/Reply/ArticleHotReply'
        url = f'{self.REPLY_API}?code={guba_code}&path={path}'

        body = {
            'param': f'postid={post_id}',
            'plat': 'Web',
            'path': 'reply/api/Reply/ArticleHotReply',
            'env': '2',
            'origin': '',
            'version': '2022',
            'product': 'Guba',
        }

        headers = self.API_HEADERS.copy()
        headers['Referer'] = f'https://guba.eastmoney.com/news,{stock_code},{post_id}.html'

        try:
            resp = requests.post(url, data=body, headers=headers, timeout=10)
            result = resp.json()
        except Exception as e:
            logger.debug(f'热门评论API失败: {e}')
            return []

        replies = []
        items = result.get('re', []) or []
        for item in items:
            try:
                user = item.get('reply_user', {}) or {}
                replies.append({
                    'text': item.get('reply_text', ''),
                    'author': user.get('user_nickname', ''),
                    'publish_time': item.get('reply_publish_time', ''),
                    'like_count': int(item.get('reply_like_count', 0) or 0),
                    'ip_location': item.get('reply_ip_address', ''),
                    'post_id': post_id,
                })
            except Exception:
                continue

        return replies

    @staticmethod
    def _parse_count(count_str: str) -> int:
        """解析评论/阅读数（如 '1.2万' → 12000）"""
        if not count_str:
            return 0
        count_str = count_str.strip()
        try:
            if '万' in count_str:
                return int(float(count_str.replace('万', '')) * 10000)
            elif '亿' in count_str:
                return int(float(count_str.replace('亿', '')) * 100000000)
            else:
                return int(count_str)
        except (ValueError, TypeError):
            return 0

    def _build_result(self, symbol: str, posts: List[GubaPost],
                       replies: List[Dict]) -> Dict:
        """构建统一输出格式"""
        formatted_posts = [
            {
                'title': p.title,
                'author': p.author,
                'post_time': p.post_time,
                'read_count': p.read_count,
                'comment_count': p.comment_count,
                'url': p.url,
            }
            for p in posts
        ]

        # 为评论关联帖子标题
        post_title_map = {p.post_id: p.title for p in posts}
        for r in replies:
            r['post_title'] = post_title_map.get(r.get('post_id', ''), '')

        hq_posts = len([p for p in posts if p.read_count >= 1000])
        hq_replies = len([r for r in replies if r.get('like_count', 0) >= 5])

        return {
            'symbol': symbol,
            'source': '东方财富股吧',
            'total_fetched': len(posts) + len(replies),
            'high_quality': hq_posts + hq_replies,
            'posts': formatted_posts,
            'comments': replies,
            'summary': {
                'total_fetched': len(posts) + len(replies),
                'posts_count': len(posts),
                'replies_count': len(replies),
                'source': '东方财富股吧',
            },
            'sentiment': self._analyze_sentiment(posts, replies),
        }

    @staticmethod
    def _analyze_sentiment(posts: List[GubaPost], replies: List[Dict]) -> str:
        """简单情感分析"""
        if not posts and not replies:
            return 'neutral'

        positive_words = ['利好', '上涨', '涨', '突破', '新高', '反弹', '机会', '看好',
                          '增持', '买入', '低估', '价值', '成长', '超预期', '超跌']
        negative_words = ['利空', '下跌', '跌', '破位', '新低', '风险', '看空',
                          '减持', '卖出', '高估', '泡沫', '暴雷', '亏损', '退市',
                          '违规', '处罚', '诉讼']

        pos_count = 0
        neg_count = 0

        for p in posts:
            text = p.title
            if any(w in text for w in positive_words):
                pos_count += 1
            if any(w in text for w in negative_words):
                neg_count += 1

        for r in replies:
            text = r.get('text', '')
            if any(w in text for w in positive_words):
                pos_count += 1
            if any(w in text for w in negative_words):
                neg_count += 1

        if pos_count > neg_count * 1.5:
            return 'positive'
        elif neg_count > pos_count * 1.5:
            return 'negative'
        return 'neutral'


def collect_guba_comments(symbol: str, count: int = 10) -> Dict:
    """便捷函数：采集东方财富股吧评论

    Args:
        symbol: 股票代码
        count: 获取帖子数量

    Returns:
        评论数据字典
    """
    collector = EastMoneyGubaCollector()
    return collector.collect_comments(symbol, max_posts=count)
