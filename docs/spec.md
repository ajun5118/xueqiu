# 财务数据分析工具 - 规格说明书

> 版本: v2.1
> 日期: 2026-06-29
> 状态: 活跃
> 前序: v2.0 (2026-06-23) 已归档

---

## 1. 项目定位

**财务数据分析工具** — 面向 A 股上市公司，以**对话式智能分析报告**为核心的数据获取与分析工具。

通过 Claude Code Skills 交互，Claude 先了解用户关注重点，再智能编排多源数据采集，生成聚焦的结构化分析报告，并支持多轮迭代深化。

### 核心目标

1. **对话式需求理解** — Claude 主动询问用户关注方向（成本优势、行业周期、技术研发等），按需确定采集和分析深度
2. **智能多源采集** — 脚本采集为主，遇到数据质量问题时自动回退（新浪MD&A→MinerU），必要时通过浏览器自动化或搜索补充
3. **结构化报告生成** — 10+1 章节框架，行业自适应（银行/科技/制造各有侧重变体），每段有数据支撑和来源标注
4. **多轮迭代深化** — 用户可在报告基础上要求深入分析某方面，追加为报告附注，不重写已有内容
5. **质量控制** — Claude 对采集数据做质量判断，缺失数据标注"暂缺"不编造，估值章节不做价值判断

### 不做什么

- 不做通用数据分析平台 — 项目服务于报告生成，不做用不到的抽象
- 不做财务报表 PDF 提取 — 三大报表从 API 获取，更快更准
- 不做自动化分析引擎 — 分析由 Claude 完成，不需要 TrendAnalyzer/ComparisonAnalyzer
- 不做 CLI 工具 — 通过 Skill 交互，不需要 `xueqiu analyze` 命令行
- 不做模板系统 — 报告框架由 skill.md 定义，Claude 根据行业和用户关注点动态展开
- **不编造数据** — 缺失数据标注"暂缺"，不推测、不预测、不模糊判断
- **不给投资建议** — 估值章节仅列历史分位和同行对比，不评价低估/高估，不给目标价

---

## 2. 架构总览

```
┌──────────────────────────────────────────────────────────┐
│              Claude Code Skills 层                        │
│  company-report (对话式分析流程，5 Phase 编排)              │
│  ┌─需求理解 → 采集计划 → 质量门控 → 报告生成 → 迭代深化─┐ │
└──────────────────┬───────────────────────────────────────┘
                   │ 调用（脚本 + MCP工具 + 浏览器）
┌──────────────────▼───────────────────────────────────────┐
│              报告生成层 (reports/)                        │
│  10+1 框架 | 行业自适应变体 | 迭代附注                    │
│  formatter.py + format_report.py（待合并）                │
└──────────────────┬───────────────────────────────────────┘
                   │ 依赖
┌──────────────────▼───────────────────────────────────────┐
│              数据采集层 (collectors/)                      │
│  脚本采集: 雪球 东方财富 新浪财经  MinerU                 │
│  辅助采集: Tavily搜索 浏览器自动化 雪球评论               │
│  质量门控: 规则预筛 → Claude判断 → 自动回退              │
└──────────────────┬───────────────────────────────────────┘
                   │ 持久化
┌──────────────────▼───────────────────────────────────────┐
│              数据存储层 (storage/)                         │
│         FileStore × 3 (raw/processed/reports)             │
└──────────────────────────────────────────────────────────┘
```

### 各层职责

| 层级 | 目录 | 职责 | 详见 |
|------|------|------|------|
| **Skills** | `.claude/skills/` | 用户交互入口，编排采集→分析→报告流程 | [05-skills.md](spec/05-skills.md) |
| **报告** | `reports/` | 数据整合、格式化、报告生成 | [03-reports.md](spec/03-reports.md) |
| **采集** | `collectors/` | 多数据源采集适配器 | [01-collectors.md](spec/01-collectors.md) |
| **存储** | `storage/` | 文件系统存储管理 | [02-storage.md](spec/02-storage.md) |
| **PDF提取** | `collectors/reports/` | PDF 年报内容提取（特殊子模块） | [04-pdf-extraction.md](spec/04-pdf-extraction.md) |
| **配置** | `config/` + `analysis/` | 指标、映射、提取配置 | [06-config.md](spec/06-config.md) |

### 辅助模块

| 模块 | 目录 | 职责 |
|------|------|------|
| **数据模型** | `models/` | FinancialData, ReportDocument 等数据类 |
| **分析** | `analysis/` | 指标配置与计算（辅助，非核心） |
| **配置** | `config/` | 全局设置、映射、PDF提取参数 |

---

## 3. 设计原则

1. **报告生成为核心** — 所有工作以"生成更好的报告"为目标，不偏离
2. **PDF 聚焦业务数据** — 提取管理层讨论、战略、风险等非报表信息；财务报表从 API 获取
3. **Skill 是用户界面** — Skill 编排完整流程，库模块提供能力，不建独立 API 层
4. **不过度工程** — 不建空壳架构，不造用不到的抽象基类，增量交付
5. **写实际而非理想** — 规格文档描述"系统实际是什么"，不描述"未来应该是什么"

---

## 4. 两条报告路径

系统存在两条生成报告的路径，**Skill 路径是核心接口**：

| 路径 | 入口 | 适用场景 | 状态 |
|------|------|----------|------|
| **Skill 路径**（核心） | `/company-report` | 交互式对话分析，Claude 驱动全流程 | 活跃（持续增强） |
| **库路径**（辅助） | `CompanyReport` 类 | 非交互式，程序化调用 | 维护 |

**Skill 路径的核心流程**（v2.1 新增对话式5 Phase）：

```
Phase 1 需求理解: Claude 询问用户关注重点 → 确定分析角度和深度
Phase 2 采集计划: 根据关注点+行业确定数据源和采集方案
Phase 3 质量控制: 关键数据质量校验 → 不合格自动回退（如新浪→MinerU）
Phase 4 报告生成: 按 10+1 框架生成结构化 Markdown 报告
Phase 5 迭代深化: 用户可要求深入分析某方面 → 追加 §N 附注
```

两条路径共享采集器和存储层，差异在于报告编排和格式化逻辑。Skill 路径的采集脚本（collect_data.py）可被 Claude 直接调用，也支持按需扩展（搜索、浏览器等）。

详见 [03-reports.md](spec/03-reports.md) 和 [05-skills.md](spec/05-skills.md)。

---

## 5. 数据源体系

### 核心数据源（脚本采集，始终可用）

| 数据源 | 类型 | 内容 | 采集器 | 状态 |
|--------|------|------|--------|------|
| 雪球网 | API | 财务报表、财务指标、可比公司 | XueqiuClient | ✅ |
| 东方财富 | API | 行情、K线、股东、分红、行业 | EastMoneyClient | ✅（股东数据待集成） |
| 新浪财经 | 网页 | 年报公告、MD&A（HTML版） | SinaCollector | ✅（部分公司不可用） |
| 年报 PDF | 文件 | MD&A、风险因素、股东章节 | MinerUExtractor | ✅（自动回退） |

### 辅助数据源（按需启用）

| 数据源 | 方式 | 内容 | 启用条件 |
|--------|------|------|----------|
| Tavily搜索 | MCP工具 | 行业数据、市场信息、研报摘要 | 用户关注点涉及行业外部数据时 |
| 浏览器自动化 | Chrome DevTools/Playwright | 登录态数据、动态渲染页面 | 需登录或有反爬限制的目标 |
| 雪球社区 | 网页抓取 | 高赞评论（定性补充，非数据源） | 用户要求社区观点时 |

### 数据源优先级

`脚本采集（准） > 自动回退（MinerU） > 搜索补充（参考） > 浏览器（非常规）`

### MD&A提取管线

```
新浪HTML（秒级）
  ├── 规则预筛 → 详见附件/空内容 → MinerU回退
  ├── Claude质量判断 → 不合格（乱码/截断） → MinerU回退
  └── 质量合格 → 直接使用 ✅

MinerU（10-30秒，有缓存）
  └── 结果 → 直接使用 ✅（pdfplumber 已知质量不可靠，不作为回退选项）
```

---

## 6. 目录结构

```
xueqiu_finance/
├── collectors/                    # 数据采集层
│   ├── base.py                    # DataCollector 抽象基类
│   ├── registry.py                # CollectorRegistry 注册表
│   ├── utils.py                   # 工具函数（normalize_symbol, cache utilities）
│   ├── financial.py               # 财务数据采集函数
│   ├── business.py                # 业务数据采集函数（MD&A + PDF）
│   ├── validation.py              # 数据完整性校验
│   ├── xueqiu.py                  # 雪球网采集器（含XueqiuSignedClient）
│   ├── eastmoney/                 # 东方财富采集器（含fetch_shareholders）
│   ├── sina.py                    # 新浪财经采集器
│   └── reports/                   # 公司报告采集（PDF + 网页）
│       ├── pdf_extractor.py       # PDF 表格提取（AnnualReportExtractor）
│       ├── mineru_extractor.py    # MinerU 云端提取（MinerUExtractor）
│       ├── web_extractor.py       # 新浪网页提取（SinaBulletinFetcher, SinaReportAnalyzer）
│       └── mdna_extractor.py      # MD&A 章节提取（MDnAExtractor）
│
├── storage/                       # 数据存储层
│   ├── base.py                    # DataStore 抽象基类
│   ├── file_store.py              # FileStore（JSON/CSV/Parquet）
│   └── manager.py                 # StorageManager（三层存储协调）
│
├── reports/                       # 报告生成层
│   ├── company.py                 # CompanyReport（库路径入口）
│   ├── data_collector.py          # CompanyDataAggregator（数据整合）
│   ├── formatter.py               # ReportFormatter（格式化）
│   ├── industry_peers.py          # 同行对比
│   └── dividend_fetcher.py        # 分红数据
│
├── models/                        # 数据模型
│   └── financial.py               # FinancialData, ReportData, BusinessData
│
├── analysis/                      # 分析辅助
│   ├── indicators_config.py       # 指标配置
│   ├── indicators_calculator.py   # 指标计算
│   └── mdna_config.py             # MD&A 配置
│
├── config/                        # 配置管理
│   ├── settings.py                # 全局设置
│   ├── mappings.py                # 字段映射
│   ├── mappings/                  # 4个行业JSON（唯一副本）
│   ├── pdf_config.py              # PDF 提取配置
│   └── pdf_extraction.yaml        # PDF 提取参数
│
└── __init__.py                    # 包入口（v2.11.0）

.claude/skills/                    # Skill 定义（用户界面）
└── company-report/
    ├── skill.md                   # 对话式分析流程定义（v2.1）
    └── scripts/
        ├── collect_data.py        # 数据采集脚本
        └── format_report.py       # 报告格式化脚本

_archive/xueqiu_finance/           # 已移除的死代码备份
```

---

## 7. 分册索引

| 分册 | 内容 | 何时阅读 |
|------|------|----------|
| [01-collectors.md](spec/01-collectors.md) | 采集器接口、注册表、各数据源说明 | 修改采集器时 |
| [02-storage.md](spec/02-storage.md) | 存储分层、FileStore、StorageManager | 修改存储层时 |
| [03-reports.md](spec/03-reports.md) | 报告生成流程、两条路径、格式化 | 修改报告生成时 |
| [04-pdf-extraction.md](spec/04-pdf-extraction.md) | PDF 提取引擎、MinerU、TOC 定位 | 修改 PDF 提取时 |
| [05-skills.md](spec/05-skills.md) | Skill 定义、company-report 详解、对话式5Phase流程、质量控制 | 修改/新增 Skill 时 |
| [06-config.md](spec/06-config.md) | 配置文件清单、YAML 规范 | 修改配置时 |

---

## 8. 验收标准

### 功能完整性

- **对话式流程**：Claude 可主动询问用户关注点，根据答复调整采集和分析深度
- **报告框架**：按 10+1 章节生成，包含摘要段、商业模式、行业分析、竞争优势、股东、资本市场等新章节
- **行业自适应**：银行/科技/制造等不同行业有指标和章节侧重差异
- **质量门控**：新浪 MD&A 质量不合格时自动回退 MinerU，Claude 可判断文本质量
- **迭代深化**：用户可要求深入分析某方面，追加为报告附注
- **估值边界**：§9 仅展示历史分位和同行对比，不评价低估/高估，不给目标价
- **数据真实性**：缺失数据标"暂缺"不编造，引用搜索来源写明具体名称

### 代码质量

- pytest 核心路径通过
- 公共 API 有 docstring 和类型注解
- 不引入已知回归

### 文档同步

- 规格文档描述实际实现
- 新增模块同步更新对应分册
- 不记录"未来应该是什么"，只记录"现在是什么"

---

## 附录：v1.0 归档说明

v1.0 规格说明书（2026-06-12）定义了完整的6层架构平台。v2.0（2026-06-23）转向"以报告生成为核心"。v2.1（2026-06-29）进一步升级为"对话式智能分析"。

v2.0 → v2.1 主要变更：
- 从固定参数运行升级为**对话式需求理解**（Claude先问用户关注点）
- 从固定5章扩展为**10+1行业自适应框架**
- 从用户手动`--pdf`升级为**自动质量门控+MinerU回退**
- 新增**估值章节边界**（不做价值判断）
- 新增**迭代深化机制**（追加附注不重写）
- 新增**多源辅助采集**（搜索+浏览器+雪球评论）
- skill.md从参数说明升级为**完整的分析流程定义**

v1.0 和 v2.0 原文保留在 git 历史中，不再维护。
