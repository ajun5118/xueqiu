# 下次会话信息

> 本文件记录**下一次会话开始时**需要掌握的信息。
> 每次会话结束后由 hooks 自动更新。
> 会话开始时，AI 应**首先阅读本文件**以获取上下文。

---

## 当前状态

- **阶段**: Phase 2 - 公司报告模块 → PDF资料提取改进
- **已完成**: Step 0-1.8 (MinerU评估 + 配置体系 + word坐标法 + 全面测试)
- **下一步**: 修复测试发现的残余问题，或继续 Step 2 (TOC提取与章节定位)

## 会话衔接要点

### 本次会话做了什么

1. **创建PDF提取全面测试框架** (Step 1.8)
   - `xueqiu_finance/config/test_companies.yaml` — 7家测试公司配置
   - `scripts/pdf_extraction_test.py` — 全面测试脚本（基准快照逐行验证）
   - 17份PDF下载完成（通过新浪财经API，优先中文版）
   - 92个基准快照已生成

2. **测试公司矩阵与结果**
   | 公司 | 代码 | 行业 | 三大报表 | 子表格 | 关键问题 |
   |------|------|------|---------|--------|---------|
   | 海螺水泥 | 600585 | 水泥 | ✅ 3年通过 | ✅ 全部成功 | 基准公司 |
   | 中国石化 | 600028 | 化工 | ✅ 2年通过 | ✅ 大部分成功 | 部分缺项 |
   | 贵州茅台 | 600519 | 白酒 | ⚠️ 利润表/现金流量表4列 | ✅ 全部成功 | 2023资产负债表仅2列 |
   | 宁德时代 | 300750 | 动力电池 | ✅ 2年通过 | ✅ 全部成功 | 2个IndexError |
   | 比亚迪 | 002594 | 新能源 | ⚠️ 仅2024年通过 | ❌ 3个ERROR | 2023年全部失败 |
   | 招商银行 | 600036 | 银行 | ⚠️ 利润表通过 | ❌ 不适用 | 银行特殊格式 |
   | 中芯国际 | 688981 | 半导体 | ❌ 全部失败 | ❌ 全部失败 | PDF编码异常 |

3. **修复的bug**
   - `extract_financial_statement()` 第286行 DataFrame真值歧义
   - `_merge_cross_page_tables()` pd.concat列名重复InvalidIndexError
   - `_align_for_concat()` 列名对齐问题
   - `ensure_test_pdf()` 优先下载中文版（排除英文版）
   - 子表格搜索 `start_ratio=0.3` → `start_ratio=0.0`

4. **发现的残余问题** (记录在TASK.md)
   - 中芯国际PDF编码异常（需OCR/MinerU）
   - 比亚迪2023提取失败
   - IndexError在部分表格上
   - 茅台2023资产负债表仅2列
   - 招商银行InvalidIndexError残留

### 下一步工作

1. **修复残余问题** — IndexError、茅台资产负债表2列、招商银行InvalidIndexError
2. **继续 Step 2** — TOC提取与章节定位（待问题修复后）
3. **或 Step 4** — MinerU API集成（解决中芯国际等编码异常PDF）

### 计划的Step

| Step | 名称 | 状态 | 关键产出 |
|------|------|------|----------|
| 0 | 实验MinerU API效果 | ✅ 完成 | [评估报告](../docs/mineru_evaluation.md) |
| 1 | 配置体系设计与实现 | ✅ 完成 | pdf_extraction.yaml + PDFExtractionConfig |
| 1.5 | word坐标法验证与实施 | ✅ 完成 | extract_tables_by_words() + 三年报验证 |
| 1.8 | PDF提取全面测试+bug修复 | ✅ 完成 | 7家17份PDF × 10项测试 + 5个bug修复 |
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
| `scripts/pdf_extraction_test.py` | 全面测试脚本（多公司多年度基准快照验证） |
| `xueqiu_finance/config/test_companies.yaml` | 测试公司配置（7家公司+报表定义+表格关键词） |
| `data/test/` | 测试PDF目录（17份年报） |
| `data/test_snapshots/` | 基准快照目录（92个JSON文件） |
| `data/test_results/` | 测试结果目录 |
| `collectors/reports/pdf_extractor.py` | 核心PDF提取引擎（已修复3个bug） |
| `xueqiu_finance/config/pdf_extraction.yaml` | PDF提取配置 |

## 参考文档

| 文档 | 作用 | 何时读取 |
|------|------|----------|
| [TASK.md](../TASK.md) | 当前任务清单 | **每次会话首先阅读** |
| [AGENTS.md](AGENTS.md) | 子代理工作规范 | **使用子代理前必读** |
| [HISTORY.md](../HISTORY.md) | 开发历史 | 需要上下文时 |

## 工作规范

### 子代理使用规范

**所有编码任务均使用子代理独立审核**（本次会话确认的规范）。
