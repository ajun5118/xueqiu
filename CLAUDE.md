# 财务数据分析工具

A股上市公司财务数据获取与**对话式智能分析报告**工具（v2.1）。

## 当前状态

项目分两个阶段，记录互相独立、不混淆：

- **使用阶段（核心）**: 公司研究 — 用 company-report skill（`.claude/skills/company-report/skill.md`，5Phase流程）生成10+1框架报告；研究记录见 [docs/RESEARCH.md](docs/RESEARCH.md)，产物在 `data/reports/<代码>/`
- **开发阶段**: 工具构建/维护 — v2.1重构已完成（Phase A-F ✅），当前问题修复；任务见 [TASK.md](docs/TASK.md)，历史见 [HISTORY.md](docs/HISTORY.md)

**待解决问题**:

1. 同业peers映射不完整（半导体/环保等行业不在雪球screener预置映射）
2. AH股MD&A提取（新浪HTML不可用 + PDF过大超MinerU限制）
3. 分红合并（`dividend_fetcher.py` 未合并年中+年末分红）
4. 雪球Cookie需定期刷新
5. FILES.md 严重过时

## 会话衔接

> **每次对话开始时，先阅读 [docs/next.md](docs/next.md) 获取上下文，再阅读 [TASK.md](docs/TASK.md) 确认任务。**

## 编码规范

- 代码简洁明了、必要注释、避免重复代码、渐进式开发
- 公共 API 必须有 docstring 和类型注解；遵循 PEP8

## 子代理审核规范（强制）

> 以下任务必须使用子代理独立审核，不可自审：

| 任务类型 | 审核方式 |
|----------|----------|
| 抽象基类定义 / 核心接口设计 / 存储层实现 | 独立审核 |
| 复杂算法实现 / 关键模块迁移 | 独立审核 |
| 分析报告关键推算 | report-reviewer 独立审核 |

流程：主代理编码 → 启动审核子代理 → 发现问题修复后重审，循环直到通过 → 更新 TASK.md/HISTORY.md。子代理不可用时记录 HISTORY.md 并转自审，服务恢复后必须补审。

检查清单：符合 SPEC.md 架构、测试覆盖率>80%、边界/异常处理完善、类型注解完整、docstring 齐全、相关文档同步。

## 质量控制（每次工作必查）

- **工作前**: 读 next.md + TASK.md，检查阻塞项
- **工作中**: 代码简洁可复用、公共 API 有 docstring、TODO 立即记入 TASK.md
- **完成后**: 核心路径可运行；开发工作更新 TASK.md + HISTORY.md，研究工作更新 RESEARCH.md；最后更新 next.md

## 文档索引

| 文档 | 作用 | 何时查看 |
|------|------|----------|
| [next.md](docs/next.md) | **下次会话信息（衔接上下文）** | **每次工作前** |
| [RESEARCH.md](docs/RESEARCH.md) | **公司研究记录（使用阶段）** | 做研究/查研究结论时 |
| [TASK.md](docs/TASK.md) | 开发任务清单（开发阶段） | **每次工作前** |
| [HISTORY.md](docs/HISTORY.md) | 开发历史（工具构建/修复/测试） | 需要上下文时 |
| [SPEC.md](docs/SPEC.md) | 规格说明书（总纲+分册 spec/01-06） | 需求变更时 |
| [PLAN.md](docs/PLAN.md) | 开发计划（路线图、任务分解） | 阶段开始时 |
| [FILES.md](docs/FILES.md) | 项目结构 | 结构变更时 |
| [AGENTS.md](docs/AGENTS.md) | 子代理工作规范 | 使用子代理时 |

## 输出目录结构（`data/`）

`data/` 目录按用途分为三类：

| 目录 | 用途 | 内容示例 |
|------|------|----------|
| **`data/reports/`** | 最终报告产物 | `data/reports/<stock_id>/report.md`（分析报告）、`raw_data.json`（采集的原始数据JSON） |
| **`data/raw/`** | 原始源文件 | 从新浪下载的年报PDF (`raw/pdfs/<stock_id>/`)、原始API响应缓存 |
| **`data/intermediate/`** | 中间处理文件 | MinerU提取缓存 (`mineru_cache/`)、MD&A分段结果 (`mdna/`)、临时处理输出 |
| **`data/test/`** | 测试数据 | 单元测试、回归测试的输入输出 |
| **`data/_exports/`** | 导出文件 | Excel、PDF等导出产物 |
