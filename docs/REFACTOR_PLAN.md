# 重构计划：以报告生成为核心

> 版本: v2.0
> 日期: 2026-06-22
> 状态: 待执行
> 前序: 20260622-01 项目全面审视

---

## Context：为什么会跑偏

上次审视（2026-06-22）发现项目严重跑偏：

1. **目标错位** — 项目定位是"财务数据分析平台→生成报告"，但6/17~6/21连续5天全花在`pdf_extractor.py`上，变成了PDF表格提取器项目
2. **PDF提取器做成了年报专用提取器** — 2800行God Class，12类业务逻辑硬编码，YAML配置形同虚设
3. **打地鼠模式** — 修比亚迪5列、宁德时代续表、中芯国际页面定位，每修一个加一段特化逻辑，永远修不完
4. **忘记了项目是干什么的** — 花5天让PDF提取利润表，而利润表从雪球API 3秒就能拿到且更准确

**核心教训：以终为始。项目目标是生成报告，所有工作都应服务于这个目标。**

---

## 重构原则

1. **报告生成为核心** — 所有工作以"生成更好的报告"为目标
2. **PDF提取聚焦业务数据** — 战略、产品、竞争优劣势、财报附注；财务报表从API获取
3. **PDF提取流程** — 定位章节/页码(TOC解析为主) → 选择工具 → 必要时用MinerU → 质量优先
4. **Skills是用户界面** — 收集信息→分析汇总→生成报告，固化为skill
5. **不过度工程** — 不建空壳架构，不造抽象基类，不做用不到的通用化
6. **增量交付** — 每步都产出可工作的系统

---

## Phase 1：修复现有Skill（立即可用）

> 目标：修复company-report skill的已知问题，让它更可靠
> 预计工作量：1个会话

### 1.1 修复collect_data.py硬编码年份

**文件**: `.claude/skills/company-report/scripts/collect_data.py`

**问题**: 第170行 `range(2025 - years + 1, 2026)` 硬编码2025/2026，明年就失效

**修复**:
```python
current_year = date.today().year
target_years = list(range(current_year - years + 1, current_year + 1))
```

### 1.2 丰富公司概览数据

**文件**: `collect_data.py`, `format_report.py`

**问题**: 公司概览只有行业和代码，缺少市值、股价、52周范围等关键信息

**修复**: 在`collect_financial_metrics`中利用XueqiuClient的quote API获取市值、当前价、52周高低，更新format_report.py展示

### 1.3 修复industry参数未传递的死代码

**文件**: `collect_data.py`

**问题**: `collect_business_info`接收industry参数但从未传给`MDnAExtractor.extract()`，导致行业特化数据提取（销量、单价等）永远不触发

**修复**: `extractor.extract(ann_id)` → `extractor.extract(ann_id, industry=industry)`

### 1.4 添加运行级缓存

**文件**: `collect_data.py`

**问题**: 每次运行都重新获取所有数据，即使刚刚获取过

**修复**: 添加`--cache-hours`参数（默认24），如果`raw_data.json`在缓存窗口内则跳过采集

---

## Phase 2：添加PDF业务数据提取能力

> 目标：让skill能从PDF年报提取业务类数据（不是财务报表）
> 预计工作量：1-2个会话

### 2.1 添加TOC章节定位方法

**文件**: `xueqiu_finance/collectors/reports/pdf_extractor.py`

**新增方法**: `locate_chapter_pages()`

**流程**:
1. 提取PDF前10页文本（目录区）
2. 解析目录条目（识别"第三节 管理层讨论与分析 ...... 45"格式）
3. 返回 `{章节名: (起始页, 结束页)}`

**为什么以TOC为主**：关键词搜索（现有的`find_table_pages`）容易误匹配（如"利润表"出现在会计政策章节），TOC解析更可靠

**实现**: ~100行新增代码，复用现有`pdfplumber`基础设施

### 2.2 创建MinerU集成模块

**新文件**: `xueqiu_finance/collectors/reports/mineru_extractor.py`

**类**: `MinerUExtractor`

**方法**:
- `extract_pages(pdf_path, page_range)` — 提取指定页范围，返回Markdown
- `extract_chapter(pdf_path, chapter_name, start_page, end_page)` — 提取命名章节

**设计**:
- 复用`scripts/test_mineru_api.py`中的submit/poll/download模式
- 大页面范围自动分批（每批≤20页，Agent API限制）
- 本地缓存（按PDF hash + 页范围）
- 返回Markdown，由Claude解读

### 2.3 添加PDF业务数据采集到skill

**文件**: `collect_data.py`

**新增函数**: `collect_pdf_business_data(symbol, years, pdf_dir)`

**流程**（对每个年份的PDF）:
1. `AnnualReportExtractor.locate_chapter_pages()` 定位章节范围
2. 对关键业务章节（MD&A、风险因素、公司战略）：
   - 先尝试pdfplumber文本提取（快，本地）
   - 质量不佳时回退MinerU（慢，但准确）
3. 返回 `{year: {chapter: content}}`

**定位**: 仅在`--pdf`参数指定时启用，**补充**Sina MD&A而非替代。Sina网页版更快更可靠，PDF补充缺失年份和缺失章节。

### 2.4 添加PDF提取高层接口

**文件**: `pdf_extractor.py` 或新文件 `pdf_business_extractor.py`

**函数**: `extract_business_chapter(pdf_path, chapter_name)`

**定位**: 组合`locate_chapter_pages` + 文本提取 + 可选MinerU回退的便捷入口，供skill脚本直接调用

---

## Phase 3：清理与文档

> 目标：消除混乱，明确方向
> 预计工作量：半个会话

### 3.1 空壳模块标记为placeholder

对以下目录添加README.md说明未来用途，不在__init__.py中导出空列表：
- `api/` — "未来：Skills调用的统一数据接口"
- `processing/` — "未来：数据清洗/转换/聚合流水线"
- `utils/` — "未来：缓存/HTTP/辅助工具"
- `reports/formats/` — "未来：多格式输出（Excel/PDF/DOCX）"

删除`skills/`下的3个空壳子目录（company_analysis/industry_analysis/portfolio_analysis），skill定义统一放在`.claude/skills/`

### 3.2 删除indicators/重导出目录

`xueqiu_finance/indicators/`只是`analysis/`的重导出，删除并更新所有引用

### 3.3 更新PLAN.md和SPEC.md

- PLAN.md反映真实进度（Phase 2/4已实现，不是"待开始"）
- SPEC.md补充PDF提取器的新定位（业务数据提取，非财务报表提取）
- 更新项目阶段描述，聚焦报告生成

### 3.4 明确两条报告路径的关系

当前存在两条路径：
1. **Skill路径**（主要）: `collect_data.py` → Claude分析 → `format_report.py`
2. **库路径**（次要）: `CompanyDataAggregator` → `CompanyReport` → `ReportFormatter`

在`data_collector.py`和`company.py`中添加注释说明skill是主要接口，库路径是非交互式API

---

## Phase 4：Skill改进（按需）

> 目标：让skill更好用
> 预计工作量：随Phase 2一起完成4.1，4.2等需求出现时再做

### 4.1 更新skill.md文档

- 添加`--pdf`和`--cache-hours`参数说明
- 更新数据源列表（含PDF年报可选）
- 添加PDF提取使用指南（何时用PDF vs Sina）

### 4.2 未来按需添加skill

- **quick-overview**: 快速概览（`--years 3 --skip-peers`，Claude写简要摘要）
- **pdf-extract**: PDF章节提取（"提取这份PDF的风险因素章节"）
- **deep-research**: 深度研究（已有skill，可集成公司数据）

**不现在做**，等有需求时再加

---

## 实施顺序

| 步骤 | 工作量 | 风险 | 价值 |
|------|--------|------|------|
| 1.1 修复硬编码年份 | 5min | 无 | 正确性 |
| 1.2 丰富公司概览 | 1-2hr | 低 | 报告质量 |
| 1.3 修复industry死代码 | 10min | 无 | 功能激活 |
| 1.4 添加缓存 | 1hr | 低 | 速度 |
| 2.1 TOC章节定位 | 2-3hr | 低 | PDF基础 |
| 2.2 MinerU集成 | 2-3hr | 低 | PDF能力 |
| 2.3 PDF业务数据采集 | 2-3hr | 中 | PDF增强报告 |
| 2.4 PDF高层接口 | 1hr | 低 | 易用性 |
| 3.1-3.4 清理文档 | 2hr | 无 | 清晰度 |
| 4.1 更新skill.md | 30min | 无 | 文档 |

**推荐执行**: Phase 1（一个会话）→ Phase 2（1-2个会话）→ Phase 3（半个会话）→ Phase 4.1（随Phase 2一起）

---

## 关键文件

| 文件 | 修改内容 |
|------|----------|
| `.claude/skills/company-report/scripts/collect_data.py` | 修复年份、丰富概览、industry传递、缓存、PDF业务数据 |
| `.claude/skills/company-report/scripts/format_report.py` | 丰富概览展示、PDF数据展示 |
| `.claude/skills/company-report/skill.md` | 新参数文档、PDF使用指南 |
| `xueqiu_finance/collectors/reports/pdf_extractor.py` | 新增`locate_chapter_pages()`方法 |
| `xueqiu_finance/collectors/reports/mineru_extractor.py` | **新文件** MinerU集成 |
| `docs/PLAN.md` | 反映真实进度 |
| `docs/SPEC.md` | PDF提取器新定位 |
| `docs/TASK.md` | 更新任务清单 |
| `docs/next.md` | 更新衔接信息 |

---

## 验证方式

1. **Phase 1**: 运行`/company-report 600585`，验证年份正确、概览丰富、industry数据提取、缓存生效
2. **Phase 2**: 准备一份PDF年报，运行`/company-report 600585 --pdf`，验证TOC解析、章节提取、MinerU回退
3. **Phase 3**: `python -c "import xueqiu_finance"` 验证导入正常，`pytest` 验证测试通过
4. 全程: `pytest` 保持通过，不引入回归

---

## 工作规范

- **使用子代理/代理组**加快进度，独立任务并行
- **每完成一项**，使用子代理独立审核
- 不做不必要的抽象，不过度工程
