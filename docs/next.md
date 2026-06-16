# 下次会话信息

> 本文件记录**下一次会话开始时**需要掌握的信息。
> 每次会话结束后由 hooks 自动更新。
> 会话开始时，AI 应**首先阅读本文件**以获取上下文。

---

## 当前状态

- **阶段**: Phase 2 - 公司报告模块
- **进行中的任务**: 无
- **上次会话完成**: 任务 2.0-2.7 全部完成（8 个任务），任务 2.8-2.10 待开始

## 会话衔接要点

### 上次会话做了什么

- **任务 2.0: 清理遗留重复代码** — 删除 10 项遗留文件/目录，更新导入路径
- **任务 2.1: 解决命名冲突** — DataCollector → CompanyDataAggregator + 向后兼容别名 + 修复硬编码年份
- **任务 2.2: 修复 analysis/ 模块** — YAML 文件迁移到 analysis/，indicators/ 改为兼容性垫片
- **任务 2.3: ReportDocument 数据模型** — ReportDocument + ExtractedReport 数据类
- **任务 2.4: ReportCollector 抽象基类** — 4 个抽象方法 + name 验证
- **任务 2.5: SinaReportCollector 适配器** — 委托到 SinaBulletinFetcher/SinaReportAnalyzer/MDnAExtractor
- **任务 2.6: PdfReportCollector 适配器** — 委托到 AnnualReportExtractor
- **任务 2.7: ReportCache** — get/put/is_fresh/invalidate + 过期自动清理

### 遗留工作

- **任务 2.8**: 改进跨页表格合并（pdf_extractor.py）
- **任务 2.9**: 改进财务报表提取（pdf_extractor.py）
- **任务 2.10**: 添加单元测试（Phase 2 新增代码的测试）

### 关键审核发现（已修复）

1. **ReportCollector.__init_subclass__** 的 `__abstractmethods__` 检查无效 → 移至 `__init__`
2. **ReportCache.lstrip** 语义错误 → 改为 `_normalize_symbol` 前缀判断
3. **ReportCache.invalidate** UnboundLocalError → 提前赋值 filename

### 关键文件

| 文件 | 作用 |
|------|------|
| `collectors/reports/base.py` | ReportCollector 抽象基类 |
| `collectors/reports/sina_collector.py` | SinaReportCollector 适配器 |
| `collectors/reports/pdf_collector.py` | PdfReportCollector 适配器 |
| `collectors/reports/cache.py` | ReportCache 缓存管理 |
| `models/report.py` | ReportDocument + ExtractedReport 数据模型 |
| `reports/data_collector.py` | CompanyDataAggregator（原 DataCollector） |

## 参考文档

| 文档 | 作用 | 何时读取 |
|------|------|----------|
| [TASK.md](TASK.md) | 当前任务清单 | **每次会话首先阅读** |
| [AGENTS.md](AGENTS.md) | 子代理工作规范 | **使用子代理前必读** |
| [HISTORY.md](HISTORY.md) | 开发历史 | 需要上下文时 |
| [SPEC.md](SPEC.md) | 规格说明书 | 设计时读 |
| [PLAN.md](PLAN.md) | 开发计划 | 阶段开始时读 |

## 工作规范

### 子代理使用规范

**所有编码任务均使用子代理独立审核**（本次会话确认的规范）。
