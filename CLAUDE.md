# 财务数据分析工具

多数据源的A股上市公司财务数据获取与分析工具。

## 当前状态

- **阶段**: 重构 — 以报告生成为核心
- **当前任务**: 修复现有Skill + PDF业务数据提取（参见 [TASK.md](docs/TASK.md) 和 [REFACTOR_PLAN.md](docs/REFACTOR_PLAN.md)）

## 会话衔接

> **每次对话开始时，先阅读 [docs/next.md](docs/next.md) 获取上下文，再阅读 [TASK.md](docs/TASK.md) 确认任务。**

## 编码规范

- 代码简洁、明了，添加必要注释
- 注意复用性，避免重复代码
- 新功能分步实施，渐进式开发
- 公共 API 必须有 docstring 和类型注解
- 遵循 PEP8 规范

## 子代理审核规范（强制）

> **以下任务类型必须使用子代理进行独立审核，不可自审。**

### 必须使用子代理审核的任务

| 任务类型 | 审核方式 | 原因 |
|----------|----------|------|
| **抽象基类定义** | **独立审核** | 影响后续所有代码，接口设计必须严谨 |
| **核心接口设计** | **独立审核** | 对外契约，变更成本高 |
| **存储层实现** | **独立审核** | 核心基础设施，数据可靠性关键 |
| **复杂算法实现** | **独立审核** | 容易引入隐蔽 bug |
| **关键模块迁移** | **独立审核** | 功能完整性必须保证 |

### 审核流程（强制）

```
1. 主代理完成编码
2. 启动审核子代理（Agent 工具，subagent_type: general-purpose）
3. 子代理审查代码，输出审核报告
4. 如发现问题：
   ├── 主代理修复
   ├── 重新提交子代理审核
   └── 循环直到通过
5. 如子代理服务不可用：
   ├── 记录到 HISTORY.md（说明原因：服务端 PathDomainError 等）
   ├── 转为自审模式
   └── 后续必须补审（服务恢复后重新提交审核）
6. 审核通过后，更新 TASK.md 和 HISTORY.md
```

### 审核检查清单

#### 架构合规
- [ ] 符合 SPEC.md 定义的架构
- [ ] 接口定义完整
- [ ] 依赖关系合理

#### 代码质量
- [ ] 测试覆盖率 > 80%
- [ ] 边界条件已处理
- [ ] 异常处理完善
- [ ] 类型注解完整

#### 文档同步
- [ ] 公共 API 有 docstring
- [ ] 复杂逻辑有注释
- [ ] 相关文档已更新

### 历史记录

- **2026-06-15**: DataStore 抽象基类因子代理服务不可用（PathDomainError）转为自审，已记录于 HISTORY.md 编号 `20260615-04`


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
| [REFACTOR_PLAN.md](docs/REFACTOR_PLAN.md) | **重构计划（以报告生成为核心）** | **执行重构时** |
| [AGENTS.md](docs/AGENTS.md) | **子代理工作规范（审核策略）** | **使用子代理时** |
| [SPEC.md](docs/SPEC.md) | **规格说明书（总纲+分册）** | 需求变更时 |
| [spec/01-collectors.md](docs/spec/01-collectors.md) | 采集层规格 | 修改采集器时 |
| [spec/02-storage.md](docs/spec/02-storage.md) | 存储层规格 | 修改存储层时 |
| [spec/03-reports.md](docs/spec/03-reports.md) | 报告生成规格 | 修改报告生成时 |
| [spec/04-pdf-extraction.md](docs/spec/04-pdf-extraction.md) | PDF提取规格 | 修改PDF提取时 |
| [spec/05-skills.md](docs/spec/05-skills.md) | Skills规格 | 修改/新增Skill时 |
| [spec/06-config.md](docs/spec/06-config.md) | 配置体系规格 | 修改配置时 |
| [PLAN.md](docs/PLAN.md) | 开发计划（路线图、任务分解） | 阶段开始时 |
| [HISTORY.md](docs/HISTORY.md) | 开发历史 | 需要上下文时 |
| [FILES.md](docs/FILES.md) | 项目结构 | 结构变更时 |
| [DOCS_GUIDE.md](docs/DOCS_GUIDE.md) | 文档体系说明 | 不清楚文档关系时 |
