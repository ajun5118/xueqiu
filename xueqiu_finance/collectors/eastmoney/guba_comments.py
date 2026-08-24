"""东方财富股吧评论采集模块

通过东方财富股吧公开API获取股票社区评论，支持两轮迭代深挖：
- 第1轮: 采集帖子+评论 → 评分排序 → 取Top N → 供AI分析
- 第2轮: AI返回有价值作者 → 获取作者画像+历史帖子 → AI二次分析

API端点:
- 帖子列表: HTML服务端渲染, https://guba.eastmoney.com/list,{code}.html
- 评论列表: POST https://guba.eastmoney.com/api/getData (ArticleNewReplyList)
- 用户画像: GET https://i.eastmoney.com/api/guba/tauserinfo?uid={uid}
- 作者帖子: GET https://i.eastmoney.com/api/guba/postCenterList?uid={uid}

反爬说明:
- guba.eastmoney.com 无TLS指纹检测，标准requests可用
- i.eastmoney.com 同样无TLS检测
- 需要Referer和Cookie (qgqp_b_id, st_pvi)
- 请求间隔建议0.5-1秒

参考: E:\\onedrive\\eastmoney-spider\\guba_api.py
"""
import re
import math
import logging
import hashlib
import time
import requests
from typing import List, Dict, Optional
from dataclasses import dataclass, field
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

# 延迟导入 BeautifulSoup
try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False


# ========== 数据类 ==========

@dataclass
class GubaPost:
    """股吧帖子"""
    post_id: str = ''
    title: str = ''
    author: str = ''
    author_uid: str = ''
    author_href: str = ''
    post_time: str = ''
    read_count: int = 0
    comment_count: int = 0
    is_top: bool = False
    post_type: int = 0  # 0=普通, 1=财赋号(评论API不支持), 20=财经号
    url: str = ''
    post_score: float = 0.0


@dataclass
class GubaAuthorProfile:
    """作者画像（来自 tauserinfo API）"""
    uid: str = ''
    nickname: str = ''
    fans_count: int = 0
    following_count: int = 0
    post_count: int = 0
    reply_count: int = 0
    total_reads: int = 0       # user_click
    total_likes: int = 0       # user_like
    influ_level: int = 0
    age: str = ''
    reg_time: str = ''
    introduce: str = ''
    history_visitors: int = 0


# ========== 评分关键词 ==========

FUNDAMENTAL_KEYWORDS = [
    '业绩', '营收', '利润', '成本', '产能', '订单', '合同', '投产', '扩产',
    '减产', '停产', '涨价', '降价', '毛利率', '净利率', 'ROE', '现金流',
    '分红', '回购', '增持', '减持', '研报', '调研', '公告', '财报', '年报',
    '季报', '指引', '预期', '超预期', '不及预期', '经营', '战略', '转型',
    '收购', '并购', '重组', '出货量', '产销量', '市占率', '渗透率',
    '技术突破', '专利', '研发', '试飞', '发射', '回收',
]

HYPE_KEYWORDS = [
    '涨停', '跌停', '抄底', '逃顶', '庄家', '主力', '洗盘', '拉升',
    '出货', '割肉', '满仓', '加杠杆', '牛市', '熊市', '国家队', '妖股',
]

RISK_KEYWORDS = [
    '风险', '违规', '处罚', '诉讼', '退市', '暴雷', '亏损', '商誉减值',
    '质押', '冻结', '停产', '违约', '退市风险',
]


# ========== 评分函数 ==========

def _log_scale(value: float, max_val: float = 100000) -> float:
    """对数缩放归一化到0-100"""
    if value <= 0:
        return 0.0
    return min(100.0, 100.0 * math.log10(value + 1) / math.log10(max_val + 1))


def _parse_author_age(age_str: str) -> float:
    """解析吧龄字符串为年数

    Examples: "11.5年" → 11.5, "4年" → 4.0, "3月" → 0.25
    """
    if not age_str:
        return 0.0
    age_str = age_str.strip()
    m = re.match(r'([\d.]+)\s*年', age_str)
    if m:
        return float(m.group(1))
    m = re.match(r'([\d.]+)\s*月', age_str)
    if m:
        return float(m.group(1)) / 12.0
    return 0.0


def score_post(post: GubaPost) -> float:
    """计算帖子价值评分 (0-100)

    评分维度:
    - 互动量(40%): 阅读数+评论数对数缩放
    - 作者类型(30%): 财经号>普通>财赋号
    - 内容质量(30%): 基本面/风险关键词加分, 炒作词减分
    """
    # 互动分
    read_score = _log_scale(post.read_count, 100000)
    comment_score = _log_scale(post.comment_count, 200)
    engagement = read_score * 0.6 + comment_score * 0.4

    # 作者类型分
    type_scores = {0: 50, 1: 20, 20: 70}
    author_type = type_scores.get(post.post_type, 50)
    if post.is_top:
        author_type = min(100, author_type + 30)

    # 内容质量分
    content = 40  # 基线
    title = post.title
    if any(w in title for w in FUNDAMENTAL_KEYWORDS):
        content += 30
    if any(w in title for w in RISK_KEYWORDS):
        content += 30
    if any(w in title for w in HYPE_KEYWORDS):
        content -= 20
    content = max(0, min(100, content))

    return engagement * 0.4 + author_type * 0.3 + content * 0.3


def score_comment(text: str, influ_level: int = 0, author_age: str = '',
                  like_count: int = 0, reply_count: int = 0,
                  is_author: bool = False, is_majia: bool = False,
                  is_verified: bool = False) -> float:
    """计算评论价值评分 (0-100)

    评分维度:
    - 可信度(40%): 影响力等级+吧龄+楼主+认证+非马甲
    - 互动量(30%): 点赞+回复数对数缩放
    - 内容质量(30%): 基本面关键词+数据引用
    """
    # 可信度分
    cred = 0.0
    cred += min(40, influ_level * 4)  # 影响力 0-40
    age_years = _parse_author_age(author_age)
    cred += min(20, age_years * 2)    # 吧龄 0-20
    cred += 15 if is_author else 0    # 楼主回复 +15
    cred += 10 if is_verified else 0  # 认证 +10
    cred += 15 if not is_majia else 0 # 非马甲 +15
    cred = min(100, cred)

    # 互动分
    like_score = _log_scale(like_count, 500)
    reply_score = _log_scale(reply_count, 50)
    engagement = like_score * 0.7 + reply_score * 0.3

    # 内容质量分
    content = 30  # 基线
    if any(w in text for w in FUNDAMENTAL_KEYWORDS):
        content += 30
    if any(w in text for w in RISK_KEYWORDS):
        content += 20
    # 数据引用: 包含具体数字或百分比
    if re.search(r'\d+\.?\d*%|\d+\.?\d*亿|\d+\.?\d*万|[\d,]+吨|[\d,]+吨', text):
        content += 20
    if any(w in text for w in HYPE_KEYWORDS):
        content -= 15
    content = max(0, min(100, content))

    return cred * 0.4 + engagement * 0.3 + content * 0.3


def credibility_label(influ_level: int = 0, author_age: str = '',
                      is_verified: bool = False) -> str:
    """可信度标记

    high: 影响力>=7 且 (认证 或 吧龄>=5年)
    medium: 影响力>=4
    low: 其他
    """
    age_years = _parse_author_age(author_age)
    if influ_level >= 7 and (is_verified or age_years >= 5):
        return 'high'
    if influ_level >= 4:
        return 'medium'
    return 'low'


# ========== 采集器 ==========

class EastMoneyGubaCollector:
    """东方财富股吧评论采集器

    两轮采集:
    1. collect_valuable_posts(): 采集帖子+评论, 评分排序, 供AI分析
    2. collect_author_deep(): 获取有价值作者的画像+历史帖子, 供AI二次分析

    反爬说明:
    - guba.eastmoney.com 无TLS指纹检测，标准requests可用
    - 需要Referer和Cookie (qgqp_b_id, st_pvi)
    - 请求间隔建议0.5-1秒
    """

    LIST_URL = 'https://guba.eastmoney.com/list,{code}.html'
    LIST_PAGE_URL = 'https://guba.eastmoney.com/list,{code}_{page}.html'
    REPLY_API = 'https://guba.eastmoney.com/api/getData'
    USER_INFO_API = 'https://i.eastmoney.com/api/guba/tauserinfo'
    AUTHOR_POSTS_API = 'https://i.eastmoney.com/api/guba/postCenterList'

    HEADERS = {
        'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                       'AppleWebKit/537.36 (KHTML, like Gecko) '
                       'Chrome/149.0.0.0 Safari/537.36'),
        'Referer': 'https://guba.eastmoney.com/',
    }

    API_HEADERS = {
        'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                       'AppleWebKit/537.36 (KHTML, like Gecko) '
                       'Chrome/149.0.0.0 Safari/537.36'),
        'Referer': 'https://guba.eastmoney.com/',
        'Content-Type': 'application/x-www-form-urlencoded',
        'Accept': 'application/json',
    }

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)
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
        """标准化股票代码为6位纯数字"""
        return re.sub(r'[^0-9]', '', symbol)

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

    # ========== 帖子列表 ==========

    def _fetch_post_list(self, code: str, max_pages: int = 2) -> List[GubaPost]:
        """获取帖子列表（HTML解析）

        Args:
            code: 6位纯数字股票代码
            max_pages: 最大页数
        """
        if not HAS_BS4:
            logger.warning('BeautifulSoup未安装，无法解析股吧帖子列表。pip install beautifulsoup4')
            return []

        posts = []
        seen_ids = set()

        for page in range(1, max_pages + 1):
            try:
                if page == 1:
                    url = self.LIST_URL.format(code=code)
                else:
                    url = self.LIST_PAGE_URL.format(code=code, page=page)

                headers = self.HEADERS.copy()
                headers['Referer'] = f'https://guba.eastmoney.com/list,{code}.html'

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
                        title_el = item.select_one('a[data-postid], .title a, a.title')
                        if not title_el:
                            continue

                        title = title_el.get_text(strip=True)
                        href = title_el.get('href', '')

                        # 从data-postid属性提取(更可靠), 否则从链接提取
                        data_postid = title_el.get('data-postid')
                        if data_postid:
                            post_id = data_postid
                        else:
                            match = re.search(r'news,\w+,(\d+)\.html', href)
                            post_id = match.group(1) if match else None

                        if not post_id or post_id in seen_ids:
                            continue
                        seen_ids.add(post_id)

                        # 帖子类型
                        post_type = int(title_el.get('data-posttype', '0') or '0')

                        # 作者
                        author_el = item.select_one('.author a, .name a')
                        author = author_el.get_text(strip=True) if author_el else ''
                        author_href = author_el.get('href', '') if author_el else ''

                        # 从作者链接提取uid
                        author_uid = ''
                        if author_href:
                            m = re.search(r'/(\d+)', author_href)
                            if m:
                                author_uid = m.group(1)

                        # 阅读数
                        read_el = item.select_one('.read')
                        read_count = self._parse_count(read_el.get_text(strip=True) if read_el else '0')

                        # 评论数 (HTML中class为"reply"而非"comment")
                        comment_el = item.select_one('.reply, .comment')
                        comment_count = self._parse_count(comment_el.get_text(strip=True) if comment_el else '0')

                        # 发帖时间
                        time_el = item.select_one('.update')
                        post_time = time_el.get_text(strip=True) if time_el else ''

                        # 是否置顶
                        is_top = bool(item.select('.top, [class*="top"]'))

                        posts.append(GubaPost(
                            post_id=post_id,
                            title=title,
                            author=author,
                            author_uid=author_uid,
                            author_href=author_href,
                            post_time=post_time,
                            read_count=read_count,
                            comment_count=comment_count,
                            is_top=is_top,
                            post_type=post_type,
                            url=f'https://guba.eastmoney.com/news/{code},{post_id}.html',
                        ))
                    except Exception:
                        continue

                if not items:
                    break
                time.sleep(0.3)

            except Exception as e:
                logger.warning(f'股吧第{page}页获取失败: {e}')
                break

        return posts

    # ========== 评论列表 ==========

    def _fetch_replies(self, code: str, post_id: str,
                       page: int = 1, page_size: int = 30,
                       sort: int = 1) -> List[Dict]:
        """获取帖子评论列表（ArticleNewReplyList API）

        Args:
            code: 6位股票代码
            post_id: 帖子ID
            page: 页码(从1开始)
            page_size: 每页数量(最大30)
            sort: 排序方式(1=最新, 2=最热)
        """
        path = 'reply/api/Reply/ArticleNewReplyList'
        params = {
            'postid': post_id,
            'sort': str(sort),
            'sorttype': '1',
            'p': str(page),
            'ps': str(page_size),
            'needHide': 'true',
        }

        url = f'{self.REPLY_API}?code={code}&path={path}'
        body = {
            'param': urlencode(params),
            'plat': 'Web',
            'path': path,
            'env': '2',
            'origin': '',
            'version': '2022',
            'product': 'Guba',
        }

        headers = self.API_HEADERS.copy()
        headers['Referer'] = f'https://guba.eastmoney.com/news,{code},{post_id}.html'

        try:
            resp = self.session.post(url, data=body, headers=headers, timeout=10)
            result = resp.json()
        except Exception as e:
            logger.debug(f'评论API失败: {e}')
            return []

        # 检查API返回状态
        rc = result.get('rc')
        if rc != 1:
            logger.debug(f'评论API返回异常: rc={rc}, me={result.get("me", "")}')
            return []

        replies = []
        items = result.get('re', []) or []
        for item in items:
            try:
                user = item.get('reply_user', {}) or {}
                extendinfos = user.get('user_extendinfos', {}) or {}

                influ_level = int(user.get('user_influ_level', 0) or 0)
                is_majia = bool(user.get('user_is_majia', False))
                bizflag = str(user.get('user_bizflag', ''))
                is_verified = bizflag == '2'
                is_enterprise = str(extendinfos.get('is_enterprise', 'false')).lower() == 'true'

                text = item.get('reply_text', '')
                like_count = int(item.get('reply_like_count', 0) or 0)
                is_author = bool(item.get('reply_is_author', False))

                c_score = score_comment(
                    text=text,
                    influ_level=influ_level,
                    author_age=user.get('user_age', ''),
                    like_count=like_count,
                    reply_count=int(item.get('child_reply_count', 0) or 0),
                    is_author=is_author,
                    is_majia=is_majia,
                    is_verified=is_verified,
                )

                replies.append({
                    'reply_id': str(item.get('reply_id', '')),
                    'text': text,
                    'author': user.get('user_nickname', ''),
                    'author_uid': str(user.get('user_id', '')),
                    'influ_level': influ_level,
                    'author_age': user.get('user_age', ''),
                    'is_majia': is_majia,
                    'is_verified': is_verified,
                    'is_enterprise': is_enterprise,
                    'publish_time': item.get('reply_publish_time', ''),
                    'like_count': like_count,
                    'reply_count': int(item.get('child_reply_count', 0) or 0),
                    'ip_location': item.get('reply_ip_address', ''),
                    'is_top': bool(item.get('reply_is_top', False)),
                    'is_author': is_author,
                    'comment_score': round(c_score, 1),
                    'credibility': credibility_label(influ_level, user.get('user_age', ''), is_verified),
                    'post_id': post_id,
                })
            except Exception:
                continue

        return replies

    # ========== 用户画像 ==========

    def _fetch_author_profile(self, uid: str) -> Optional[GubaAuthorProfile]:
        """获取作者画像（tauserinfo API）

        Args:
            uid: 用户ID (如 "6256094261380882")
        """
        url = f'{self.USER_INFO_API}?uid={uid}'
        headers = {
            'User-Agent': self.HEADERS['User-Agent'],
            'Referer': f'https://i.eastmoney.com/{uid}',
            'Accept': 'application/json',
        }

        try:
            resp = self.session.get(url, headers=headers, timeout=10)
            result = resp.json()
        except Exception as e:
            logger.debug(f'用户画像API失败(uid={uid}): {e}')
            return None

        data = result.get('result', {})
        if not data:
            return None

        return GubaAuthorProfile(
            uid=str(data.get('user_id', '')),
            nickname=data.get('user_nickname', ''),
            fans_count=int(data.get('user_fans_count', 0) or 0),
            following_count=int(data.get('user_following_count', 0) or 0),
            post_count=int(data.get('user_post_count', 0) or 0),
            reply_count=int(data.get('user_reply_count', 0) or 0),
            total_reads=int(data.get('user_click', 0) or 0),
            total_likes=int(data.get('user_like', 0) or 0),
            influ_level=int(data.get('user_influ_level', 0) or 0),
            age=data.get('user_age', ''),
            reg_time=data.get('user_reg_time', ''),
            introduce=data.get('user_introduce', ''),
            history_visitors=int(data.get('user_history_visitor_count', 0) or 0),
        )

    # ========== 作者历史帖子 ==========

    def _fetch_author_posts(self, uid: str, pagesize: int = 10,
                            page: int = 1) -> List[Dict]:
        """获取作者历史帖子（postCenterList API）

        Args:
            uid: 用户ID
            pagesize: 每页数量
            page: 页码
        """
        url = self.AUTHOR_POSTS_API
        params = {
            'uid': uid,
            'pagenum': str(page),
            'pagesize': str(pagesize),
            'type': '1',       # 1=帖子
            'filterType': '0',
            'onlyYt': '0',
            '_': str(int(time.time() * 1000)),
        }
        headers = {
            'User-Agent': self.HEADERS['User-Agent'],
            'Referer': f'https://i.eastmoney.com/{uid}',
            'Accept': 'application/json',
        }

        try:
            resp = self.session.get(url, params=params, headers=headers, timeout=10)
            result = resp.json()
        except Exception as e:
            logger.debug(f'作者帖子API失败(uid={uid}): {e}')
            return []

        items = result.get('result', []) or []
        posts = []
        for item in items:
            try:
                guba = item.get('post_guba', {}) or {}
                posts.append({
                    'post_id': str(item.get('post_id', '')),
                    'content': item.get('post_content', ''),
                    'title': item.get('post_title', ''),
                    'publish_time': item.get('post_publish_time', ''),
                    'click_count': int(item.get('post_click_count', 0) or 0),
                    'comment_count': int(item.get('post_comment_count', 0) or 0),
                    'like_count': int(item.get('post_like_count', 0) or 0),
                    'post_type': int(item.get('post_type', 0) or 0),
                    'stock_bar': guba.get('stockbar_name', ''),
                    'stock_code': guba.get('stockbar_code', ''),
                    'post_from': item.get('post_from', ''),
                })
            except Exception:
                continue

        return posts

    # ========== 社区信号提取 ==========

    @staticmethod
    def _extract_community_signals(posts: List[GubaPost],
                                   comments: List[Dict]) -> Dict:
        """从帖子/评论中提取结构化社区信号"""
        # 热门话题: 从帖子标题中提取基本面关键词
        topic_counts: Dict[str, int] = {}
        topic_reads: Dict[str, int] = {}
        for p in posts:
            for kw in FUNDAMENTAL_KEYWORDS:
                if kw in p.title:
                    topic_counts[kw] = topic_counts.get(kw, 0) + 1
                    topic_reads[kw] = topic_reads.get(kw, 0) + p.read_count

        hot_topics = [
            {'topic': k, 'post_count': topic_counts[k], 'total_reads': topic_reads.get(k, 0)}
            for k in sorted(topic_counts, key=topic_counts.get, reverse=True)
            if topic_counts[k] >= 1
        ][:5]

        # 风险提及
        risk_counts: Dict[str, int] = {}
        risk_max_influ: Dict[str, int] = {}
        for c in comments:
            for kw in RISK_KEYWORDS:
                if kw in c.get('text', ''):
                    risk_counts[kw] = risk_counts.get(kw, 0) + 1
                    influ = c.get('influ_level', 0)
                    risk_max_influ[kw] = max(risk_max_influ.get(kw, 0), influ)

        risk_mentions = [
            {'risk': k, 'mention_count': risk_counts[k], 'max_influ_level': risk_max_influ.get(k, 0)}
            for k in sorted(risk_counts, key=risk_counts.get, reverse=True)
        ][:5]

        # 情感
        pos = sum(1 for p in posts if any(w in p.title for w in FUNDAMENTAL_KEYWORDS))
        neg = sum(1 for p in posts if any(w in p.title for w in RISK_KEYWORDS))
        for c in comments:
            text = c.get('text', '')
            if any(w in text for w in FUNDAMENTAL_KEYWORDS):
                pos += 1
            if any(w in text for w in RISK_KEYWORDS):
                neg += 1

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

    # ========== 第1轮: 采集有价值帖子 ==========

    def collect_valuable_posts(self, symbol: str, max_posts: int = 15,
                               replies_per_post: int = 3,
                               max_pages: int = 2) -> Dict:
        """第1轮: 采集帖子+评论, 评分排序, 返回结构化数据供AI分析

        Args:
            symbol: 股票代码
            max_posts: 返回的最大帖子数
            replies_per_post: 每帖返回的高价值评论数
            max_pages: 帖子列表最大页数

        Returns:
            结构化数据，含帖子、评论、作者汇总、社区信号
        """
        code = self._normalize_code(symbol)

        # 1. 获取帖子列表
        posts = self._fetch_post_list(code, max_pages=max_pages)

        # 2. 排除财赋号文章(评论API不支持)
        posts = [p for p in posts if p.post_type != 1]

        if not posts:
            logger.info(f'股吧帖子列表为空: {symbol}')
            return self._build_valuable_result(symbol, [], [], {})

        # 3. 帖子评分+排序
        for p in posts:
            p.post_score = round(score_post(p), 1)
        posts.sort(key=lambda p: p.post_score, reverse=True)
        posts = posts[:max_posts]

        # 4. 获取评论
        all_comments = []
        for post in posts:
            if post.comment_count > 0:
                try:
                    replies = self._fetch_replies(code, post.post_id, page_size=10, sort=2)
                    # 按评分排序取top N
                    replies.sort(key=lambda r: r.get('comment_score', 0), reverse=True)
                    all_comments.extend(replies[:replies_per_post])
                    time.sleep(0.3)
                except Exception as e:
                    logger.debug(f'帖子{post.post_id}评论获取失败: {e}')
                    continue

        # 5. 提取社区信号
        signals = self._extract_community_signals(posts, all_comments)

        return self._build_valuable_result(symbol, posts, all_comments, signals)

    @staticmethod
    def _build_valuable_result(symbol: str, posts: List[GubaPost],
                                comments: List[Dict],
                                signals: Dict) -> Dict:
        """构建第1轮输出格式"""
        formatted_posts = []
        authors_summary = {}
        for p in posts:
            # 为评论关联帖子标题
            post_comments = [
                {k: v for k, v in c.items() if k != 'post_id'}
                for c in comments if c.get('post_id') == p.post_id
            ]

            formatted_posts.append({
                'post_id': p.post_id,
                'title': p.title,
                'author': p.author,
                'author_uid': p.author_uid,
                'author_influ_level': 0,  # 帖子列表不提供, 从评论中补充
                'author_age': '',
                'read_count': p.read_count,
                'comment_count': p.comment_count,
                'post_time': p.post_time,
                'post_score': p.post_score,
                'url': p.url,
                'top_comments': post_comments,
            })

            # 收集作者信息
            if p.author_uid:
                authors_summary[p.author_uid] = {
                    'uid': p.author_uid,
                    'nickname': p.author,
                    'influ': 0,
                    'age': '',
                }

        # 从评论中补充作者影响力信息
        for c in comments:
            uid = c.get('author_uid', '')
            if uid in authors_summary:
                if c.get('influ_level', 0) > authors_summary[uid]['influ']:
                    authors_summary[uid]['influ'] = c.get('influ_level', 0)
                    authors_summary[uid]['age'] = c.get('author_age', '')

        hq_posts = len([p for p in posts if p.read_count >= 1000])
        hq_comments = len([c for c in comments if c.get('like_count', 0) >= 5])

        return {
            'symbol': symbol,
            'round': 1,
            'source': '东方财富股吧',
            'total_fetched': len(posts) + len(comments),
            'high_quality': hq_posts + hq_comments,
            'posts': formatted_posts,
            'authors_summary': list(authors_summary.values()),
            'community_signals': signals,
            'sentiment': signals.get('sentiment', 'neutral'),
        }

    # ========== 第2轮: 作者深挖 ==========

    def collect_author_deep(self, author_uids: List[str],
                            max_posts_per_author: int = 10) -> Dict:
        """第2轮: 获取有价值作者的画像+历史帖子, 供AI二次分析

        Args:
            author_uids: 有价值作者的uid列表(AI从第1轮结果中选出)
            max_posts_per_author: 每个作者获取的最大帖子数

        Returns:
            作者画像+历史帖子结构化数据
        """
        authors = []
        for uid in author_uids:
            try:
                # 获取画像
                profile = self._fetch_author_profile(uid)
                time.sleep(0.3)

                # 获取历史帖子
                recent_posts = self._fetch_author_posts(uid, pagesize=max_posts_per_author)
                time.sleep(0.3)

                author_data = {
                    'profile': {
                        'uid': uid,
                        'nickname': profile.nickname if profile else '',
                        'fans_count': profile.fans_count if profile else 0,
                        'following_count': profile.following_count if profile else 0,
                        'post_count': profile.post_count if profile else 0,
                        'reply_count': profile.reply_count if profile else 0,
                        'total_reads': profile.total_reads if profile else 0,
                        'total_likes': profile.total_likes if profile else 0,
                        'influ_level': profile.influ_level if profile else 0,
                        'age': profile.age if profile else '',
                        'reg_time': profile.reg_time if profile else '',
                        'introduce': profile.introduce if profile else '',
                    } if profile else {'uid': uid},
                    'recent_posts': recent_posts,
                }
                authors.append(author_data)

            except Exception as e:
                logger.warning(f'作者深挖失败(uid={uid}): {e}')
                continue

        return {
            'round': 2,
            'source': '东方财富股吧',
            'authors': authors,
        }

    # ========== 向后兼容接口 ==========

    def collect_comments(self, symbol: str, max_posts: int = 10,
                         replies_per_post: int = 5) -> Dict:
        """采集股吧评论（向后兼容接口）

        Args:
            symbol: 股票代码
            max_posts: 最大帖子数
            replies_per_post: 每帖热门评论数

        Returns:
            包含帖子列表、评论和汇总的字典
        """
        code = self._normalize_code(symbol)

        # 获取帖子列表
        posts = self._fetch_post_list(code, max_pages=2)
        posts = [p for p in posts if p.post_type != 1]
        posts = posts[:max_posts]

        if not posts:
            logger.info(f'股吧帖子列表为空: {symbol}')
            return self._build_result(symbol, [], [])

        # 获取评论
        all_replies = []
        for post in posts:
            if post.comment_count > 0:
                try:
                    replies = self._fetch_replies(code, post.post_id, page_size=replies_per_post)
                    all_replies.extend(replies[:replies_per_post])
                    time.sleep(0.3)
                except Exception as e:
                    logger.debug(f'帖子{post.post_id}评论获取失败: {e}')
                    continue

        return self._build_result(symbol, posts, all_replies)

    def _build_result(self, symbol: str, posts: List[GubaPost],
                       replies: List[Dict]) -> Dict:
        """构建向后兼容的输出格式"""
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


# ========== 便捷函数 ==========

def collect_guba_comments(symbol: str, count: int = 10) -> Dict:
    """便捷函数：采集东方财富股吧评论（向后兼容）

    Args:
        symbol: 股票代码
        count: 获取帖子数量

    Returns:
        评论数据字典
    """
    collector = EastMoneyGubaCollector()
    return collector.collect_comments(symbol, max_posts=count)


def collect_valuable_posts(symbol: str, max_posts: int = 15,
                           replies_per_post: int = 3) -> Dict:
    """便捷函数：第1轮采集有价值帖子+评论

    Args:
        symbol: 股票代码
        max_posts: 最大帖子数
        replies_per_post: 每帖评论数

    Returns:
        结构化数据，含评分、社区信号
    """
    collector = EastMoneyGubaCollector()
    return collector.collect_valuable_posts(symbol, max_posts=max_posts,
                                             replies_per_post=replies_per_post)


def collect_author_deep(author_uids: List[str],
                        max_posts_per_author: int = 10) -> Dict:
    """便捷函数：第2轮获取有价值作者的画像+历史帖子

    Args:
        author_uids: 有价值作者的uid列表
        max_posts_per_author: 每个作者最大帖子数

    Returns:
        作者画像+历史帖子
    """
    collector = EastMoneyGubaCollector()
    return collector.collect_author_deep(author_uids,
                                          max_posts_per_author=max_posts_per_author)
