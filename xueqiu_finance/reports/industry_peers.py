"""行业可比公司获取模块

获取同行业可比公司列表及核心财务指标，用于行业对比分析。
数据来源：雪球网同行业API + 新浪财经行业分类。
"""
import re
import json
import requests
from http.cookies import SimpleCookie
from typing import List, Dict, Optional
from dataclasses import dataclass
from pathlib import Path
import time

from xueqiu_finance.config.settings import API_URLS, HEADERS, ORG_TYPE_NAMES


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


# 预置行业可比公司配置
# 键: org_type或行业关键词, 值: 可比公司股票代码列表
INDUSTRY_PEERS = {
    # 水泥行业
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
}


class IndustryPeers:
    """行业可比公司获取器"""

    def __init__(self, use_cache: bool = True, cache_dir: str = None):
        self.headers = HEADERS.copy()
        self._cookie_ready = False
        self.use_cache = use_cache
        self.cache_dir = Path(cache_dir or '.cache/xueqiu')
        if use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._peers: List[PeerCompany] = []
        self._industry_name: str = ''

    def _ensure_cookie(self):
        """确保Cookie有效"""
        if self._cookie_ready:
            return
        resp = requests.get(
            'https://xueqiu.com/snowman/S/SH600019/detail',
            headers=self.headers
        )
        cookie = SimpleCookie()
        cookie.load(resp.cookies)
        self.headers['cookie'] = cookie.output(header='', sep=';').strip()
        self._cookie_ready = True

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

    def get_industry_name(self, symbol: str) -> str:
        """获取公司所属行业名称

        通过雪球stock/quote.json获取公司基本信息中的行业字段
        """
        self._ensure_cookie()
        stock_id = self._normalize_code(symbol)

        # 尝试从缓存获取
        cached = self._load_cache(f'info_{stock_id}')
        if cached and cached.get('industry'):
            self._industry_name = cached['industry']
            return self._industry_name

        # 通过雪球API获取公司信息
        url = 'https://stock.xueqiu.com/v5/stock/quote.json'
        params = {'symbol': symbol if symbol[0] in ('s',) else f'sh{stock_id}'}
        try:
            resp = requests.get(url, params=params, headers=self.headers, timeout=10)
            data = resp.json()
            quote = data.get('data', {}).get('quote', {})
            industry_name = quote.get('industry', '')

            # 也尝试从org_type推断行业
            org_type = quote.get('org_type', 0)
            if not industry_name and org_type in ORG_TYPE_NAMES:
                industry_name = ORG_TYPE_NAMES[org_type]

            self._industry_name = industry_name

            # 缓存
            self._save_cache(f'info_{stock_id}', {
                'symbol': symbol,
                'industry': industry_name,
                'org_type': org_type,
                'name': quote.get('name', ''),
            })
            return industry_name
        except Exception:
            return ''

    @staticmethod
    def _normalize_code(symbol: str) -> str:
        """标准化股票代码为6位数字"""
        return re.sub(r'[^0-9]', '', symbol)

    def _match_industry_key(self, industry_name: str, org_type: int = 0) -> Optional[str]:
        """根据行业名称匹配预置行业key"""
        # 行业关键词匹配
        industry_keywords = {
            'cement': ['水泥', 'cement'],
        }
        for key, keywords in industry_keywords.items():
            for kw in keywords:
                if kw in industry_name.lower():
                    return key
        return None

    def fetch(self, symbol: str, top_n: int = 5, industry_key: str = None) -> List[PeerCompany]:
        """获取同行业可比公司

        Args:
            symbol: 股票代码
            top_n: 返回可比公司数量（不含自身）
            industry_key: 行业标识（如'cement'），None则自动识别

        Returns:
            可比公司列表（含目标公司自身）
        """
        self._ensure_cookie()
        stock_id = self._normalize_code(symbol)

        # 获取行业信息
        if not industry_key:
            industry_name = self.get_industry_name(symbol)
            industry_key = self._match_industry_key(industry_name)

        # 获取可比公司代码列表
        peer_codes = []
        if industry_key and industry_key in INDUSTRY_PEERS:
            peer_codes = INDUSTRY_PEERS[industry_key]
        else:
            # 尝试通过雪球同行业API获取
            peer_codes = self._fetch_xueqiu_peers(symbol)

        if not peer_codes:
            return []

        # 获取每个可比公司的核心财务指标
        peers = self._fetch_peers_financials(peer_codes, top_n)

        self._peers = peers
        return peers

    def _fetch_xueqiu_peers(self, symbol: str) -> List[str]:
        """通过雪球同行业API获取可比公司代码"""
        try:
            url = 'https://stock.xueqiu.com/v5/stock/same_industry.json'
            params = {'symbol': symbol, 'size': '20'}
            resp = requests.get(url, params=params, headers=self.headers, timeout=10)
            data = resp.json()
            items = data.get('data', {}).get('list', [])
            return [item.get('symbol', '') for item in items if item.get('symbol')]
        except Exception:
            return []

    def _fetch_peers_financials(self, peer_codes: List[str], top_n: int) -> List[PeerCompany]:
        """获取可比公司核心财务指标

        通过雪球indicator API获取各公司最新年度核心指标
        """
        peers = []
        for code in peer_codes[:top_n + 2]:  # 多取几个，以防某些获取失败
            try:
                peer = self._fetch_single_peer(code)
                if peer:
                    peers.append(peer)
                time.sleep(0.3)  # 请求间隔
            except Exception:
                continue

        # 按市值降序排列，取top_n + 1（含自身）
        peers.sort(key=lambda p: p.market_cap, reverse=True)
        return peers[:top_n + 1]

    def _fetch_single_peer(self, symbol: str) -> Optional[PeerCompany]:
        """获取单个公司的基本信息和核心指标"""
        try:
            # 获取公司信息
            url = 'https://stock.xueqiu.com/v5/stock/quote.json'
            params = {'symbol': symbol}
            resp = requests.get(url, params=params, headers=self.headers, timeout=10)
            data = resp.json()
            quote = data.get('data', {}).get('quote', {})

            name = quote.get('name', '')
            market_cap = quote.get('market_capital', 0) / 1e8  # 转为亿元
            industry = quote.get('industry', '')

            # 获取indicator数据（最新年度）
            url2 = API_URLS['indicator']
            params2 = {'symbol': symbol, 'type': 'Q4', 'is_detail': 'true', 'count': '1'}
            resp2 = requests.get(url2, params=params2, headers=self.headers, timeout=10)
            data2 = resp2.json()
            items = data2.get('data', {}).get('list', [])

            if not items:
                return PeerCompany(symbol=symbol, name=name, industry=industry,
                                   market_cap=market_cap)

            item = items[0]
            return PeerCompany(
                symbol=symbol,
                name=name,
                industry=industry,
                market_cap=round(market_cap, 2),
                revenue=self._safe_float(item.get('total_revenue', 0)) / 1e8 if item.get('total_revenue') else 0,
                net_profit=self._safe_float(item.get('net_profit', 0)) / 1e8 if item.get('net_profit') else 0,
                gross_margin=self._safe_float(item.get('gross_profit_margin', 0)),
                net_margin=self._safe_float(item.get('net_profit_margin', 0)),
                roe=self._safe_float(item.get('roe', 0)),
                debt_ratio=self._safe_float(item.get('asset_liab_ratio', 0)),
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
        } for p in self._peers]
