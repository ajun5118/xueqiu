# 分册 02：数据存储层

> 对应目录：`xueqiu_finance/storage/`
> 最后更新：2026-07-15

---

## 1. 架构概览

```
storage/
├── base.py          # DataStore 抽象基类 + StorageError
├── file_store.py    # FileStore（JSON/CSV/Parquet）
└── manager.py       # StorageManager（三层存储协调）
```

---

## 2. 存储分层

| 层级 | 目录 | 内容 | 更新策略 |
|------|------|------|----------|
| **原始数据** (raw) | `data/raw/` | API 返回、PDF 文件、HTML 缓存 | 首次获取后缓存，支持过期重刷 |
| **中间数据** (intermediate) | `data/intermediate/` | 清洗后结构化数据、MD&A提取结果、MinerU缓存 | 原始数据更新后重新生成 |
| **报告数据** (reports) | `data/reports/` | 生成的报告文件 | 按需生成 |

报告层按 `{symbol}/` 组织，raw 和 intermediate 层按业务逻辑细分目录。

---

## 3. 核心接口

### 3.1 DataStore（存储基类）

**文件**：`storage/base.py`

```python
class DataStore(ABC):
    store_name: str = ""    # 存储名称标识
    store_type: str = ""    # 存储类型标识 (file/db/cache 等)

    @abstractmethod
    def save(self, key: str, data: dict, metadata: dict = None,
             fmt: Optional[str] = None) -> Path: ...
    @abstractmethod
    def load(self, key: str) -> Optional[dict]: ...
    @abstractmethod
    def exists(self, key: str) -> bool: ...
    @abstractmethod
    def delete(self, key: str) -> bool: ...
    @abstractmethod
    def list(self, pattern: str = "*") -> List[str]: ...

    def get_info(self) -> Dict[str, Any]: ...
```

**异常类**：`StorageError(Exception)` — 存储操作失败时抛出

**约定**：
- `delete` 返回 `True`（删除成功）/ `False`（数据不存在）/ 抛 `StorageError`（操作失败）
- `load` 返回 `None` 表示数据不存在
- `save` 返回存储路径 `Path`

### 3.2 FileStore（文件系统存储）

**文件**：`storage/file_store.py`（596行）
**继承**：`DataStore`
**store_name**：`"file_store"` / **store_type**：`"file"`

**支持格式**：
- JSON（默认）— 通用字典数据
- CSV — 表格数据
- Parquet（可选）— 大型数据集

**额外方法**：
```python
def get_meta(self, key: str) -> Optional[dict]: ...    # 获取元数据
def get_format(self, key: str) -> Optional[str]: ...   # 获取存储格式
def get_path(self, key: str) -> Optional[Path]: ...    # 获取文件路径
def clear(self): ...                                    # 清空存储
def get_size(self, key: str) -> int: ...               # 获取数据大小
def get_disk_usage(self) -> Dict[str, int]: ...        # 磁盘使用统计
```

**安全性**：`_validate_key()` 禁止路径遍历（`/`、`\\`、`..`）。

**原子性**：元数据保存使用临时文件 + `os.replace` 原子替换。

**元数据管理**：保存时自动记录 `created_at` 和 `updated_at`，更新时保留首次 `created_at`。

### 3.3 StorageManager（存储管理器）

**文件**：`storage/manager.py`（448行）

```python
class StorageManager:
    def __init__(self, base_dir: str = None): ...
    # 三层存储实例
    raw: FileStore
    intermediate: FileStore         # 中间数据层
    processed: FileStore            # 已废弃，等同 intermediate（兼容别名）
    reports: FileStore

    # 路径生成
    def get_company_path(self, symbol: str, layer: str = "raw", create: bool = True) -> Path: ...
    def get_industry_path(self, industry: str, layer: str = "raw", create: bool = True) -> Path: ...
    def get_report_path(self, symbol: str, year: int, report_type: str = "annual", fmt: str = "pdf") -> Path: ...
    def get_source_path(self, symbol: str, source: str, layer: str = "raw", create: bool = True) -> Path: ...

    # 便捷方法
    def get_store(self, layer: str) -> FileStore: ...
    def get_layer_path(self, layer: str) -> Path: ...
    def list_companies(self, layer: str = "raw") -> List[str]: ...
    def list_industries(self, layer: str = "raw") -> List[str]: ...
    def get_info(self) -> Dict[str, Any]: ...
```

**参数校验**：symbol/industry/source 非空、layer 在 `{"raw", "intermediate", "reports"}` 中、year >= 1990、fmt 在 `{"pdf", "html"}` 中。

**延迟初始化**：`base_dir=None` 时从 `config.settings.get_data_dir()` 获取，避免循环依赖。

---

## 4. 目录结构

```
data/                           # 存储根目录（指向项目根 data/）
├── raw/                        # 原始数据层 — API 返回、PDF 原文、HTML 缓存
│   ├── pdfs/{symbol}/          # PDF 年报文件
│   ├── companies/{symbol}/     # API 原始响应（雪球/东方财富/新浪 HTML）
│   └── screenshots/            # PDF 截图（用于调试/对比）
├── intermediate/               # 中间数据层 — 清洗后结构化数据
│   ├── mdna/{symbol}/          # MD&A 提取结果及子章节
│   ├── mineru_cache/           # MinerU API 缓存
│   ├── mineru_output/          # MinerU 批量提取输出
│   └── financial/{symbol}/     # （预留）清洗后财务数据
├── reports/                    # 报告数据层
│   └── {symbol}/               # 公司分析报告（.md + .pdf）
├── test/                       # 测试文件
│   ├── compare_results/        # 提取对照测试结果
│   └── _debug/                 # 调试输出
└── _exports/                   # 临时导出（Excel 等）

---

## 5. 典型用法

```python
from xueqiu_finance.storage import StorageManager

# 初始化
mgr = StorageManager()

# 保存原始数据
path = mgr.raw.save("companies/600585/xueqiu/financial", data)

# 加载数据
data = mgr.raw.load("companies/600585/xueqiu/financial")

# 获取公司路径
company_dir = mgr.get_company_path("600585", layer="raw")

# 获取报告存储路径
report_path = mgr.get_report_path("600585", year=2024, fmt="pdf")
```

---

## 6. 与采集器集成

采集器可选注入 `StorageManager`：

```python
from xueqiu_finance.storage import StorageManager
from xueqiu_finance.collectors import XueqiuClient

mgr = StorageManager()
client = XueqiuClient(storage=mgr)  # 可选注入

data = client.fetch("600585")  # fetch() 自动持久化到 raw 层
```

存储失败不中断采集，仅记录警告日志。
