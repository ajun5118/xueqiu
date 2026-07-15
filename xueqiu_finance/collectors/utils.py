"""采集工具函数

公共工具：股票代码标准化、缓存路径管理。
"""
import re
import time
from pathlib import Path


def normalize_symbol(symbol: str) -> str:
    """标准化股票代码: 600585 → sh600585"""
    symbol = symbol.strip()
    if symbol.startswith(('sh', 'sz', 'SH', 'SZ')):
        return symbol.lower()
    code = re.sub(r'[^0-9]', '', symbol)
    if code.startswith('6'):
        return f'sh{code}'
    elif code.startswith(('0', '3')):
        return f'sz{code}'
    return f'sh{code}'


def cache_path(output_dir: Path, stock_id: str) -> Path:
    """获取缓存文件路径"""
    return output_dir / stock_id / 'raw_data.json'


def is_cache_valid(cache_file: Path, cache_hours: int) -> bool:
    """检查缓存是否在有效期内

    Args:
        cache_file: 缓存文件路径
        cache_hours: 缓存有效小时数，0表示不使用缓存

    Returns:
        True 表示缓存有效可复用
    """
    if cache_hours <= 0 or not cache_file.exists():
        return False
    mtime = cache_file.stat().st_mtime
    age_hours = (time.time() - mtime) / 3600
    return age_hours <= cache_hours
