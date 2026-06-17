# 下次会话信息

> 本文件记录**下一次会话开始时**需要掌握的信息。
> 每次会话结束后由 hooks 自动更新。
> 会话开始时，AI 应**首先阅读本文件**以获取上下文。

---

## 当前状态

- **阶段**: Phase 2 - 公司报告模块 → PDF资料提取改进
- **已完成**: Step 0 (MinerU评估) + Step 1 (配置体系) + Step 1.5 (word坐标法)
- **下一步**: Step 2 — TOC提取与章节定位

## 会话衔接要点

### 上次会话做了什么

1. **Step 1.5: word坐标法表格提取 — 验证与实施（完成）**
   - 实现 `_extract_table_by_words(page)` 核心方法（10+个私有方法）
   - 新增公共方法 `extract_tables_by_words(pages)`
   - 增强 `extract_tables_smart()` — 所有策略执行后选最佳结果
   - 重写 `extract_financial_statement()` — word法优先
   - 配置体系：`pdf_extraction.yaml` word_coord 配置节 + table_footer 关键词
   - PdfReportCollector 升级使用 `extract_tables_smart`
   - 子代理审核通过，10项问题修复

2. **验证结果：三大报表4列完整**
   | 年报 | 资产负债表 | 利润表 | 现金流量表 |
   |------|-----------|--------|-----------|
   | 2023 | ✅ 4列 | ✅ 4列 | ✅ 4列 |
   | 2024 | ✅ 4列 | ✅ 4列 | ✅ 4列 |
   | 2025 | ✅ 4列 | ✅ 4列 | ✅ 4列 |

### 方案对比（最终确认）

| 方案 | 列数 | 数据正确 | 优缺点 |
|------|------|---------|--------|
| lines策略 | 2列 | ❌ 严重缺失 | 只识别有边框线区域 |
| text策略 | 3列 | ⚠️ 部分合并 | 附注和数值混在一列 |
| **word坐标法** | **4列** | **✅ 完整正确** | 不依赖边框，自动检测列边界 |
| MinerU API | 4列 | ✅ 完整正确 | 依赖网络，有页数限制 |

### 下一步工作：Step 2 — TOC提取与章节定位

**核心任务**: 实现PDF目录(TOC)提取和章节定位能力

**设计要点**:
- `PDFTocExtractor`: 从PDF书签或文本中提取目录结构
- `PdfSectionLocator`: 基于目录定位章节起止页面
- YAML驱动的章节映射（年报/招股书不同章节结构）
- 参考 `mdna_extractor.py` 的双策略章节定位（严格/宽松）

**现有代码审计发现**:
- 现有 `pdf_extractor.py` 无章节定位能力（只有关键词搜索页面）
- `mdna_extractor.py` 有成熟的章节定位模式可参考
  - 双策略章节定位（严格/宽松）
  - 5级子节识别（L1-L3 + 展望 + 风险）
  - YAML驱动的行业配置
  - TOC检测和跳过

### 计划的Step

| Step | 名称 | 状态 | 关键产出 |
|------|------|------|----------|
| 0 | 实验MinerU API效果 | ✅ 完成 | [评估报告](../docs/mineru_evaluation.md) |
| 1 | 配置体系设计与实现 | ✅ 完成 | pdf_extraction.yaml + PDFExtractionConfig |
| 1.5 | word坐标法验证与实施 | ✅ 完成 | extract_tables_by_words() + 三年报验证 |
| 2 | TOC提取与章节定位 | ⬜ 待开始 | PDFTocExtractor + PdfSectionLocator |
| 3 | 表格类型分类体系 | ⬜ 待开始 | TableClassifier + 置信度评估 |
| 4 | MinerU API集成 | ⬜ 待开始 | MinerUClient + 双引擎策略 |
| 5 | 招股说明书提取 | ⬜ 待开始 | ProspectusExtractor + ProspectusCollector |

### 核心策略

1. **配置驱动** — 所有关键词、章节映射、表格类型规则外置到YAML
2. **先定位再提取** — TOC→章节→页面→表格，层层缩小范围
3. **分层策略** — word坐标法(本地主引擎) → MinerU(云端增强) → 低置信度标注
4. **先易后难** — 先做配置和基础设施，再做复杂功能

## 关键文件

| 文件 | 作用 |
|------|------|
| `collectors/reports/pdf_extractor.py` | 核心PDF提取引擎（已含word坐标法） |
| `collectors/reports/mdna_extractor.py` | HTML MD&A提取器（成熟，参考模式） |
| `collectors/reports/pdf_collector.py` | PDF ReportCollector适配器 |
| `xueqiu_finance/config/pdf_extraction.yaml` | PDF提取配置 |
| `xueqiu_finance/config/pdf_config.py` | 配置加载器 |
| `docs/mineru_evaluation.md` | MinerU评估报告 |
| `scripts/verify_word_coords_integration.py` | word坐标法验证脚本 |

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
