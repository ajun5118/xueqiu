# Company-Report References 目录

本目录存放按行业分类的公司分析指南、报告模板，以及**数据源参考手册**。

## 目录结构

```
references/
├── _index.md               ← 本文件，索引
├── data_sources.md         ← ★ 数据源参考手册（从哪拿/怎么拿/可替换性/格式与保存/质量控制）
├── mining.md               ← 采矿/资源类（含钾肥/锂/铜/煤炭等）
├── banking.md              ← 银行/保险类（框架，待完善）
├── tech.md                 ← 科技/研发类（框架，待完善）
├── consumer.md             ← 消费品牌类（框架，待完善）
├── manufacturing.md        ← 制造/大宗商品类（框架，待完善）
├── default.md              ← 缺省模版（无匹配行业时使用）
└── templates/
    ├── mining_template.md      ← 采矿资源类报告模板
    ├── banking_template.md     ← 银行保险类报告模板
    ├── tech_template.md        ← 科技研发类报告模板
    └── default_template.md     ← 缺省报告模板
```

## 行业类型选择机制

```
用户请求分析某公司
    │
    ├── 用户指定 --industry → 使用指定行业指南
    │
    ├── Claude初步分析判断行业类型
    │   ├── 从公司名称/主营描述识别关键词
    │   ├── 从雪球API返回的行业分类识别
    │   └── 从MD&A文本中识别
    │   │
    │   ├── 匹配 references/ 中某行业 → 使用对应指南
    │   └── 无匹配 → 使用 default.md 缺省指南
    │
    └── Claude也可选择自行探索性分析
```

## 行业映射参考

| 公司特征 | 行业类型 | 指南文件 |
|----------|---------|---------|
| 钾肥/锂/铜/煤炭/石油/矿业/盐湖/矿 | mining | `mining.md` |
| 银行/保险/证券/金融 | banking | `banking.md`（框架） |
| 科技/软件/半导体/电子/通信/人工智能 | tech | `tech.md`（框架） |
| 白酒/食品/饮料/家电/服装/日化 | consumer | `consumer.md`（框架） |
| 水泥/钢铁/化工/机械/汽车/制造 | manufacturing | `manufacturing.md`（框架） |

> 关键词映射仅供参考。Claude 可根据对公司的理解自行选择更合适的行业类型，
> 也可在实际分析中探索新的行业类型，后续补充到本目录。

## 数据源参考

**采集任何数据前，先读 [`data_sources.md`](data_sources.md)** —— 它规划了 10+1 框架各章节数据从哪拿、怎么拿、源之间如何回退替换、产出格式与保存位置、以及质量控制门控规则。skill.md 的数据源与反爬段落只做流程编排，采集知识统一以此文件为准。
