# 下次会话信息

> 本文件记录**下一次会话开始时**需要掌握的信息。
> 每次会话结束后由 hooks 自动更新。
> 会话开始时，AI 应**首先阅读本文件**以获取上下文。

---

## 当前状态

- **阶段**: Phase 1 - 基础架构重构
- **进行中的任务**: 任务 1.2 实现 DataCollector 抽象基类
- **上次会话完成**: 目录结构重构（任务 1.1）

## 会话衔接要点

### 上次会话做了什么

- **完成了任务 1.1：目录结构重构**
  - 创建了新目录结构（collectors/, storage/, processing/, analysis/, reports/, api/, models/, utils/, config/, skills/, data/）
  - 迁移了核心模块到新位置
  - 更新了所有导入路径
  - 验证了所有模块导入正常
  - 详见 [HISTORY.md](HISTORY.md) 编号 `20260615-01`

### 遗留工作

- **任务 1.2**: 实现 DataCollector 抽象基类（待开始）
  - 定义抽象方法: fetch, fetch_batch, validate
  - 有完整的 docstring
  - 有类型注解
- **任务 1.3**: 实现 CollectorRegistry 注册表（依赖 1.2）
- **旧文件清理**: 旧位置的文件（client.py, models.py 等）需要清理

### 关键上下文

- 项目目标：模块化、可扩展的财务数据分析工具
- 当前架构：6 层（采集→存储→处理→分析→报告→API）
- 公司报告是核心数据源（PDF + 网页）
- **Hooks 已配置**：
  - SessionStart：新会话开始时提示读取 next.md
  - Stop：会话结束时自动清理临时文件 + 更新 next.md
- **新规范**: HISTORY.md 使用 `YYYYMMDD-NN` 编号，便于快速定位
- **权限已完善**: 大多数常用操作免人工确认

## 下次会话建议

1. **首先阅读 TASK.md** 确认当前任务状态
2. **阅读 HISTORY.md 索引表** 快速了解历史记录（通过编号定位）
3. **开始任务 1.2**: 实现 DataCollector 抽象基类
   - 参考 SPEC.md 第 4.1 节
   - 定义抽象方法: fetch, fetch_batch, validate
   - 确保有完整的 docstring 和类型注解

## 参考文档

| 文档 | 作用 |
|------|------|
| [TASK.md](TASK.md) | 当前任务清单（必读） |
| [AGENTS.md](AGENTS.md) | **子代理工作规范（使用子代理时必读）** |
| [HISTORY.md](HISTORY.md) | 开发历史（使用编号索引快速定位，如 `20260615-01`） |
| [SPEC.md](SPEC.md) | 规格说明书（设计时读） |
| [PLAN.md](PLAN.md) | 开发计划（阶段开始时读） |
| [FILES.md](FILES.md) | 项目结构（结构变更时读） |
| [DOCS_GUIDE.md](DOCS_GUIDE.md) | 文档体系说明（不清楚文档关系时读） |
