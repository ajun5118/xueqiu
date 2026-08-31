"""行业可比公司获取模块

获取同行业可比公司列表及核心财务指标，用于行业对比分析。

数据源回退链：
1. 硬编码（水泥等高频行业的预置股票代码）
2. 雪球签名API — screener行业编码（134个细分行业）
3. 雪球签名API — industry/stockList（按公司自动识别行业）
4. 雪球签名API — quote/relevant.json 关联股票（行业映射缺失时回退，
   如科创板公司思特威/格科微不在任何行业分类中）
5. AKShare回退（申万行业分类31个 + 同花顺90个，无需登录）
"""
import re
import json
import logging
import requests
from http.cookies import SimpleCookie
from typing import List, Dict, Optional
from dataclasses import dataclass
from pathlib import Path
import time

from xueqiu_finance.config.settings import (
    API_URLS, HEADERS, ORG_TYPE_NAMES,
    XUEQIU_SIGNER_CONFIG, AKSHARE_FALLBACK,
)

logger = logging.getLogger(__name__)


@dataclass
class PeerCompany:
    """可比公司"""
    symbol: str           # 股票代码
    name: str             # 公司简称
    industry: str = ''    # 所属行业
    market_cap: float = 0 # 总市值(亿元)
    revenue: float = 0    # 营业收入(亿元)
    net_profit: float = 0 # 净利润(亿元)
    gross_margin: float = 0  # 毛利率(%)
    net_margin: float = 0    # 净利率(%)
    roe: float = 0           # ROE(%)
    debt_ratio: float = 0    # 资产负债率(%)
    pe_ttm: float = 0        # 市盈率TTM
    pb: float = 0            # 市净率


# ─── 硬编码行业配置（高频行业） ───
INDUSTRY_PEERS = {
    'cement': [
        'sh600585',  # 海螺水泥
        'sh600801',  # 华新水泥
        'sz000789',  # 万年青
        'sh600720',  # 祁连山
        'sz000877',  # 天山股份
        'sz000935',  # 四川双马
        'sh600425',  # 青松建化
        'sz000885',  # 同力水泥
        'sh600553',  # 冀东水泥
        'sh600668',  # 尖峰集团
        'sz002233',  # 塔牌集团
        'sh600318',  # 巢东股份
        'sz000672',  # 上峰水泥
        'sh600970',  # 中材国际
    ],
    'mining': [
        'sh601899',  # 紫金矿业
        'sh600362',  # 江西铜业
        'sh601168',  # 西部矿业
        'sz000630',  # 铜陵有色
        'sh600497',  # 驰宏锌锗
        'sz000878',  # 云南铜业
        'sh601600',  # 中国铝业
        'sz000807',  # 云铝股份
        'sz000426',  # 兴业银锡
        'sh600547',  # 山东黄金
        'sh600489',  # 中金黄金
        'sz002155',  # 湖南黄金
        'sh600988',  # 赤峰黄金
        'sz000975',  # 山金国际
    ],
}

# ─── 雪球行业编码 → 行业key映射 ───
# 134个雪球细分行业 → 对应的行业key
XUEQIU_IND_CODE_MAP = {
    'S6101': 'cement',       # 水泥
    'S4802': 'bank',         # 国有大型银行
    'S4803': 'bank',         # 股份制银行
    'S4804': 'bank',         # 城商行
    'S4805': 'bank',         # 农商行
    'S4806': 'bank',         # 其他银行
    'S4901': 'securities',   # 证券
    'S4902': 'insurance',    # 保险
    'S4903': 'finance',      # 多元金融
    'S2303': 'steel',        # 冶钢原料
    'S2304': 'steel',        # 普钢
    'S2305': 'steel',        # 特钢
    'S7401': 'coal',         # 煤炭开采
    'S3405': 'liquor',       # 白酒
    'S4301': 'real_estate',  # 房地产开发
    'S2805': 'auto',         # 乘用车
    'S2806': 'auto',         # 商用车
    'S2403': 'mining',       # 工业金属
    'S2404': 'mining',       # 贵金属
    'S2405': 'mining',       # 小金属
    'S2406': 'mining',       # 能源金属
    'S2701': 'semiconductor', # 半导体（芯片设计/制造/封测，含CIS同行）
    'S2703': 'semiconductor', # 光学光电子（CIS/面板/镜头/模组）
}

# ─── 雪球行业名 → 申万/同花顺行业名映射（AKShare回退） ───
XUEQIU_TO_AKSHARE = {
    '水泥': '建筑材料',
    '玻璃玻纤': '建筑材料',
    '装修建材': '建筑材料',
    '国有大型银行': '银行',
    '股份制银行': '银行',
    '城商行': '银行',
    '农商行': '银行',
    '其他银行': '银行',
    '证券': '证券',
    '保险': '保险',
    '多元金融': '多元金融',
    '冶钢原料': '钢铁',
    '普钢': '钢铁',
    '特钢': '钢铁',
    '煤炭开采': '煤炭开采加工',
    '焦炭': '煤炭开采加工',
    '白酒': '白酒',
    '房地产开发': '房地产',
    '乘用车': '汽车整车',
    '商用车': '汽车整车',
    '汽车零部件': '汽车零部件',
    '半导体': '半导体',
    '化学原料': '化学原料',
    '化学制品': '化学制品',
    '电力': '电力',
    '种植业': '种植业与林业',
    '渔业': '农林牧渔',
    '渔业': '农林牧渔',
    '林业': '农林牧渔',
    '中药': '中药',
    '化学制药': '化学制药',
    '生物制品': '生物制品',
    '医疗器械': '医疗器械',
    '医疗服务': '医疗服务',
    '工业金属': '有色金属',
    '贵金属': '有色金属',
    '小金属': '有色金属',
    '能源金属': '有色金属',
    '有色金属': '有色金属',
    '矿业': '有色金属',
}

# ─── 公司名称 → 行业关键词映射 ───
_NAME_INDUSTRY_MAP = {
    'cement': ['水泥', '海螺', '华新', '冀东', '祁连山', '万年青', '天山股份',
                '塔牌', '上峰', '同力', '青松', '尖峰'],
    'bank': ['银行', '工商银行', '建设银行', '农业银行', '中国银行', '招商银行',
             '兴业银行', '浦发', '民生银行', '光大银行', '中信银行'],
    'securities': ['证券', '中信证券', '海通证券', '国泰君安', '华泰证券',
                   '招商证券', '广发证券', '东方证券'],
    'insurance': ['保险', '中国平安', '中国人寿', '中国太保', '新华保险',
                  '中国人保'],
    'steel': ['钢铁', '宝钢', '鞍钢', '河钢', '首钢', '沙钢', '太钢'],
    'coal': ['煤', '中国神华', '陕西煤业', '中煤能源', '兖矿', '潞安'],
    'liquor': ['酒', '茅台', '五粮液', '泸州老窖', '洋河', '汾酒', '古井贡'],
    'real_estate': ['地产', '万科', '保利', '碧桂园', '融创', '恒大', '招商蛇口'],
    'auto': ['汽车', '比亚迪', '上汽', '长城汽车', '吉利', '长安汽车'],
    'mining': ['矿业', '紫金', '铜业', '铝业', '黄金', '锌锗', '有色',
               '江西铜业', '西部矿业', '铜陵有色', '山东黄金', '中金黄金'],
    'semiconductor': ['半导体', '芯片', '集成电路', '图像传感器', '韦尔',
                      '豪威', '格科', '思特威', '君正', '富瀚微', '晶方'],
}

# ─── 行业key → 中文名关键词匹配 ───
_INDUSTRY_KEYWORDS = {
    'cement': ['水泥', 'cement'],
    'bank': ['银行', 'bank'],
    'securities': ['证券', 'securities'],
    'insurance': ['保险', 'insurance'],
    'steel': ['钢铁', 'steel'],
    'coal': ['煤', 'coal'],
    'liquor': ['酒', 'liquor'],
    'real_estate': ['地产', '房地产', 'real_estate'],
    'auto': ['汽车', 'auto'],
    'mining': ['矿业', '有色', '金属', 'mining'],
    'semiconductor': ['半导体', '芯片', '集成电路', 'semiconductor'],
}


class IndustryPeers:
    """行业可比公司获取器（多级回退）"""

    def __init__(self, use_cache: bool = True, cache_dir: str = None):
        self.headers = HEADERS.copy()
        self._cookie_ready = False
        self.use_cache = use_cache
        self.cache_dir = Path(cache_dir or '.cache/xueqiu')
        if use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._peers: List[PeerCompany] = []
        self._industry_name: str = ''
        self._signed_client = None  # 雪球签名客户端（懒加载）
        self._source: str = ''      # 实际命中的数据源（供报告标注）
        self._error: str = ''       # 失败原因（所有源均失败时）

    # ─── Cookie管理（简单cookie，用于非签名请求） ───

    def _ensure_cookie(self):
        """确保Cookie有效（简单方式，用于quote等非签名API）"""
        if self._cookie_ready:
            return
        try:
            resp = requests.get(
                'https://xueqiu.com/snowman/S/SH600019/detail',
                headers=self.headers, timeout=10
            )
            cookie = SimpleCookie()
            cookie.load(resp.cookies)
            self.headers['cookie'] = cookie.output(header='', sep=';').strip()
            self._cookie_ready = True
        except Exception:
            logger.warning('Cookie获取失败，非签名请求可能不工作')

    # ─── 雪球签名客户端（懒加载） ───

    def _get_signed_client(self):
        """获取/初始化雪球签名客户端"""
        if self._signed_client is not None:
            return self._signed_client

        if not XUEQIU_SIGNER_CONFIG.get('use_signer', True):
            return None

        try:
            from xueqiu_finance.collectors.xueqiu_signed_client import XueqiuSignedClient
            client = XueqiuSignedClient(
                cookie_file=XUEQIU_SIGNER_CONFIG.get('cookie_file')
            )
            client.init()
            self._signed_client = client
            logger.info(f'雪球签名客户端初始化成功, userId={client.user_id}')
            return client
        except Exception as e:
            logger.warning(f'雪球签名客户端初始化失败: {e}')
            self._signed_client = None  # 标记为不可用
            return None

    # ─── 缓存 ───

    def _get_cache_path(self, key: str) -> Path:
        return self.cache_dir / f'peers_{key}.json'

    def _load_cache(self, key: str) -> Optional[dict]:
        if not self.use_cache:
            return None
        path = self._get_cache_path(key)
        if path.exists():
            if time.time() - path.stat().st_mtime < 86400 * 7:
                return json.loads(path.read_text(encoding='utf-8'))
        return None

    def _save_cache(self, key: str, data: dict):
        if not self.use_cache:
            return
        self._get_cache_path(key).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8'
        )

    # ─── 行业识别 ───

    def get_industry_name(self, symbol: str) -> str:
        """获取公司所属行业名称

        多策略回退：雪球quote → 签名API(same_industry) → 名称关键词匹配
        """
        stock_id = self._normalize_code(symbol)

        # 尝试从缓存获取
        cached = self._load_cache(f'info_{stock_id}')
        if cached and cached.get('industry'):
            self._industry_name = cached['industry']
            return self._industry_name

        # 策略1: 通过签名客户端获取行业列表并匹配
        signed_client = self._get_signed_client()
        if signed_client and signed_client.is_available:
            # 先获取公司信息（通过签名quote API）
            data = signed_client.signed_request(
                f'https://stock.xueqiu.com/v5/stock/quote.json?symbol={symbol}&extend=detail'
            )
            if data:
                quote = data.get('data', {}).get('quote', {})
                industry_name = quote.get('industry', '')
                if industry_name:
                    self._industry_name = industry_name
                    self._save_cache(f'info_{stock_id}', {
                        'symbol': symbol, 'industry': industry_name,
                        'name': quote.get('name', ''),
                    })
                    return industry_name

        # 策略2: 简单cookie方式获取（旧方式，可能不工作）
        self._ensure_cookie()
        url = 'https://stock.xueqiu.com/v5/stock/quote.json'
        params = {'symbol': symbol if symbol[0] in ('s',) else f'sh{stock_id}'}
        try:
            resp = requests.get(url, params=params, headers=self.headers, timeout=10)
            data = resp.json()
            quote = data.get('data', {}).get('quote', {})
            industry_name = quote.get('industry', '')

            org_type = quote.get('org_type', 0)
            if not industry_name and org_type in ORG_TYPE_NAMES:
                industry_name = ORG_TYPE_NAMES[org_type]

            if industry_name:
                self._industry_name = industry_name
                self._save_cache(f'info_{stock_id}', {
                    'symbol': symbol, 'industry': industry_name,
                    'name': quote.get('name', ''),
                })
                return industry_name
        except Exception:
            pass

        # 策略3: 名称关键词匹配
        company_name = self._get_company_name_from_xueqiu(symbol)
        if company_name:
            industry_key = self._infer_industry_from_name(company_name)
            if industry_key:
                # 将key转为中文行业名
                cn_name_map = {
                    'cement': '水泥', 'bank': '银行', 'securities': '证券',
                    'insurance': '保险', 'steel': '钢铁', 'coal': '煤炭',
                    'liquor': '白酒', 'real_estate': '房地产', 'auto': '汽车',
                    'mining': '矿业', 'semiconductor': '半导体',
                }
                industry_name = cn_name_map.get(industry_key, industry_key)
                self._industry_name = industry_name
                self._save_cache(f'info_{stock_id}', {
                    'symbol': symbol, 'industry': industry_name,
                    'name': company_name,
                })
                return industry_name

        return ''

    def _get_company_name_from_xueqiu(self, symbol: str) -> str:
        """通过雪球财务API获取公司名称"""
        try:
            url = 'https://stock.xueqiu.com/v5/stock/finance/cn/balance.json'
            params = {'symbol': symbol, 'type': 'Q4', 'is_detail': 'true', 'count': '1'}
            resp = requests.get(url, params=params, headers=self.headers, timeout=10)
            data = resp.json()
            return data.get('data', {}).get('quote_name', '')
        except Exception:
            return ''

    def _infer_industry_from_name(self, company_name: str) -> str:
        """根据公司名称推断行业标识"""
        for industry_key, keywords in _NAME_INDUSTRY_MAP.items():
            for kw in keywords:
                if kw in company_name:
                    return industry_key
        return ''

    @staticmethod
    def _normalize_code(symbol: str) -> str:
        """标准化股票代码为6位数字"""
        return re.sub(r'[^0-9]', '', symbol)

    def _match_industry_key(self, industry_name: str, org_type: int = 0) -> Optional[str]:
        """根据行业名称匹配行业key"""
        # 如果已经是行业key，直接返回
        if industry_name in INDUSTRY_PEERS:
            return industry_name

        # 中文名关键词匹配
        for key, keywords in _INDUSTRY_KEYWORDS.items():
            for kw in keywords:
                if kw in industry_name.lower():
                    return key
        return None

    # ─── 可比公司获取（多级回退） ───

    def fetch(self, symbol: str, top_n: int = 5, industry_key: str = None) -> List[PeerCompany]:
        """获取同行业可比公司（多级回退）

        Args:
            symbol: 股票代码
            top_n: 返回可比公司数量（不含自身）
            industry_key: 行业标识（如'cement'），None则自动识别

        Returns:
            可比公司列表（含目标公司自身）
        """
        # 获取行业信息
        industry_name = self._industry_name  # 使用已缓存的行业名
        if not industry_key:
            industry_name = self.get_industry_name(symbol)
            industry_key = self._match_industry_key(industry_name)
        else:
            # industry_key已传入：直接以其中文关键词作为行业名
            # （避免依赖识别结果/陈旧实例属性导致的行业错配）
            kws = _INDUSTRY_KEYWORDS.get(industry_key, [])
            industry_name = kws[0] if kws else self.get_industry_name(symbol)
            if kws:
                self._industry_name = industry_name

        # 行业识别为空、"一般行业"等占位、或返回了英文key本身时，
        # 用industry_key的中文关键词作为行业名（_find_xueqiu_ind_codes只认中文）
        if industry_key and (
            not industry_name
            or industry_name in ('一般行业', '综合')
            or industry_name == industry_key
        ):
            kws = _INDUSTRY_KEYWORDS.get(industry_key, [])
            if kws:
                industry_name = kws[0]
                self._industry_name = industry_name  # 同步对外输出的行业名

        # 多级回退获取可比公司代码列表
        peer_codes = []

        # 第1级：硬编码（水泥等高频行业）
        if industry_key and industry_key in INDUSTRY_PEERS:
            peer_codes = INDUSTRY_PEERS[industry_key]
            logger.info(f'使用硬编码peers ({industry_key}): {len(peer_codes)}家')

        # 第2级：雪球签名API
        if not peer_codes:
            peer_codes = self._fetch_xueqiu_signed_peers(symbol, industry_name)
            if peer_codes:
                logger.info(f'雪球签名API获取peers: {len(peer_codes)}家')

        # 第3级：AKShare回退
        if not peer_codes:
            peer_codes = self._fetch_akshare_peers(industry_name)
            if peer_codes:
                logger.info(f'AKShare回退获取peers: {len(peer_codes)}家')

        if not peer_codes:
            logger.warning(f'所有数据源均未获取到可比公司: symbol={symbol}, industry={industry_name}')
            return []

        # 获取各可比公司的核心财务指标
        peers = self._fetch_peers_financials(peer_codes, top_n)

        self._peers = peers
        return peers

    def _fetch_xueqiu_signed_peers(self, symbol: str,
                                     industry_name: str = '') -> List[str]:
        """通过雪球签名API获取可比公司代码

        四条路径（按优先级）：
        1. industries + screener — 按行业编码筛选，最精确（合并相关子行业）
        2. industry/stockList — 传入股票代码自动识别行业，较宽泛
        3. quote/relevant.json — 关联股票（行业映射缺失时回退）
        4. same_industry API — 直接获取同行业（可能403）
        """
        signed_client = self._get_signed_client()
        if not signed_client or not signed_client.is_available:
            return []

        # 路径1: industries + screener（合并所有子行业，最精确）
        ind_codes = self._find_xueqiu_ind_codes(industry_name)
        if ind_codes:
            all_symbols = []
            for code in ind_codes:
                stocks = signed_client.get_industry_stocks(code, size=50)
                for s in stocks:
                    sym = s.get('symbol', '')
                    # screener返回大写(SZ002594)，需统一为小写(sz002594)
                    if sym:
                        sym = sym.lower()
                    # 只取A股
                    if sym and sym not in all_symbols and (
                        sym.startswith('sh') or sym.startswith('sz')
                    ):
                        all_symbols.append(sym)
            if all_symbols:
                logger.info(f'screener获取peers: {len(all_symbols)}家A股 (行业编码={ind_codes})')
                return all_symbols

        # 路径2: industry/stockList（较宽泛，但无需行业编码）
        result = signed_client.get_industry_stock_list(symbol, size=100)
        stocks = result.get('industrystocks', [])
        if stocks:
            # 只取A股（SH/SZ），过滤港股和北交所
            symbols = [s['symbol'] for s in stocks
                       if s.get('exchange') in ('SH', 'SZ') and s.get('symbol')]
            if symbols:
                platename = result.get('platename', '')
                logger.info(f'industry/stockList获取peers: {len(symbols)}家A股 (行业={platename})')
                return symbols

        # 路径3: quote/relevant.json 关联股票（无行业映射时的回退）
        # 对有行业映射的公司质量高；对科创板公司（如思特威，行业分类缺失）可能偏差
        symbols = self._fetch_relevant_peers(symbol)
        if symbols:
            return symbols

        # 路径4: same_industry API
        peers = signed_client.get_same_industry(symbol, size=20)
        if peers:
            return [p.get('symbol', '') for p in peers if p.get('symbol')]

        return []

    def _fetch_relevant_peers(self, symbol: str) -> List[str]:
        """通过 quote/relevant.json 获取关联股票代码列表

        雪球"关联股票"接口，返回同行业/产业链相关股票。
        过滤规则：只取A股股票，排除港股、ETF/LOF基金、B股、指数等。

        Args:
            symbol: 股票代码（如 'SH688213'）

        Returns:
            A股关联股票代码列表（小写格式），失败时返回空列表
        """
        signed_client = self._get_signed_client()
        if not signed_client or not signed_client.is_available:
            return []
        try:
            url = (
                'https://stock.xueqiu.com/v5/stock/quote/relevant.json'
                f'?symbol={symbol}'
            )
            data = signed_client.signed_request(url)
            items = (data.get('data') or {}).get('items') or []
            symbols = []
            for it in items:
                if not isinstance(it, dict):
                    continue
                sym = str(it.get('symbol') or '').lower()
                # 只取A股股票：sh6开头(沪主板/科创板)、sz0/3开头(深主板/创业板)
                # 排除：sh5(沪ETF)、sh9(B股)、sz1(深基金/LOF)、sz2(B股)
                if sym.startswith(('sh6', 'sz0', 'sz3')):
                    if sym not in symbols:
                        symbols.append(sym)
            if symbols:
                logger.info(f'relevant.json获取peers: {len(symbols)}家A股')
            return symbols
        except Exception as e:
            logger.info(f'relevant.json获取失败: {e}')
            return []

    def _find_xueqiu_ind_codes(self, industry_name: str) -> List[str]:
        """根据行业名查找雪球行业编码（返回所有匹配的子行业编码）

        银行业示例: '银行' → ['S4802', 'S4803', 'S4804', 'S4805']
        水泥行业: '水泥' → ['S6101']
        汽车行业: '汽车' → ['S2805', 'S2806']（乘用车+商用车，不含零部件）
        """
        if not industry_name:
            return []  # 空行业名不匹配（避免'' in name恒真导致全行业扫荡）
        matched_codes = []

        # 从已知映射查找所有匹配的子行业编码
        cn_names = {
            'cement': ['水泥'], 'bank': ['银行'], 'securities': ['证券'],
            'insurance': ['保险'], 'steel': ['钢铁'], 'coal': ['煤'],
            'liquor': ['酒', '白酒'], 'real_estate': ['地产', '房地产'],
            'auto': ['汽车'], 'mining': ['有色', '矿业', '金属'],
            'semiconductor': ['半导体', '芯片', '集成电路', '光学光电子'],
        }
        for code, key in XUEQIU_IND_CODE_MAP.items():
            names = cn_names.get(key, [])
            if any(n in industry_name for n in names):
                matched_codes.append(code)

        # 特殊处理：汽车行业只取整车（乘用车+商用车），排除零部件
        if industry_name == '汽车':
            # XUEQIU_IND_CODE_MAP中auto映射了S2805和S2806
            # 但也包含了S2802(汽车零部件)等，需要过滤
            auto_vehicle_codes = {'S2805', 'S2806'}  # 乘用车 + 商用车
            matched_codes = [c for c in matched_codes if c in auto_vehicle_codes]
            # 如果过滤后为空，用整车编码
            if not matched_codes:
                matched_codes = ['S2805', 'S2806']

        # 动态获取行业列表，补充未在映射中的子行业编码
        signed_client = self._get_signed_client()
        if signed_client and signed_client.is_available:
            industries = signed_client.get_industries()
            # 精确匹配行业名
            for ind in industries:
                if ind.get('name') == industry_name:
                    encode = ind.get('encode')
                    if encode and encode not in matched_codes:
                        matched_codes.append(encode)
            # 关键词匹配：行业名包含子行业关键词（如"银行"匹配"国有大型银行"等）
            if not matched_codes:
                for ind in industries:
                    ind_name = ind.get('name', '')
                    if any(n in ind_name for n in [industry_name]) or industry_name in ind_name:
                        encode = ind.get('encode')
                        if encode and encode not in matched_codes:
                            matched_codes.append(encode)

        return matched_codes

    def _fetch_akshare_peers(self, industry_name: str) -> List[str]:
        """AKShare回退：通过申万/同花顺行业分类获取成分股

        流程（多接口重试）：
        1. 东方财富行业板块成分股 stock_board_industry_cons_em
        2. 同花顺行业列表+匹配
        3. 申万行业分类
        """
        if not AKSHARE_FALLBACK.get('enabled', True):
            return []

        if not industry_name:
            return []  # 空行业名不匹配（避免'' in name恒真错误命中）

        # 行业名映射
        akshare_name = XUEQIU_TO_AKSHARE.get(industry_name, '')
        if not akshare_name:
            # 尝试关键词匹配
            for xq_name, ak_name in XUEQIU_TO_AKSHARE.items():
                if xq_name in industry_name or industry_name in xq_name:
                    akshare_name = ak_name
                    break

        if not akshare_name:
            logger.info(f'无AKShare行业映射: {industry_name}')
            return []

        try:
            import akshare as ak
        except ImportError:
            logger.warning('akshare未安装，AKShare回退不可用')
            return []

        delay = AKSHARE_FALLBACK.get('request_delay', 1.0)

        # 方法1: 东方财富行业板块成分股
        # 需要使用东方财富的行业板块名称（不同于申万名称）
        # 水泥→水泥建材, 银行→银行, 证券→证券 等
        em_name_map = {
            '建筑材料': '水泥建材', '银行': '银行', '证券': '证券',
            '保险': '保险', '钢铁': '钢铁', '煤炭开采加工': '煤炭',
            '白酒': '白酒', '房地产': '房地产', '汽车整车': '汽车整车',
            '半导体': '半导体', '化学原料': '化学原料', '化学制品': '化学制品',
            '电力': '电力', '中药': '中药', '化学制药': '化学制药',
            '医疗器械': '医疗器械', '有色金属': '有色金属',
        }
        em_name = em_name_map.get(akshare_name, akshare_name)

        try:
            time.sleep(delay)
            df = ak.stock_board_industry_cons_em(symbol=em_name)
            if df is not None and not df.empty:
                col = '代码' if '代码' in df.columns else '股票代码'
                codes = df[col].tolist()
                logger.info(f'东方财富行业成分股({em_name}): {len(codes)}家')
                return self._convert_codes_to_xueqiu(codes)
        except Exception as e:
            logger.info(f'东方财富行业成分股失败({em_name}): {e}')

        # 方法2: 用东方财富行业板块列表找到匹配的行业名
        try:
            time.sleep(delay)
            ths_list = ak.stock_board_industry_name_em()
            if ths_list is not None and not ths_list.empty:
                col_name = ths_list.columns[1]  # 板块名称列
                # 精确匹配
                matched = ths_list[ths_list[col_name] == em_name]
                # 关键词匹配
                if matched.empty:
                    matched = ths_list[ths_list[col_name].str.contains(
                        akshare_name, na=False)]

                if not matched.empty:
                    real_name = matched.iloc[0][col_name]
                    time.sleep(delay)
                    df = ak.stock_board_industry_cons_em(symbol=real_name)
                    if df is not None and not df.empty:
                        col = '代码' if '代码' in df.columns else '股票代码'
                        codes = df[col].tolist()
                        logger.info(f'东方财富行业成分股({real_name}): {len(codes)}家')
                        return self._convert_codes_to_xueqiu(codes)
        except Exception as e:
            logger.info(f'东方财富行业列表匹配失败: {e}')

        # 方法3: 同花顺行业板块
        try:
            time.sleep(delay)
            ths_list = ak.stock_board_industry_name_ths()
            if ths_list is not None and not ths_list.empty:
                matched = ths_list[ths_list['name'] == akshare_name]
                if matched.empty:
                    matched = ths_list[ths_list['name'].str.contains(
                        akshare_name, na=False)]

                if not matched.empty:
                    ths_name = matched.iloc[0]['name']
                    logger.info(f'同花顺行业匹配: {ths_name}, 尝试东方财富成分股')
                    time.sleep(delay)
                    try:
                        df = ak.stock_board_industry_cons_em(symbol=ths_name)
                        if df is not None and not df.empty:
                            col = '代码' if '代码' in df.columns else '股票代码'
                            return self._convert_codes_to_xueqiu(df[col].tolist())
                    except Exception:
                        pass
        except Exception as e:
            logger.info(f'同花顺行业板块失败: {e}')

        logger.warning(f'AKShare所有方法均未获取到成分股: {industry_name} → {akshare_name}')
        return []

    @staticmethod
    def _convert_codes_to_xueqiu(codes: List[str]) -> List[str]:
        """将6位股票代码转换为雪球格式

        '600585' → 'sh600585'
        '000519' → 'sz000519'
        '300059' → 'sz300059'
        '688001' → 'sh688001'
        """
        result = []
        for code in codes:
            code = str(code).strip()
            if len(code) != 6 or not code.isdigit():
                continue
            # 上海：6开头（60/68/90）
            # 深圳：0/3开头（00/30）
            # 北京：8/4开头（83/87/43）
            if code.startswith(('6', '9')):
                result.append(f'sh{code}')
            elif code.startswith(('0', '3')):
                result.append(f'sz{code}')
            elif code.startswith(('8', '4')):
                result.append(f'bj{code}')  # 北交所暂不包含
            else:
                result.append(f'sz{code}')
        return result

    # ─── 财务指标获取 ───

    def _fetch_peers_financials(self, peer_codes: List[str],
                                 top_n: int) -> List[PeerCompany]:
        """获取可比公司核心财务指标

        多源回退链（每级失败记录 _source/_error）：
        1. 雪球 indicator API（签名客户端，最全）
        2. 雪球简单 cookie 方式
        3. 东方财富 push2 行情 + datacenter 指标（雪球不可用时）
        4. 已研究报告库提取（data/reports/*/raw_data.json）
        """
        peers = []

        # 源1: 雪球签名客户端
        signed_client = self._get_signed_client()
        if signed_client and signed_client.is_available:
            for code in peer_codes[:top_n + 2]:
                try:
                    peer = self._fetch_single_peer_signed(code, signed_client)
                    if peer:
                        peers.append(peer)
                    time.sleep(0.3)
                except Exception:
                    continue
            if peers:
                self._source = '雪球签名API'
                peers.sort(key=lambda p: p.market_cap, reverse=True)
                return peers[:top_n + 1]

        # 源2: 雪球简单cookie方式
        if not peers:
            self._ensure_cookie()
            for code in peer_codes[:top_n + 2]:
                try:
                    peer = self._fetch_single_peer(code)
                    if peer:
                        peers.append(peer)
                    time.sleep(0.3)
                except Exception:
                    continue
            if peers:
                self._source = '雪球(简单cookie)'
                peers.sort(key=lambda p: p.market_cap, reverse=True)
                return peers[:top_n + 1]

        # 源3: 东方财富 push2 行情 + datacenter 指标（雪球不可用时的回退）
        if not peers:
            peers = self._fetch_peers_from_eastmoney(peer_codes, top_n)
            if peers:
                self._source = '东方财富(push2+datacenter)'
                return peers

        # 源4: 已研究报告库提取
        if not peers:
            peers = self._fetch_peers_from_report_library(peer_codes, top_n)
            if peers:
                self._source = '已研究报告库'
                return peers

        if not peers:
            self._source = ''
            self._error = '所有数据源均未获取到可比公司财务数据'
        return peers

    def _fetch_peers_from_eastmoney(self, peer_codes: List[str],
                                     top_n: int) -> List[PeerCompany]:
        """东方财富回退：push2 行情(市值/PE/PB) + datacenter 指标(营收/净利/ROE)

        雪球不可用时使用。push2 单股请求带重试退避（见 eastmoney/utils），
        datacenter v1 开放端点取财务指标（无反爬）。
        """
        try:
            from xueqiu_finance.collectors.eastmoney.client import EastMoneyClient
            em = EastMoneyClient()
        except Exception as e:
            self._error = f'东方财富客户端初始化失败: {e}'
            return []

        peers = []
        for code in peer_codes[:top_n + 2]:
            try:
                # 行情：push2 stock/get（带重试退避）
                quote = em.fetch_quote(code)
                if not quote or not quote.name:
                    continue
                # 指标：datacenter（v1 开放端点回退已内置）
                indicators = em.fetch_indicators(code, count=1)
                ind = indicators.records[0] if indicators and indicators.records else {}

                def _f(d, *keys):
                    for k in keys:
                        v = d.get(k)
                        if v not in (None, '', '--'):
                            try:
                                return float(v)
                            except (ValueError, TypeError):
                                continue
                    return 0.0

                peers.append(PeerCompany(
                    symbol=code, name=quote.name,
                    market_cap=round(quote.market_cap / 1e8, 2) if quote.market_cap else 0,
                    revenue=round(_f(ind, 'TOTAL_OPERATE_INCOME') / 1e8, 2),
                    net_profit=round(_f(ind, 'PARENT_NETPROFIT') / 1e8, 2),
                    gross_margin=_f(ind, 'XSMLL'),
                    roe=_f(ind, 'WEIGHTAVG_ROE'),
                    pe_ttm=quote.pe_dynamic or 0,
                    pb=quote.pb or 0,
                ))
                time.sleep(1.0)  # 避免触发 push2 限流
            except Exception as e:
                logger.info(f'东方财富获取 {code} 失败: {e}')
                continue

        peers.sort(key=lambda p: p.market_cap, reverse=True)
        return peers[:top_n + 1]

    def _fetch_peers_from_report_library(self, peer_codes: List[str],
                                          top_n: int) -> List[PeerCompany]:
        """已研究报告库回退：从 reports_v2/raw（或旧 data/reports）提取同行业标的财务

        紫光国微采集时验证可行：复旦微/臻镭/铖昌等已研究标的的财务可从报告提取。
        """
        # 主：reports_v2/raw/<code>_<公司> ；旧：data/reports/<code>（若干目录迁移后不再存在）
        reports_bases = [Path('data/reports_v2/raw'), Path('data/reports')]
        report_map = {}
        for base in reports_bases:
            if not base.exists() or not base.is_dir():
                continue
            for rd in base.iterdir():
                if not rd.is_dir():
                    continue
                raw = rd / 'raw_data.json'
                if not raw.exists():
                    continue
                # 目录名兼容 <code>（旧库）与 <code>_<公司>（reports_v2），统一按代码前缀建映射
                m = re.match(r'^(\d+)', rd.name)
                if m:
                    report_map.setdefault(m.group(1), raw)
        if not report_map:
            self._error = '报告库目录不存在'
            return []

        peers = []
        for code in peer_codes[:top_n + 2]:
            stock_id = self._normalize_code(code)
            raw_path = report_map.get(stock_id)
            if not raw_path:
                continue
            try:
                data = json.loads(raw_path.read_text(encoding='utf-8'))
                fin = data.get('financial', {})
                metrics = fin.get('metrics', {})
                years = sorted(fin.get('years', []), reverse=True)
                latest = years[0] if years else ''
                overview = data.get('overview', {})

                def _latest(metric_name):
                    vals = metrics.get(metric_name, {})
                    return vals.get(latest) if latest else None

                name = overview.get('name') or data.get('name', '')
                peers.append(PeerCompany(
                    symbol=code, name=name,
                    market_cap=round(overview.get('market_cap', 0) or 0, 2),
                    revenue=_latest('营业收入') or 0,
                    net_profit=_latest('归母净利润') or 0,
                    gross_margin=_latest('毛利率') or 0,
                    net_margin=_latest('净利率') or 0,
                    roe=_latest('ROE') or 0,
                    pe_ttm=overview.get('pe_ttm') or overview.get('pe_dynamic') or 0,
                    pb=overview.get('pb') or 0,
                ))
            except Exception as e:
                logger.info(f'报告库提取 {stock_id} 失败: {e}')
                continue

        peers.sort(key=lambda p: p.market_cap, reverse=True)
        return peers[:top_n + 1]

    def _fetch_single_peer_signed(self, symbol: str,
                                   client) -> Optional[PeerCompany]:
        """通过签名客户端获取单个公司信息和指标"""
        try:
            # 获取公司信息
            quote = client.get_quote(symbol)
            if not quote:
                return None

            name = quote.get('name', '')
            market_cap = quote.get('market_capital', 0) / 1e8
            industry = quote.get('industry', '')
            pe_ttm = self._safe_float(quote.get('pe_ttm', 0))
            pb = self._safe_float(quote.get('pb', 0))

            # 获取indicator数据
            items = client.get_indicator(symbol)

            if not items:
                return PeerCompany(symbol=symbol, name=name, industry=industry,
                                   market_cap=market_cap, pe_ttm=pe_ttm, pb=pb)

            item = items[0]
            return PeerCompany(
                symbol=symbol, name=name, industry=industry,
                market_cap=round(market_cap, 2),
                revenue=self._extract_indicator(item, 'total_revenue') / 1e8,
                net_profit=self._extract_indicator(item, 'net_profit_atsopc') / 1e8,
                gross_margin=self._extract_indicator(item, 'gross_selling_rate'),
                net_margin=self._extract_indicator(item, 'net_selling_rate'),
                roe=self._extract_indicator(item, 'avg_roe'),
                debt_ratio=self._extract_indicator(item, 'asset_liab_ratio'),
                pe_ttm=pe_ttm,
                pb=pb,
            )
        except Exception:
            return None

    def _fetch_single_peer(self, symbol: str) -> Optional[PeerCompany]:
        """获取单个公司的基本信息和核心指标（简单cookie方式）"""
        try:
            url = 'https://stock.xueqiu.com/v5/stock/quote.json'
            params = {'symbol': symbol}
            resp = requests.get(url, params=params, headers=self.headers, timeout=10)
            data = resp.json()
            quote = data.get('data', {}).get('quote', {})

            name = quote.get('name', '')
            market_cap = quote.get('market_capital', 0) / 1e8
            industry = quote.get('industry', '')
            pe_ttm = self._safe_float(quote.get('pe_ttm', 0))
            pb = self._safe_float(quote.get('pb', 0))

            url2 = API_URLS['indicator']
            params2 = {'symbol': symbol, 'type': 'Q4', 'is_detail': 'true', 'count': '1'}
            resp2 = requests.get(url2, params=params2, headers=self.headers, timeout=10)
            data2 = resp2.json()
            items = data2.get('data', {}).get('list', [])

            if not items:
                return PeerCompany(symbol=symbol, name=name, industry=industry,
                                   market_cap=market_cap, pe_ttm=pe_ttm, pb=pb)

            item = items[0]
            return PeerCompany(
                symbol=symbol, name=name, industry=industry,
                market_cap=round(market_cap, 2),
                revenue=self._extract_indicator(item, 'total_revenue') / 1e8,
                net_profit=self._extract_indicator(item, 'net_profit_atsopc') / 1e8,
                gross_margin=self._extract_indicator(item, 'gross_selling_rate'),
                net_margin=self._extract_indicator(item, 'net_selling_rate'),
                roe=self._extract_indicator(item, 'avg_roe'),
                debt_ratio=self._extract_indicator(item, 'asset_liab_ratio'),
                pe_ttm=pe_ttm,
                pb=pb,
            )
        except Exception:
            return None

    @staticmethod
    def _safe_float(val) -> float:
        """安全转换为float"""
        if val is None or val == '--' or val == '':
            return 0.0
        try:
            return float(val)
        except (ValueError, TypeError):
            return 0.0

    def _extract_indicator(self, item: dict, key: str) -> float:
        """从indicator API返回中提取指标值

        雪球indicator API值格式为 [value, change_rate] 数组，
        需提取第一个元素；旧格式可能仍是标量。

        Args:
            item: indicator API response 的 data.list[0] 字典
            key: 指标字段名，如 'total_revenue', 'avg_roe' 等

        Returns:
            提取的浮点数值，无法解析时返回 0.0
        """
        val = item.get(key)
        if val is None or val == '--' or val == '':
            return 0.0
        # 处理 [value, change_rate] 数组格式
        if isinstance(val, list):
            if len(val) == 0 or val[0] is None or val[0] == '--':
                return 0.0
            val = val[0]
        return self._safe_float(val)

    def to_dict_list(self) -> List[Dict]:
        """转为字典列表"""
        return [{
            '股票代码': p.symbol,
            '公司简称': p.name,
            '行业': p.industry,
            '总市值(亿元)': p.market_cap,
            '营业收入(亿元)': round(p.revenue, 2) if p.revenue else None,
            '净利润(亿元)': round(p.net_profit, 2) if p.net_profit else None,
            '毛利率(%)': p.gross_margin if p.gross_margin else None,
            '净利率(%)': p.net_margin if p.net_margin else None,
            'ROE(%)': p.roe if p.roe else None,
            '资产负债率(%)': p.debt_ratio if p.debt_ratio else None,
            'PE(TTM)': round(p.pe_ttm, 2) if p.pe_ttm else None,
            'PB': round(p.pb, 2) if p.pb else None,
        } for p in self._peers]
