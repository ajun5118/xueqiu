"""分红送转数据获取模块

通过东方财富API获取上市公司分红送转历史数据。
API: https://emweb.securities.eastmoney.com/PC_HSF10/BonusFinancing/PageAjax?code={symbol}
"""
import re
import json
import requests
from typing import List, Dict, Optional
from dataclasses import dataclass
from pathlib import Path
import time


@dataclass
class DividendRecord:
    """分红送转记录"""
    year: int                            # 年度
    report_name: str                     # 报告名称
    cash_per_10: Optional[float] = None  # 每10股派息(元)
    stock_per_10: Optional[float] = None # 每10股送转(股)
    cash_amount: Optional[float] = None  # 分红总额(亿元)
    ex_date: Optional[str] = None        # 除权除息日
    yield_rate: Optional[float] = None   # 股息率(%)


class DividendFetcher:
    """分红送转数据获取器（东方财富）"""

    EM_URL = 'https://emweb.securities.eastmoney.com/PC_HSF10/BonusFinancing/PageAjax'

    def __init__(self, use_cache: bool = True, cache_dir: str = None):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json, text/plain, */*',
        }
        self.use_cache = use_cache
        self.cache_dir = Path(cache_dir or '.cache/em')
        if use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._records: List[DividendRecord] = []

    def _get_cache_path(self, key: str) -> Path:
        return self.cache_dir / f'dividend_{key}.json'

    def _load_cache(self, key: str) -> Optional[dict]:
        if not self.use_cache:
            return None
        path = self._get_cache_path(key)
        if path.exists():
            if time.time() - path.stat().st_mtime < 86400 * 7:  # 7天有效
                return json.loads(path.read_text(encoding='utf-8'))
        return None

    def _save_cache(self, key: str, data: dict):
        if not self.use_cache:
            return
        self._get_cache_path(key).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8'
        )

    def fetch(self, symbol: str, years: int = 5) -> List[DividendRecord]:
        """获取分红送转记录

        Args:
            symbol: 股票代码，如 'sh600585' 或 '600585'
            years: 获取年数，默认5年

        Returns:
            分红送转记录列表，按年度降序
        """
        stock_id = self._normalize_code(symbol)
        em_code = self._to_em_code(symbol)

        # 尝试从缓存获取
        cached = self._load_cache(f'data_{stock_id}')
        if cached:
            items = cached.get('fhyx', [])
            annual = cached.get('lnfhrz', [])
        else:
            # 从东方财富API获取
            data = self._fetch_dividend_data(em_code)
            if not data:
                return []
            items = data.get('fhyx', [])
            annual = data.get('lnfhrz', [])
            self._save_cache(f'data_{stock_id}', data)

        # 解析分红记录
        records = self._parse_dividend_items(items, annual)

        # 按年度降序，取最近N年
        records.sort(key=lambda r: r.year, reverse=True)
        if records and years > 0:
            latest_year = records[0].year
            records = [r for r in records if r.year >= latest_year - years + 1]

        self._records = records
        return records

    @staticmethod
    def _normalize_code(symbol: str) -> str:
        """标准化股票代码为6位数字"""
        return re.sub(r'[^0-9]', '', symbol)

    @staticmethod
    def _to_em_code(symbol: str) -> str:
        """转换为东方财富代码格式: SH600585 或 SZ000001"""
        code = re.sub(r'[^0-9]', '', symbol)
        if code.startswith('6'):
            return f'SH{code}'
        else:
            return f'SZ{code}'

    def _fetch_dividend_data(self, em_code: str) -> Optional[dict]:
        """从东方财富API获取分红数据"""
        try:
            params = {'code': em_code}
            resp = requests.get(self.EM_URL, params=params, headers=self.headers, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            if data and ('fhyx' in data or 'lnfhrz' in data):
                return data
            return None
        except Exception:
            return None

    def _parse_dividend_items(self, items: list, annual: list) -> List[DividendRecord]:
        """解析东方财富分红数据

        fhyx: 分红预案列表
        - IMPL_PLAN_PROFILE: "10派6.1元" 或 "不分配不转增"
        - ASSIGN_PROGRESS: "实施方案" / "董事会预案" / "股东大会预案" / "预披露"
        - NOTICE_DATE: 公告日期
        - EX_DIVIDEND_DATE: 除权除息日
        - EQUITY_RECORD_DATE: 股权登记日
        - PAY_CASH_DATE: 派息日

        lnfhrz: 历年分红融资汇总
        - STATISTICS_YEAR: 年度
        - TOTAL_DIVIDEND: 年度分红总额(元)
        """
        # 构建年度分红总额映射
        annual_total = {}
        for a in annual:
            year = a.get('STATISTICS_YEAR')
            total = a.get('TOTAL_DIVIDEND', 0)
            if year and total:
                annual_total[str(year)] = round(float(total) / 1e8, 2)  # 转亿元

        records = []
        seen_years = set()  # 避免同一年度重复

        for item in items:
            profile = item.get('IMPL_PLAN_PROFILE', '')
            progress = item.get('ASSIGN_PROGRESS', '')

            # 只取已实施的分红
            if progress not in ('实施方案',):
                continue

            # 解析年度（从公告日期）
            notice_date = item.get('NOTICE_DATE', '')
            year_match = re.search(r'(\d{4})', str(notice_date))
            if not year_match:
                continue
            year = int(year_match.group(1))

            # 跳过不分配
            if '不分配' in profile or '不转增' in profile:
                continue

            # 解析 "10派X元" 和 "10送Y股" 和 "10转Z股"
            cash_per_10 = None
            stock_per_10 = None

            # 匹配 10派X元
            cash_match = re.search(r'10派([\d.]+)元', profile)
            if cash_match:
                cash_per_10 = float(cash_match.group(1))

            # 匹配 10送X股
            stock_div_match = re.search(r'10送([\d.]+)股', profile)
            stock_div = float(stock_div_match.group(1)) if stock_div_match else 0

            # 匹配 10转X股
            stock_trans_match = re.search(r'10转([\d.]+)股', profile)
            stock_trans = float(stock_trans_match.group(1)) if stock_trans_match else 0

            total_stock = stock_div + stock_trans
            if total_stock > 0:
                stock_per_10 = total_stock

            # 只记录有实质分红内容的
            if cash_per_10 is None and stock_per_10 is None:
                continue

            # 避免同一年度重复（取金额更大的）
            if year in seen_years:
                continue
            seen_years.add(year)

            # 分红总额
            cash_amount = annual_total.get(str(year))

            # 除权除息日
            ex_date = item.get('EX_DIVIDEND_DATE')
            if ex_date:
                ex_date = str(ex_date).split(' ')[0]  # 去掉时间部分

            records.append(DividendRecord(
                year=year,
                report_name=profile,
                cash_per_10=cash_per_10,
                stock_per_10=stock_per_10,
                cash_amount=cash_amount,
                ex_date=ex_date,
            ))

        return records

    def to_dataframe(self) -> 'pd.DataFrame':
        """转为DataFrame"""
        import pandas as pd
        if not self._records:
            return pd.DataFrame()
        data = [{
            '年度': r.year,
            '每10股派息(元)': r.cash_per_10,
            '每10股送转(股)': r.stock_per_10,
            '分红总额(亿元)': r.cash_amount,
            '除权除息日': r.ex_date,
            '股息率(%)': r.yield_rate,
        } for r in self._records]
        return pd.DataFrame(data)

    def to_dict_list(self) -> List[Dict]:
        """转为字典列表"""
        return [{
            '年度': r.year,
            '每10股派息(元)': r.cash_per_10,
            '每10股送转(股)': r.stock_per_10,
            '分红总额(亿元)': r.cash_amount,
            '除权除息日': r.ex_date,
            '股息率(%)': r.yield_rate,
        } for r in self._records]
