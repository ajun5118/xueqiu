# 分册 01：数据采集层

> 对应目录：`xueqiu_finance/collectors/`
> 最后更新：2026-06-23

---

## 1. 架构概览

```
collectors/
├── base.py              # DataCollector 抽象基类 + DataFetchError + RawData
├── registry.py          # CollectorRegistry 单例注册表
├── xueqiu.py            # XueqiuClient（雪球网）
├── sina.py              # SinaCollector（新浪财经）
├── eastmoney/           # EastMoneyClient（东方财富）
│   ├── client.py        # 主客户端
│   ├── models.py        # 数据模型
│   ├── field_maps.py    # 字段映射
│   ├── config.py        # API 配置
│   └── utils.py         # 工具函数
└── reports/             # 公司报告采集（详见 04-pdf-extraction.md）
    ├── base.py          # ReportCollector 基类
    ├── web_extractor.py # 新浪网页提取
    ├── mdna_extractor.py# MD&A 提取
    ├── pdf_extractor.py # PDF 提取
    ├── mineru_extractor.py # MinerU 云端提取
    ├── pdf_collector.py # PDF 报告下载
    ├── sina_collector.py# 新浪报告采集
    └── cache.py         # 报告缓存
```

---

## 2. 核心接口

### 2.1 DataCollector（采集器基类）

**文件**：`collectors/base.py`

```python
class DataCollector(ABC):
    name: str = ""           # 采集器名称（子类必须设置）
    source_type: str = ""    # 数据源类型（子类必须设置）

    @abstractmethod
    def fetch(self, symbol: str, **kwargs) -> RawData:
        """获取单只股票数据"""

    @abstractmethod
    def fetch_batch(self, symbols: list[str], **kwargs) -> Iterator[RawData]:
        """批量获取数据（生成器，单条失败跳过）"""

    @abstractmethod
    def validate(self, data: RawData) -> bool:
        """验证数据完整性"""

    def fetch_with_validate(self, symbol: str, **kwargs) -> Optional[RawData]:
        """获取并自动验证（组合方法）"""

    def get_info(self) -> Dict[str, Any]:
        """获取采集器元信息"""
```

**类型别名**：`RawData = Union[pd.DataFrame, Dict[str, Any]]`

**异常类**：`DataFetchError(Exception)` — 数据获取失败时抛出

**约束**：`__init__` 校验 `name` 和 `source_type` 非空。

### 2.2 CollectorRegistry（注册表）

**文件**：`collectors/registry.py`

单例模式，线程安全（`threading.Lock`）。

```python
class CollectorRegistry:
    @classmethod
    def register(cls, name: str, collector_class: Type[DataCollector]): ...
    @classmethod
    def get(cls, name: str) -> Optional[Type[DataCollector]]: ...
    @classmethod
    def list(cls) -> Tuple[str, ...]: ...
    @classmethod
    def unregister(cls, name: str) -> bool: ...
    @classmethod
    def clear(cls): ...
    @classmethod
    def create(cls, name: str, **kwargs) -> Optional[DataCollector]: ...
    @classmethod
    def items(cls) -> Iterator[Tuple[str, Type[DataCollector]]]: ...
    @classmethod
    def _reset(cls): ...  # 仅供测试使用
```

**自动注册**：各采集器模块在 `__init__.py` 中调用 `CollectorRegistry.register()`。

### 2.3 ReportCollector（报告采集器基类）

**文件**：`collectors/reports/base.py`

```python
class ReportCollector(ABC):
    name: str = ""  # 采集器名称（子类必须设置）

    @abstractmethod
    def get_report_list(self, symbol: str, report_type: str = "annual") -> List[Dict]: ...
    @abstractmethod
    def fetch_report(self, report_info: Dict) -> ReportDocument: ...
    @abstractmethod
    def extract_tables(self, doc: ReportDocument, keywords: List[str]) -> List[Dict]: ...
    @abstractmethod
    def extract_text(self, doc: ReportDocument, section: str = None) -> str: ...
```

---

## 3. 各采集器说明

### 3.1 XueqiuClient（雪球网）

**文件**：`collectors/xueqiu.py`（366行）
**注册名**：`"xueqiu"`
**source_type**：`"financial"`

**核心能力**：
- `fetch(symbol, data_type="all")` — 获取财务数据（利润表/资产负债表/现金流量表/财务指标/业务数据）
- `fetch_financial(symbol, years)` — 向后兼容方法，返回 `FinancialData` 对象
- `fetch_all(symbol, years)` — 向后兼容方法
- `reset_cookie()` — 重置 Cookie 缓存

**数据格式**：`data_type` 参数控制返回类型，`"all"` 返回全部，其他返回单类。

### 3.2 EastMoneyClient（东方财富）

**文件**：`collectors/eastmoney/client.py`（880行）
**注册名**：`"eastmoney"`
**source_type**：`"financial"`

**核心能力**：
- `fetch(symbol, data_type="financial")` — 多类型数据获取
- 向后兼容方法：`fetch_financial`, `fetch_indicators`, `fetch_quote`, `fetch_kline`, `fetch_shareholders`, `fetch_dividend`, `fetch_income_ratio`, `fetch_dupont`
- 行业方法：`fetch_industry_list`, `fetch_industry_stocks`, `fetch_quotes_batch`

**数据类型**：financial / indicators / quote / kline / shareholders / dividend / income_ratio / dupont

**数据模型**（`collectors/eastmoney/models.py`）：
- `FinancialReport`, `IndicatorData`, `ShareholderData`, `DividendData`, `KlineData`, `QuoteData`
- 均有 `to_dict()` / `from_dict()` 序列化方法

### 3.3 SinaCollector（新浪财经）

**文件**：`collectors/sina.py`（491行）
**注册名**：`"sina"`
**source_type**：`"report"`

**核心能力**：
- `fetch(symbol, data_type="all")` — 支持 5 种数据类型：all / mdna / product / bulletin / pdf
- 内部组合 `SinaBulletinFetcher` + `SinaReportAnalyzer` + `MDnAExtractor`（懒加载）
- 向后兼容方法：`get_announcement_list`, `fetch_page`, `extract_mdna`, `extract_product`

**可选存储**：构造时注入 `StorageManager`，`fetch()` 自动持久化，存储失败不中断采集。

---

## 4. 报告采集子模块

报告采集是独立的子模块，详细规格见 [04-pdf-extraction.md](04-pdf-extraction.md)。

| 类 | 文件 | 职责 |
|---|------|------|
| `ReportCollector` | `reports/base.py` | 报告采集器基类 |
| `SinaReportCollector` | `reports/sina_collector.py` | 新浪财经报告采集 |
| `PdfReportCollector` | `reports/pdf_collector.py` | PDF 报告下载和提取 |
| `SinaBulletinFetcher` | `reports/web_extractor.py` | 新浪公告获取（同步+异步） |
| `SinaReportAnalyzer` | `reports/web_extractor.py` | 新浪公告数据分析 |
| `MDnAExtractor` | `reports/mdna_extractor.py` | MD&A 章节提取 |
| `AnnualReportExtractor` | `reports/pdf_extractor.py` | PDF 表格提取 |
| `MinerUExtractor` | `reports/mineru_extractor.py` | MinerU 云端提取 |
| `ReportCache` | `reports/cache.py` | 报告提取结果缓存 |

---

## 5. 扩展新数据源

1. 继承 `DataCollector`，设置 `name` 和 `source_type`
2. 实现 `fetch`、`fetch_batch`、`validate` 三个抽象方法
3. 在模块 `__init__.py` 中调用 `CollectorRegistry.register(name, CollectorClass)`
4. 更新本分册的采集器说明

**注意**：不建空壳架构，新数据源有实际需求时才添加。
