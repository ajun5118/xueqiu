# 下次会话信息

> **上次工作**: 2026-07-15 — 项目全面审视：数据存储、MD&A拆分+子代理、PDF生成、规整清理
>
> **今日完成**:
> - 审视报告：4大类问题（数据存储分层、MD&A章节拆分+跨年合并+子代理分析、PDF报告生成、项目规整）
> - 更新 `docs/next.md`（本次会话衔接信息）
> - 更新 `docs/TASK.md`（新增13项审视发现任务，P0-P3 分级）
> - 更新 `docs/HISTORY.md`（追加 20260715-01 审视记录）
>
> **下次建议**: 从 P0 任务开始 — ①合并重复的 `md_to_pdf.py` 到 `scripts/md_to_pdf.py` ②清理根目录散落文件

## 当前状态

### 当前阶段: Phase 1（修复现有Skill）→ 审视后新发现13项待清理任务

### 审视发现的优先任务

| 优先级 | 任务 | 状态 |
|--------|------|------|
| 🔴 P0 | 合并 md_to_pdf.py（两份重复→scripts/md_to_pdf.py） | ⬜ 待执行 |
| 🔴 P0 | 清理根目录散落文件（CSV/PDF/XLSX→data/raw/） | ⬜ 待执行 |
| 🟡 P1 | MD&A 章节拆分（split_by_sections）+ 跨年合并脚本 | ⬜ 待执行 |
| 🟡 P1 | 统一数据目录为三层结构（raw/intermediate/reports） | ⬜ 待执行 |
| 🟡 P1 | 统一两套数据目录（data/+xueqiu_finance/data/→只用 data/） | ⬜ 待执行 |
| 🟢 P2 | 子代理并行分析 MD&A（跨年合并后分主题分析） | ⬜ 待执行 |
| 🟢 P2 | 评估 WeasyPrint 替代 reportlab 方案 | ⬜ 待执行 |
| ⚪ P3 | 清理 debug 文件、更新过时 FILES.md | ⬜ 待执行 |

### 之前待解决问题（延续）

1. **东方财富股吧URL格式** — 可参考 `E:\onedrive\eastmoney-spider\docs\eastmoney_api_reference.md`
2. **雪球签名客户端cookie过期** — Node.js脚本已验证可用，可暂不修
3. **行业peers映射不完整** — mining/锂矿不在预置映射中
4. **分红合并逻辑** — `dividend_fetcher.py` 未合并年中+年末分红

### 新增审视要点

5. **数据目录命名规范** — 建议 `{symbol}_{year}_{type}.{ext}` 模式（见审视报告§1.3）
6. **MD&A 章节规范化映射表** — 不同公司章节标题不同，需 `SECTION_NORMALIZE` 字典
7. **Sina MD&A 页HTML缓存** — 当前在 `.cache/sina/`，应归入 `data/raw/html/{symbol}/`
8. **MinerU 缓存三处分散** — `mineru_cache/`, `mineru_comprehensive/cache/`, `mineru_batch_output/` 应统一
9. **项目结构文档 `FILES.md` 严重过时** — 描述的是2026-06-12重构前的状态

### 关键文件

| 文件 | 说明 |
|------|------|
| `.claude/skills/company-report/scripts/collect_data.py` | 采集脚本（数据输出路径硬编码） |
| `xueqiu_finance/storage/manager.py` | StorageManager（设计目标vs实际使用不一致） |
| `data/reports/*/md_to_pdf.py` | PDF转换（两份重复代码） |
| `xueqiu_finance/collectors/reports/mdna_extractor.py` | MD&A提取（可扩展章节拆分） |
| `docs/FILES.md` | 项目结构文档（严重过时需更新） |
| `E:\onedrive\eastmoney-spider\docs\eastmoney_api_reference.md` | 东方财富API参考（用于修复股吧URL） |
| `E:\onedrive\xueqiu_nx\README.md` | 雪球WAF逆向参考（API分级策略） |
