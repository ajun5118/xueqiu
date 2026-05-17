# 雪球财务数据项目重构计划

## 一、重构目标

将现有混乱的代码结构重构为简洁、实用的模块化设计，核心改进：
- 利用 API 返回的 `org_type` 自动选择行业对应的 mapping
- 简化 API 使用方式，从 4 个类减少到 1 个 Client 入口
- 合并散落的 mapping 文件，按行业类型组织

---

## 二、行业类型与 Mapping 对应关系

| org_type | 行业 | 原 mapping 文件 | 新 mapping 文件 |
|----------|------|-----------------|-----------------|
| 1 | 一般行业 | `*1.json` | `general.json` |
| 2 | 银行 | `*2.json` | `bank.json` |
| 3 | 保险 | `*3.json` | `insurance.json` |
| 4 | 证券 | `*4.json` | `securities.json` |

---

## 三、新项目结构

```
xueqiu/
├── __init__.py              # 导出 XueqiuClient，版本信息
├── client.py                # XueqiuClient 类（核心入口）
├── models.py                # FinancialData 数据模型
├── mappings.py              # Mapping 加载器
├── config.py                # 配置常量（URL、Headers等）
├── utils.py                 # 工具函数（股票代码处理等）
├── mappings/                # 合并后的映射文件目录
│   ├── general.json         # 一般行业 (org_type=1)
│   ├── bank.json            # 银行 (org_type=2)
│   ├── insurance.json       # 保险 (org_type=3)
│   └── securities.json      # 证券 (org_type=4)
└── data/                    # 输出数据目录（可选）
```

---

## 四、模块设计详情

### 4.1 `config.py` - 配置模块

```python
"""配置管理"""
from pathlib import Path
import os

# API URLs
API_URLS = {
    'income': 'https://stock.xueqiu.com/v5/stock/finance/cn/income.json',
    'cash_flow': 'https://stock.xueqiu.com/v5/stock/finance/cn/cash_flow.json',
    'balance': 'https://stock.xueqiu.com/v5/stock/finance/cn/balance.json',
    'indicator': 'https://stock.xueqiu.com/v5/stock/finance/cn/indicator.json',
    'business': 'https://stock.xueqiu.com/v5/stock/finance/cn/business.json',
    'special': 'https://stock.xueqiu.com/v5/stock/finance/cn/special_indicator.json',
}

# 请求头
HEADERS = {
    'accept': 'application/json, text/plain, */*',
    'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'origin': 'https://xueqiu.com',
}

# 行业类型映射
ORG_TYPE_NAMES = {
    1: 'general',
    2: 'bank',
    3: 'insurance',
    4: 'securities',
}

# 数据类型
DATA_TYPES = ['income', 'cash_flow', 'balance', 'indicator', 'business', 'special']

# 请求间隔
REQUEST_DELAY = 1.0

# 路径配置
BASE_DIR = Path(__file__).parent
MAPPINGS_DIR = BASE_DIR / 'mappings'

def get_data_dir() -> Path:
    """获取数据目录，优先使用环境变量配置"""
    data_dir = os.environ.get('XUEQIU_DATA_DIR')
    if data_dir:
        return Path(data_dir)
    return BASE_DIR / 'data'

DATA_DIR = property(get_data_dir)
```

### 4.2 `mappings.py` - Mapping 加载器

```python
"""字段映射加载器"""
import json
from pathlib import Path
from .config import MAPPINGS_DIR, ORG_TYPE_NAMES

class Mappings:
    _cache = {}  # 缓存已加载的 mapping

    @classmethod
    def load(cls, org_type: int) -> dict:
        """根据 org_type 加载对应的字段映射"""
        industry = ORG_TYPE_NAMES.get(org_type, 'general')
        if industry not in cls._cache:
            path = MAPPINGS_DIR / f'{industry}.json'
            cls._cache[industry] = json.load(path.open(encoding='utf-8'))
        return cls._cache[industry]

    @classmethod
    def get_field_name(cls, org_type: int, field_key: str) -> str:
        """获取字段的中文名称"""
        mapping = cls.load(org_type)
        if field_key in mapping:
            return mapping[field_key][0]  # [中文名, 类型]
        return field_key

    @classmethod
    def get_field_type(cls, org_type: int, field_key: str) -> str:
        """获取字段的数据类型（standard/pct/currency/day等）"""
        mapping = cls.load(org_type)
        if field_key in mapping:
            return mapping[field_key][1]  # [中文名, 类型]
        return 'standard'
```

### 4.3 `models.py` - 数据模型

```python
"""财务数据模型"""
from dataclasses import dataclass, field
from typing import Optional
import pandas as pd
from .mappings import Mappings

@dataclass
class ReportData:
    """单张报表数据"""
    report_type: str          # income/balance/cash_flow/indicator/business/special
    records: list             # 原始数据列表
    org_type: int             # 行业类型

    def to_dataframe(self) -> pd.DataFrame:
        """转换为 DataFrame，应用字段映射"""
        # 解析每条记录，提取年份、季度、字段值
        # 应用对应 org_type 的 mapping
        ...

@dataclass
class FinancialData:
    """公司完整财务数据"""
    symbol: str               # 股票代码
    name: str                 # 公司名称
    org_type: int             # 行业类型 (1-4)
    income: Optional[ReportData] = None
    balance: Optional[ReportData] = None
    cash_flow: Optional[ReportData] = None
    indicator: Optional[ReportData] = None
    business: Optional[ReportData] = None
    special: Optional[ReportData] = None

    def to_dataframe(self, report_types: list = None) -> pd.DataFrame:
        """合并所有报表为单一 DataFrame"""
        ...

    def to_csv(self, path: str, report_types: list = None):
        """保存为 CSV 文件"""
        ...

    def extract(self, year=None, period=None, field=None) -> pd.DataFrame:
        """按条件提取数据"""
        ...
```

### 4.4 `client.py` - API 客户端

```python
"""雪球 API 客户端"""
import requests
from http.cookies import SimpleCookie
import time
from typing import Iterator, List, Optional
from .config import API_URLS, HEADERS, DATA_TYPES, REQUEST_DELAY
from .models import FinancialData, ReportData

class XueqiuClient:
    """雪球财务数据客户端"""

    def __init__(self):
        self.headers = HEADERS.copy()
        self._cookie_ready = False

    def _ensure_cookie(self):
        """确保 Cookie 有效"""
        if self._cookie_ready:
            return
        resp = requests.get('https://xueqiu.com/snowman/S/SH600019/detail',
                           headers=self.headers)
        cookie = SimpleCookie()
        cookie.load(resp.cookies)
        self.headers['cookie'] = cookie.output(header='', sep=';').strip()
        self._cookie_ready = True

    def _request(self, symbol: str, report_type: str,
                 period_type: str = 'all', count: int = 50) -> dict:
        """发送 API 请求

        Args:
            symbol: 股票代码
            report_type: 报表类型 (income/balance/cash_flow/indicator/business/special)
            period_type: 报告期类型 (all/Q1/Q2/Q3/Q4)
            count: 返回记录数
        """
        self._ensure_cookie()
        url = API_URLS[report_type]
        params = {
            'symbol': symbol,
            'type': period_type,
            'is_detail': 'true',
            'count': str(count),
        }
        resp = requests.get(url, params=params, headers=self.headers)
        return resp.json()

    def fetch(self, symbol: str,
              report_types: List[str] = None,
              period_type: str = 'all',
              count: int = 50) -> FinancialData:
        """获取单只股票的财务数据

        Args:
            symbol: 股票代码，如 'sz000001', 'sh600519'
            report_types: 要获取的报表类型，默认全部
            period_type: 报告期类型，默认 'all'（全部期间）
                - 'all': 全部报告期
                - 'Q1': 仅一季报
                - 'Q2': 仅中报
                - 'Q3': 仅三季报
                - 'Q4': 仅年报
            count: 返回记录数，默认50

        Returns:
            FinancialData 对象，包含所有财务数据
        """
        if report_types is None:
            report_types = DATA_TYPES

        # 先获取 balance 以确定 org_type
        first_data = self._request(symbol, 'balance', period_type, count)
        org_type = first_data['data'].get('org_type', 1)
        name = first_data['data'].get('quote_name', '')

        result = FinancialData(symbol=symbol, name=name, org_type=org_type)

        # 设置 balance 数据
        if 'balance' in report_types:
            result.balance = ReportData(
                report_type='balance',
                records=first_data['data'].get('list', []),
                org_type=org_type
            )

        # 获取其他报表
        for report_type in report_types:
            if report_type == 'balance':
                continue  # 已获取
            time.sleep(REQUEST_DELAY)
            raw = self._request(symbol, report_type, period_type, count)
            if 'data' in raw and 'list' in raw['data']:
                setattr(result, report_type, ReportData(
                    report_type=report_type,
                    records=raw['data']['list'],
                    org_type=org_type
                ))

        return result

    def fetch_all(self, symbols: List[str],
                  report_types: List[str] = None,
                  period_type: str = 'all',
                  count: int = 50) -> Iterator[FinancialData]:
        """批量获取多只股票数据

        Args:
            symbols: 股票代码列表
            report_types: 要获取的报表类型
            period_type: 报告期类型
            count: 返回记录数

        Yields:
            每只股票的 FinancialData 对象
        """
        for symbol in symbols:
            time.sleep(REQUEST_DELAY)
            yield self.fetch(symbol, report_types)
```

### 4.5 `__init__.py` - 模块入口

```python
"""雪球财务数据工具"""
from .client import XueqiuClient
from .models import FinancialData, ReportData
from .mappings import Mappings
from .config import get_data_dir

__version__ = '2.0.0'
__all__ = ['XueqiuClient', 'FinancialData', 'ReportData', 'Mappings', 'get_data_dir']
```

---

## 五、配置说明

### 数据目录配置

支持三种方式配置数据输出目录：

**方式1：环境变量**
```bash
# Windows
set XUEQIU_DATA_DIR=D:\stock_data

# Linux/Mac
export XUEQIU_DATA_DIR=/data/stock
```

**方式2：代码设置**
```python
import os
os.environ['XUEQIU_DATA_DIR'] = 'D:/stock_data'

from xueqiu import XueqiuClient, get_data_dir
print(get_data_dir())  # D:/stock_data
```

**方式3：默认**
- 未配置时使用项目内 `xueqiu/data/` 目录

---

## 六、使用示例

### 旧版用法（繁琐）
```python
from finance.xueqiu_data import CompanyQuery, BatchDataFetcher

company_queries = [
    CompanyQuery(symbol="sz000001", data_types=['income', 'balance']),
]
scheduler = BatchDataFetcher(company_queries)
scheduler.fetch_all()
scheduler.save_all_as_csv(output_dir="data")

# 提取数据需要从 data_objects 中获取
for company in scheduler.data_objects:
    df = company.extract_data(year='2018-2022', field='net_profit')
```

### 新版用法（简洁）
```python
from xueqiu import XueqiuClient, get_data_dir

client = XueqiuClient()

# 默认：全部报表、全部报告期、最近50期
data = client.fetch("sz000001")

# 指定报告期类型
data = client.fetch("sz000001", period_type='Q4')  # 仅年报
data = client.fetch("sz000001", period_type='Q2')  # 仅中报

# 指定报表类型
data = client.fetch("sz000001", report_types=['income', 'balance'])

# 指定记录数
data = client.fetch("sz000001", count=20)  # 最近20期

# 转换和保存
df = data.to_dataframe()
data.to_csv("平安银行.csv")

# 按条件提取（本地筛选）
df = data.extract(year='2018-2022', period='Q4', field='净利润')

# 批量获取
for data in client.fetch_all(["sz000001", "sh600519"]):
    data.to_csv(f"data/{data.name}.csv")
```

---

## 六、实施步骤

### Step 1: 合并 Mapping 文件
- 将 `mapping/` 目录下的 `*1.json` 合并为 `general.json`
- 将 `*2.json` 合并为 `bank.json`
- 将 `*3.json` 合并为 `insurance.json`
- 将 `*4.json` 合并为 `securities.json`
- 合并格式：按报表类型组织，如 `{income: {...}, balance: {...}, ...}`

### Step 2: 创建配置模块
- 创建 `config.py`，定义常量和路径

### Step 3: 创建 Mapping 加载器
- 创建 `mappings.py`，实现按 org_type 加载

### Step 4: 创建数据模型
- 创建 `models.py`，定义 ReportData 和 FinancialData

### Step 5: 创建 API 客户端
- 创建 `client.py`，实现 XueqiuClient

### Step 6: 创建模块入口
- 创建 `__init__.py`，导出主要类

### Step 7: 清理旧代码
- 删除测试文件（test.py, test2.py, test3.py, special_down_test.py）
- 删除旧的 mapping 目录
- 保留 `get_company_name.py` 作为可选工具

### Step 8: 测试验证

**基础测试**
```python
from xueqiu import XueqiuClient, get_data_dir

# 1. 导入测试
print("导入成功")

# 2. 数据目录测试
print(f"数据目录: {get_data_dir()}")

# 3. 单只股票获取
client = XueqiuClient()
data = client.fetch("sz000001")
print(f"名称: {data.name}, 行业: {data.org_type}")

# 4. DataFrame转换
df = data.to_dataframe()
print(f"记录数: {len(df)}")

# 5. 数据提取
df_extract = data.extract(year='2023-2024', period='Q4')
print(f"筛选记录: {len(df_extract)}")

# 6. CSV保存
data.to_csv("test_output.csv")
print("保存成功")
```

**多行业测试**
```python
# 测试不同行业
symbols = [
    ("sz000001", "银行"),
    ("sh600519", "一般"),
    ("sh600030", "证券"),
    ("sh601318", "保险"),
]
for symbol, expected in symbols:
    data = client.fetch(symbol)
    print(f"{symbol}: org_type={data.org_type}")
```

**参数测试**
```python
# 报告期筛选
data = client.fetch("sz000001", period_type='Q4', count=5)
print(f"年报数据: {len(data.balance.records)}期")

# 报表类型筛选
data = client.fetch("sz000001", report_types=['income', 'balance'])
print(f"报表类型: {data.income is not None}, {data.balance is not None}")
```

### Step 9: 更新文档
- 更新 FILES.md
- 更新 HISTORY.md

---

## 七、预期收益

| 改进项 | 旧版 | 新版 |
|--------|------|------|
| 入口类数量 | 4个 | 1个 |
| 获取数据代码行数 | 6行 | 1行 |
| Mapping 文件数量 | 20个 | 4个 |
| 行业识别 | 手动/无 | 自动(org_type) |
| 字段映射 | 硬编码 | 动态加载 |

---

## 八、风险与备选方案

### 风险
1. API 结构变化 - 需要测试验证
2. org_type 可能不存在 - 默认使用 general

### 备选方案
如果重构过程中遇到问题，可回退到保守重构：
- 保持原有类结构
- 仅添加 org_type 自动识别
- 仅合并 mapping 文件