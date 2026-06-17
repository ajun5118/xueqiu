# 下次会话信息

> 本文件记录**下一次会话开始时**需要掌握的信息。
> 每次会话结束后由 hooks 自动更新。
> 会话开始时，AI 应**首先阅读本文件**以获取上下文。

---

## 当前状态

- **阶段**: Phase 2 - 公司报告模块 → PDF资料提取改进
- **进行中的任务**: Step 1.5 — word坐标法表格提取（验证+实施）
- **上次会话完成**: Step 0 (MinerU评估) + Step 1 (配置体系) + word坐标法原型验证

## 会话衔接要点

### 上次会话做了什么

1. **Step 0: MinerU API 评估完成**
   - 三批测试（1-20页、13-32页、102-109页）
   - 评估报告 `docs/mineru_evaluation.md`

2. **Step 1: 配置体系实现完成**
   - `pdf_extraction.yaml` + `PDFExtractionConfig` + `pdf_extractor.py` 迁移
   - 子代理审核通过

3. **pdfplumber 财务报表缺失列根因分析**
   - 根因: 年报财务报表"项目"列和"上年数"列无边框线，lines策略只识别有线的2列
   - 垂直线 x=285~441（有边框），项目列(0~285)和上年列(441~595)无线

4. **word坐标法原型验证（重要发现！）**
   - pdfplumber 的 `extract_words()` 可获取每个文字的精确(x,y)坐标
   - 按y分行、按x分列，即可还原完整4列表格，**不依赖边框线**
   - 三大报表全部4列完整、数据正确 ✅

### word坐标法验证结果

| 报表 | 验证项 | 结果 |
|------|--------|------|
| 合并资产负债表 | 货币资金 70,229,347,994 / 68,382,205,847 | ✅ |
| 合并利润表 | 营业收入 91,029,615,303 / 141,157,206,613 | ✅ |
| 合并现金流量表 | 销售商品收到现金 100,983,809,524 | ✅ |

### 方案对比（更新）

| 方案 | 列数 | 数据正确 | 优缺点 |
|------|------|---------|--------|
| lines策略 | 2列 | ❌ 严重缺失 | 只识别有边框线区域 |
| text策略 | 3列 | ⚠️ 部分合并 | 附注和数值混在一列 |
| **word坐标法** | **4列** | **✅ 完整正确** | 不依赖边框，自动检测列边界 |
| MinerU API | 4列 | ✅ 完整正确 | 依赖网络，有页数限制 |

### 下一步工作：Step 1.5 — word坐标法深入验证与实施

**核心任务**: 在不同公司、不同年份、不同文档类型中测试word坐标法，发现问题并完善方案

**测试范围**:
1. 不同公司年报 — 验证列边界自动检测的鲁棒性
   - 制造业（海螺水泥 600585 — 已验证）
   - 金融业（如工商银行 601398 — 表格结构可能不同）
   - 科技业（如中兴通讯 000063 — 可能有研发投入表格）
   - 房地产（如万科 000002 — 可能有特殊报表格式）
2. 不同年份 — 同一公司不同年份的PDF格式变化
   - 600585_2023_年报.pdf（已有）
3. 招股说明书 — 完全不同的表格结构
   - 需要找到测试样本

**预期问题**:
- 列边界自动检测可能不准确（不同PDF排版差异）
- 多行表头、合并单元格的处理
- 非表格区域（页眉、页脚、段落文本）的过滤
- 跨页表格的word坐标法合并

**实施路径**:
1. 先广泛测试发现问题 → 记录到文档
2. 根据问题完善word坐标法算法
3. 集成到 `pdf_extractor.py` 作为 `extract_tables_by_words()` 方法
4. 在 `AnnualReportExtractor` 中增加自动切换逻辑（lines列数不足时切换word法）

### 计划的Step（更新）

| Step | 名称 | 状态 | 关键产出 |
|------|------|------|----------|
| 0 | 实验MinerU API效果 | ✅ 完成 | [评估报告](../docs/mineru_evaluation.md) |
| 1 | 配置体系设计与实现 | ✅ 完成 | pdf_extraction.yaml + PDFExtractionConfig |
| 1.5 | word坐标法验证与实施 | 🔄 进行中 | extract_tables_by_words() + 多样本测试 |
| 2 | TOC提取与章节定位 | ⬜ 待开始 | PDFTocExtractor + PdfSectionLocator |
| 3 | 表格类型分类体系 | ⬜ 待开始 | TableClassifier + 置信度评估 |
| 4 | MinerU API集成 | ⬜ 待开始 | MinerUClient + 双引擎策略 |
| 5 | 招股说明书提取 | ⬜ 待开始 | ProspectusExtractor + ProspectusCollector |

### 核心策略（更新）

1. **配置驱动** — 所有关键词、章节映射、表格类型规则外置到YAML
2. **先定位再提取** — TOC→章节→页面→表格，层层缩小范围
3. **分层策略** — word坐标法(本地主引擎) → MinerU(云端增强) → 低置信度标注
4. **先易后难** — 先做配置和基础设施，再做复杂功能

### MinerU 评估结论（Step 0完成）

- MinerU效果好，但word坐标法可作为**本地主引擎**，无需网络
- MinerU作为**云端增强**：处理word法无法解决的复杂版式
- 双引擎策略：word法(本地优先) + MinerU(云端补充)

### word坐标法原型代码（已验证，待集成）

```python
def extract_table_by_words(page, col_thresholds=None):
    """基于word位置提取表格（解决pdfplumber线条策略缺失列的问题）
    
    核心原理: extract_words()获取每个文字的精确坐标，
    按y坐标分行、按x坐标分列，还原完整表格——不依赖边框线。
    """
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    # 按y分行（5像素误差容限）
    # 自动检测列边界（x坐标密度峰值+间隙）
    # 按列阈值分配word到列
    # 返回二维字符串列表
```

### 代码审计发现

**现有pdf_extractor.py的缺陷:**
1. 无章节定位能力 — 只有关键词搜索页面
2. 无表格类型分类 — 返回原始DataFrame无类型标注
3. ~~所有配置硬编码~~ — ✅ 已迁移到YAML配置
4. 跨页合并列对齐错误 — _align_for_concat简单填充导致4列→2列
5. ~~财务报表提取失败~~ — ✅ word坐标法已验证可行，待集成
6. ~~无边框表格无法识别~~ — ✅ word坐标法不依赖边框线

**现有mdna_extractor.py的优势（可参考）:**
- 双策略章节定位（严格/宽松）
- 5级子节识别（L1-L3 + 展望 + 风险）
- YAML驱动的行业配置
- 表格分类11种类型
- 目录(TOC)检测和跳过

## 关键文件

| 文件 | 作用 |
|------|------|
| `scripts/test_mineru_api.py` | MinerU API测试脚本 |
| `collectors/reports/pdf_extractor.py` | 核心PDF提取引擎（需增加word法） |
| `collectors/reports/mdna_extractor.py` | HTML MD&A提取器（成熟，参考模式） |
| `collectors/reports/pdf_collector.py` | PDF ReportCollector适配器 |
| `models/report.py` | 数据模型 |
| `xueqiu_finance/config/pdf_extraction.yaml` | PDF提取配置 |
| `xueqiu_finance/config/pdf_config.py` | 配置加载器 |
| `D:\.claude\plans\compiled-whistling-toucan.md` | 完整计划文件 |
| `docs/mineru_evaluation.md` | MinerU评估报告（含根因分析） |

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
