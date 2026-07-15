# 当前任务清单

> 最后更新: 2026-07-15
> 方向: v2.1 对话式智能分析报告 + 项目审视清理

---

## 新增（2026-07-15 审视）— 全部完成 ✅

### P0 — 已完成

- [x] **合并 md_to_pdf.py** → `scripts/md_to_pdf.py`（参数化路径+自动解析标题）
- [x] **清理根目录散落文件** 9个文件 → `data/raw/companies/600028/`
- [x] **统一数据目录为三层结构** `data/{raw,intermediate,reports}/`，废弃 `xueqiu_finance/data/pdfs/`
- [x] **废弃 xueqiu_finance/data/** 所有数据统一到根 `data/`，StorageManager 已更新
- [x] **MD&A 章节拆分** `mdna_extractor.py` 新增 `split_by_sections()` + 归一化映射
- [x] **MD&A 跨年合并函数** `merge_across_years()` + `save_section_files()`
- [x] **章节标题归一化映射** `SECTION_NORMALIZE` 字典（70+条目）
- [x] **统一 MinerU 缓存** 三处缓存已合并到 `data/intermediate/mineru_cache/`
- [x] **数据文件命名规范化** 统一路径硬编码更新（4处代码文件）

### 审视参考 — 外部可用资源

- [ ] **东方财富 API 文档** — `E:\onedrive\eastmoney-spider\docs\eastmoney_api_reference.md` 可用于修复股吧 URL
- [ ] **雪球 WAF 逆向参考** — `E:\onedrive\xueqiu_nx\README.md` 含 API 分级策略

---

## 已完成 ✅

### Phase A — 文档更新

- [x] SPEC.md — v2.1：对话式流程、质量门控、MinerU回退、10+1框架、估值边界
- [x] spec/03-reports.md — 10+1框架、行业变体、迭代机制、质量评估、来源标注、估值边界
- [x] spec/05-skills.md — 5Phase流程、核心原则、引用规范、质量门控、估值边界、迭代原则
- [x] PLAN.md — v2.1方向、PhaseA-F实施计划
- [x] TASK.md
- [x] skill.md — 全面重写：5Phase流程+10+1框架+质量门控+MinerU回退+行业变体+估值边界+迭代机制
- [x] next.md — 会话衔接信息

### Phase B — 股东数据集成

- [x] `CompanyReportData` 添加 `shareholder_data` 字段
- [x] `CompanyDataAggregator.collect_all()` 添加 `fetch_shareholders()` 调用
- [x] `collect_data.py` 添加股东数据采集步骤
- [x] `formatter.py` / `format_report.py` 添加 §7 控股股东章节
- [x] 测试验证：海螺水泥(600585) — 实际控制人+前十大股东+机构持仓+股东户数正常展示 ✅

### Phase C — skill.md全面重写

- [x] 对话式5Phase流程（需求理解→采集计划→质量门控→报告生成→迭代深化）
- [x] 10+1报告框架 + 行业特化变体
- [x] 质量门控规则（规则预筛 + Claude判断）
- [x] MD&A提取管线说明（新浪→MinerU自动回退）
- [x] 数据源标注规范 + 估值章节边界

### Phase D — MinerU自动回退

- [x] 采集层：`collect_business_info` 内部自动回退逻辑（`check_mdna_quality`/`find_pdf_for_year`/`extract_mdna_via_mineru`）
- [x] 质量判断：规则预筛（详见附件/空/乱码）
- [x] 接口兼容：返回值新增 `quality`/`mineru_fallback`/`notes` 字段，向后兼容
- [ ] PDF自动下载：从新浪公告列表获取PDF URL并下载（待后续实现）
- [ ] 缓存机制：复用MinerUExtractor已有缓存（待验证）

### Phase E — 报告框架合并

- [x] `analysis_core.py` — 新建共享分析模块（7个函数：compute_trend/assess_level/compute_cash_flow_quality/compute_dividend_analysis/compute_peer_rank/compute_overall_assessment/compute_dashboard）
- [x] `formatter.py` — 重构为调用analysis_core，消除70行重复逻辑，新增§7股东章节
- [x] `format_report.py` — 支持 `_auto_analysis` 字段回退（Claude分析为空时自动填充）
- [x] `collect_data.py` — 输出 `_auto_analysis` 字段
- [x] 审核修复 — 修复P1问题1项（股东格式化重复）、P2问题5项（trend方向/类型异常/梯队逻辑等）
- [x] 测试验证：海螺水泥(600585) 报告生成正常 ✅

---

## 进行中 🔄

### Phase F — 辅助源接入（P3）✅ 全部完成

- [x] **雪球高赞评论摘录** — 模块 `xueqiu_finance/collectors/xueqiu_comments.py`
  - [x] `XueqiuCommentCollector` 类（采集+格式化+情感判断）
  - [x] `collect_xueqiu_comments()` 便捷函数
  - [x] 集成到 `collect_data.py`（Step 7，`--skip-comments` 跳过）
  - [x] 数据完整性校验跳过（WAF拦截时留空不阻塞）
  - [ ] **WAF限制**：`xueqiu.com` 域名有Aliyun WAF，Python requests无法通过
        → 待实现：通过 Playwright 浏览器交互采集评论
- [x] **Tavily搜索行业数据补充** — 模块 `xueqiu_finance/search/tavily_search.py`
  - [x] `search_industry_info()` 搜索函数（Tavily API）
  - [x] `IndustrySearchData` 数据结构（统一输出格式）
  - [x] `build_search_queries()` 按行业/关注点生成查询
  - [x] 结果标注规范（注明具体来源，不做定量引用）
  - [ ] 需要设置 `TAVILY_API_KEY` 环境变量才可使用
- [x] ✅ **TAVILY_API_KEY 已配置** — 保存于 `.env` 文件（已加入 `.gitignore`），settings.py 自动加载
- [x] **报告标注规范文档** — [spec/03-reports.md §4.5](../docs/spec/03-reports.md#45-来源标注规范)
  - [x] Level 0-5 标注层级（含详细规则+示例+使用限制）
  - [x] 搜索来源具体化要求（域名→来源名称映射表）
  - [x] Level 5 AI判断仅限总结章节
  - [x] 引用检查清单

---

## 已知问题（待修复）

1. **银行MD&A编码问题** — 招商银行等新浪HTML版编码混乱，MD&A无法提取。Phase D已提供MinerU回退能力，但银行类报告的自动回退尚未端到端验证
2. ~~**海螺水泥2023年MD&A缺失**~~ — ✅ **已解决**：PDF自动下载+MinerU回退管线，无需用户提供PDF即可自动补全
3. **format_report.py 缺少 sys.path 设置** — 已修复（添加了PROJECT_ROOT路径插入）
4. **analysis_core.py 指标键名兼容** — 已修复（`_get_metric`支持带单位和不带单位键名）

---

## 文档索引

| 文档 | 作用 |
|------|------|
| [SPEC.md](./SPEC.md) | 规格说明书（v2.1 对话式智能分析） |
| [spec/03-reports.md](./spec/03-reports.md) | 报告生成分册（10+1框架） |
| [spec/05-skills.md](./spec/05-skills.md) | Skills分册（5Phase流程+质量控制） |
| [PLAN.md](./PLAN.md) | 开发计划（Phase A-F） |
| [next.md](./next.md) | 下次会话衔接 |
| [HISTORY.md](./HISTORY.md) | 开发历史 |
