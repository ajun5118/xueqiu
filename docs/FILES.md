# 项目结构

> 本文档描述项目的目录结构和关键文件，帮助快速了解代码组织。
> 最后更新: 2026-06-12

---

## 文档目录 (docs/)

| 文件 | 作用 | 层级 |
|------|------|------|
| [SPEC.md](./SPEC.md) | 项目规格说明书（目标、架构、接口、验收标准） | 战略层 |
| [PLAN.md](./PLAN.md) | 开发计划（路线图、里程碑、任务分解） | 执行层 |
| [TASK.md](./TASK.md) | 当前任务清单（每日更新） | 执行层 |
| [NEXT_PLAN.md](./NEXT_PLAN.md) | 下次工作计划（优先级、待完成项） | 执行层 |
| [HISTORY.md](./HISTORY.md) | 开发历史记录（已完成工作） | 记录层 |
| [FILES.md](./FILES.md) | 本文件，项目结构说明 | 辅助 |
| [DOCS_GUIDE.md](./DOCS_GUIDE.md) | 文档体系指南（文档关系、编写规范） | 辅助 |
| [SUMMARY.md](./SUMMARY.md) | 雪球 API 注意事项 | 参考 |

---

## 核心代码目录 (xueqiu_finance/)

### 当前结构（重构前）

```
xueqiu_finance/
├── __init__.py              # 包入口，导出公共 API
├── config.py                # 全局配置常量（URL、Headers 等）
├── client.py                # 雪球网 API 客户端
├── models.py                # 财务数据模型（FinancialData, ReportData, BusinessData）
├── mappings.py              # 字段映射加载器
│
├── eastmoney/               # 东方财富数据源
│   ├── __init__.py
│   ├── client.py            # EastMoneyClient
│   ├── config.py            # 配置常量
│   ├── field_maps.py        # 字段映射
│   ├── models.py            # 数据模型
│   └── utils.py             # 工具函数
│
├── indicators/              # 指标配置与计算
│   ├── __init__.py
│   ├── calculator.py        # IndicatorCalculator
│   ├── config.py            # IndicatorConfig
│   ├── mdna_config.py       # MD&A 配置
│   ├── general.yaml         # 一般行业指标配置
│   ├── bank.yaml            # 银行行业指标配置
│   ├── insurance.yaml       # 保险行业指标配置
│   └── securities.yaml      # 证券行业指标配置
│
├── mappings/                # 字段映射文件
│   ├── general.json         # 一般行业映射
│   ├── bank.json            # 银行行业映射
│   ├── insurance.json       # 保险行业映射
│   └── securities.json      # 证券行业映射
│
├── report/                  # 报告生成
│   ├── __init__.py
│   ├── data_collector.py    # 多数据源采集整合
│   ├── dividend_fetcher.py  # 分红送转获取
│   ├── formatter.py         # 报告格式化
│   ├── generator.py         # CompanyReport 生成器
│   └── industry_peers.py  # 行业可比公司
│
├── sina_bulletin.py         # 新浪财经公告获取
├── sina_extractor.py        # 新浪财经数据提取（HTML）
├── pdf_extractor.py         # PDF 表格提取
└── mdna_extractor.py         # MD&A 章节提取
```

### 目标结构（重构后）

```
xueqiu_finance/                    # 根包
├── __init__.py                    # 包入口，导出公共 API
├── config.py                      # 全局配置常量
│
├── collectors/                    # 数据采集层
│   ├── __init__.py
│   ├── base.py                    # DataCollector 抽象基类
│   ├── registry.py                # CollectorRegistry 注册表
│   ├── xueqiu.py                  # 雪球网采集器
│   ├── eastmoney.py               # 东方财富采集器
│   ├── sina.py                    # 新浪财经采集器
│   └── reports/                   # 公司报告采集
│       ├── __init__.py
│       ├── base.py                # ReportCollector 基类
│       ├── sina_bulletin.py       # 新浪财经公告获取
│       ├── pdf_extractor.py       # PDF 表格提取
│       └── mdna_extractor.py      # MD&A 章节提取
│
├── storage/                       # 数据存储层
│   ├── __init__.py
│   ├── base.py                    # DataStore 抽象基类
│   ├── raw.py                     # 原始数据存储
│   ├── processed.py               # 中间数据存储
│   ├── reports.py                 # 报告数据存储
│   └── manager.py                 # StorageManager
│
├── processing/                    # 数据处理层
│   ├── __init__.py
│   ├── pipeline.py                # ProcessingPipeline
│   ├── cleaner.py                 # 数据清洗
│   ├── transformer.py             # 数据转换
│   └── aggregator.py              # 数据聚合
│
├── analysis/                      # 分析引擎层
│   ├── __init__.py
│   ├── base.py                    # Analyzer 基类
│   ├── indicators.py              # 指标计算
│   ├── trends.py                  # 趋势分析
│   └── comparison.py              # 对比分析
│
├── reports/                       # 报告生成层
│   ├── __init__.py
│   ├── base.py                    # ReportGenerator 基类
│   ├── company.py                 # 公司分析报告
│   ├── industry.py                # 行业分析报告
│   ├── formats/                   # 格式输出
│   │   ├── __init__.py
│   │   ├── markdown.py            # Markdown 输出
│   │   ├── excel.py               # Excel 输出
│   │   ├── pdf.py                 # PDF 输出
│   │   └── docx.py                # Word 输出
│   └── templates/                 # 报告模板
│       ├── company_default.yaml
│       └── industry_default.yaml
│
├── api/                           # 数据接口层 (Skills 调用)
│   ├── __init__.py
│   ├── company.py                 # 公司数据 API
│   ├── industry.py                # 行业数据 API
│   └── utils.py                   # 接口工具函数
│
├── config/                        # 配置文件
│   ├── __init__.py
│   ├── indicators/                # 指标配置
│   │   ├── general.yaml
│   │   ├── bank.yaml
│   │   ├── insurance.yaml
│   │   └── securities.yaml
│   ├── mappings/                  # 字段映射
│   │   ├── general.json
│   │   ├── bank.json
│   │   ├── insurance.json
│   │   └── securities.json
│   └── templates/                 # 报告模板配置
│       ├── company_quick.yaml
│       ├── company_deep.yaml
│       └── industry_compare.yaml
│
├── models/                        # 数据模型
│   ├── __init__.py
│   ├── base.py                    # 基础模型
│   ├── financial.py               # 财务数据模型
│   └── report.py                  # 报告数据模型
│
├── skills/                        # Claude Code Skills
│   ├── company_analysis/
│   ├── industry_analysis/
│   └── portfolio_analysis/
│
└── utils/                         # 通用工具
    ├── __init__.py
    ├── cache.py                   # 缓存工具
    ├── http.py                    # HTTP 请求工具
    └── helpers.py                 # 通用辅助函数
```

---

## 数据目录 (data/)

```
data/                              # 数据目录 (gitignore)
├── raw/                           # 原始数据
│   ├── companies/                 # 按公司分
│   │   └── {symbol}/              # 如 600585/
│   │       ├── xueqiu/            # 雪球原始数据
│   │       ├── eastmoney/         # 东方财富原始数据
│   │       └── reports/           # 公司报告
│   │           ├── pdf/           # PDF 文件
│   │           └── html/          # HTML 缓存
│   └── industries/                # 按行业分
├── processed/                     # 中间数据
│   ├── companies/
│   └── industries/
└── reports/                       # 报告数据
    ├── companies/
    └── industries/
```

---

## 关键文件迁移清单

| 文件 | 当前位置 | 目标位置 | 状态 |
|------|----------|----------|------|
| `client.py` | `xueqiu_finance/client.py` | `collectors/xueqiu.py` | ⬜ 待迁移 |
| `eastmoney/` | `xueqiu_finance/eastmoney/` | `collectors/eastmoney/` | ⬜ 待迁移 |
| `sina_bulletin.py` | `xueqiu_finance/sina_bulletin.py` | `collectors/reports/sina_bulletin.py` | ⬜ 待迁移 |
| `sina_extractor.py` | `xueqiu_finance/sina_extractor.py` | `collectors/reports/web_extractor.py` | ⬜ 待迁移 |
| `pdf_extractor.py` | `xueqiu_finance/pdf_extractor.py` | `collectors/reports/pdf_extractor.py` | ⬜ 待迁移 |
| `mdna_extractor.py` | `xueqiu_finance/mdna_extractor.py` | `collectors/reports/mdna_extractor.py` | ⬜ 待迁移 |
| `indicators/` | `xueqiu_finance/indicators/` | `analysis/indicators/` | ⬜ 待迁移 |
| `report/` | `xueqiu_finance/report/` | `reports/` | ⬜ 待迁移 |
| `models.py` | `xueqiu_finance/models.py` | `models/financial.py` | ⬜ 待迁移 |
| `mappings.py` | `xueqiu_finance/mappings.py` | `config/mappings/` | ⬜ 待迁移 |
| `config.py` | `xueqiu_finance/config.py` | `config/` | ⬜ 待迁移 |

---

## 测试目录 (tests/)

```
tests/
├── __init__.py
├── conftest.py                    # pytest 配置
├── test_collectors/               # 采集器测试
│   ├── __init__.py
│   ├── test_xueqiu.py
│   ├── test_eastmoney.py
│   └── test_reports/
│       ├── test_pdf_extractor.py
│       └── test_mdna_extractor.py
├── test_storage/                  # 存储层测试
├── test_processing/               # 数据处理测试
├── test_analysis/                 # 分析引擎测试
├── test_reports/                  # 报告生成测试
└── test_api/                      # API 测试
```

---

## 其他文件

| 文件 | 说明 |
|------|------|
| `CLAUDE.md` | 项目规范（编码规范、项目维护、文档说明） |
| `gen_report.py` | 生成标准格式财务报表 Excel（中国石化示例） |
| `test_images/` | 年报 PDF 截图（用于测试 PDF 提取器） |
| `_reference/` | 参考资料 |
| `analysis/` | 分析脚本 |
