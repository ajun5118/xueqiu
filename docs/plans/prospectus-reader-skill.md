# 招股说明书/意向书阅读 Skill 设计方案

> 创建日期：2026-07-27
> 状态：待实施

## Context

需要一个 Claude Code skill 来阅读和分析 A 股 IPO 招股说明书和招股意向书。项目已有 `company-report` skill 的成熟模式（阶段式工作流、Python 采集脚本、参考文档），以及 MinerU PDF 提取基础设施。`pdf_extraction.yaml` 中已有 `prospectus:` 章节配置骨架，但缺少完整的提取器和 skill 定义。

**目标**：创建 `prospectus-reader` skill，自动从巨潮资讯网下载 PDF，逐章提取关键数据，生成结构化分析报告。同时支持招股说明书和招股意向书，自动识别文档类型。

### 监管背景（实施时需注意）

当前 A 股招股说明书统一遵循 **《公开发行证券的公司信息披露内容与格式准则第57号》**（全面注册制下统一标准，适用主板/科创板/创业板）。北交所适用第46号准则。

**第57号准则章节顺序**（与早期版本有差异，配置 chapter_map.md 时需注意）：
1. 总则 → 2.一般规定（封面/扉页/目录/释义、概览、风险因素、发行人基本情况、业务与技术、财务会计信息与管理层分析、募集资金运用与未来发展规划、公司治理与独立性、投资者保护、其他重要事项、声明、附件） → 3.特别规定 → 4.附则

**第57号相对早期版本的关键变化**：
- "重大事项提示"与"本次发行概况"合并入"概览"章节（早期版本"本次发行概况"是独立章节）
- "财务会计信息与管理层分析"和"募集资金运用"前移至"业务与技术"之后
- 特别表决权股份和 VIE 架构移入"发行人基本情况"
- 风险因素须分三类：发行人相关、行业相关、其他风险

> ⚠️ 因此类型检测不应仅依赖"本次发行概况"章节名——在新准则下定价信息可能在"概览"章节。实施时 `detect_document_type()` 应同时扫描"概览"和"本次发行概况"两章，检查发行价格/发行日期关键词。

---

## 架构总览

```
xueqiu/.claude/skills/prospectus-reader/
├── skill.md                          # Skill 定义
├── scripts/
│   ├── collect_data.py               # PDF下载 + MinerU逐章提取 + 结构化数据
│   └── format_report.py              # 报告格式化
└── references/
    ├── _index.md                     # 文档类型选择逻辑
    ├── prospectus_full.md            # 招股说明书提取指南
    ├── letter_of_intent.md           # 招股意向书提取指南
    └── chapter_map.md                # 标准章节结构 + 数据提取目标
```

新增基础设施模块：
```
xueqiu_finance/collectors/cninfo/
├── __init__.py
├── client.py                         # CnInfoClient: 搜索+下载公告
└── models.py                         # 巨潮公告数据模型
```

---

## 实施步骤

### Step 1：创建 CnInfo 客户端模块

**文件**：`xueqiu_finance/collectors/cninfo/client.py`, `models.py`

- `CnInfoClient` 类：
  - `search_announcements(stock, searchkey, category, start_date, end_date)` → 搜索公告列表
  - `search_ipo_filings(company, filing_type)` → 搜索招股说明书/意向书
  - `download_pdf(announcement, save_dir)` → 下载 PDF 到本地
- API 端点：
  - 搜索：`POST https://www.cninfo.com.cn/new/hisAnnouncement/query`
  - 下载：`https://static.cninfo.com.cn/{adjunctUrl}`
- 数据模型 `CnInfoAnnouncement`：title, sec_code, sec_name, announcement_time, adjunct_url, announcement_id
- 处理未上市企业（无股票代码）：用 `searchkey` 关键词搜索

### Step 2：扩展 pdf_extraction.yaml

**文件**：`xueqiu_finance/config/pdf_extraction.yaml`

扩展现有 `prospectus:` 章节，补充完整的 12 章定义：
- 封面与释义、概览、本次发行概况、风险因素、发行人基本情况
- 业务与技术（含 sub_sections: 主要产品/客户/供应商/研发）
- 公司治理与独立性
- 财务会计信息（含 sub_sections: 主要财务指标/经营成果分析/资产负债分析）
- 募集资金运用、投资者保护、其他重要事项
- 每章配置：keywords, chapter_number, key_fields, table_types, sub_sections

### Step 3：创建 Skill 目录结构

```
mkdir -p xueqiu/.claude/skills/prospectus-reader/scripts
mkdir -p xueqiu/.claude/skills/prospectus-reader/references
```

### Step 4：实现 collect_data.py

**文件**：`xueqiu/.claude/skills/prospectus-reader/scripts/collect_data.py`

命令行：`python collect_data.py <company> [--type auto] [--pdf path] [--focus area] [--chapters ch1,ch2] [--cache-hours 24] [--output-dir data/ipo_reports] [--skip-download]`

主流程：
1. **解析公司名称/代码** — `resolve_company()`
2. **获取 PDF** — 本地路径 or CnInfoClient 自动下载
3. **检测文档类型** — 解析 TOC，检查"本次发行概况"是否含发行价格/发行日期 → prospectus or letter
4. **逐章 MinerU 提取** — 核心循环：
   - `PdfExtractor.locate_chapter_pages()` 解析目录页码
   - 遍历章节定义，`MinerUExtractor.extract_chapter()` 提取每章
   - `MinerUExtractor.parse_tables()` 解析表格
   - 按章存储 markdown + tables + headings
5. **结构化数据提取** — 每章应用特定提取逻辑，产出结构化字段
6. **质量校验** — 章节完整性、财务数据交叉校验
7. **输出** — `raw_data.json`

关键设计：
- **大 PDF 处理**：逐章提取（每章 10-50 页），MinerU 自带 20 页/批拆分 + 10MB 文件拆分 + 缓存
- **意向书处理**：在 Step 3 检测到缺失定价信息时标记 `_doc_type: "letter"`，后续提取正常进行
- **复用现有模块**：MinerUExtractor, PdfExtractor, PDFExtractionConfig

### Step 5：实现 format_report.py

**文件**：`xueqiu/.claude/skills/prospectus-reader/scripts/format_report.py`

- 读取 `raw_data.json` + Claude 分析文本
- 12+1 报告框架格式化
- 意向书特殊处理：S2 发行概况标注缺失定价字段
- 财务表格格式化（三大报表、主要指标）

### Step 6：创建参考文档

4 个文件：
- `_index.md`：文档类型选择逻辑流程图
- `prospectus_full.md`：招股说明书完整提取指南（12 章全量）
- `letter_of_intent.md`：意向书提取指南（标注缺失字段，建议后续补充）
- `chapter_map.md`：标准章节结构 + 每章关键数据点 + 表格类型 + 板块差异

### Step 7：编写 skill.md

**文件**：`xueqiu/.claude/skills/prospectus-reader/skill.md`

核心内容：
- **触发条件**：招股说明书、招股意向书、IPO分析、prospectus
- **参数表**：company, --type, --pdf, --focus, --chapters, --cache-hours, --skip-download, --output-dir
- **工作流 5+1 阶段**：文档获取 → 类型检测 → 逐章提取 → 质量控制 → 报告生成(+审核) → 迭代深化
- **12+1 报告框架**：S0 关键发现 → S1 公司概况 → S2 发行概况 → S3 业务模式 → S4 行业分析 → S5 风险评估 → S6 财务深度 → S7 治理与独立性 → S8 募集资金运用 → S9 投资者保护 → S10 综合评价 → S11 附录 → SN 迭代附注
- **数据源表**：MinerU(PDF提取), CnInfo(PDF下载), Tavily(行业补充)
- **质量控制规则**：数据不编造、来源标注层级、估值边界

### Step 8：集成测试

- 用近期科创板 IPO 招股说明书测试完整流程
- 用招股意向书测试类型检测和缺失标注
- 验证章节提取完整性和报告质量

---

## 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| PDF 提取策略 | **逐章提取** | 300-500 页 PDF 整体提取会超时超限；逐章支持缓存粒度和部分结果 |
| CnInfo 模块位置 | **xueqiu_finance/collectors/cninfo/** | 通用基础设施，未来可复用（下载年报等） |
| 类型检测策略 | **提取"本次发行概况"章节检查定价关键词** | 标题不可靠，章节内容是确定性指标 |
| 报告框架 | **12+1** (非 10+1) | IPO 分析需额外章节：发行概况、风险评估、募集资金运用、投资者保护 |

---

## 招股说明书标准章节结构

按中国证监会《公开发行证券的公司信息披露内容与格式准则》统一格式：

| # | 章节 | 关键词 | 关键数据目标 | 提取方式 |
|---|------|--------|-------------|----------|
| 0 | 封面/扉页/目录/释义 | 封面, 扉页, 释义 | 公司法定名称、上市交易所、保荐人、审计机构、律师 | TOC解析 + MinerU 前5页 |
| 1 | 概览 | 概览 | 概要财务数据、上市亮点 | MinerU |
| 2 | 本次发行概况 | 本次发行概况, 发行概况 | **发行价格, 发行数量, 发行日期, 承销商, 募集资金总额, 发行费用** | MinerU + 表格解析 |
| 3 | 风险因素 | 风险因素 | 风险类别、风险数量、关键风险描述 | MinerU 文本提取 |
| 4 | 发行人基本情况 | 发行人基本情况 | 注册资本, 成立日期, 历史沿革, 股权结构, 实际控制人, 前十大股东 | MinerU + 表格解析 |
| 5 | 业务与技术 | 业务与技术 | 业务模式, 行业分类, 主要产品/客户(Top5)/供应商(Top5), 研发投入/人员, 核心技术/专利 | MinerU + 重度表格提取 |
| 6 | 公司治理与独立性 | 公司治理, 独立性 | 董监高结构, 独立性声明, 关联交易, 同业竞争 | MinerU |
| 7 | 财务会计信息 | 财务会计信息, 管理层讨论 | **3年三大报表, 主要财务指标, 经营成果分析** | MinerU + 重度表格提取（最重章节100+页） |
| 8 | 募集资金运用 | 募集资金运用 | 募投项目明细, 投资额, 建设期, 预期收益 | MinerU + 表格解析 |
| 9 | 投资者保护 | 投资者保护 | 稳定股价预案, 股利分配政策 | MinerU |
| 10 | 其他重要事项 | 其他重要事项 | 重大合同, 诉讼/仲裁, 对外担保 | MinerU |
| 11 | 声明 | 声明 | （跳过，样板文件） | 跳过 |
| 12 | 附件 | 审计报告, 法律意见书 | （可选） | 可选 MinerU |

### 招股意向书 vs 招股说明书差异

| 差异点 | 招股说明书 | 招股意向书 |
|--------|-----------|-----------|
| 发行价格 | ✅ 有 | ❌ 缺失（标注"【】元"） |
| 发行日期 | ✅ 有 | ❌ 缺失 |
| 最终发行数量 | ✅ 有 | ❌ 缺失 |
| 网下/网上发行数量 | ✅ 有 | ❌ 缺失 |
| 承销商/保荐人 | ✅ 有 | ✅ 有 |
| 募集资金总额 | ✅ 确切数字 | ⚠️ 可能为区间 |
| 其余章节 | 完整 | 完整 |

---

## 12+1 报告框架

| 章节 | 核心内容 | 数据来源 | 生成方式 |
|------|----------|----------|----------|
| **S0 关键发现** | 3-5条核心判断，每句可追溯 | 全部数据 | AI综合提炼 |
| **S1 公司概况** | 法定名称、注册信息、成立日期、行业分类、拟上市板块 | 章节Ch4+TOC | 自动化填充 |
| **S2 发行概况** | 发行价格、数量、日期、募集资金总额、承销商、发行费用（意向书标注缺失） | 章节Ch2 | 自动化+缺失标注 |
| **S3 业务模式** | 收入模式、产品/服务结构、行业地位 | 章节Ch5 | AI归纳 |
| **S4 行业分析** | 行业分类、市场规模、竞争格局、增长趋势 | 章节Ch5 + Tavily搜索 | AI分析 |
| **S5 风险评估** | 主要风险类别、风险严重性评估、风险缓释 | 章节Ch3 | AI结构化提取 |
| **S6 财务深度** | 3年财务趋势、杜邦分解、现金流、关键指标 | 章节Ch7 | 自动计算+AI解读 |
| **S7 治理与独立性** | 董监高结构、实际控制人、关联交易、独立性 | 章节Ch4+Ch6 | AI分析 |
| **S8 募集资金运用** | 投资项目、金额、建设期、预期收益 | 章节Ch8 | 自动化+AI评估 |
| **S9 投资者保护** | 稳定股价预案、分红政策、锁定期 | 章节Ch9 | 自动化填充 |
| **S10 综合评价** | 整体评估、关键跟踪变量、优势/关注点 | 全部数据 | AI汇总 |
| **S11 附录** | 原始数据表格、财务报表明细、交叉索引 | 章节Ch7,Ch12 | 自动化填充 |
| **SN 迭代附注** | 用户追问的深化分析 | 按需 | AI按轮次追加 |

---

## 质量控制规则

### 数据真实性（强制）

| 规则 | 说明 |
|------|------|
| **不编造** | 任何数据点必须来自提取结果或API |
| **不推测** | 缺失标注"数据暂缺"，不用外部知识填补 |
| **不预测** | 不写"预计上市后大涨"、"有望成为行业龙头" |
| **不模糊** | "研发投入较高"需附具体数字和占比 |

### 来源标注层级

```
Level 0: MinerU提取 → "据招股书第X章"
Level 1: CnInfo下载 → "据巨潮资讯网"
Level 2: Tavily搜索 → "据[具体来源名称]"
Level 3: AI判断 → 仅限S10综合评价章节
```

### 章节级校验

| 章节 | 校验规则 | 不合格处理 |
|------|----------|-----------|
| 本次发行概况 | 至少2个关键字段；prospectus类型必须有定价 | 标注缺失，继续 |
| 风险因素 | 至少3个风险项 | 警告，继续 |
| 发行人基本情况 | 必须含公司名称和注册信息 | 错误（关键） |
| 业务与技术 | 必须含营收数据 | 警告，继续 |
| 财务会计信息 | 至少2年财务数据 | 不足2年则报错 |
| 募集资金运用 | 至少1个募投项目 | 警告，继续 |

### 财务数据交叉校验

- 资产负债表：总资产 = 总负债 + 所有者权益（容差 1%）
- 利润表：营收 - 营业成本 = 毛利（容差 1%）
- 现金流量表：经营+投资+筹资 = 净变动（容差 1%）

---

## 复用的现有基础设施

| 模块 | 文件路径 | 用途 |
|------|----------|------|
| MinerUExtractor | `xueqiu_finance/collectors/reports/mineru_extractor.py` | PDF 逐章提取（含缓存、拆分、API 调用） |
| PdfExtractor | `xueqiu_finance/collectors/reports/pdf_extractor_base.py` | TOC 解析、章节页码定位 |
| PDFExtractionConfig | `xueqiu_finance/config/pdf_config.py` | 读取 prospectus 章节配置 |
| table_classifier | `xueqiu_finance/collectors/reports/table_classifier.py` | 表格类型分类（已支持 prospectus） |
| format_shareholder_section | `xueqiu_finance/reports/formatter.py` | 股东信息格式化（可复用） |

---

## 验证方法

1. **CnInfo 模块**：用已知 IPO 公司（如近期上市科创板公司）测试搜索和下载
2. **类型检测**：分别用招股说明书和意向书 PDF 测试自动识别
3. **章节提取**：验证 12 章节提取完整性，检查表格解析质量
4. **报告生成**：人工审核 12+1 框架报告质量，核对数据准确性
5. **端到端**：`/prospectus-reader <公司名>` 完整流程测试
