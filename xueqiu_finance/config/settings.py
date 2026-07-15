"""配置管理"""
from pathlib import Path
import os

# 从 .env 文件加载环境变量（如果存在）
_env_file = Path(__file__).resolve().parent.parent.parent / '.env'
if _env_file.exists():
    with open(_env_file, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                os.environ.setdefault(key.strip(), value.strip())

API_URLS = {
    'income': 'https://stock.xueqiu.com/v5/stock/finance/cn/income.json',
    'cash_flow': 'https://stock.xueqiu.com/v5/stock/finance/cn/cash_flow.json',
    'balance': 'https://stock.xueqiu.com/v5/stock/finance/cn/balance.json',
    'indicator': 'https://stock.xueqiu.com/v5/stock/finance/cn/indicator.json',
    'business': 'https://stock.xueqiu.com/v5/stock/finance/cn/business.json',
    'special': 'https://stock.xueqiu.com/v5/stock/finance/cn/special_indicator.json',
}

HEADERS = {
    'accept': 'application/json, text/plain, */*',
    'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'origin': 'https://xueqiu.com',
}

ORG_TYPE_NAMES = {
    1: 'general',
    2: 'bank',
    3: 'insurance',
    4: 'securities',
}

# 行业中文显示名称（用于报告展示）
ORG_TYPE_DISPLAY = {
    1: '一般行业',
    2: '银行',
    3: '保险',
    4: '证券',
}

DATA_TYPES = ['income', 'balance', 'cash_flow', 'indicator', 'business', 'special']

REQUEST_DELAY = 1.0

# 雪球签名配置（md5__1038 签名参数）
XUEQIU_SIGNER_CONFIG = {
    'cookie_file': 'E:/onedrive/xueqiu_nx/md5__1038_generator/.xueqiu_cookies.txt',
    'secret_key': '28d1692735',
    'use_signer': True,  # 是否启用签名（签名失败时自动回退到AKShare）
}

# AKShare回退配置
AKSHARE_FALLBACK = {
    'enabled': True,
    'request_delay': 1.0,
}

BASE_DIR = Path(__file__).parent
MAPPINGS_DIR = BASE_DIR / 'mappings'


def get_data_dir() -> Path:
    """获取数据目录，优先使用环境变量配置"""
    data_dir = os.environ.get('XUEQIU_DATA_DIR')
    if data_dir:
        return Path(data_dir)
    return BASE_DIR / 'data'
