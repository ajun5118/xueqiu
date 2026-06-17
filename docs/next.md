# 下次会话信息

> 本文件记录**下一次会话开始时**需要掌握的信息。
> 每次会话结束后由 hooks 自动更新。
> 会话开始时，AI 应**首先阅读本文件**以获取上下文。

---

## 当前状态

- **阶段**: Phase 2 - 公司报告模块 → PDF资料提取改进
- **进行中的任务**: Step 2 - TOC提取与章节定位
- **上次会话完成**: Step 0 (MinerU评估) + Step 1 (配置体系)

## 会话衔接要点

### 上次会话做了什么

- 完成 MinerU Agent API 三批测试（1-20页、13-32页、102-109页）
- 修复测试脚本：OSS上传签名问题、page_range参数支持
- 详细对比 MinerU vs pdfplumber 提取质量
- 写出评估报告 `docs/mineru_evaluation.md`
- **实现 Step 1 配置体系**:
  - 新建 `xueqiu_finance/config/pdf_extraction.yaml` — 完整YAML配置
  - 新建 `xueqiu_finance/config/pdf_config.py` — PDFExtractionConfig 加载器
  - 修改 `pdf_extractor.py` — 所有硬编码值迁移到配置
  - 更新 `config/__init__.py` 导出 PDFExtractionConfig
  - 子代理审核通过，修复 P1-P4 四个问题

### MinerU 评估结论（Step 0完成）

**核心结论: MinerU效果优秀，应以MinerU为主引擎**

| 场景 | 推荐引擎 | 原因 |
|------|----------|------|
| 章节定位 | MinerU | 标题层级识别远超关键词搜索 |
| MD&A表格 | MinerU | 列名更干净，表格聚合更完整 |
| 财务报表 | **必须MinerU** | pdfplumber严重缺失列（只有2列/4列） |
| 简单文本 | pdfplumber | 足够好，无需API调用 |

- Agent API无需Token，≤20页/次，需分批处理
- 表格输出为HTML格式（含colspan/rowspan），需HTML→DataFrame解析
- 标题层级识别优秀，可直接用于章节定位
- Precision API有content_list.json（含坐标），需Token

### 核心策略

1. **配置驱动** — 所有关键词、章节映射、表格类型规则外置到YAML
2. **先定位再提取** — TOC→章节→页面→表格，层层缩小范围
3. **分层策略** — MinerU为主 → pdfplumber本地回退 → 低置信度标注说明
4. **先易后难** — 先做配置和基础设施，再做复杂功能

### 计划的6个Step

| Step | 名称 | 状态 | 关键产出 |
|------|------|------|----------|
| 0 | 实验MinerU API效果 | ✅ 完成 | [评估报告](../docs/mineru_evaluation.md) |
| 1 | 配置体系设计与实现 | ✅ 完成 | pdf_extraction.yaml + PDFExtractionConfig |
| 2 | TOC提取与章节定位 | 🔄 下一步 | PDFTocExtractor + PdfSectionLocator |
| 3 | 表格类型分类体系 | ⬜ 待开始 | TableClassifier + 置信度评估 |
| 4 | MinerU API集成 | ⬜ 待开始 | MinerUClient + 双引擎策略 |
| 5 | 招股说明书提取 | ⬜ 待开始 | ProspectusExtractor + ProspectusCollector |

### 当前阻塞

- 无阻塞项，可直接开始 Step 1

### MinerU API 关键信息

- Agent轻量API: 无需Token, ≤20页, ≤10MB, 仅Markdown输出（含HTML表格）
- Precision API: 需Token, ≤200页, ≤200MB, 输出Markdown+JSON+ZIP
- page_range参数格式: "1-10"（在提交任务时指定，不是上传后）
- 每账号每天1000页优先级额度
- 输出格式: Markdown包含HTML表格（<table>）和标题层级（# ## ###）
- OSS上传不能设置Content-Type（签名不匹配问题已解决）

### 代码审计发现

**现有pdf_extractor.py的缺陷:**
1. 无章节定位能力 — 只有关键词搜索页面
2. 无表格类型分类 — 返回原始DataFrame无类型标注
3. 所有配置硬编码 — HEADER_KEYWORDS等4个常量无法扩展
4. 跨页合并列对齐错误 — _align_for_concat简单填充导致4列→2列
5. 财务报表提取失败 — 三大报表列数不对（pdfplumber只得到2列，应为4列）
6. 无边框表格无法识别 — pdfplumber line-based策略对此失效

**现有mdna_extractor.py的优势（可参考）:**
- 双策略章节定位（严格/宽松）
- 5级子节识别（L1-L3 + 展望 + 风险）
- YAML驱动的行业配置
- 表格分类11种类型
- 目录(TOC)检测和跳过

## 关键文件

| 文件 | 作用 |
|------|------|
| `scripts/test_mineru_api.py` | MinerU API测试脚本（待运行） |
| `collectors/reports/pdf_extractor.py` | 核心PDF提取引擎（需改进） |
| `collectors/reports/mdna_extractor.py` | HTML MD&A提取器（成熟，参考模式） |
| `collectors/reports/pdf_collector.py` | PDF ReportCollector适配器 |
| `models/report.py` | 数据模型（ReportDocument + ExtractedReport） |
| `D:\.claude\plans\compiled-whistling-toucan.md` | 完整计划文件 |

## 参考文档

| 文档 | 作用 | 何时读取 |
|------|------|----------|
| [TASK.md](../TASK.md) | 当前任务清单 | **每次会话首先阅读** |
| [AGENTS.md](AGENTS.md) | 子代理工作规范 | **使用子代理前必读** |
| [HISTORY.md](../HISTORY.md) | 开发历史 | 需要上下文时 |
| [ANNUAL_REPORT_STRUCTURE.md](ANNUAL_REPORT_STRUCTURE.md) | 年报结构文档 | 设计章节定位时 |

## 工作规范

### 子代理使用规范

**所有编码任务均使用子代理独立审核**（本次会话确认的规范）。
