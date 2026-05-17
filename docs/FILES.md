# 项目文件结构说明

## 当前结构

```
xueqiu-finance/
├── CLAUDE.md              # 项目简介、文档管理规则
├── README.md              # 项目说明
├── docs/                  # 文档目录
│   ├── PLAN.md            # 重构计划
│   ├── HISTORY.md         # 开发历史（只追加）
│   ├── SUMMARY.md         # API特点、注意事项汇总
│   ├── NEXT_PLAN.md       # 下次工作内容
│   └── FILES.md           # 本文件
│
├── xueqiu_finance/        # 核心模块目录
│   ├── __init__.py        # 模块入口，导出主要类
│   ├── config.py          # 配置常量（URL、Headers等）
│   ├── client.py          # XueqiuClient 客户端
│   ├── models.py          # FinancialData, ReportData 数据模型
│   ├── mappings.py        # Mapping 加载器
│   └── mappings/          # 字段映射文件
│       ├── general.json   # 一般行业 (org_type=1)
│       ├── bank.json      # 银行 (org_type=2)
│       ├── insurance.json # 保险 (org_type=3)
│       └── securities.json # 证券 (org_type=4)
│
├── _backup/               # 旧文件备份目录
│   └── finance/           # 旧代码
│
└── data/                  # 输出数据目录（可选）
```

## 文件说明

### 文档文件

| 文件 | 说明 |
|------|------|
| CLAUDE.md | 项目入口文档 |
| README.md | 项目说明 |
| docs/PLAN.md | 重构详细设计 |
| docs/HISTORY.md | 开发过程记录 |
| docs/SUMMARY.md | API参数、注意事项 |
| docs/NEXT_PLAN.md | 下次任务 |
| docs/FILES.md | 本文件 |

### 核心模块

| 文件 | 说明 |
|------|------|
| xueqiu_finance/config.py | 配置常量 |
| xueqiu_finance/client.py | XueqiuClient 入口类 |
| xueqiu_finance/models.py | FinancialData, ReportData 数据模型 |
| xueqiu_finance/mappings.py | Mapping 加载器 |
| xueqiu_finance/__init__.py | 模块入口 |

## 扩展说明

项目采用模块化设计，后续可：
- 添加新模块到 `xueqiu_finance/` 目录
- 创建独立目录实现特定功能（如分析、导出等）

## 更新记录

- 2026-05-17: 包名改为 xueqiu_finance
- 2026-05-17: 重构完成，创建新模块结构
- 2026-05-17: 初始创建