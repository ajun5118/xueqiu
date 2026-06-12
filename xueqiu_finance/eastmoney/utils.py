"""东方财富工具函数

代码格式转换、缓存管理、通用请求封装。
"""
import re
import json
import time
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

def _request_with_retry(method, url, max_retries=3, retry_delay=2, **kwargs) -> Optional[requests.Response]:
    """带重试的HTTP请求

    Args:
        method: 'get' 或 'post'
        url: 请求URL
        max_retries: 最大重试次数
        retry_delay: 重试间隔(秒)
        **kwargs: 传递给 requests 的参数(headers, params, timeout等)
    """
    for i in range(max_retries):
        try:
            if method == 'get':
                resp = requests.get(url, **kwargs)
            else:
                resp = requests.post(url, **kwargs)
            resp.raise_for_status()
            return resp
        except (requests.ConnectionError, requests.Timeout) as e:
            if i < max_retries - 1:
                time.sleep(retry_delay * (i + 1))
                continue
            return None
        except requests.HTTPError:
            return None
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
