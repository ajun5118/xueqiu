"""带签名认证的雪球HTTP客户端

整合 md5__1038 签名 + Cookie管理 + WAF参数获取，
使雪球API请求能够通过反爬验证。

Cookie来源：
- 默认共享 xueqiu_nx/md5__1038_generator/.xueqiu_cookies.txt
- 可通过 auto_login_v2.js 重新登录获取（约30天有效期，过期需刷新）

使用流程：
    client = XueqiuSignedClient()
    client.init()  # 加载Cookie + 获取WAF参数
    data = client.signed_request('https://stock.xueqiu.com/v5/stock/quote.json?symbol=SH600585')

签名失败时自动降级：对 stock.xueqiu.com 域（行情/财务 API，无需签名直连可用），
signed_request 内部降级为 direct_request（仅带 cookie，不带 md5__1038 签名）。
"""
import json
import base64
import time
import logging
from pathlib import Path
from typing import Optional

import requests

from xueqiu_finance.collectors.xueqiu_signer import sign_url

logger = logging.getLogger(__name__)


class XueqiuCookieError(RuntimeError):
    """雪球 cookie 不可用（缺失/过期/解析失败），携带原因供调用方明确提示"""

    def __init__(self, reason: str, cookie_file: str = ''):
        self.reason = reason
        self.cookie_file = cookie_file
        super().__init__(
            f'雪球 cookie {reason}：{cookie_file}\n'
            f'雪球数据源不可用，请刷新：cd E:/onedrive/xueqiu_nx/md5__1038_generator && node auto_login_v2.js'
        )

# 默认Cookie文件路径（共享xueqiu_nx的登录态）
DEFAULT_COOKIE_FILE = Path('E:/onedrive/xueqiu_nx/md5__1038_generator/.xueqiu_cookies.txt')

# 请求头模板
_REQUEST_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'zh-CN,zh;q=0.9',
    'Origin': 'https://xueqiu.com',
    'Referer': 'https://xueqiu.com/',
}


class XueqiuSignedClient:
    """带签名认证的雪球HTTP客户端"""

    def __init__(self, cookie_file: str = None):
        self.cookie_file = Path(cookie_file) if cookie_file else DEFAULT_COOKIE_FILE
        self.cookie_string = ''
        self.device_id = ''
        self.waf_param = ''
        self.user_id: Optional[int] = None
        self._initialized = False
        self._cookie_expired = False

    def init(self) -> 'XueqiuSignedClient':
        """初始化客户端：加载Cookie + 获取WAF参数

        Returns:
            self（支持链式调用）

        Raises:
            RuntimeError: Cookie文件不存在或登录已过期
        """
        # 1. 加载Cookie
        self._load_cookies()

        # 2. 获取WAF参数（同时刷新acw_tc）
        self._fetch_waf_param()

        # 3. 验证登录态
        self._verify_login()

        self._initialized = True
        return self

    def _load_cookies(self):
        """从文件加载Cookie字符串

        Raises:
            XueqiuCookieError: cookie 文件不存在或为空
        """
        if not self.cookie_file.exists():
            raise XueqiuCookieError('文件缺失', str(self.cookie_file))

        self.cookie_string = self.cookie_file.read_text(encoding='utf-8').strip()
        if not self.cookie_string:
            raise XueqiuCookieError('文件为空', str(self.cookie_file))

        # 提取device_id
        self.device_id = self._extract_cookie('device_id') or 'default_device'

    def _extract_cookie(self, name: str) -> Optional[str]:
        """从Cookie字符串中提取指定字段"""
        import re
        match = re.search(rf'{name}=([^;]+)', self.cookie_string)
        return match.group(1) if match else None

    def _fetch_waf_param(self):
        """访问雪球首页获取WAF参数和acw_tc"""
        headers = _REQUEST_HEADERS.copy()
        headers['Cookie'] = self.cookie_string

        try:
            resp = requests.get('https://xueqiu.com/', headers=headers, timeout=15)

            # 更新acw_tc
            for cookie_val in resp.headers.get('Set-Cookie', '').split(','):
                if 'acw_tc=' in cookie_val:
                    acw_match = cookie_val.split('acw_tc=')[1].split(';')[0]
                    if 'acw_tc=' in self.cookie_string:
                        import re
                        self.cookie_string = re.sub(
                            r'acw_tc=[^;]+', f'acw_tc={acw_match}', self.cookie_string
                        )
                    else:
                        self.cookie_string += f'; acw_tc={acw_match}'
                    break

            # 提取WAF参数
            import re
            waf_match = re.search(r'"_waf_bd8ce2ce37"\s*:\s*"([^"]+)"', resp.text)
            self.waf_param = waf_match.group(1) if waf_match else ''

            if not self.waf_param:
                logger.warning('未获取到WAF参数，签名请求可能失败')

        except Exception as e:
            logger.warning(f'获取WAF参数失败: {e}')
            self.waf_param = ''

    def _verify_login(self):
        """验证登录态（解析JWT token）"""
        xq_id_token = self._extract_cookie('xq_id_token')
        if not xq_id_token:
            logger.warning('未找到xq_id_token，可能未登录')
            self._cookie_expired = True
            return

        try:
            # 解析JWT payload
            parts = xq_id_token.split('.')
            if len(parts) < 2:
                raise ValueError('Invalid JWT format')

            # Base64解码（添加padding）
            payload_b64 = parts[1]
            padding = 4 - len(payload_b64) % 4
            if padding != 4:
                payload_b64 += '=' * padding

            payload = json.loads(base64.b64decode(payload_b64))
            self.user_id = payload.get('uid')

            # 检查过期
            exp = payload.get('exp', 0)
            if exp and time.time() > exp:
                logger.warning(f'登录已过期（exp={exp}），雪球API可能返回错误')
                self._cookie_expired = True
            else:
                logger.info(f'登录有效，userId={self.user_id}')

        except Exception as e:
            logger.warning(f'JWT解析失败: {e}')
            self._cookie_expired = True

    def signed_request(self, url: str, method: str = 'GET',
                       timeout: int = 15) -> Optional[dict]:
        """发送带签名的HTTP请求

        签名失败时自动降级：对 stock.xueqiu.com 域（行情/财务 API，无需签名直连可用，
        见 xueqiu_nx README "无需任何签名"分类），降级为 direct_request 重试一次。

        Args:
            url: 雪球API URL
            method: HTTP方法
            timeout: 超时秒数

        Returns:
            响应JSON数据，失败返回None
        """
        if not self._initialized and not self.cookie_string:
            logger.error('客户端未初始化，请先调用init()')
            return None

        # 生成签名URL
        signed_url = sign_url(url, self.waf_param, self.device_id, method)

        headers = _REQUEST_HEADERS.copy()
        headers['Cookie'] = self.cookie_string

        try:
            resp = requests.get(signed_url, headers=headers, timeout=timeout)
            data = resp.json()

            # 检查错误
            error_code = data.get('error_code', 0)
            if error_code:
                error_desc = data.get('error_description', '')
                logger.warning(f'雪球API错误: code={error_code}, desc={error_desc}')

                # Cookie过期错误码
                if error_code == 400016:
                    self._cookie_expired = True
                    logger.error('Cookie已过期，请重新登录')

                # 签名/错误降级：stock.xueqiu.com 域行情财务API直连可用
                if self._is_direct_ok(url):
                    logger.info('签名失败，降级直连: %s', url)
                    return self.direct_request(url, method, timeout)

                return None

            return data

        except Exception as e:
            logger.warning(f'签名请求失败: {e}')
            # 签名请求异常时降级直连
            if self._is_direct_ok(url):
                return self.direct_request(url, method, timeout)
            return None

    @staticmethod
    def _is_direct_ok(url: str) -> bool:
        """判断 URL 是否可走直连（不带签名）。

        据 xueqiu_nx README：stock.xueqiu.com 域行情/财务 API 无需签名直连可用；
        xueqiu.com 域（评论/搜索/时间线）受 TLS 指纹保护，直连无效。
        """
        return 'stock.xueqiu.com' in url

    def direct_request(self, url: str, method: str = 'GET',
                       timeout: int = 15) -> Optional[dict]:
        """直连雪球API（不带 md5__1038 签名，仅带 cookie）

        适用于 stock.xueqiu.com 域行情/财务 API（签名失败时的降级路径）。
        xueqiu.com 域受保护 API 直连会被 TLS 指纹拦截，不适用。

        Args:
            url: 雪球API URL（原URL，无需签名）
            method: HTTP方法
            timeout: 超时秒数

        Returns:
            响应JSON数据，失败返回None
        """
        if not self.cookie_string:
            return None
        headers = _REQUEST_HEADERS.copy()
        headers['Cookie'] = self.cookie_string
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            data = resp.json()
            if data.get('error_code', 0):
                logger.warning('直连雪球API错误: code=%s', data.get('error_code'))
                return None
            return data
        except Exception as e:
            logger.warning(f'直连请求失败: {e}')
            return None

    @property
    def is_available(self) -> bool:
        """客户端是否可用（已初始化且Cookie未过期）"""
        return self._initialized and not self._cookie_expired

    def get_industries(self) -> list:
        """获取雪球行业分类列表

        Returns:
            行业列表 [{'encode': 'S6101', 'name': '水泥', 'pinyin': 'sn'}, ...]
        """
        data = self.signed_request(
            'https://stock.xueqiu.com/v5/stock/screener/industries.json?category=cn'
        )
        if data and 'data' in data:
            return data['data'].get('industries', [])
        return []

    def get_industry_stocks(self, ind_code: str, size: int = 30,
                            order_by: str = 'market_capital') -> list:
        """通过选股器获取指定行业的上市公司

        Args:
            ind_code: 行业编码（如'S6101'代表水泥）
            size: 返回数量
            order_by: 排序字段（'market_capital'市值, 'percent'涨跌幅）

        Returns:
            股票列表 [{'symbol': 'SH600585', 'name': '海螺水泥', ...}, ...]
        """
        # 注意：参数名必须是 market/ind_code（非category/indCode）
        # 这是雪球网页版实际使用的参数格式
        url = (
            f'https://stock.xueqiu.com/v5/stock/screener/quote/list.json'
            f'?page=1&size={size}'
            f'&order=desc&order_by={order_by}'
            f'&market=CN&ind_code={ind_code}'
        )
        data = self.signed_request(url)
        if data and 'data' in data:
            return data['data'].get('list', [])
        return []

    def get_same_industry(self, symbol: str, size: int = 20) -> list:
        """获取同行业公司列表（stock.xueqiu.com域，可能403）

        Args:
            symbol: 股票代码（如'SH600585'）
            size: 返回数量

        Returns:
            同行业公司列表
        """
        url = (
            f'https://stock.xueqiu.com/v5/stock/same_industry.json'
            f'?symbol={symbol}&size={size}'
        )
        data = self.signed_request(url)
        if data and 'data' in data:
            return data['data'].get('list', [])
        return []

    def get_industry_stock_list(self, symbol: str, size: int = 100) -> dict:
        """通过行业板块获取同行业公司列表（xueqiu.com域，推荐）

        只需传入股票代码，自动识别所属行业并返回同行业公司。
        返回数据包含A股和港股，按涨跌幅排序。

        比screener API更优：
        - 不需要知道行业编码
        - 自动合并子行业（银行53家 vs screener 42家）
        - 包含港股
        - 返回实时行情数据

        Args:
            symbol: 股票代码（如'SH600585'、'SZ000672'）
            size: 返回数量（默认100）

        Returns:
            {'platename': '建筑材料', 'industrystocks': [...]}
            每个stock包含: symbol, code, name, exchange, current,
            percentage, change, volume, pe_ttm, marketCapital
        """
        url = (
            f'https://xueqiu.com/stock/industry/stockList.json'
            f'?code={symbol}&type=1&size={size}'
        )
        data = self.signed_request(url)
        if data:
            return {
                'platename': data.get('platename', ''),
                'industrystocks': data.get('industrystocks', []),
            }
        return {'platename': '', 'industrystocks': []}

    def get_quote(self, symbol: str, extend: str = 'detail') -> Optional[dict]:
        """获取股票行情信息

        Args:
            symbol: 股票代码（如'SH600585'）
            extend: 扩展参数（'detail'获取详细信息）

        Returns:
            quote字典，包含 name, industry, market_capital 等
        """
        url = (
            f'https://stock.xueqiu.com/v5/stock/quote.json'
            f'?symbol={symbol}&extend={extend}'
        )
        data = self.signed_request(url)
        if data and 'data' in data:
            return data['data'].get('quote')
        return None

    def get_indicator(self, symbol: str, count: int = 1,
                      period_type: str = 'Q4') -> list:
        """获取股票财务指标

        Args:
            symbol: 股票代码（如'SH600585'）
            count: 返回记录数
            period_type: 报告期类型（'Q4'年报, 'Q3'三季报等）

        Returns:
            指标列表，每个元素包含 total_revenue, avg_roe 等
        """
        url = (
            f'https://stock.xueqiu.com/v5/stock/finance/cn/indicator.json'
            f'?symbol={symbol}&type={period_type}'
            f'&is_detail=true&count={count}'
        )
        data = self.signed_request(url)
        if data and 'data' in data:
            return data['data'].get('list', [])
        return []

    def get_income(self, symbol: str, count: int = 1,
                   period_type: str = 'Q4') -> list:
        """获取利润表数据

        Args:
            symbol: 股票代码（如'SH600585'）
            count: 返回记录数
            period_type: 报告期类型

        Returns:
            利润表记录列表
        """
        url = (
            f'https://stock.xueqiu.com/v5/stock/finance/cn/income.json'
            f'?symbol={symbol}&type={period_type}'
            f'&is_detail=true&count={count}'
        )
        data = self.signed_request(url)
        if data and 'data' in data:
            return data['data'].get('list', [])
        return []

    def suggest_stock(self, query: str, count: int = 5) -> list:
        """搜索股票（公司名称/代码→匹配列表）

        利用雪球股票搜索/自动补全API，支持公司名称、股票代码、部分匹配。

        API文档：xueqiu_nx/_docs/xueqiu_api_catalog.md §10.1
        访问级别：🟢 无需签名，需Cookie

        Args:
            query: 搜索关键词（如"臻镭科技"、"688270"、"茅台"）
            count: 返回数量（默认5）

        Returns:
            匹配列表，每项含:
            - code: 股票代码（如'SH688270'）
            - query: 匹配的公司/股票名称（如'臻镭科技'）
            - stock_type: 股票类型（11=A股, 30=港股, 0=美股）
            - state: 状态（1=正常, 2=已退市）
        """
        from urllib.parse import quote
        url = (
            f'https://xueqiu.com/query/v1/suggest_stock.json'
            f'?q={quote(query)}&count={count}'
        )
        data = self.signed_request(url)
        if data and 'data' in data:
            return data['data']
        return []

    def get_bonus(self, symbol: str) -> Optional[dict]:
        """获取分红送配记录

        利用雪球F10数据API获取分红、增发、配股记录。

        API文档：xueqiu_nx/_docs/xueqiu_api_catalog.md §7.13
        访问级别：需Cookie（F10数据需登录），无需md5__1038签名

        Args:
            symbol: 股票代码（如'SH600585'）

        Returns:
            分红送配字典，含:
            - items: 分红记录列表
            - addtions: 增发记录列表
            - allots: 配股记录列表
            失败返回None
        """
        url = (
            f'https://stock.xueqiu.com/v5/stock/f10/cn/bonus.json'
            f'?symbol={symbol}'
        )
        data = self.signed_request(url)
        if data and 'data' in data:
            return data['data']
        return None

    def get_company_info(self, symbol: str) -> Optional[dict]:
        """获取公司简介信息

        利用雪球F10数据API获取公司基本信息。

        API文档：xueqiu_nx/_docs/xueqiu_api_catalog.md §7.5
        访问级别：需Cookie（F10数据需登录），无需md5__1038签名

        Args:
            symbol: 股票代码（如'SH600585'）

        Returns:
            公司信息字典，含 org_name_cn, main_operation_business,
            actual_controller, affiliate_industry, staff_num 等，
            失败返回None
        """
        url = (
            f'https://stock.xueqiu.com/v5/stock/f10/cn/company.json'
            f'?symbol={symbol}'
        )
        data = self.signed_request(url)
        if data and 'data' in data:
            return data['data'].get('company')
        return None
