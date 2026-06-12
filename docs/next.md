# 下次会话信息

> 本文件记录**下一次会话开始时**需要掌握的信息。
> 每次会话结束后由 hooks 自动更新。
> 会话开始时，AI 应**首先阅读本文件**以获取上下文。

---

## 当前状态

- **阶段**: Phase 1 - 基础架构重构
- **进行中的任务**: 目录结构重构（任务 1.1）
- **上次会话完成**: 完善项目文档编号系统 + Git 配置 + 权限配置

## 会话衔接要点

### 上次会话做了什么
- **完善了 HISTORY.md 编号系统**
  - 编号规则: `YYYYMMDD-NN`（年月日-当日序号），例如 `20260612-01`
  - 文件开头新增索引表，包含编号、日期、主题、锚点链接
  - 所有历史记录（8条）已补全编号
  - 详见 [HISTORY.md](HISTORY.md) 索引表

- **更新了 DOCS_GUIDE.md**
  - 新增 HISTORY.md 编写规范（编号规则、索引表维护、锚点格式）

- **更新了 TASK.md**
  - 文件头部加入编号规则引用提示

- **更新了 next.md**
  - 加入 HISTORY.md 编号引用说明

- **Git 配置完善**
  - 设置全局配置：user.name, user.email, autocrlf, quotepath, push.default
  - 提交所有变更到本地仓库（56 个文件）
  - 推送到远程仓库 `origin/master`

- **权限配置完善**
  - 更新 `.claude/settings.local.json`
  - 添加 PowerShell(*), WebFetch(*), Read/Edit/Write/Glob/Grep(*) 通配权限
  - 添加常用 Skill 权限（code-review, simplify, verify, run）
  - 添加 MCP 工具通配权限（playwright, chrome-devtools, tavily）
  - 调整 `.gitignore` 将 settings.local.json 纳入版本管理

### 遗留工作
- **任务 1.1**: 目录结构重构（尚未开始实际代码迁移）
  - 需要创建新目录结构
  - 需要迁移现有文件到新位置
- **任务 0.1-0.3**: 文档体系制定（已完成）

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
3. **开始任务 1.1**: 目录结构重构
   - 创建新目录结构（collectors/, storage/, processing/, analysis/, reports/, api/, models/, utils/）
   - 迁移现有文件到新位置

## 参考文档

| 文档 | 作用 |
|------|------|
| [TASK.md](TASK.md) | 当前任务清单（必读） |
| [AGENTS.md](AGENTS.md) | **子代理工作规范（使用子代理时必读）** |
| [HISTORY.md](HISTORY.md) | 开发历史（使用编号索引快速定位，如 `20260612-02`） |
| [SPEC.md](SPEC.md) | 规格说明书（设计时读） |
| [PLAN.md](PLAN.md) | 开发计划（阶段开始时读） |
| [FILES.md](FILES.md) | 项目结构（结构变更时读） |
| [DOCS_GUIDE.md](DOCS_GUIDE.md) | 文档体系说明（不清楚文档关系时读） |
