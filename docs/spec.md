# 财务数据分析工具 - 重构规格说明书

> 版本: v1.0
> 日期: 2026-06-12
> 状态: 草案

---

## 1. 项目定位

**财务数据分析工具** 是一个面向 Claude Code 的模块化数据分析平台，用于获取、整合、分析 A 股上市公司及行业的基本面数据，最终生成结构化的分析报告。

**核心目标**：
- 数据获取自动化：从多数据源采集原始数据
- 数据存储结构化：分层存储原始数据、中间数据、报告数据
- 分析接口标准化：为 Claude Code Skills 提供统一的数据接口
- 报告生成灵活化：支持多种格式、多种分析维度的报告输出

**关键数据源**：
1. **结构化财务数据**：雪球网、东方财富（利润表、资产负债表、现金流量表、财务指标）
2. **公司报告文档**：年报、招股说明书等 PDF 文件，以及新浪财经网页版
3. **业务经营数据**：MD&A 章节、产品产销数据、分红送转
4. **行业对比数据**：同行公司财务指标对比

---

## 2. 架构设计

### 2.1 整体架构

```
┌─────────────────────────────────────────────────────────────────┐
│                      Claude Code Skills 层                       │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐│
│  │ 公司分析    │  │ 行业分析    │  │ 投资组合分析            ││
│  │ Skill       │  │ Skill       │  │ Skill                   ││
│  └──────┬──────┘  └──────┬──────┘  └───────────┬─────────────┘│
│         └─────────────────┼─────────────────────┘              │
│                           ▼                                    │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │              数据接口层 (Data Interface)                   │ │
│  │  - 统一数据查询 API                                       │ │
│  │  - 数据格式标准化输出                                     │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                      分析引擎层 (Analysis)                       │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐│
│  │ 指标计算    │  │ 趋势分析    │  │ 对比分析                ││
│  │ (Indicator) │  │ (Trend)     │  │ (Comparison)            ││
│  └─────────────┘  └─────────────┘  └─────────────────────────┘│
└─────────────────────────────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                      数据处理层 (Data Processing)                │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐│
│  │ 数据清洗    │  │ 数据转换    │  │ 数据聚合                ││
│  │ (Clean)     │  │ (Transform) │  │ (Aggregate)             ││
│  └─────────────┘  └─────────────┘  └─────────────────────────┘│
└─────────────────────────────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                      数据采集层 (Data Collection)                │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────┐│
│  │ 雪球网   │  │ 东方财富 │  │ 新浪财经 │  │ 公司报告     ││
│  │ Xueqiu   │  │ EastMoney│  │ Sina     │  │ (PDF/Web)    ││
│  └──────────┘  └──────────┘  └──────────┘  └──────────────┘│
└─────────────────────────────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                      数据存储层 (Data Storage)                     │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐│
│  │ 原始数据    │  │ 中间数据    │  │ 报告数据                ││
│  │ (Raw)       │  │ (Processed) │  │ (Reports)               ││
│  └─────────────┘  └─────────────┘  └─────────────────────────┘│
└─────────────────────────────────────────────────────────────────┘
```

### 2.2 模块职责

| 层级 | 模块 | 职责 |
|------|------|------|
| **Skills** | `skills/` | Claude Code 技能定义，提供交互式分析入口 |
| **接口** | `api/` | 统一数据查询接口，供 Skills 调用 |
| **分析** | `analysis/` | 财务指标计算、趋势分析、对比分析 |
| **处理** | `processing/` | 数据清洗、转换、聚合 |
| **采集** | `collectors/` | 多数据源采集适配器 |
| **存储** | `storage/` | 分层数据存储管理 |
| **配置** | `config/` | 行业配置、指标配置、映射配置、报告模板配置 |

---

## 3. 目录结构

```
xueqiu_finance/                    # 根包
├── __init__.py                    # 包入口，导出公共 API
├── config.py                      # 全局配置常量
│
├── collectors/                    # 数据采集层
│   ├── __init__.py
│   ├── base.py                    # 采集器抽象基类
│   ├── xueqiu.py                  # 雪球网采集器
│   ├── eastmoney.py               # 东方财富采集器
│   ├── sina.py                    # 新浪财经采集器（公告+HTML）
│   ├── reports/                   # 公司报告采集
│   │   ├── __init__.py
│   │   ├── base.py                # 报告采集器基类
│   │   ├── sina_bulletin.py       # 新浪财经公告获取
│   │   ├── pdf_extractor.py       # PDF 表格提取
│   │   └── mdna_extractor.py      # MD&A 章节提取
│   └── registry.py                # 采集器注册表
│
├── storage/                       # 数据存储层
│   ├── __init__.py
│   ├── base.py                    # 存储抽象基类
│   ├── raw.py                     # 原始数据存储
│   ├── processed.py               # 中间数据存储
│   ├── reports.py                 # 报告数据存储
│   └── manager.py                 # 存储管理器
│
├── processing/                    # 数据处理层
│   ├── __init__.py
│   ├── cleaner.py                 # 数据清洗
│   ├── transformer.py             # 数据转换
│   └── aggregator.py              # 数据聚合
│
├── analysis/                      # 分析引擎层
│   ├── __init__.py
│   ├── base.py                    # 分析器基类
│   ├── indicators.py              # 指标计算
│   ├── trends.py                  # 趋势分析
│   └── comparison.py              # 对比分析
│
├── reports/                       # 报告生成层
│   ├── __init__.py
│   ├── base.py                    # 报告生成器基类
│   ├── company.py                 # 公司分析报告
│   ├── industry.py                # 行业分析报告
│   ├── formats/                   # 格式输出
│   │   ├── __init__.py
│   │   ├── markdown.py            # Markdown 输出
│   │   ├── excel.py               # Excel 输出
│   │   ├── pdf.py                 # PDF 输出
│   │   └── docx.py                # Word 输出
│   └── templates/                 # 报告模板
│       ├── company_default.yaml   # 公司报告默认模板
│       └── industry_default.yaml  # 行业报告默认模板
│
├── api/                           # 数据接口层 (Skills 调用)
│   ├── __init__.py
│   ├── company.py                 # 公司数据 API
│   ├── industry.py                # 行业数据 API
│   └── utils.py                   # 接口工具函数
│
├── config/                        # 配置文件
│   ├── __init__.py
│   ├── indicators/                # 指标配置
│   │   ├── general.yaml
│   │   ├── bank.yaml
│   │   ├── insurance.yaml
│   │   └── securities.yaml
│   ├── mappings/                  # 字段映射
│   │   ├── general.json
│   │   ├── bank.json
│   │   ├── insurance.json
│   │   └── securities.json
│   └── templates/                 # 报告模板配置
│       ├── company_quick.yaml     # 快速概览
│       ├── company_deep.yaml      # 深度分析
│       └── industry_compare.yaml  # 行业对比
│
├── models/                        # 数据模型
│   ├── __init__.py
│   ├── base.py                    # 基础模型
│   ├── financial.py               # 财务数据模型
│   └── report.py                  # 报告数据模型
│
├── skills/                        # Claude Code Skills
│   ├── company_analysis/           # 公司分析 Skill
│   │   ├── skill.yaml             # Skill 定义
│   │   └── prompts/               # Prompt 模板
│   ├── industry_analysis/          # 行业分析 Skill
│   └── portfolio_analysis/         # 投资组合分析 Skill
│
├── utils/                         # 通用工具
│   ├── __init__.py
│   ├── cache.py                   # 缓存工具
│   ├── http.py                    # HTTP 请求工具
│   └── helpers.py                 # 通用辅助函数
│
└── data/                          # 数据目录 (gitignore)
    ├── raw/                       # 原始数据
    │   ├── companies/             # 按公司分
    │   │   └── {symbol}/          # 如 600585/
    │   │       ├── xueqiu/        # 雪球原始数据
    │   │       ├── eastmoney/     # 东方财富原始数据
    │   │       └── reports/       # 公司报告
    │   │           ├── pdf/       # PDF 文件
    │   │           └── html/      # HTML 缓存
    │   └── industries/            # 按行业分
    ├── processed/                 # 中间数据
    │   ├── companies/
    │   └── industries/
    └── reports/                   # 报告数据
        ├── companies/
        └── industries/
```

---

## 4. 核心设计

### 4.1 数据采集层 (Collectors)

#### 4.1.1 抽象基类

```python
from abc import ABC, abstractmethod
from typing import Iterator, Optional


class DataCollector(ABC):
    """数据采集器抽象基类"""

    name: str = ""           # 采集器名称
    source_type: str = ""  # 数据源类型

    @abstractmethod
    def fetch(self, symbol: str, **kwargs) -> "RawData":
        """获取单只股票数据"""
        pass

    @abstractmethod
    def fetch_batch(self, symbols: list[str], **kwargs) -> Iterator["RawData"]:
        """批量获取数据"""
        pass

    @abstractmethod
    def validate(self, data: "RawData") -> bool:
        """验证数据完整性"""
        pass
```

#### 4.1.2 采集器注册表

```python
# collectors/registry.py
from typing import Dict, Type


class CollectorRegistry:
    """采集器注册表"""

    _collectors: Dict[str, Type[DataCollector]] = {}

    @classmethod
    def register(cls, name: str, collector_class: Type[DataCollector]):
        cls._collectors[name] = collector_class

    @classmethod
    def get(cls, name: str) -> Type[DataCollector]:
        return cls._collectors.get(name)

    @classmethod
    def list(cls) -> list[str]:
        return list(cls._collectors.keys())
```

### 4.2 公司报告采集 (核心数据源)

公司报告（年报、招股说明书等）是最重要的基本面信息来源，支持两种获取方式：

#### 4.2.1 报告采集器基类

```python
# collectors/reports/base.py
from abc import ABC, abstractmethod
from typing import Optional, List, Dict
from pathlib import Path


class ReportCollector(ABC):
    """公司报告采集器基类

    支持两种报告来源：
    1. PDF 文件：从公告平台下载，使用 pdfplumber 提取
    2. 网页版：从新浪财经等平台获取 HTML 内容
    """

    @abstractmethod
    def get_report_list(self, symbol: str,
                        report_type: str = "annual") -> List[Dict]:
        """获取报告列表

        Args:
            symbol: 股票代码
            report_type: 报告类型 (annual/semiannual/prospectus)

        Returns:
            [{"year": 2024, "title": "...", "url": "...", "format": "pdf|html"}]
        """
        pass

    @abstractmethod
    def fetch_report(self, report_info: Dict) -> "ReportDocument":
        """获取单份报告

        Args:
            report_info: 报告信息（来自 get_report_list）

        Returns:
            ReportDocument 对象
        """
        pass

    @abstractmethod
    def extract_tables(self, doc: "ReportDocument",
                       keywords: List[str]) -> List[Dict]:
        """从报告中提取表格

        Args:
            doc: 报告文档
            keywords: 表格关键词

        Returns:
            [{"headers": [...], "rows": [...], "title": "..."}]
        """
        pass

    @abstractmethod
    def extract_text(self, doc: "ReportDocument",
                     section: str = None) -> str:
        """从报告中提取文本

        Args:
            doc: 报告文档
            section: 章节名称（如 "MD&A"）

        Returns:
            文本内容
        """
        pass
```

#### 4.2.2 PDF 报告提取器

```python
# collectors/reports/pdf_extractor.py
import pdfplumber
from typing import Optional, List, Dict


class PDFReportExtractor:
    """PDF 报告提取器

    使用 pdfplumber 从 PDF 中提取：
    - 财务报表（利润表、资产负债表、现金流量表）
    - 业务数据表格（分产品、分地区、分行业）
    - 文本内容（MD&A 章节）

    特性：
    - 跨页表格自动合并
    - 多行表头检测与合并
    - 子表格自动拆分
    """

    def __init__(self, pdf_path: str):
        self.pdf_path = pdf_path
        self._pdf = None

    def __enter__(self):
        self._pdf = pdfplumber.open(self.pdf_path)
        return self

    def __exit__(self, *args):
        if self._pdf:
            self._pdf.close()

    def find_pages(self, keywords: List[str],
                   match_all: bool = True) -> List[int]:
        """搜索包含关键词的页面"""
        pass

    def extract_tables(self, pages: List[int] = None,
                       merge_across_pages: bool = True) -> List[Dict]:
        """提取表格"""
        pass

    def extract_financial_statements(self) -> Dict:
        """提取三大财务报表

        Returns:
            {
                "income": DataFrame,
                "balance": DataFrame,
                "cash_flow": DataFrame
            }
        """
        pass

    def extract_mdna(self) -> Dict:
        """提取 MD&A 章节"""
        pass
```

#### 4.2.3 网页版报告提取器

```python
# collectors/reports/mdna_extractor.py
import requests
from bs4 import BeautifulSoup


class WebReportExtractor:
    """网页版报告提取器（新浪财经）

    从新浪财经年报网页版提取：
    - MD&A 章节（结构化 JSON）
    - 产品产销数据
    - 业务分析表格
    """

    DETAIL_URL = 'https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php'

    def __init__(self, use_cache: bool = True):
        self.use_cache = use_cache
        self.cache_dir = Path('.cache/sina')
        if use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    def fetch_page(self, ann_id: str) -> str:
        """获取年报详情页 HTML"""
        pass

    def extract_mdna(self, ann_id: str) -> Dict:
        """提取 MD&A 章节

        Returns:
            {
                "行业概况": "...",
                "主营业务介绍": "...",
                "核心竞争力": "...",
                "经营情况": {...},
                "风险因素": [...]
            }
        """
        pass

    def extract_tables(self, ann_id: str) -> List[Dict]:
        """提取业务数据表格"""
        pass
```

#### 4.2.4 报告文档模型

```python
# models/report.py
from dataclasses import dataclass, field
from typing import Optional, List, Dict
from pathlib import Path
import pandas as pd


@dataclass
class ReportDocument:
    """报告文档模型"""

    symbol: str                    # 股票代码
    year: int                      # 报告年份
    title: str                     # 报告标题
    report_type: str               # 报告类型 (annual/semiannual/prospectus)
    source: str                    # 来源 (sina/juchao/other)
    format: str                    # 格式 (pdf/html)
    file_path: Optional[Path] = None  # 本地文件路径
    url: Optional[str] = None      # 原始 URL
    metadata: Dict = field(default_factory=dict)  # 元数据

    def is_local(self) -> bool:
        """是否已下载到本地"""
        return self.file_path is not None and self.file_path.exists()

    def get_extractor(self):
        """获取对应的提取器"""
        if self.format == "pdf":
            return PDFReportExtractor(str(self.file_path))
        elif self.format == "html":
            return WebReportExtractor()
        else:
            raise ValueError(f"不支持的格式: {self.format}")


@dataclass
class ExtractedReport:
    """提取后的报告数据"""

    symbol: str
    year: int
    report_type: str

    # 财务报表
    financial_statements: Dict[str, pd.DataFrame] = field(default_factory=dict)

    # MD&A 章节
    mdna: Dict[str, str] = field(default_factory=dict)

    # 业务数据表格
    business_tables: List[Dict] = field(default_factory=list)

    # 产品产销数据
    product_data: Dict = field(default_factory=dict)

    # 原始文本（用于全文搜索）
    raw_text: str = ""

    def get_section(self, name: str) -> Optional[str]:
        """获取指定章节"""
        return self.mdna.get(name)

    def search_tables(self, keywords: List[str]) -> List[Dict]:
        """搜索包含关键词的表格"""
        pass
```

### 4.3 数据存储层 (Storage)

#### 4.3.1 存储分层

| 层级 | 路径 | 内容 | 更新策略 |
|------|------|------|----------|
| **原始数据** | `data/raw/{companies,industries}/` | API 原始返回、PDF 文件、HTML 缓存 | 首次获取后缓存，支持过期重刷 |
| **中间数据** | `data/processed/{companies,industries}/` | 清洗后的结构化数据、提取的表格 | 原始数据更新后重新生成 |
| **报告数据** | `data/reports/{companies,industries}/` | 生成的报告文件 | 按需生成，可配置保留策略 |

#### 4.3.2 存储抽象

```python
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional


class DataStore(ABC):
    """数据存储抽象基类"""

    @abstractmethod
    def save(self, key: str, data: dict, metadata: dict = None) -> Path:
        """保存数据"""
        pass

    @abstractmethod
    def load(self, key: str) -> Optional[dict]:
        """加载数据"""
        pass

    @abstractmethod
    def exists(self, key: str) -> bool:
        """检查数据是否存在"""
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除数据"""
        pass

    @abstractmethod
    def list(self, pattern: str = "*") -> list[str]:
        """列出数据键"""
        pass
```

#### 4.3.3 存储管理器

```python
# storage/manager.py
from pathlib import Path


class StorageManager:
    """存储管理器

    统一管理三层存储：
    - raw: 原始数据
    - processed: 中间数据
    - reports: 报告数据
    """

    def __init__(self, base_dir: str = "data"):
        self.base_dir = Path(base_dir)
        self.raw = FileStore(self.base_dir / "raw")
        self.processed = FileStore(self.base_dir / "processed")
        self.reports = FileStore(self.base_dir / "reports")

    def get_company_path(self, symbol: str, layer: str = "raw") -> Path:
        """获取公司数据存储路径"""
        base = self.base_dir / layer / "companies" / symbol
        base.mkdir(parents=True, exist_ok=True)
        return base

    def get_industry_path(self, industry: str, layer: str = "raw") -> Path:
        """获取行业数据存储路径"""
        base = self.base_dir / layer / "industries" / industry
        base.mkdir(parents=True, exist_ok=True)
        return base

    def get_report_path(self, symbol: str, year: int,
                        report_type: str = "annual") -> Path:
        """获取报告存储路径"""
        base = self.get_company_path(symbol, "raw") / "reports"
        base.mkdir(parents=True, exist_ok=True)
        return base / f"{year}_{report_type}.pdf"
```

### 4.4 数据处理层 (Processing)

#### 4.4.1 处理流水线

```python
# processing/pipeline.py
from typing import Callable, List


class ProcessingPipeline:
    """数据处理流水线"""

    def __init__(self):
        self.steps: List[Callable] = []

    def add_step(self, step: Callable) -> "ProcessingPipeline":
        self.steps.append(step)
        return self

    def run(self, data: dict) -> dict:
        for step in self.steps:
            data = step(data)
        return data
```

#### 4.4.2 标准处理步骤

```python
# processing/steps.py

def clean_null_values(data: dict) -> dict:
    """清洗空值"""
    pass

def normalize_units(data: dict) -> dict:
    """统一单位"""
    pass

def calculate_derived_fields(data: dict) -> dict:
    """计算派生指标"""
    pass

def validate_data_integrity(data: dict) -> dict:
    """验证数据完整性"""
    pass
```

### 4.5 分析引擎层 (Analysis)

#### 4.5.1 分析器基类

```python
# analysis/base.py
from abc import ABC, abstractmethod
from typing import Dict, Any


class Analyzer(ABC):
    """分析器抽象基类"""

    @abstractmethod
    def analyze(self, data: dict, **kwargs) -> dict:
        """执行分析"""
        pass

    @abstractmethod
    def get_summary(self, result: dict) -> str:
        """获取分析摘要"""
        pass
```

#### 4.5.2 指标计算

```python
# analysis/indicators.py

class IndicatorAnalyzer(Analyzer):
    """财务指标分析器"""

    def __init__(self, config: dict = None):
        self.config = config or {}

    def analyze(self, data: dict, indicators: list[str] = None) -> dict:
        """计算指定指标

        Args:
            data: 财务数据
            indicators: 指标列表，None 则计算全部

        Returns:
            {指标名: {年份: 值}}
        """
        pass

    def get_summary(self, result: dict) -> str:
        pass
```

#### 4.5.3 趋势分析

```python
# analysis/trends.py

class TrendAnalyzer(Analyzer):
    """趋势分析器"""

    def analyze(self, data: dict, periods: int = 5) -> dict:
        """分析趋势

        Args:
            data: 时间序列数据
            periods: 分析周期数

        Returns:
            {
                "trend": "上升/下降/平稳",
                "growth_rate": 年均增长率,
                "volatility": 波动率,
                "peaks": [峰值年份],
                "troughs": [谷值年份]
            }
        """
        pass
```

#### 4.5.4 对比分析

```python
# analysis/comparison.py

class ComparisonAnalyzer(Analyzer):
    """对比分析器"""

    def compare_companies(self, data_map: dict[str, dict]) -> dict:
        """多公司对比

        Args:
            data_map: {公司代码: 财务数据}

        Returns:
            {
                "rankings": {指标: [(公司, 值, 排名)]},
                "gaps": {指标: {公司: 与最佳差距}},
                "similarities": [(公司A, 公司B, 相似度)]
            }
        """
        pass
```

### 4.6 报告生成层 (Reports)

#### 4.6.1 报告生成器基类

```python
# reports/base.py
from abc import ABC, abstractmethod
from typing import Dict, Any


class ReportGenerator(ABC):
    """报告生成器抽象基类"""

    def __init__(self, template: str = None, config: dict = None):
        self.template = template
        self.config = config or {}

    @abstractmethod
    def generate(self, data: dict, output_path: str = None) -> str:
        """生成报告

        Args:
            data: 分析结果数据
            output_path: 输出路径

        Returns:
            报告文件路径
        """
        pass
```

#### 4.6.2 报告模板配置

```yaml
# config/templates/company_quick.yaml
# 快速概览模板

name: "公司快速概览"
description: "5分钟了解公司基本面"
sections:
  - id: "overview"
    name: "公司概况"
    required: true
    fields:
      - "symbol"
      - "name"
      - "industry"
      - "market_cap"

  - id: "financial_summary"
    name: "财务摘要"
    required: true
    indicators:
      - "revenue"
      - "net_profit"
      - "gross_margin"
      - "roe"
    periods: 3

  - id: "key_highlights"
    name: "关键发现"
    required: true
    auto_generate: true

output:
  formats: ["markdown", "excel"]
  default_format: "markdown"
```

```yaml
# config/templates/company_deep.yaml
# 深度分析模板

name: "公司深度分析"
description: "全面深入的公司财务分析"
sections:
  - id: "overview"
    name: "公司概况"
    required: true

  - id: "financial_analysis"
    name: "财务分析"
    required: true
    subsections:
      - "profitability"
      - "solvency"
      - "operation"
      - "growth"
      - "cashflow"

  - id: "business_analysis"
    name: "业务分析"
    required: true
    sources: ["sina_mdna", "report_pdf"]

  - id: "industry_position"
    name: "行业地位"
    required: true
    sources: ["peers"]

  - id: "risk_assessment"
    name: "风险评估"
    required: true
    auto_generate: true

  - id: "valuation"
    name: "估值分析"
    required: false

output:
  formats: ["markdown", "pdf", "docx", "excel"]
  default_format: "markdown"
```

#### 4.6.3 格式输出

```python
# reports/formats/markdown.py

class MarkdownFormatter:
    """Markdown 格式输出"""

    def format_table(self, headers: list, rows: list) -> str:
        pass

    def format_section(self, title: str, content: str) -> str:
        pass


# reports/formats/excel.py

class ExcelFormatter:
    """Excel 格式输出"""

    def create_workbook(self) -> "Workbook":
        pass

    def add_sheet(self, name: str, data: dict) -> None:
        pass

    def save(self, path: str) -> str:
        pass
```

### 4.7 数据接口层 (API)

#### 4.7.1 公司数据接口

```python
# api/company.py
from typing import Optional, Dict, Any


class CompanyAPI:
    """公司数据 API

    为 Claude Code Skills 提供统一的数据查询接口。
    """

    def __init__(self):
        self.storage = StorageManager()
        self.collectors = CollectorRegistry()

    def get_financial_data(self, symbol: str, years: int = 5,
                          force_refresh: bool = False) -> Dict:
        """获取公司财务数据

        Args:
            symbol: 股票代码
            years: 年数
            force_refresh: 强制刷新缓存

        Returns:
            结构化财务数据
        """
        pass

    def get_report_data(self, symbol: str, year: int = None,
                         report_type: str = "annual") -> Dict:
        """获取公司报告数据

        优先从本地缓存获取，不存在则下载并提取。

        Args:
            symbol: 股票代码
            year: 报告年份，None 则获取最新
            report_type: 报告类型 (annual/semiannual/prospectus)

        Returns:
            ExtractedReport 数据
        """
        pass

    def get_indicators(self, symbol: str,
                      indicator_type: str = "all") -> Dict:
        """获取财务指标

        Args:
            symbol: 股票代码
            indicator_type: 指标类型 (all/profitability/solvency/...)

        Returns:
            指标数据
        """
        pass

    def get_business_info(self, symbol: str) -> Dict:
        """获取业务信息（MD&A）"""
        pass

    def get_peers(self, symbol: str, top_n: int = 5) -> list[Dict]:
        """获取可比公司"""
        pass

    def get_dividend(self, symbol: str, years: int = 5) -> list[Dict]:
        """获取分红数据"""
        pass
```

#### 4.7.2 行业数据接口

```python
# api/industry.py

class IndustryAPI:
    """行业数据 API"""

    def get_industry_list(self) -> list[str]:
        """获取行业列表"""
        pass

    def get_industry_companies(self, industry: str) -> list[Dict]:
        """获取行业公司列表"""
        pass

    def get_industry_metrics(self, industry: str) -> Dict:
        """获取行业指标"""
        pass

    def compare_companies(self, symbols: list[str],
                          metrics: list[str] = None) -> Dict:
        """对比多家公司"""
        pass
```

### 4.8 Skills 层

#### 4.8.1 Skill 定义

```yaml
# skills/company_analysis/skill.yaml

name: "公司财务分析"
description: "获取并分析指定公司的财务数据，生成分析报告"
version: "1.0.0"

inputs:
  - name: "symbol"
    description: "股票代码，如 600585"
    required: true

  - name: "analysis_type"
    description: "分析类型: quick/deep/custom"
    required: false
    default: "quick"

  - name: "years"
    description: "分析年数"
    required: false
    default: 5

  - name: "output_format"
    description: "输出格式: md/pdf/docx/xlsx"
    required: false
    default: "md"

steps:
  - name: "fetch_data"
    description: "获取公司财务数据"
    action: "api.company.get_financial_data"

  - name: "fetch_report"
    description: "获取公司报告（PDF/网页）"
    action: "api.company.get_report_data"

  - name: "analyze"
    description: "执行分析"
    action: "analysis.run"

  - name: "generate_report"
    description: "生成报告"
    action: "reports.generate"

outputs:
  - name: "report_path"
    description: "报告文件路径"
```

#### 4.8.2 Skill Prompt 模板

```
# skills/company_analysis/prompts/analysis.txt

你是一位资深的财务分析师。请根据以下公司财务数据和报告内容，进行分析并生成报告。

## 公司信息
- 股票代码: {{symbol}}
- 公司名称: {{name}}
- 所属行业: {{industry}}

## 财务数据
{{financial_data}}

## 报告摘要
{{report_summary}}

## 分析要求
1. 分析公司的盈利能力、偿债能力、运营能力和成长能力
2. 识别关键趋势和变化
3. 评估财务健康度
4. 结合报告内容分析业务前景
5. 给出综合评价

## 输出格式
请使用中文，以结构化的方式输出分析结果。
```

---

## 5. 数据流

### 5.1 公司分析数据流

```
用户输入 (股票代码)
    │
    ▼
┌─────────────────────────────────────────┐
│ 1. 数据采集                            │
│    - 检查缓存是否存在且未过期          │
│    - 若不存在/过期，调用采集器获取     │
│    - 保存到原始数据层                   │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ 2. 报告数据获取（核心）                │
│    - 检查本地是否有 PDF/缓存           │
│    - 若无，从新浪财经下载              │
│    - 提取财务报表、MD&A、业务数据      │
│    - 保存提取结果到中间数据层          │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ 3. 数据处理                            │
│    - 读取原始数据                       │
│    - 清洗、转换、计算派生指标          │
│    - 保存到中间数据层                   │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ 4. 分析计算                            │
│    - 计算财务指标                       │
│    - 趋势分析                           │
│    - 同行对比（如需要）                 │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ 5. 报告生成                            │
│    - 根据模板组装报告                   │
│    - 输出指定格式                       │
│    - 保存到报告数据层                   │
└─────────────────────────────────────────┘
    │
    ▼
输出报告文件
```

### 5.2 行业分析数据流

```
用户输入 (行业名称)
    │
    ▼
┌─────────────────────────────────────────┐
│ 1. 获取行业公司列表                    │
│    - 从配置或数据库获取                │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ 2. 批量采集数据                        │
│    - 并行采集各公司数据                 │
│    - 统一存储到原始数据层               │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ 3. 聚合分析                            │
│    - 行业指标统计                       │
│    - 公司排名                           │
│    - 趋势对比                           │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ 4. 生成行业报告                        │
│    - 行业概况                           │
│    - 公司对比                           │
│    - 趋势分析                           │
└─────────────────────────────────────────┘
    │
    ▼
输出行业报告
```

---

## 6. 配置设计

### 6.1 行业配置

```yaml
# config/indicators/general.yaml
# 一般行业指标配置

metadata:
  org_type: 1
  name: "一般行业"
  description: "适用于大多数非金融类公司"

categories:
  profitability:
    name: "盈利能力"
    indicators:
      - field: gross_selling_rate
        name: "毛利率"
        unit: "%"
        description: "(营业收入-营业成本)/营业收入"
        thresholds: [30, 20, 10]
        labels: ["优秀", "良好", "一般", "较差"]

      - field: net_selling_rate
        name: "净利率"
        unit: "%"
        description: "净利润/营业收入"
        thresholds: [15, 10, 5]
        labels: ["优秀", "良好", "一般", "较差"]

      - field: roe
        name: "ROE"
        unit: "%"
        description: "净资产收益率"
        thresholds: [15, 10, 5]
        labels: ["优秀", "良好", "一般", "较差"]

  solvency:
    name: "偿债能力"
    indicators:
      - field: debt_asset_rate
        name: "资产负债率"
        unit: "%"
        description: "总负债/总资产"
        thresholds: [40, 60, 80]
        labels: ["稳健", "适中", "偏高", "高风险"]

  growth:
    name: "成长能力"
    indicators:
      - field: operating_income_yoy
        name: "营收增长率"
        unit: "%"
        description: "营业收入同比增长率"
        thresholds: [20, 10, 0]
        labels: ["高增长", "增长", "平稳", "下滑"]
```

### 6.2 报告模板配置

```yaml
# config/templates/company_quick.yaml

name: "公司快速概览"
description: "5分钟了解公司基本面"
version: "1.0"

sections:
  - id: overview
    name: "公司概况"
    required: true
    fields:
      - symbol
      - name
      - industry
      - market_cap

  - id: financial_summary
    name: "财务摘要"
    required: true
    indicators:
      - revenue
      - net_profit
      - gross_margin
      - roe
    periods: 3

  - id: key_highlights
    name: "关键发现"
    required: true
    auto_generate: true

output:
  formats: [markdown, excel]
  default_format: markdown
```

---

## 7. 扩展性设计

### 7.1 新增数据源

```python
# 1. 继承 DataCollector 基类
class NewDataCollector(DataCollector):
    name = "new_source"
    source_type = "financial"

    def fetch(self, symbol: str, **kwargs):
        # 实现数据获取逻辑
        pass

    def validate(self, data: dict) -> bool:
        # 实现数据验证逻辑
        pass

# 2. 注册到采集器注册表
from collectors.registry import CollectorRegistry

CollectorRegistry.register("new_source", NewDataCollector)

# 3. 在配置中启用
# config/settings.yaml
collectors:
  enabled:
    - xueqiu
    - eastmoney
    - sina
    - new_source  # 新增
```

### 7.2 新增分析维度

```python
# 1. 继承 Analyzer 基类
class NewAnalyzer(Analyzer):
    def analyze(self, data: dict, **kwargs) -> dict:
        # 实现分析逻辑
        pass

    def get_summary(self, result: dict) -> str:
        # 实现摘要生成
        pass

# 2. 在报告模板中引用
# config/templates/company_deep.yaml
sections:
  - id: new_analysis
    name: "新增分析维度"
    analyzer: "NewAnalyzer"
```

### 7.3 新增报告格式

```python
# 1. 继承 ReportGenerator 基类
class NewFormatGenerator(ReportGenerator):
    def generate(self, data: dict, output_path: str = None) -> str:
        # 实现格式转换逻辑
        pass

# 2. 注册到格式注册表
from reports.formats import FormatRegistry

FormatRegistry.register("new_format", NewFormatGenerator)
```

---

## 8. CLI 设计

```bash
# 公司分析
xueqiu analyze company 600585 --type deep --years 5 --format md

# 行业分析
xueqiu analyze industry 水泥 --companies 600585,600801,000401 --format xlsx

# 数据管理
xueqiu data fetch 600585 --source xueqiu,eastmoney
xueqiu data list 600585
xueqiu data clean 600585

# 报告管理
xueqiu report list
xueqiu report generate 600585 --template deep
xueqiu report export 600585 --format pdf
```

---

## 9. 实施计划

> 详细任务分解和排期参见 [PLAN.md](./PLAN.md)

### 阶段划分

| 阶段 | 名称 | 周期 | 目标 |
|------|------|------|------|
| Phase 1 | 基础架构 | 2-3 周 | 建立模块化架构，迁移现有代码 |
| Phase 2 | 公司报告模块 | 2-3 周 | 完善 PDF/网页报告提取 |
| Phase 3 | 数据处理与分析 | 2-3 周 | 实现数据处理流水线和分析引擎 |
| Phase 4 | 报告生成 | 2 周 | 实现多格式报告生成和模板系统 |
| Phase 5 | Skills 集成 | 1-2 周 | 实现 Claude Code Skills |
| Phase 6 | 扩展与优化 | 持续 | 新增数据源、分析维度、性能优化 |

### 验收标准

> 分阶段验收标准参见 [PLAN.md](./PLAN.md) 各阶段章节。
> 总体验收标准如下：

| 维度 | 标准 | 验证方法 |
|------|------|----------|
| **功能完整性** | 所有 SPEC 中定义的功能已实现 | 功能测试通过 |
| **代码质量** | 测试覆盖率 > 80%，无严重 bug | pytest + coverage |
| **文档完整性** | 所有公共 API 有 docstring | 人工检查 |
| **性能达标** | 单次数据请求 < 3秒，报告生成 < 10秒 | 性能测试 |
| **兼容性** | Python 3.9+，Windows/Linux | CI 测试 |

### 质量门禁

#### 代码提交前
- [ ] 代码通过所有测试 (`pytest`)
- [ ] 新增代码有测试覆盖 (coverage > 80%)
- [ ] 代码符合 PEP8 规范
- [ ] 公共 API 有 docstring
- [ ] 类型注解覆盖率 > 80%

#### 阶段完成前
- [ ] 所有 P0 任务完成
- [ ] 验收标准全部通过
- [ ] HISTORY.md 已记录
- [ ] NEXT_PLAN.md 已更新


---

## 10. 附录

### 10.1 术语表

| 术语 | 说明 |
|------|------|
| **org_type** | 公司组织类型，决定行业分类和指标配置 |
| **MD&A** | 管理层讨论与分析 (Management Discussion and Analysis) |
| **Skill** | Claude Code 的技能单元，可通过命令调用 |
| **Raw Data** | 从数据源获取的原始数据，未经处理 |
| **Processed Data** | 经过清洗、转换后的结构化数据 |
| **Report Data** | 生成的报告文件 |
| **PDF Extractor** | PDF 文档内容提取器 |
| **Web Extractor** | 网页版报告内容提取器 |

### 10.2 参考文档

- [Claude Code Skills 文档](https://docs.anthropic.com/claude-code/skills)
- [雪球网 API](https://xueqiu.com)
- [东方财富 API](https://emweb.securities.eastmoney.com)
- [新浪财经 API](https://finance.sina.com.cn)
- [pdfplumber 文档](https://github.com/jsvine/pdfplumber)

### 10.3 现有模块迁移清单

| 现有文件 | 新位置 | 说明 |
|----------|--------|------|
| `xueqiu_finance/client.py` | `collectors/xueqiu.py` | 雪球网采集器 |
| `xueqiu_finance/eastmoney/` | `collectors/eastmoney/` | 东方财富采集器 |
| `xueqiu_finance/sina_bulletin.py` | `collectors/reports/sina_bulletin.py` | 新浪财经公告获取 |
| `xueqiu_finance/sina_extractor.py` | `collectors/reports/web_extractor.py` | 新浪财经数据提取 |
| `xueqiu_finance/pdf_extractor.py` | `collectors/reports/pdf_extractor.py` | PDF 表格提取 |
| `xueqiu_finance/mdna_extractor.py` | `collectors/reports/mdna_extractor.py` | MD&A 章节提取 |
| `xueqiu_finance/indicators/` | `analysis/indicators/` | 指标计算 |
| `xueqiu_finance/report/` | `reports/` | 报告生成 |
| `xueqiu_finance/models.py` | `models/financial.py` | 财务数据模型 |
| `xueqiu_finance/mappings.py` | `config/mappings/` | 字段映射配置 |
| `xueqiu_finance/config.py` | `config/` | 全局配置 |
