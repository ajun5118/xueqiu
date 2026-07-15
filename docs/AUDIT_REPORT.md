# 信息采集层代码审视报告

> 审视日期: 2026-06-23
> 审视范围: `xueqiu_finance/collectors/` + `.claude/skills/company-report/scripts/collect_data.py` + PDF配置体系
> 审视目标: 评估代码结构化、通用化设计质量，识别耦合与硬编码问题

---

## 一、总体评价

**结论：信息采集层代码"混到一块"的问题确实严重，核心矛盾是"年报专用逻辑"与"通用采集框架"的定位冲突。**

| 维度 | 评分 | 说明 |
|------|------|------|
| 模块职责划分 | ⭐⭐ | `pdf_extractor.py` 3127行God Class，`collect_data.py` 904行混合编排 |
| 层级依赖方向 | ⭐⭐ | 存在反向依赖（collectors→analysis）、跨文件穿透访问私有属性 |
| 接口一致性 | ⭐⭐ | 双基类体系并行，kwargs替代显式参数，返回类型过于宽泛 |
| 配置化程度 | ⭐⭐ | 配置只覆盖表层，方法体内大量同等性质的业务逻辑仍硬编码 |
| 缓存机制 | ⭐ | 5种独立缓存实现，互不兼容，无统一抽象 |
| 复用性 | ⭐⭐ | 表格分类3处重复且不一致，中文数字映射2处重复，HTML解析2处重复 |

---

## 二、核心问题详解

### 问题1：God Class — `pdf_extractor.py` 3127行88方法

这是项目最严重的设计问题。`AnnualReportExtractor` 一个类承担了至少 **10个独立职责**：

| # | 职责 | 方法数 | 应独立为 |
|---|------|--------|----------|
| A | PDF打开/关闭/页码管理 | ~5 | PDFDocument 封装 |
| B | 目录(TOC)解析与章节定位 | ~8 | TOCParser |
| C | 表格页面搜索与验证 | ~10 | TablePageFinder |
| D | pdfplumber表格提取 | ~6 | PdfplumberTableExtractor |
| E | word坐标法提取(列边界/投影密度) | ~15 | WordCoordExtractor |
| F | 跨页合并与子表格拆分 | ~12 | TableMerger |
| G | 多行表头检测与合并 | ~8 | HeaderProcessor |
| H | 续行合并与括号修饰语处理 | ~8 | TextPostProcessor |
| I | 财务报表专用提取(核心项目验证等) | ~10 | FinancialStatementExtractor |
| J | 质量校验 | ~6 | QualityChecker |

**问题本质**：这个类名为"年报提取器"，实际上是一个把所有PDF处理逻辑堆在一起的"万能类"。任何修改（加一个章节关键词、改一个跨页合并阈值、修一个续行bug）都要改动同一个3127行文件，风险极高。

**更深层矛盾**：项目规格明确说"PDF提取聚焦业务数据，不提取财务报表"，但这个类仍保留了完整的财务报表提取逻辑（`core_items`、`independent_kw`、`policy_kw`等硬编码），占代码量约30%。这些逻辑在当前架构下是死代码——三大报表从API获取更快更准。

### 问题2：双基类体系并行，采集器重复

项目中存在两套完全独立的采集器抽象基类：

```
DataCollector (collectors/base.py)     ReportCollector (reports/base.py)
    ├── XueqiuClient                       ├── PdfReportCollector
    ├── EastMoneyClient                    └── SinaReportCollector
    └── SinaCollector
```

**问题**：
- 两个ABC没有共同父类，`ReportCollector` 无法注册到 `CollectorRegistry`
- 新浪数据有 `SinaCollector`（DataCollector体系）和 `SinaReportCollector`（ReportCollector体系）**两个入口**，封装同样的三个底层组件（`SinaBulletinFetcher`/`SinaReportAnalyzer`/`MDnAExtractor`），功能高度重叠
- 接口契约完全不同：`DataCollector.fetch()` vs `ReportCollector.extract_tables()`

### 问题3：5种缓存机制碎片化

| 缓存实现 | 位置 | 过期策略 | 键类型 | 存储 |
|----------|------|----------|--------|------|
| `SinaBulletinFetcher._load_cache` | web_extractor.py | 24h | ann_id | JSON文件 |
| `MDnAExtractor` 文件缓存 | mdna_extractor.py | 永不过期 | ann_id | HTML文件 |
| `MinerUExtractor` 文件缓存 | mineru_extractor.py | 永不过期 | PDF hash + 页范围 | JSON文件 |
| `ReportCache` | cache.py | 可配置 | symbol + ann_id | StorageManager |
| `CacheManager` | eastmoney/utils.py | 可配置 | URL | JSON文件 |

五套缓存实现，互不兼容，无统一抽象。新增任何采集器都要重新实现缓存逻辑。

### 问题4：配置化"只做了一半"

`pdf_config.py` + `pdf_extraction.yaml` 将关键词、阈值、引擎参数配置化了，但 `pdf_extractor.py` 方法体内仍有大量**同等性质**的业务逻辑硬编码，配置改了也不生效：

| 硬编码位置 | 内容 | 性质 |
|-----------|------|------|
| `core_items` 字典 (602-612行) | 各报表核心项目关键词 | 与 `keywords.financial_statement` 同类 |
| `policy_kw` 列表 (647-649行) | 会计政策排除关键词 | 与 `keywords.table_footer` 同类 |
| `independent_kw` 列表 (2364-2370行) | 独立项目名判断关键词 | 与 `keywords.header_detection` 同类 |
| `similarity >= 0.7` (1312行) | 跨页合并阈值 | 与 `thresholds.header_similarity` 同类 |
| `['项目','营业收入','资产','现金']` (854行) | 表头检测关键词 | 与 `keywords.header_detection` 同类 |
| `'续'`, `'（续）'` (1317行) | 续表标记 | 应属于配置 |

**双重维护问题**：`pdf_config.py` 的 `_DEFAULTS` 字典与 `pdf_extraction.yaml` 内容几乎1:1重复，任何修改需改两处。

**MinerU配置断裂**：YAML中定义了完整的 `engines.mineru` 配置，但 `mineru_extractor.py` 完全不用，以模块常量硬编码。YAML这部分是**死配置**。

### 问题5：`collect_data.py` 职责混合

904行的skill脚本混合了多种不相关职责：

| 职责 | 行数 | 占比 | 问题 |
|------|------|------|------|
| 数据采集函数(5个collect_*) | ~335行 | 37% | 核心职责 |
| PDF专用逻辑 | ~174行 | **19%** | 可选功能却深度侵入 |
| 数据质量校验 | ~261行 | **29%** | 单函数261行，严重过重 |
| 命令行编排 | ~147行 | 16% | 参数解析+缓存+编排+输出 |

**PDF代码占比22.6%**，但这是可选功能（需 `--pdf` 参数启用）。`extract_business_chapter` 甚至直接访问 `ext._pdf.pages[i]`，突破了 `AnnualReportExtractor` 的封装边界。

**确定性bug**：`extract_business_chapter` 中使用了 `logger.info()` / `logger.warning()`，但文件头部没有 `import logging` 或 `logger` 定义，运行时会 `NameError`。

### 问题6：表格分类逻辑3处重复且不一致

| 位置 | 分类维度 | 分类数 |
|------|----------|--------|
| `TableExtractor._classify_table` (web_extractor.py) | 财务/产品/成本/数据/其他 | 5类 |
| `MDnAExtractor._classify_table` (mdna_extractor.py) | 主营业务分品种/分行业/分地区/成本分析/期间费用/损益/资产负债/现金流量/产品收入成本/其他 | 10类 |
| `MinerUExtractor._classify_table` (mineru_extractor.py) | business/financial/other | 3类 |

三者的关键词集合和输出格式完全不同，同一份报告可能给出三种不同的分类结果。

### 问题7：层级依赖方向违规

```
collectors/reports/mdna_extractor.py
  → analysis/mdna_config.py  [反向依赖！collectors → analysis]

collectors/reports/web_extractor.py (SinaReportAnalyzer)
  → collectors/reports/pdf_extractor.py (AnnualReportExtractor)  [跨文件直接依赖]
  → 直接访问 extractor._pdf.pages  [穿透私有属性]
```

---

## 三、问题严重程度排序

| 优先级 | 问题 | 影响 | 修复难度 |
|--------|------|------|----------|
| **P0** | `pdf_extractor.py` 3127行God Class | 任何修改风险极高，测试困难 | 高（需拆分） |
| **P0** | 5种缓存机制碎片化 | 新增采集器必须重写缓存，维护成本5× | 中（统一抽象） |
| **P1** | 双基类体系并行 | 采集器重复，无法统一管理 | 中（合并或桥接） |
| **P1** | 配置化只做一半 | 改配置不生效，用户困惑 | 中（迁移硬编码到配置） |
| **P1** | `collect_data.py` 职责混合 | PDF逻辑侵入核心流程，bug难定位 | 低（拆分文件） |
| **P2** | 表格分类3处重复 | 分类结果不一致 | 低（统一为TableClassifier） |
| **P2** | 层级依赖方向违规 | 循环依赖风险，测试隔离困难 | 低（依赖注入替代） |
| **P2** | `validate_data_quality` 261行单函数 | 难以维护和扩展 | 低（按数据源拆分） |
| **P3** | 页码约定不一致 | 跨组件传页码容易off-by-one | 低（定义PageNumber类型） |
| **P3** | 中文数字映射重复定义 | 小问题 | 低（提取到utils） |

---

## 四、理想架构 vs 当前架构

### 当前架构（问题视图）

```
collect_data.py (904行混合)
  ├── 5个collect_*函数
  ├── PDF专用逻辑 (extract_business_chapter, collect_pdf_business_data)
  ├── validate_data_quality (261行巨型函数)
  └── main (命令行编排)

collectors/reports/
  ├── pdf_extractor.py (3127行God Class: TOC+表格+合并+验证+...)
  ├── mineru_extractor.py (525行, 自带缓存, 不用配置)
  ├── web_extractor.py (1269行, 3个类, 自带缓存, 直接依赖pdf_extractor)
  ├── mdna_extractor.py (973行, 自带缓存, 反向依赖analysis层)
  ├── pdf_collector.py (211行适配器)
  ├── sina_collector.py (230行适配器, 与sina.py重复)
  └── cache.py (243行, 第4种缓存)
```

### 理想架构（结构化视图）

```
collect_data.py (编排层, ~200行)
  └── 调度各collector函数

collectors/
  ├── core/                          # 通用基础设施
  │   ├── base.py                    # 统一采集器ABC
  │   ├── cache.py                   # 统一缓存抽象 (CacheProvider接口)
  │   ├── registry.py                # 采集器注册表
  │   └── page_number.py             # 页码类型与转换
  │
  ├── xueqiu/                        # 雪球数据源
  ├── eastmoney/                     # 东方财富数据源
  ├── sina/                          # 新浪数据源
  │   ├── bulletin_fetcher.py
  │   ├── report_analyzer.py
  │   └── mdna_extractor.py
  │
  └── pdf/                           # PDF提取子系统
      ├── document.py                # PDFDocument (打开/关闭/页码)
      ├── toc_parser.py              # TOCParser (目录解析+章节定位)
      ├── extractors/                # 提取引擎
      │   ├── pdfplumber_ext.py      # pdfplumber扩展
      │   ├── word_coord.py          # word坐标法
      │   └── mineru.py              # MinerU云端提取
      ├── table/                     # 表格处理
      │   ├── classifier.py          # 统一表格分类器
      │   ├── merger.py              # 跨页合并
      │   └── header_processor.py    # 多行表头处理
      ├── text/                      # 文本后处理
      │   ├── continuation.py        # 续行合并
      │   └── bracket_modifier.py    # 括号修饰语
      └── quality.py                 # 质量校验

config/
  └── pdf_extraction.yaml            # 唯一配置源 (删除_DEFAULTS重复)
```

**关键改进**：
1. `pdf_extractor.py` 拆分为 6+ 个独立模块，每个 < 500行
2. 统一缓存抽象，所有组件通过 `CacheProvider` 接口使用
3. 统一表格分类器，消除3处重复
4. 配置只保留YAML一份，删除 `_DEFAULTS` 双重维护
5. `collect_data.py` 只做编排，PDF逻辑独立到 `pdf/` 子系统

---

## 五、重构建议（分阶段）

### Phase R1：拆分 `collect_data.py`（低风险，立即可行）

```
collect_data.py (编排, ~200行)
  ├── collectors.py (5个collect_*函数 + normalize_symbol, ~350行)
  ├── pdf_collector.py (extract_business_chapter + collect_pdf_business_data, ~180行)
  ├── quality.py (validate_data_quality按数据源拆分, ~280行)
  └── cli.py (main + 参数解析 + 缓存, ~150行)
```

同时修复 `logger` 未定义的bug。

### Phase R2：拆分 `pdf_extractor.py`（中风险，需充分测试）

优先拆出**当前在用**的部分：
1. `TOCParser` — 目录解析与章节定位（这是Phase 2新增的核心能力）
2. `WordCoordExtractor` — word坐标法表格提取
3. `TableMerger` — 跨页合并与子表格拆分

**暂不拆**的部分（标记为 `@deprecated`）：
- `FinancialStatementExtractor` — 财务报表专用提取（三大报表从API获取，此为死代码）
- `core_items` / `independent_kw` / `policy_kw` — 财务报表验证关键词

### Phase R3：统一缓存与表格分类（中风险）

1. 定义 `CacheProvider` 接口（`get(key)`, `set(key, value, ttl)`, `invalidate(key)`）
2. 实现 `FileCacheProvider` 和 `StorageManagerCacheProvider`
3. 各组件通过构造函数注入 `cache_provider`
4. 统一 `TableClassifier`，配置驱动关键词集合

### Phase R4：配置体系清理（低风险）

1. 删除 `_DEFAULTS` 字典，YAML为唯一配置源
2. 将方法体内硬编码的关键词/阈值迁移到YAML
3. MinerU配置接入 `PDFExtractionConfig`
4. 修复模块级别名在 `clear_cache()` 后的过期问题

### Phase R5：双基类合并（高风险，影响面广）

1. 让 `ReportCollector` 继承 `DataCollector` 或定义共同根ABC
2. 消除 `SinaCollector` / `SinaReportCollector` 重复
3. 统一返回类型（去掉 `RawData = Union[DataFrame, Dict]`，统一为 `Dict`）

---

## 六、与现有重构计划的关系

当前 [REFACTOR_PLAN.md](REFACTOR_PLAN.md) 的 Phase 1-2 已完成，Phase 3（清理与文档）部分完成。本审视报告发现的问题**不在原重构计划范围内**——原计划聚焦于"修复skill + 添加PDF业务数据能力"，而本报告聚焦于"代码结构化与通用化设计"。

**建议**：将本报告的 Phase R1（拆分 `collect_data.py`）纳入当前 Phase 3 一起执行，其余 R2-R5 作为后续独立重构阶段。

---

## 七、关键数据

| 文件 | 行数 | 类数 | 方法数 | 硬编码业务逻辑数 |
|------|------|------|--------|-----------------|
| pdf_extractor.py | 3127 | 1 | 88 | 12+ |
| web_extractor.py | 1269 | 3 | ~40 | 5 |
| mdna_extractor.py | 973 | 1 | ~25 | 6 |
| collect_data.py | 904 | 0 | 13 | 8 |
| mineru_extractor.py | 525 | 1 | ~15 | 3 |
| eastmoney/client.py | 881 | 1 | ~20 | 3 |
| sina.py | 492 | 1 | ~10 | 2 |
| **合计** | **7171** | **8** | **~211** | **39+** |

**缓存实现数**: 5  
**表格分类实现数**: 3  
**中文数字映射定义数**: 2  
**采集器基类数**: 2（无共同根）
