# 财务数据分析工具 - 开发计划

> 版本: v2.1
> 日期: 2026-06-29
> 状态: 进行中（Phase A-E ✅，Phase F ⬜）
> 对应 SPEC: [SPEC.md](./SPEC.md)（v2.1 对话式智能分析）

---

## 一、项目定位

面向 A 股上市公司，以**对话式智能分析报告**为核心的财务数据分析工具。

通过 Claude Code Skills 交互，Claude 先了解用户关注重点，智能编排多源数据采集、质量门控、自动回退，生成聚焦的结构化分析报告，并支持多轮迭代深化。

详见 [SPEC.md](./SPEC.md) 第1章。

---

## 二、实际进度

### 已完成 ✅（v2.1）

| Phase | 内容 | 完成日期 |
|-------|------|----------|
| A | 文档更新 — SPEC.md/03-reports.md/05-skills.md/PLAN.md/TASK.md/skill.md 全部对齐v2.1方向 | 2026-06-29 |
| B | 股东数据集成 — EastMoneyClient.fetch_shareholders() 接入采集管线+§7四子章节展示+测试通过 | 2026-06-29 |
| C | skill.md全面重写 — 对话式5Phase流程+10+1框架+质量门控+MinerU回退+行业变体+估值边界 | 2026-06-29 |
| D | MinerU自动回退 — check_mdna_quality/find_pdf_for_year/extract_mdna_via_mineru 三个新函数 + collect_business_info新增参数 | 2026-06-29 |
| E | 报告框架合并 — analysis_core.py新建（7函数共享模块）/formatter.py重构/format_report.py支持auto_analysis回退/审核修复6项 | 2026-06-29 |

### 待开始 ⬜

| Phase | 内容 | 优先级 |
|-------|------|--------|
| F | 辅助源接入 — Tavily搜索+雪球评论 | P3 |

### 已完成 ✅（v2.0）

| 阶段 | 内容 | 完成日期 |
|------|------|----------|
| Phase 1 | 基础架构（目录结构 + DataCollector ABC + 注册表 + 存储层 + 采集器迁移） | 2026-06-15 |
| Phase 1-Skill | 修复 collect_data.py + 公司概览 + 运行级缓存 | 2026-06-22 |
| Phase 2 | PDF 业务数据提取（TOC定位 + MinerU集成 + 业务数据采集） | 2026-06-22/23 |
| Phase 3-部分 | 清理死代码 + 文档更新 | 2026-06-23 |
| 结构重构 R1 | 拆分 collect_data.py（904行→4模块） | 2026-06-23 |

### 不做 ❌

| 任务 | 原因 |
|------|------|
| 缓存接口统一 | 过度工程，5种缓存各有合理用途 |
| 双基类合并 | ReportCollector 已是死代码，DataCollector 是在用的 |
| 建空壳 core/ 目录 | 不建用不到的抽象基类 |
| 财务报表 PDF 提取 | 三大报表从 API 获取更快更准 |
| pdfplumber本地提取MD&A | 已知质量不可靠，MinerU直接替代 |
| 模板系统 | 报告框架由skill.md定义+Claude动态展开 |

---

## 三、实施计划（v2.1 新方向）

### Phase A — 文档先行（当前）

更新规格说明、计划、skill.md 对齐 v2.1 方向。包括 SPEC.md、03-reports.md、05-skills.md、PLAN.md、TASK.md、skill.md。

### Phase B — 股东数据集成

将 `EastMoneyClient.fetch_shareholders()` 集成到采集管线中：
1. `CompanyReportData` 添加 `shareholder_data` 字段
2. `CompanyDataAggregator.collect_all()` 添加调用
3. `collect_data.py` 添加采集步骤
4. `formatter.py` / `format_report.py` 添加 §7 股东章节

### Phase C — skill.md全面重写

将对话式5Phase流程、10+1报告框架、质量门控、MinerU回退、行业变体完全写入 skill.md。

### Phase D — MinerU自动回退

实现新浪MD&A→质量判断（规则+Claude）→MinerU的全自动管线：
1. 采集层：collect_business_info内部自动回退逻辑
2. 质量判断：规则预筛 + Claude判断
3. PDF自动下载：从新浪公告列表获取PDF URL并下载

### Phase E — 报告框架合并

将 `format_report.py`（Skill路径）和 `formatter.py`（库路径）的格式化逻辑融合：
1. 库路径的自动化分析（杜邦分解、趋势判断、现金流质量）以结构化参数传给Skill路径
2. Claude在这基础上做深度解读，而不是从零开始
3. 统一为一个公共的输出模块

### Phase F — 辅助源接入

Tavily搜索 + 雪球评论作为辅助定性数据源接入。

---

## 四、关键文件

| 文件 | 作用 |
|------|------|
| [TASK.md](./TASK.md) | 当前任务清单 |
| [REFACTOR_PLAN.md](./REFACTOR_PLAN.md) | 重构计划（以报告生成为核心） |
| [REFACTOR_STRUCTURE_PLAN.md](./REFACTOR_STRUCTURE_PLAN.md) | 结构化重构方案 |
| [AUDIT_REPORT.md](./AUDIT_REPORT.md) | 信息采集层审视报告 |
| [SPEC.md](./SPEC.md) | 规格说明书（v2.1 对话式智能分析） |
| [HISTORY.md](./HISTORY.md) | 开发历史 |
| [next.md](./next.md) | 下次会话衔接信息 |
