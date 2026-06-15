"""东方财富数据模型

定义各数据类型的数据类，均支持 to_dataframe() 输出。
_YOY 字段自动映射为"X同比(%)"格式。
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional, Dict
import pandas as pd

from .field_maps import REPORT_FIELD_MAPS, SKIP_FIELDS
from .utils import safe_float


def _build_row(item: dict, field_map: dict) -> dict:
    """将API返回的单条记录转为中文列名行

    自动处理:
    - 跳过 SKIP_FIELDS 中的内部字段
    - 跳过 SECUCODE/SECURITY_CODE/SECURITY_NAME_ABBR（由 insert 添加）
    - 值字段使用 field_map 映射
    - _YOY 字段自动映射为 "X同比(%)"
    - 未映射的字段保留原英文名
    """
    skip_keys = {
        'SECUCODE', 'SECURITY_CODE', 'SECURITY_NAME_ABBR',
        'NOTICE_DATE', 'UPDATE_DATE',
    } | SKIP_FIELDS

    row = {}
    for key, value in item.items():
        if key in skip_keys:
            continue

        # 处理 _YOY 字段
        if key.endswith('_YOY'):
            base_key = key[:-4]  # 去掉 _YOY
            # 如果基础字段在跳过列表中，也跳过其YOY
            if base_key in skip_keys:
                continue
            base_cn = field_map.get(base_key, base_key)
            # 如果基础字段无中文映射（返回英文名），说明不是核心字段，跳过
            if base_cn == base_key and base_key not in field_map:
                continue
            row[f'{base_cn}同比(%)'] = value
            continue

        # 报告期日期截取
        if key == 'REPORT_DATE' and value:
            value = str(value)[:10]

        # 使用映射
        cn_name = field_map.get(key, key)
        row[cn_name] = value

    return row


@dataclass
class FinancialReport:
    """财务报表数据（利润表/资产负债表/现金流量表通用）

    支持 to_dataframe() 输出中文列名 DataFrame，
    以及 to_dict()/from_dict() 序列化用于 DataCollector.fetch() 返回值。
    """
    symbol: str
    name: str
    report_type: str          # income / balance / cashflow / income_ratio
    records: List[dict]
    date_type: str = ''       # 001年报 / 002中报 / 003一季报 / 004三季报

    def to_dataframe(self) -> pd.DataFrame:
        """转换为中文列名的 DataFrame"""
        if not self.records:
            return pd.DataFrame()

        field_map = REPORT_FIELD_MAPS.get(self.report_type, {})
        rows = [_build_row(item, field_map) for item in self.records]

        df = pd.DataFrame(rows)
        df.insert(0, '股票代码', self.symbol)
        df.insert(1, '公司简称', self.name)
        return df

    def to_dict(self) -> Dict:
        """序列化为字典

        用于 DataCollector.fetch() 的返回值，可被 from_dict() 还原。

        Returns:
            包含全部字段的字典
        """
        return {
            'symbol': self.symbol,
            'name': self.name,
            'report_type': self.report_type,
            'records': self.records,
            'date_type': self.date_type,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'FinancialReport':
        """从字典反序列化

        Args:
            data: to_dict() 生成的字典

        Returns:
            FinancialReport 实例
        """
        return cls(
            symbol=data.get('symbol', ''),
            name=data.get('name', ''),
            report_type=data.get('report_type', ''),
            records=data.get('records', []),
            date_type=data.get('date_type', ''),
        )


@dataclass
class IndicatorData:
    """财务指标数据

    支持 to_dataframe() 输出中文列名 DataFrame，
    以及 to_dict()/from_dict() 序列化。
    """
    symbol: str
    name: str
    records: List[dict]

    def to_dataframe(self) -> pd.DataFrame:
        """转换为中文列名的 DataFrame"""
        if not self.records:
            return pd.DataFrame()

        from .field_maps import INDICATOR_FIELD_MAP
        rows = [_build_row(item, INDICATOR_FIELD_MAP) for item in self.records]

        df = pd.DataFrame(rows)
        df.insert(0, '股票代码', self.symbol)
        df.insert(1, '公司简称', self.name)
        return df

    def to_dict(self) -> Dict:
        """序列化为字典"""
        return {
            'symbol': self.symbol,
            'name': self.name,
            'records': self.records,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'IndicatorData':
        """从字典反序列化"""
        return cls(
            symbol=data.get('symbol', ''),
            name=data.get('name', ''),
            records=data.get('records', []),
        )


@dataclass
class QuoteData:
    """实时行情数据

    支持 to_dict()/from_dict() 序列化用于 DataCollector.fetch() 返回值，
    以及 to_display_dict() 输出中文 key 的字典用于展示。
    """
    symbol: str
    name: str
    price: float = 0.0
    change_pct: float = 0.0
    change_amt: float = 0.0
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    pre_close: float = 0.0
    volume: float = 0.0
    amount: float = 0.0
    amplitude: float = 0.0
    turnover_rate: float = 0.0
    pe_dynamic: float = 0.0
    pe_static: float = 0.0
    pb: float = 0.0
    market_cap: float = 0.0
    circ_market_cap: float = 0.0
    main_net_inflow: float = 0.0

    def to_dict(self) -> Dict:
        """序列化为字典（英文 key，与其他模型一致）

        用于 DataCollector.fetch() 的返回值，可被 from_dict() 还原。

        Returns:
            包含全部字段的字典
        """
        return {
            'symbol': self.symbol, 'name': self.name,
            'price': self.price, 'change_pct': self.change_pct,
            'change_amt': self.change_amt, 'open': self.open,
            'high': self.high, 'low': self.low,
            'pre_close': self.pre_close, 'volume': self.volume,
            'amount': self.amount, 'amplitude': self.amplitude,
            'turnover_rate': self.turnover_rate, 'pe_dynamic': self.pe_dynamic,
            'pe_static': self.pe_static, 'pb': self.pb,
            'market_cap': self.market_cap, 'circ_market_cap': self.circ_market_cap,
            'main_net_inflow': self.main_net_inflow,
        }

    def to_display_dict(self) -> Dict:
        """转为中文 key 的展示字典（向后兼容原版 to_dict 输出格式）"""
        return {
            '股票代码': self.symbol, '名称': self.name,
            '最新价': self.price, '涨跌幅(%)': self.change_pct,
            '涨跌额': self.change_amt, '今开': self.open,
            '最高': self.high, '最低': self.low,
            '昨收': self.pre_close, '成交量(手)': self.volume,
            '成交额': self.amount, '振幅(%)': self.amplitude,
            '换手率(%)': self.turnover_rate, '动态市盈率': self.pe_dynamic,
            '静态市盈率': self.pe_static, '市净率': self.pb,
            '总市值': self.market_cap, '流通市值': self.circ_market_cap,
            '主力净流入': self.main_net_inflow,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'QuoteData':
        """从字典反序列化

        Args:
            data: to_dict() 生成的字典

        Returns:
            QuoteData 实例
        """
        return cls(
            symbol=data.get('symbol', ''),
            name=data.get('name', ''),
            price=data.get('price', 0.0),
            change_pct=data.get('change_pct', 0.0),
            change_amt=data.get('change_amt', 0.0),
            open=data.get('open', 0.0),
            high=data.get('high', 0.0),
            low=data.get('low', 0.0),
            pre_close=data.get('pre_close', 0.0),
            volume=data.get('volume', 0.0),
            amount=data.get('amount', 0.0),
            amplitude=data.get('amplitude', 0.0),
            turnover_rate=data.get('turnover_rate', 0.0),
            pe_dynamic=data.get('pe_dynamic', 0.0),
            pe_static=data.get('pe_static', 0.0),
            pb=data.get('pb', 0.0),
            market_cap=data.get('market_cap', 0.0),
            circ_market_cap=data.get('circ_market_cap', 0.0),
            main_net_inflow=data.get('main_net_inflow', 0.0),
        )


@dataclass
class KlineData:
    """K线历史数据

    支持 to_dataframe() 输出中文列名 DataFrame，
    以及 to_dict()/from_dict() 序列化。
    """
    symbol: str
    name: str
    period: str
    records: List[dict]

    def to_dataframe(self) -> pd.DataFrame:
        if not self.records:
            return pd.DataFrame()
        df = pd.DataFrame(self.records)
        df.insert(0, '股票代码', self.symbol)
        df.insert(1, '名称', self.name)
        return df

    def to_dict(self) -> Dict:
        """序列化为字典

        用于 DataCollector.fetch() 的返回值，可被 from_dict() 还原。

        Returns:
            包含全部字段的字典
        """
        return {
            'symbol': self.symbol,
            'name': self.name,
            'period': self.period,
            'records': self.records,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'KlineData':
        """从字典反序列化

        Args:
            data: to_dict() 生成的字典

        Returns:
            KlineData 实例
        """
        return cls(
            symbol=data.get('symbol', ''),
            name=data.get('name', ''),
            period=data.get('period', 'daily'),
            records=data.get('records', []),
        )


@dataclass
class ShareholderData:
    """股东数据（综合）

    支持 to_dataframe() 输出中文列名 DataFrame，
    以及 to_dict()/from_dict() 序列化。
    """
    symbol: str
    name: str
    holder_count: List[dict] = field(default_factory=list)
    top10: List[dict] = field(default_factory=list)
    top10_circulate: List[dict] = field(default_factory=list)
    institutional: List[dict] = field(default_factory=list)
    actual_controller: str = ''

    def to_dataframe(self, data_type: str = 'top10') -> pd.DataFrame:
        data_map = {
            'holder_count': self.holder_count,
            'top10': self.top10,
            'top10_circulate': self.top10_circulate,
            'institutional': self.institutional,
        }
        records = data_map.get(data_type, [])
        if not records:
            return pd.DataFrame()
        return pd.DataFrame(records)

    def to_dict(self) -> Dict:
        """序列化为字典"""
        return {
            'symbol': self.symbol,
            'name': self.name,
            'holder_count': self.holder_count,
            'top10': self.top10,
            'top10_circulate': self.top10_circulate,
            'institutional': self.institutional,
            'actual_controller': self.actual_controller,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'ShareholderData':
        """从字典反序列化"""
        return cls(
            symbol=data.get('symbol', ''),
            name=data.get('name', ''),
            holder_count=data.get('holder_count', []),
            top10=data.get('top10', []),
            top10_circulate=data.get('top10_circulate', []),
            institutional=data.get('institutional', []),
            actual_controller=data.get('actual_controller', ''),
        )


@dataclass
class DividendData:
    """分红送转数据

    支持 to_dataframe() 输出中文列名 DataFrame，
    以及 to_dict()/from_dict() 序列化。
    """
    symbol: str
    name: str
    records: List[dict] = field(default_factory=list)

    def to_dataframe(self) -> pd.DataFrame:
        if not self.records:
            return pd.DataFrame()
        df = pd.DataFrame(self.records)
        df.insert(0, '股票代码', self.symbol)
        df.insert(1, '公司简称', self.name)
        return df

    def to_dict(self) -> Dict:
        """序列化为字典"""
        return {
            'symbol': self.symbol,
            'name': self.name,
            'records': self.records,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'DividendData':
        """从字典反序列化"""
        return cls(
            symbol=data.get('symbol', ''),
            name=data.get('name', ''),
            records=data.get('records', []),
        )
