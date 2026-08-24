"""东方财富工具函数

代码格式转换、缓存管理、通用请求封装。
"""
import re
import json
import time
import logging
import requests
from typing import Optional
from pathlib import Path

from .config import (
    MARKET_ID, DATACENTER_URL, DATACENTER_HEADERS,
    DATACENTER_SEC_URL, DATACENTER_SEC_HEADERS,
    PUSH2_LIST_URL, PUSH2_HEADERS,
    PUSH2HIS_KLINE_URL,
    EMWEB_SHAREHOLDER_URL, EMWEB_DIVIDEND_URL, EMWEB_HEADERS,
    REQUEST_DELAY,
)

logger = logging.getLogger(__name__)


# ========== 代码格式转换 ==========

def normalize_code(symbol: str) -> str:
    """标准化股票代码为6位纯数字

    支持: '600585', 'sh600585', 'SH600585', 'sz000001' 等
    """
    return re.sub(r'[^0-9]', '', symbol)


def to_em_code(symbol: str) -> str:
    """转换为东方财富emweb代码格式: SH600585 / SZ000001"""
    code = normalize_code(symbol)
    if code.startswith('6'):
        return f'SH{code}'
    return f'SZ{code}'


def to_secid(symbol: str) -> str:
    """转换为push2的secid格式: 1.600585 / 0.000001"""
    code = normalize_code(symbol)
    market = MARKET_ID.get(code[0], 0)
    return f'{market}.{code}'


def to_security_code(symbol: str) -> str:
    """转换为datacenter的SECURITY_CODE格式: 纯6位数字"""
    return normalize_code(symbol)


def to_secucode(symbol: str) -> str:
    """转换为datacenter-sec的SECUCODE格式: 600028.SH / 000001.SZ

    F10财务分析页面使用的代码格式。
    """
    code = normalize_code(symbol)
    if code.startswith('6'):
        return f'{code}.SH'
    return f'{code}.SZ'


def em_code_to_symbol(em_code: str) -> str:
    """东方财富代码转项目格式: SH600585 → sh600585"""
    return em_code.lower()


# ========== 缓存管理 ==========

class CacheManager:
    """JSON文件缓存管理器"""

    def __init__(self, use_cache: bool = True, cache_dir: str = None,
                 expire_days: int = 7):
        self.use_cache = use_cache
        self.expire_days = expire_days
        self.cache_dir = Path(cache_dir or '.cache/em')
        if use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _get_path(self, key: str) -> Path:
        return self.cache_dir / f'{key}.json'

    def load(self, key: str) -> Optional[dict]:
        """从缓存加载数据，过期返回None"""
        if not self.use_cache:
            return None
        path = self._get_path(key)
        if path.exists():
            if time.time() - path.stat().st_mtime < 86400 * self.expire_days:
                try:
                    return json.loads(path.read_text(encoding='utf-8'))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    return None
        return None

    def save(self, key: str, data: dict):
        """保存数据到缓存"""
        if not self.use_cache:
            return
        self._get_path(key).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8'
        )


# ========== 通用请求方法 ==========

# 模块级冷却状态：东财对同 IP 短时高频请求触发临时限流（RemoteDisconnected），
# 连续失败后主动冷却，避免雪崩式重试。
_COOLDOWN = {'until': 0.0, 'fails': 0}
_COOLDOWN_SECONDS = 60      # 冷却时长
_FAIL_THRESHOLD = 3        # 连续失败次数达此值触发冷却
_BACKOFF_SCHEDULE = (2, 5, 10)  # 指数退避间隔（秒），对应 3 次重试


def _is_transient(err) -> bool:
    """判断异常是否为可重试的瞬时故障（限流/网络抖动）。

    RemoteDisconnected / ConnectionError / Timeout / 5xx 视为瞬时；
    4xx（含 403/429）不在此列——参数或风控问题，重试无益。
    """
    import requests as _req
    if isinstance(err, (_req.ConnectionError, _req.Timeout)):
        return True
    if isinstance(err, _req.HTTPError):
        return 500 <= (err.response.status_code if err.response is not None else 0) < 600
    return False


def _classify_error(err) -> str:
    """归类异常，供采集结果 _error 字段记录。"""
    import requests as _req
    if isinstance(err, _req.ConnectionError):
        return '网络/限流'
    if isinstance(err, _req.Timeout):
        return '超时'
    if isinstance(err, _req.HTTPError) and err.response is not None:
        sc = err.response.status_code
        if sc == 429:
            return '限流(429)'
        if 400 <= sc < 500:
            return f'客户端错误({sc})'
        return f'服务端错误({sc})'
    return type(err).__name__


def _request_with_retry(method, url, max_retries=3, retry_delay=2, **kwargs) -> Optional[requests.Response]:
    """带重试+退避+冷却的 HTTP 请求

    - 遇 RemoteDisconnected/ConnectionError/Timeout/5xx → 指数退避重试（2s/5s/10s）
    - 连续失败达 _FAIL_THRESHOLD 次 → 设 _COOLDOWN_SECONDS 冷却期，期间直接返回 None
    - 4xx 不重试（参数/风控问题）

    Args:
        method: 'get' 或 'post'
        url: 请求URL
        max_retries: 最大重试次数
        retry_delay: 首次重试间隔（秒），后续指数增长
        **kwargs: 传递给 requests 的参数(headers, params, timeout等)
    """
    # 冷却期内直接跳过，不发请求
    if time.time() < _COOLDOWN['until']:
        logger.warning('东财请求在冷却期内跳过（剩余 %ds）', int(_COOLDOWN['until'] - time.time()))
        return None

    for i in range(max_retries):
        try:
            if method == 'get':
                resp = requests.get(url, **kwargs)
            else:
                resp = requests.post(url, **kwargs)
            resp.raise_for_status()
            # 成功：重置连续失败计数
            _COOLDOWN['fails'] = 0
            return resp
        except requests.HTTPError as e:
            # 4xx 不重试
            if e.response is not None and 400 <= e.response.status_code < 500:
                _COOLDOWN['fails'] = 0
                return None
            # 5xx 视为瞬时，继续重试
            if i < max_retries - 1:
                wait = _BACKOFF_SCHEDULE[i] if i < len(_BACKOFF_SCHEDULE) else retry_delay * (i + 1)
                time.sleep(wait)
                continue
            break
        except (requests.ConnectionError, requests.Timeout) as e:
            if i < max_retries - 1:
                wait = _BACKOFF_SCHEDULE[i] if i < len(_BACKOFF_SCHEDULE) else retry_delay * (i + 1)
                logger.warning('东财请求瞬时失败(%s)，%ds后重试 [%s]', type(e).__name__, wait, url)
                time.sleep(wait)
                continue
            break
    # 全部重试失败：累计失败并可能触发冷却
    _COOLDOWN['fails'] += 1
    if _COOLDOWN['fails'] >= _FAIL_THRESHOLD:
        _COOLDOWN['until'] = time.time() + _COOLDOWN_SECONDS
        logger.warning('东财连续失败 %d 次，触发 %ds 冷却', _COOLDOWN['fails'], _COOLDOWN_SECONDS)
    return None


def request_datacenter(report_name: str, security_code: str,
                       date_type: str = None, page_size: int = 50,
                       page_number: int = 1) -> Optional[dict]:
    """请求 datacenter-web API

    Args:
        report_name: 报表名称 (RPT_DMSK_FN_INCOME 等)
        security_code: 6位股票代码
        date_type: 报告期类型代码 (001=年报, 002=中报 等)
        page_size: 每页条数
        page_number: 页码

    Returns:
        API 返回的 JSON 数据，失败返回 None
    """
    # 构造过滤条件
    filters = f'(SECURITY_CODE="{security_code}")'
    if date_type:
        filters += f'(DATE_TYPE_CODE="{date_type}")'

    params = {
        'reportName': report_name,
        'filter': filters,
        'sortColumns': 'REPORT_DATE',
        'sortTypes': '-1',
        'pageSize': str(page_size),
        'pageNumber': str(page_number),
        'columns': 'ALL',
    }

    try:
        resp = _request_with_retry('get', DATACENTER_URL,
                                   params=params, headers=DATACENTER_HEADERS, timeout=15)
        if resp is None:
            return None
        data = resp.json()
        if data.get('success') and data.get('result'):
            return data
        return None
    except Exception:
        return None


def request_datacenter_sec(type_name: str, secucode: str,
                           sty: str = 'ALL', page_size: int = 50,
                           page_number: int = 1) -> Optional[list]:
    """请求 datacenter 证券数据 API（F10财务分析页面接口）

    数据完整，每个值带 _YOY 同比字段。

    Args:
        type_name: 报表类型 (如 RPT_F10_FINANCE_GINCOME)
        secucode: 证券代码 (如 600028.SH)
        sty: 返回字段集 (如 APP_F10_GINCOME, ALL)
        page_size: 每页条数
        page_number: 页码

    Returns:
        记录列表，失败返回 None
    """
    filter_str = f'(SECUCODE="{secucode}")'

    params = {
        'type': type_name,
        'sty': sty,
        'filter': filter_str,
        'p': str(page_number),
        'ps': str(page_size),
        'sr': '-1',
        'st': 'REPORT_DATE',
        'source': 'HSF10',
        'client': 'PC',
    }

    try:
        resp = _request_with_retry('get', DATACENTER_SEC_URL,
                                   params=params, headers=DATACENTER_SEC_HEADERS, timeout=15)
        if resp is None:
            return None
        data = resp.json()
        if data.get('success') and data.get('result', {}).get('data'):
            return data['result']['data']
        return None
    except Exception:
        return None


def request_datacenter_with_fallback(report_key: str, secucode: str,
                                      sty: str = 'ALL', page_size: int = 50) -> Optional[list]:
    """请求财务报表，F10 datacenter_sec 失败时回退到 datacenter-web v1 开放端点

    v1 端点（datacenter-web.eastmoney.com/api/data/v1/get）完全开放、无反爬，
    作 F10 接口失效/限流时的回退（字段可能不如 F10 完整，但保证可用）。

    Args:
        report_key: 报表类型 key（income/balance/cashflow/indicator）
        secucode: 证券代码（如 600028.SH）—— sec 用；v1 回退时取纯数字 SECURITY_CODE
        sty: F10 字段集（v1 不使用，仅 sec 路径用）
        page_size: 每页条数

    Returns:
        记录列表，两条路径均失败返回 None
    """
    # 第一路径：F10 datacenter_sec（数据完整，带同比）
    from .config import REPORT_NAME_MAP
    type_name = REPORT_NAME_MAP.get(report_key)
    if type_name:
        items = request_datacenter_sec(type_name, secucode, sty, page_size=page_size)
        if items:
            return items
        logger.info('F10 datacenter_sec 无数据(%s)，回退到 v1 开放端点', report_key)

    # 第二路径：datacenter-web v1（开放、无反爬）
    from .config import DATACENTER_V1_REPORT_MAP
    v1_report = DATACENTER_V1_REPORT_MAP.get(report_key)
    if not v1_report:
        return None
    security_code = re.sub(r'[^0-9]', '', secucode)  # 600028.SH → 600028
    data = request_datacenter(v1_report, security_code, page_size=page_size)
    if data and data.get('result', {}).get('data'):
        return data['result']['data']
    return None


def request_push2_list(fs: str, fields: str = None,
                       page_size: int = 5000, page_number: int = 1,
                       sort_field: str = 'f3', sort_dir: int = 1) -> Optional[dict]:
    """请求 push2 行情列表 API

    Args:
        fs: 市场筛选 (如 'm:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23' 全A股)
        fields: 返回字段列表 (如 'f2,f3,f12,f14')
        page_size: 每页条数
        page_number: 页码
        sort_field: 排序字段
        sort_dir: 排序方向 1=升序

    Returns:
        API 返回的 JSON 数据
    """
    from .config import QUOTE_FIELDS_STR

    params = {
        'pn': str(page_number),
        'pz': str(page_size),
        'po': str(sort_dir),
        'np': '1',
        'fltt': '2',
        'invt': '2',
        'fid': sort_field,
        'fs': fs,
        'fields': fields or QUOTE_FIELDS_STR,
    }

    try:
        resp = _request_with_retry('get', PUSH2_LIST_URL,
                                   params=params, headers=PUSH2_HEADERS, timeout=15)
        if resp is None:
            return None
        return resp.json()
    except Exception:
        return None


def request_push2_stock(secid: str, fields: str) -> Optional[dict]:
    """请求 push2 个股详情 API

    Args:
        secid: 市场ID.股票代码 (如 '1.600585')
        fields: 返回字段列表
    """
    from .config import PUSH2_STOCK_URL

    params = {
        'secid': secid,
        'fields': fields,
        'fltt': '2',     # 返回浮点数而非分单位整数
        'invt': '2',     # 价格换算口径，与 push2_list 一致（兼容性）
    }

    try:
        resp = _request_with_retry('get', PUSH2_STOCK_URL,
                                   params=params, headers=PUSH2_HEADERS, timeout=15)
        if resp is None:
            return None
        return resp.json()
    except Exception:
        return None


def request_kline(secid: str, klt: int = 101, fqt: int = 1,
                  beg: str = '0', end: str = '20500101',
                  lmt: int = 0) -> Optional[dict]:
    """请求 K线历史数据

    Args:
        secid: 市场ID.股票代码
        klt: 周期 (101=日K, 102=周K, 103=月K)
        fqt: 复权 (0=不复权, 1=前复权, 2=后复权)
        beg: 开始日期 (如 '20240101'，0=最早)
        end: 结束日期
        lmt: 限制条数 (0=不限制)
    """
    params = {
        'secid': secid,
        'fields1': 'f1,f2,f3,f4,f5,f6',
        'fields2': 'f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61',
        'klt': str(klt),
        'fqt': str(fqt),
        'beg': beg,
        'end': end,
        'lmt': str(lmt),
    }

    try:
        resp = _request_with_retry('get', PUSH2HIS_KLINE_URL,
                                   params=params, headers=PUSH2_HEADERS, timeout=15)
        if resp is None:
            return None
        return resp.json()
    except Exception:
        return None


def request_emweb(url: str, em_code: str) -> Optional[dict]:
    """请求 emweb API (股东、分红等)

    Args:
        url: 完整API URL
        em_code: 东方财富代码 (如 SH600585)
    """
    params = {'code': em_code}

    try:
        resp = _request_with_retry('get', url,
                                   params=params, headers=EMWEB_HEADERS, timeout=15)
        if resp is None:
            return None
        return resp.json()
    except Exception:
        return None


# ========== 数据转换辅助 ==========

def safe_float(val) -> float:
    """安全转换为float，处理 None / '--' / '' 等情况"""
    if val is None or val == '--' or val == '' or val == '-':
        return 0.0
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def safe_int(val) -> int:
    """安全转换为int"""
    if val is None or val == '--' or val == '' or val == '-':
        return 0
    try:
        return int(val)
    except (ValueError, TypeError):
        return 0
