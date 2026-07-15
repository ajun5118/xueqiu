# 分册 03：报告生成层

> 对应目录：`xueqiu_finance/reports/`
> 最后更新：2026-06-29

---

## 1. 架构概览

```
reports/
├── company.py           # CompanyReport（库路径入口）
├── data_collector.py    # CompanyDataAggregator + CompanyReportData（数据整合）
├── formatter.py         # ReportFormatter（格式化输出）
├── industry_peers.py    # IndustryPeers + PeerCompany（同行对比）
├── dividend_fetcher.py  # DividendFetcher（分红数据）
└── formats/             # [placeholder] 多格式输出（未实现）
```

---

## 2. 两条报告路径

系统存在两条生成报告的路径：

### 路径 A：Skill 路径（主要）

```
用户: /company-report 600585
     │
     ▼
Skill 脚本 (collect_data.py)
  ├── collect_company_overview()    → 东方财富行情数据
  ├── collect_financial_metrics()   → 雪球财务数据
  ├── collect_business_info()       → 新浪 MD&A 数据
  ├── collect_dividend_data()       → 东方财富分红数据
  ├── collect_peer_comparison()     → 同行对比数据
  ├── [可选] collect_pdf_business_data() → PDF 业务数据
     │
     ▼
raw_data.json → Claude 分析解读 → format_report.py → Markdown 报告
```

**特点**：
- Skill 脚本编排采集流程
- Claude 参与分析解读，不是纯程序化
- 报告内容由 Claude 基于数据生成
- 灵活，可交互调整

### 路径 B：库路径（次要）

```
CompanyReport(symbol, years, format)
     │
     ▼
CompanyDataAggregator.collect()
  ├── XueqiuClient.fetch_financial()     → 财务数据
  ├── SinaCollector.fetch(data_type)     → 业务数据
  ├── EastMoneyClient.fetch_dividend()   → 分红数据
  ├── IndustryPeers.get_peers()          → 同行数据
     │
     ▼
CompanyReportData → ReportFormatter.format_markdown() → Markdown 报告
```

**特点**：
- 程序化调用，不需要 Claude 参与
- 报告结构固定，格式化器硬编码
- 适合批量生成或自动化场景
- 维护但不作为主发展方向

### 两条路径共享

- 所有采集器（XueqiuClient, EastMoneyClient, SinaCollector 等）
- 存储层（StorageManager）
- 数据模型（FinancialData, CompanyReportData 等）

---

## 3. 核心类

### 3.1 CompanyReportData（报告数据容器）

**文件**：`reports/data_collector.py`

```python
@dataclass
class CompanyReportData:
    """报告所需的全部数据"""
    symbol: str = ''
    name: str = ''
    org_type: int = 1
    industry_name: str = ''

    # 核心财务指标: {指标名: {年份: 值}}
    financial_metrics: Dict[str, Dict[str, Optional[float]]] = field(default_factory=dict)

    # 业务信息（来自MD&A）
    mdna_data: Dict = field(default_factory=dict)
    product_data: Dict = field(default_factory=dict)

    # 分红送转
    dividend_data: List[Dict] = field(default_factory=list)

    # 同行对比
    peers: List[PeerCompany] = field(default_factory=list)

    # 公司概览（来自东方财富）
    overview: Dict = field(default_factory=dict)
```

### 3.2 CompanyDataAggregator（数据采集整合器）

**文件**：`reports/data_collector.py`（382行）

多数据源编排器，组合多个 `DataCollector` 实例：

```python
class CompanyDataAggregator:
    """多数据源数据采集整合器"""

    def __init__(self, use_cache: bool = True): ...

    def collect(self, symbol: str, years: int = 5,
                industry: str = None) -> CompanyReportData: ...

    def collect_financial(self, symbol: str, years: int) -> Dict: ...
    def collect_business_info(self, symbol: str, industry: str) -> Dict: ...
    def collect_dividend(self, symbol: str, years: int) -> List[Dict]: ...
    def collect_peers(self, symbol: str, industry: str) -> List[PeerCompany]: ...
    def collect_latest_quarter(self, symbol: str) -> Dict: ...
```

**注意**：与 `collectors/base.py` 的 `DataCollector` 是不同的类：
- `DataCollector`: 单一数据源的抽象基类
- `CompanyDataAggregator`: 多数据源的编排器

### 3.3 ReportFormatter（报告格式化器）

**文件**：`reports/formatter.py`（687行）

```python
class ReportFormatter:
    """报告格式化器"""

    def __init__(self, data: CompanyReportData): ...

    def format_markdown(self) -> str: ...
    def format_summary(self) -> str: ...
```

**当前实现**：硬编码报告结构（公司概况 → 财务摘要 → 业务分析 → 分红 → 同行对比）。不使用模板系统。

### 3.4 CompanyReport（库路径入口）

**文件**：`reports/company.py`（303行）

```python
class CompanyReport:
    """公司财务分析报告生成器"""

    SUPPORTED_FORMATS = ('md', 'pdf', 'docx')

    def __init__(self, symbol: str, years: int = 5,
                 format: str = 'md', industry: str = None,
                 custom_indicators: List[str] = None): ...

    def generate(self) -> str: ...
```

**流程**：`CompanyDataAggregator.collect()` → `ReportFormatter.format_markdown()` → 输出

### 3.5 IndustryPeers + PeerCompany（同行对比）

**文件**：`reports/industry_peers.py`（290行）

```python
@dataclass
class PeerCompany:
    """可比公司"""
    symbol: str; name: str; industry: str = ''
    market_cap: float = 0; revenue: float = 0
    # ...

class IndustryPeers:
    """行业可比公司获取器"""
    def get_peers(self, symbol: str, industry: str = None) -> List[PeerCompany]: ...
```

### 3.6 DividendFetcher（分红数据）

**文件**：`reports/dividend_fetcher.py`（246行）

```python
class DividendFetcher:
    """分红送转数据获取器（东方财富）"""
    def fetch(self, symbol: str, years: int = 10) -> List[Dict]: ...
```

---

## 4. 报告内容结构（v2.1 10+1框架）

### 4.1 完整章节

| 章节 | 核心内容 | 数据源 | 生成方式 | 质量控制 |
|------|----------|--------|----------|----------|
| **§0 关键发现** | 3-5条核心判断，每句可追溯 | 全部数据 | AI综合提炼 | 不写空话，每句有数支撑 |
| **§1 公司概况** | 简介、行业、市值、股价、PE/PB | 东方财富+雪球 | 自动填充 | 纯数据，不解读 |
| **§2 商业模式** | 怎么赚钱、业务构成、收入结构 | MD&A+年报 | AI归纳 | 不臆想，年报说啥写啥 |
| **§3 行业分析** | 周期阶段、供需格局、产能状况 | MD&A+搜索 | AI分析 | 周期判断需标明依据 |
| **§4 财务深度** | 杜邦分解、现金流、费用结构、关键指标 | 雪球API | 自动计算+AI解读 | 公式严格，不编数 |
| **§5 业务经营** | MD&A核心、产品销量、研发（科技类展开） | MD&A(MinerU回退) | AI分析 | 引用必须在原文可查 |
| **§6 竞争优势** | 壁垒、品牌、核心资产、护城河 | MD&A+年报 | AI从事实推导 | 壁垒判断须有事实支撑 |
| **§7 控股股东** | 实控人、前十大股东、股权结构 | 东方财富API | 自动化+AI | 数据来自公开披露 |
| **§8 资本市场** | 融资史、增减持、回购、分红 | 东方财富+雪球 | 事实整理 | 纯事实，不做预测 |
| **§9 估值视角** | PE/PB历史分位、同行对比、驱动因素 | 雪球API | AI客观分析 | 不给目标价和买卖建议 |
| **§10 总结** | 综合判断+需跟踪的关键变量 | 全部数据 | AI汇总 | 每点判断可回溯到§X |
| **§N 附注** | 迭代追加的深化分析 | 按需 | AI按轮次追加 | 标明更新日期 |

### 4.2 行业特化变体

基线章节不变，以下情况触发变体：

**银行/保险类**：
- §3 行业分析 → 深度展开：监管环境、利率周期、信用周期
- §4 财务分析 → 替换指标：净息差(NIM)、不良率(NPL)、拨备覆盖率、资本充足率
- §5 业务分析 → 信贷结构、零售/对公占比、中间业务收入
- §6 竞争优势 → 客户基础、网点网络、风控能力

**科技/研发类**：
- §5 业务经营 → 深度展开：研发费用率、资本化比例、研发人员结构
- §6 竞争优势 → 技术壁垒、专利布局、生态粘性、数据资产
- 新增特化段落：技术路线、产品矩阵、迭代周期

**大宗商品/制造类**：
- §3 行业分析 → 深度展开：供需平衡表、产能周期、成本曲线位置
- §5 业务经营 → 成本结构（原材料/能源/人工占比）、单位成本趋势
- §6 竞争优势 → 资源储量（矿）、产能规模、区位优势

**消费品牌类**：
- §5 业务经营 → 核心大单品、价格带、渠道网络
- §6 竞争优势 → 深度展开：品牌力、老客复购、高端化能力

### 4.3 迭代机制

- 第1轮 → 完整报告（§0-§10）
- 第N轮（N≥2）→ 追加 §N 附注
  - 附注包含：分析主题、数据来源、Claude判断
  - 不修改已有§0-§10内容
  - 附注间可引用之前附注的结论
- 迭代由用户指令触发（"再深入分析一下成本结构"）

### 4.4 质量评估（自动+Claude）

**规则预筛**：
- 内容长度 < 100字 → 质量差
- 包含"详见附件"、"以PDF为准" → 质量差
- 非中文字符占比 > 30% → 质量差

**Claude判断**（规则筛不掉时）：
- 是否为完整的年报段落
- 是否存在明显乱码或截断
- 是否包含有意义的财务/业务数据

### 4.5 来源标注规范

#### 标注层级总表

```
Level 0: 雪球/东方财富API  → 不特别标注（默认来源）
Level 1: 新浪MD&A          → "据年报披露"
Level 2: PDF提取           → "据年报PDF（MinerU提取）"
Level 3: 搜索              → "据[具体来源名称]"
Level 4: 雪球评论          → "雪球社区高赞观点"
Level 5: AI判断            → 仅限§10总结章节
```

#### 各层级详细规则

##### Level 0 — 雪球/东方财富API（默认来源）
- **适用数据**: 财务指标、行情数据、可比公司、PE/PB、分红记录、股东数据
- **标注方式**: 报告中不特别标注来源
- **理由**: 这些API数据稳定可靠，且属于公开市场数据，频繁标注会影响可读性

##### Level 1 — 新浪MD&A/年报披露
- **适用数据**: 管理层讨论与分析、业务构成、成本结构、产品销量等年报文本
- **标注方式**: 段落后注明 `（据年报披露）`
- **示例**:
  ```
  2025年海螺水泥水泥熟料综合成本同比下降12元/吨。（据年报披露）
  ```
- **特殊情况**: 当 MD&A 数据来自 MinerU 回退时，升级为 Level 2

##### Level 2 — PDF提取（MinerU）
- **适用数据**: MinerU PDF回退提取的所有数据
- **标注方式**: 段落后注明 `（据年报PDF提取）`
- **示例**:
  ```
  2025年公司研发投入17.38亿元，占营收比例3.8%。（据年报PDF提取）
  ```

##### Level 3 — Tavily搜索/外部来源
- **适用数据**: 行业新闻、研报摘要、政策解读、市场数据等通过Tavily搜索获取的信息
- **标注方式**: 段落后注明 `（据[具体来源名称]）`
- **禁止标注**: ❌ "据网络搜索" ❌ "据公开信息" ❌ "据Tavily搜索"
- **来源名称提取规则**:
  | 域名 | 标注名称 |
  |------|----------|
  | eastmoney.com | 东方财富 |
  | cls.cn | 财联社 |
  | wallstreetcn.com | 华尔街见闻 |
  | yicai.com | 第一财经 |
  | caixin.com | 财新 |
  | ce.cn | 中国经济网 |
  | cnstock.com | 中国证券网 |
  | 其他 | 取域名主站名 |
- **示例**:
  ```
  2025年全国水泥产量18.8亿吨，同比下降5.2%。（据数字水泥网）
  多家券商预计2026年水泥价格有望企稳回升。（据财联社）
  ```
- **使用限制**:
  - 仅引用事实性数据（价格/产量/产能等）
  - 不引用投资建议、目标价、买卖评级
  - 不将搜索来源作为定量分析的唯一依据

##### Level 4 — 雪球社区评论
- **适用数据**: 雪球高赞讨论帖抽取的投资者观点
- **标注方式**: 引用段落后注明 `（雪球社区观点）`
- **示例**:
  ```
  部分投资者认为水泥行业已处于周期底部，估值具备安全边际。（雪球社区观点）
  也有投资者担忧需求下行周期可能持续，股价仍有下行空间。（雪球社区观点）
  ```
- **使用限制**:
  - 仅反映部分投资者观点，不代表市场整体
  - 不做定量分析引用
  - 每条观点需注明点赞数作为参考
  - ⚠️ 因Aliyun WAF限制，需通过Playwright浏览器交互采集

##### Level 5 — AI判断/综合分析
- **适用数据**: 综合多个数据源后的AI分析结论
- **标注方式**: 仅限 §0 关键发现 和 §10 总结
- **示例**:
  ```
  综合判断：海螺水泥基本面稳健，但短期内行业下行压力加大。
  ```
- **使用限制**: 仅在总结章节使用，不得在 §1-§9 的事实陈述中使用

#### 综合引用示例

```
§3 行业分析
2025年全国水泥产量18.8亿吨，同比下降5.2%。（据数字水泥网）
行业总利润仅为2021年高点的16%，过半规模企业亏损。（据年报披露）
产能利用率降至60%以下，为近十年最低水平。

§10 总结
综合来看，海螺水泥拥有行业内最低的成本结构和最优的资产负债表，
但行业供需格局的改善尚需时间。（AI综合判断）
```

#### 引用检查清单

- [ ] 所有数据点都有对应的来源标注
- [ ] 搜索来源标注了具体网站名称，非"据网络搜索"
- [ ] Level 5 AI判断仅出现在 §0/§10
- [ ] 雪球评论标注了"雪球社区观点"并有点赞数参考
- [ ] 缺失数据标注了"数据暂缺"，不编造
- [ ] 趋势判断覆盖至少2年数据
- [ ] "大幅/显著"等程度词附百分比数字

### 4.6 估值章节边界（强制）

§9 估值视角**允许**：
- PE/PB当前值与近5年历史分位
- PE/PB与同行的对比（偏高/偏低/一致）
- 估值驱动因素分析（利润驱动vs情绪驱动）

§9 估值视角**禁止**：
- "低估/高估"判断
- 目标价或合理估值区间
- "建议买入/卖出/持有"
- 未来股价预测

---

## 5. 未来方向（v2.1）

- **两条路径合并** — `format_report.py`（Skill路径）与 `formatter.py`（库路径）的格式化逻辑融合，Skill路径复用库路径的自动化分析能力
- **股东数据集成** — `EastMoneyClient.fetch_shareholders()` 接入采集管线
- **MinerU自动回退** — 新浪MD&A→质量判断→MinerU的全自动管线
- **搜索/评论补充** — Tavily搜索和雪球评论作为辅助源接入
- **PDF自动下载** — 根据年报公告列表自动下载PDF，无需用户手动提供目录
- `reports/formats/` 多格式输出在有需求时再实现
- 不建模板系统，报告结构由 skill.md 定义 + Claude 动态展开
