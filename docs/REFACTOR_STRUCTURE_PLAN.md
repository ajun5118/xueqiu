# 重构计划：信息采集层结构化

## Context

项目目标是"以报告生成为核心"，但信息采集层代码混到一起，不符合结构化、通用化设计。具体表现为：
- `pdf_extractor.py` 3127行God Class（10个职责）
- `collect_data.py` 904行混合（采集+PDF+校验+CLI）
- 5种缓存碎片化、双基类体系并行、配置双重维护
- 大量死代码和空壳模块占据项目空间

**用户要求**：按照项目目标重构，不需要的文件先放到备份文件夹。

---

## 阶段 0：备份死代码和空壳（零风险）

### 移到 `_archive/xueqiu_finance/` 的文件

| 文件/目录 | 原因 |
|-----------|------|
| `collectors/reports/base.py` | ReportCollector 从未被实例化 |
| `collectors/reports/pdf_collector.py` | PdfReportCollector 从未被实例化 |
| `collectors/reports/sina_collector.py` | SinaReportCollector 从未被实例化 |
| `collectors/reports/cache.py` | ReportCache 从未被使用 |
| `indicators/` 整目录 | 全是 analysis/ 的重导出+YAML副本，无代码直接import |
| `api/` 整目录 | 空壳 `__all__ = []` |
| `processing/` 整目录 | 空壳 |
| `utils/` 整目录 | 空壳 |
| `reports/formats/` 整目录 | 空壳 |
| `skills/` 整目录 | 3个空子目录 |
| `models/report.py` | ReportDocument/ExtractedReport 仅被上述死代码引用 |
| `mappings/` 目录 | 与 config/mappings/ 完全重复的4个JSON |
| `config/indicators/` | 空目录 |
| `config/templates/` | 空目录 |

### 同步修改的 __init__.py

1. **`collectors/reports/__init__.py`** — 移除 ReportCollector, SinaReportCollector, PdfReportCollector, ReportCache 的导入和导出
2. **`models/__init__.py`** — 移除 ReportDocument, ExtractedReport
3. **`xueqiu_finance/__init__.py`** — 移除死代码相关导出，精简 docstring（删除 api/processing/utils/skills 层描述）
4. **`collectors/__init__.py`** — 不变（未引用上述类）

### 验证

```bash
python -c "from xueqiu_finance.collectors.xueqiu import XueqiuClient; print('OK')"
python -c "from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor; print('OK')"
python -c "from xueqiu_finance.collectors.reports.web_extractor import SinaBulletinFetcher; print('OK')"
python -c "from xueqiu_finance.collectors.reports.mdna_extractor import MDnAExtractor; print('OK')"
python .claude/skills/company-report/scripts/collect_data.py --help
pytest tests/ -x
```

---

## 阶段 1：拆分 collect_data.py（低风险）

### 新建文件

| 文件 | 内容 | 估算行数 |
|------|------|----------|
| `xueqiu_finance/collectors/utils.py` | `normalize_symbol()`, `cache_path()`, `is_cache_valid()` | ~50 |
| `xueqiu_finance/collectors/financial.py` | `collect_financial_metrics()`, `collect_company_overview()`, `collect_dividend()`, `collect_peers()` | ~200 |
| `xueqiu_finance/collectors/business.py` | `collect_business_info()`, `extract_business_chapter()`, `collect_pdf_business_data()` | ~280 |
| `xueqiu_finance/collectors/validation.py` | `validate_data_quality()`, `KEY_SECTION_PATTERNS`, `_match_key_section()` | ~280 |

### 修改后的 collect_data.py

精简为 ~150 行的薄入口：
- CLI 参数解析
- 调度各模块采集函数
- 保存 raw_data.json
- 打印数据质量摘要

所有 `from xueqiu_finance.xxx import` 延迟导入改为模块级导入（拆到包内后不再需要延迟）。

### bug 修复

- `business.py` 顶部添加 `import logging; logger = logging.getLogger(__name__)`，修复 `extract_business_chapter()` 中 logger 未定义的 NameError

### 验证

```bash
python .claude/skills/company-report/scripts/collect_data.py 600585 --years 2 --skip-peers --cache-hours 0
python -c "import json; d=json.load(open('data/reports/sh600585/raw_data.json')); print(sorted(d.keys()))"
pytest tests/ -x
```

---

## 阶段 2：拆分 pdf_extractor.py（中风险）

### 拆分方案

将 `AnnualReportExtractor` 从 3127 行拆为门面+5个子模块：

| 新文件 | 职责 | 来源方法 | 估算行数 |
|--------|------|----------|----------|
| `pdf_extractor.py`（瘦身后） | 门面类：生命周期管理 + 委托调用 | `__init__`, `open`, `close`, `__enter__`, `__exit__`, `page_count` | ~200 |
| `pdf_toc.py` | TOC目录解析与章节定位 | `locate_chapter_pages`, `_find_toc_pages`, `_extract_toc_text`, `_parse_toc_entries`, `_detect_page_offset`, `_compute_chapter_ranges` | ~300 |
| `pdf_chapter_finder.py` | 章节页码查找 | `find_chapter`, `find_table_pages`, `find_table_pages_fast`, `find_pages_by_title`, `find_statement_pages`, `_validate_statement_page`, `_is_policy_page` | ~350 |
| `pdf_table_plumber.py` | pdfplumber表格提取+后处理 | `extract_tables`, `extract_tables_merged`, `extract_tables_smart`, `extract_financial_statement`, + 约20个表格后处理方法 | ~850 |
| `pdf_table_words.py` | word坐标法提取+后处理 | `extract_tables_by_words`, + 约20个word坐标法方法 | ~1400 |
| `pdf_table_parser.py` | TableDataParser 独立类 | `TableDataParser` 类 | ~140 |

### 向后兼容

- `from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor` 路径不变
- `AnnualReportExtractor` 所有公共方法签名不变
- 内部实现通过 `from .pdf_toc import ...` 等延迟委托到子模块
- `TableDataParser` 仍从 `pdf_extractor.py` 重导出

### 验证

```bash
python -c "from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor; print('OK')"
pytest tests/test_pdf_extractor.py -x
python .claude/skills/company-report/scripts/collect_data.py 600585 --years 2 --skip-peers
```

---

## 阶段 3：消除重复 + MinerU接入配置 + 缓存统一（低风险）

### 3a. MinerU Extractor 接入配置体系

当前 `mineru_extractor.py`（525行）结构清晰，**不需要拆分**，但存在两个问题：

**问题1：常量硬编码，YAML中的mineru配置是死代码**

当前状态：
- `pdf_extraction.yaml` 定义了 `engines.mineru` 配置（api_base, timeout, poll_interval等）
- `mineru_extractor.py` 完全不读 `PDFExtractionConfig`，用模块常量硬编码

修复：
- `MinerUExtractor.__init__()` 读取 `PDFExtractionConfig.get_engine_config('mineru')`
- 模块常量改为 `_DEFAULT_*` 作为代码内默认值，被配置覆盖
- `from xueqiu_finance.config.pdf_config import PDFExtractionConfig` 已在文件中（第46行），只需实际使用

具体改动：
```python
# 修改前（模块级硬编码）
API_BASE = "https://mineru.net"
MAX_PAGES_PER_BATCH = 20
...

# 修改后（构造函数中从配置读取）
class MinerUExtractor:
    def __init__(self, cache_dir=None, use_cache=True):
        mineru_config = PDFExtractionConfig.get_engine_config('mineru')
        self.api_base = mineru_config.get('api_base', 'https://mineru.net')
        self.max_pages_per_batch = mineru_config.get('max_pages_per_batch', 20)
        self.poll_interval = mineru_config.get('poll_interval', 10)
        self.poll_max_wait = mineru_config.get('timeout', 300)
        self.cache_dir = cache_dir or mineru_config.get('cache_dir', 'data/mineru_cache')
        self.use_cache = use_cache
```

**问题2：表格分类逻辑重复**

当前3处独立的 `_classify_table`：
- `MinerUExtractor._classify_table` — 3类（business/financial/other）
- `TableExtractor._classify_table`（web_extractor.py）— 5类（财务/产品/成本/数据/其他）
- `MDnAExtractor._classify_table`（mdna_extractor.py）— 10类

修复：在 `collectors/reports/` 下新建 `table_classifier.py`，统一分类逻辑：
- 定义 `classify_table(text, mode='simple')` 函数
- `mode='simple'` — 3类（MinerU用）
- `mode='detailed'` — 10类（MD&A用）
- 关键词集合从 `pdf_extraction.yaml` 的 `table_classification` 配置读取
- 三个提取器改为调用统一函数

### 3b. CompanyDataAggregator 委托模式

`reports/data_collector.py` 中的采集方法委托给阶段1拆出的模块函数，消除与 `collect_data.py` 的逻辑重复。

### 3c. 缓存目录统一

4种运行时缓存（SinaBulletinFetcher、MDnAExtractor、MinerUExtractor、collect_data.py）统一到 `data/cache/` 下，在 `collectors/utils.py` 提供 `get_cache_dir()` 工具函数。

### 3d. 配置精简

- `pdf_extraction.yaml` 只保留需要覆盖默认值的配置，删除与 `_DEFAULTS` 完全相同的条目
- 顶部添加注释说明"仅放需要覆盖默认值的配置"
- MinerU 配置不再是死代码（3a已接入），保留但精简

### 验证

```bash
python .claude/skills/company-report/scripts/collect_data.py 600585 --years 2 --skip-peers
python -c "from xueqiu_finance.reports.company import CompanyReport; print('OK')"
python -c "from xueqiu_finance.collectors.reports.mineru_extractor import MinerUExtractor; m=MinerUExtractor(); print('api_base:', m.api_base)"
pytest tests/ -x
```

---

## 重构后的目录结构

```
xueqiu_finance/
  __init__.py
  collectors/
    __init__.py
    base.py                      # DataCollector 抽象基类
    registry.py                  # 采集器注册表
    utils.py                     # [新] normalize_symbol, cache utilities
    financial.py                 # [新] 财务数据采集函数
    business.py                  # [新] MD&A/PDF业务数据采集函数
    validation.py                # [新] 数据完整性校验
    xueqiu.py                    # 雪球采集器
    sina.py                      # 新浪采集器
    eastmoney/                   # 东方财富采集器（不变）
    reports/
      __init__.py                # 精简导出（移除死代码）
      web_extractor.py           # 新浪公告获取+表格提取
      mdna_extractor.py          # MD&A章节提取
      pdf_extractor.py           # [瘦身后] PDF门面类
      pdf_toc.py                 # [新] TOC解析
      pdf_chapter_finder.py      # [新] 章节查找
      pdf_table_plumber.py       # [新] pdfplumber表格
      pdf_table_words.py         # [新] word坐标法表格
      pdf_table_parser.py        # [新] TableDataParser
      table_classifier.py        # [新] 统一表格分类器
      mineru_extractor.py        # MinerU API提取（接入配置）
  config/
    __init__.py
    settings.py
    mappings.py
    mappings/                    # 4个行业JSON（唯一副本）
    pdf_config.py
    pdf_extraction.yaml          # 精简版
  models/
    __init__.py
    financial.py
  reports/
    __init__.py
    company.py
    data_collector.py            # 改为委托模式
    dividend_fetcher.py
    industry_peers.py
    formatter.py
  analysis/
    __init__.py
    indicators_calculator.py
    indicators_config.py
    mdna_config.py
    *.yaml
  storage/
    __init__.py
    base.py
    file_store.py
    manager.py

_archive/
  xueqiu_finance/               # 备份的死代码
    collectors/reports/
      base.py
      pdf_collector.py
      sina_collector.py
      cache.py
    indicators/
    api/
    processing/
    utils/
    reports/formats/
    skills/
    models/report.py
    mappings/
    config/indicators/
    config/templates/
```

---

## 执行策略

- **阶段0** 最优先，纯文件移动 + __init__.py 修改，零功能影响
- **阶段1** 其次，拆分 collect_data.py + 修复 logger bug
- **阶段2** 较复杂，需仔细拆分 God Class，保持向后兼容
- **阶段3** 收尾，消除重复 + 配置简化

每个阶段完成后执行对应验证命令，确认项目可正常运行后再进入下一阶段。

每阶段完成后更新 TASK.md、HISTORY.md、next.md。
