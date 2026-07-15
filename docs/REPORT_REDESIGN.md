# 公司分析报告结构重设计

## Context

当前报告标题是"财务分析报告"，章节结构偏财务数字展示（财务指标占最大篇幅、业务分析只是"暂无数据"），但项目目标是**公司分析报告** — 业务分析是主角，财务指标是配角。

核心问题：
1. 标题写"财务分析报告"，项目定位是"公司分析报告"
2. 财务指标独立成章占最大篇幅，业务分析只是空壳
3. MD&A丰富数据（行业概况、主营业务、核心竞争力、展望、风险等）被浪费，全甩给Claude自由发挥
4. 可比公司数据孤立展示，没有融入竞争分析
5. 分红仅3行数据却独立成章

## 新报告结构

标题：`{公司名}({代码}) 公司分析报告`

| 编号 | 章节名 | 占比 | 生成方式 | 数据来源 | 必须 |
|------|--------|------|---------|---------|------|
| 一 | 公司概况 | 5% | 脚本 | overview + latest_quarter + industry | 是 |
| 二 | 行业与市场 | 15% | Claude | business.sections[行业概况] | 有数据时 |
| 三 | 商业模式 | 20% | Claude | business.sections[主营业务+收入成本] | 是 |
| 四 | 竞争优势 | 15% | Claude+脚本 | business.sections[核心竞争力] + peers | 是 |
| 五 | 经营分析 | 25% | Claude+脚本 | financial.metrics + business.sections[经营类] | 是 |
| 六 | 展望与风险 | 10% | Claude | business.sections[展望+风险] | 有数据时 |
| 七 | 股东回报 | 5% | 脚本+Claude | dividend | 是 |
| 八 | 综合评价 | 5% | Claude | 全部 | 是 |

**业务章节（二+三+四）占比50%，经营分析25%，其余25%**

### 各章节详细设计

**一、公司概况** — 基本信息卡片（名称、行业、市值、股价、PE/PB、换手率、最近一季概要）。脚本格式化，与现有基本一致，但把最新一季数据从"财务指标"移至此处。

**二、行业与市场** — 行业概况、周期位置、供需格局、核心驱动因素。Claude基于MD&A"行业概况"章节分析。

**三、商业模式** — 产品/服务结构、经营模式、收入来源、独特性。Claude基于MD&A"主营业务介绍"+"收入和成本分析"分析。**核心章节。**

**四、竞争优势** — 核心竞争力 + 可比公司对比。peers对比表由脚本格式化嵌入本章，Claude结合MD&A"核心竞争力"做解读，用peers数据验证/质疑优势。

**五、经营分析** — 整合MD&A经营数据与财务指标。子结构：5.1经营趋势（营收/利润/增速）5.2盈利质量（毛利率/净利率/ROE）5.3成本与效率 5.4现金流与资本配置。财务指标表嵌入本章而非独立成章。

**六、展望与风险** — 管理层展望 + 风险因素。Claude提炼展望合理性、识别关键风险。

**七、股东回报** — 分红记录 + 分红政策分析。分红表由脚本格式化，Claude简要评估分红政策。

**八、综合评价** — 跨维度总结。Claude从业务+财务两个维度判断投资价值，提供PE/PB参考但不做估值模型。

## 实施步骤

### Step 1: 重构 format_report.py

**文件**: `.claude/skills/company-report/scripts/format_report.py`

核心改动：
1. 标题改为"公司分析报告"
2. `build_report()` 签名改为接收 `claude_sections: dict`（7个子章节）而非 `(business_analysis, assessment)` 两个字符串
3. 新增8章结构，脚本格式化部分（公司概况、财务表、peers表、分红表）由内部函数生成
4. 新增 `format_compact_financial_table()` — 精简财务表（嵌入经营分析，非独立章节）
5. 新增 `_extract_business_sections()` — 从 `business.sections` 按关键词匹配提取指定类型的章节内容，供Claude分析时引用
6. peers对比表嵌入"竞争优势"章节

`claude_sections` 结构：
```python
{
    'industry': str,          # 二、行业与市场
    'business_model': str,    # 三、商业模式
    'competitive': str,       # 四、竞争优势
    'operations': str,        # 五、经营分析
    'outlook_risks': str,     # 六、展望与风险
    'shareholder_return': str, # 七、股东回报
    'assessment': str,        # 八、综合评价
}
```

### Step 2: 更新 skill.md

**文件**: `.claude/skills/company-report/skill.md`

关键改动：
1. 报告类型描述从"财务分析"改为"公司分析"
2. 新增Claude分析指引 — 明确每个章节应关注的分析维度和数据来源
3. 更新报告章节表

### Step 3: 小幅更新 validation.py

**文件**: `xueqiu_finance/collectors/validation.py`

改动：
1. `KEY_SECTION_PATTERNS` 新增 `("展望", ["展望", "未来发展", "经营计划"])`
2. 将 `_match_key_section()` 提取为公共函数，供 format_report.py 复用

### Step 4: 更新文档

- `docs/spec/03-reports.md` — 更新报告内容结构章节
- `docs/spec/05-skills.md` — 更新报告章节表
- `docs/SPEC.md` — 更新项目定位描述
- `docs/TASK.md` — 记录完成
- `docs/next.md` — 更新衔接信息

### 不改的文件

- `collect_data.py` — 数据采集逻辑不变，raw_data.json结构已包含所有需要的字段
- `collectors/financial.py` — 财务指标采集不变
- `collectors/business.py` — 业务数据采集不变
- `reports/industry_peers.py` — 可比公司获取不变
- `reports/formatter.py` — 库路径的ReportFormatter暂不同步（维护但不主发展）

## 验证方式

1. 用海螺水泥(600585)的raw_data.json生成新结构报告，确认8章结构正确
2. 用比亚迪(002594)的raw_data.json生成报告，确认数据缺失时标注正确
3. 确认脚本格式化部分（概况卡片、财务表、peers表、分红表）正确渲染
4. 确认Claude分析占位符正确显示
