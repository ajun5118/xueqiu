# 财务数据分析工具

多数据源的A股上市公司财务数据获取与分析工具。

## 当前状态

- **阶段**: Phase 1 - 基础架构重构
- **当前任务**: 目录结构重构（参见 [TASK.md](docs/TASK.md)）

## 会话衔接

> **每次对话开始时，先阅读 [docs/next.md](docs/next.md) 获取上下文，再阅读 [TASK.md](docs/TASK.md) 确认任务。**

## 编码规范

- 代码简洁、明了，添加必要注释
- 注意复用性，避免重复代码
- 新功能分步实施，渐进式开发
- 公共 API 必须有 docstring 和类型注解
- 遵循 PEP8 规范

## 质量控制（每次工作必查）

### 工作前
- [ ] 阅读 [docs/next.md](docs/next.md) 了解上下文
- [ ] 阅读 [TASK.md](docs/TASK.md) 确认今日任务
- [ ] 检查是否有阻塞项

### 工作中
- [ ] 代码简洁、可复用
- [ ] 公共 API 有 docstring 和类型注解
- [ ] 遇到 TODO 立即记录到 TASK.md

### 工作完成后
- [ ] 代码能正常运行（至少核心路径通过）
- [ ] 更新 [TASK.md](docs/TASK.md)（标记完成/未完成）
- [ ] 更新 [HISTORY.md](docs/HISTORY.md)（记录本次工作）
- [ ] 更新 [docs/next.md](docs/next.md)（为下次会话做准备）

## 文档索引

| 文档 | 作用 | 何时查看 |
|------|------|----------|
| [docs/next.md](docs/next.md) | **下次会话信息（衔接上下文）** | **每次工作前** |
| [TASK.md](docs/TASK.md) | 当前任务清单 | **每次工作前** |
| [AGENTS.md](docs/AGENTS.md) | **子代理工作规范（审核策略）** | **使用子代理时** |
| [SPEC.md](docs/SPEC.md) | 规格说明书（目标、架构、验收标准） | 需求变更时 |
| [PLAN.md](docs/PLAN.md) | 开发计划（路线图、任务分解） | 阶段开始时 |
| [HISTORY.md](docs/HISTORY.md) | 开发历史 | 需要上下文时 |
| [FILES.md](docs/FILES.md) | 项目结构 | 结构变更时 |
| [DOCS_GUIDE.md](docs/DOCS_GUIDE.md) | 文档体系说明 | 不清楚文档关系时 |
