# 当前任务清单

> 最后更新: 2026-08-31
> 方向: v2.1 对话式智能分析报告 + 项目审视清理
> 定位: **开发阶段任务清单**（工具构建/维护）。公司研究（使用阶段）记录见 [RESEARCH.md](RESEARCH.md)，不在本清单。

---

## 近期完成（存储层/死代码退役，2026-08-31）

> 详见 [HISTORY.md #20260831-01](../docs/HISTORY.md#20260831-01-报告存储层路径迁移--datareports--reports_v2)（存储迁移）与 #20260831-02（死代码退役）

- [x] **报告存储层 data/reports → reports_v2 迁移收尾**：collect_data.py 写路径 → `reports_v2/raw/<代码>_<公司>`；format_report.py 报告输出 → `reports_v2/final/<代码>_<公司>`；industry_peers.py 报告库读取 → 扫描 reports_v2/raw；skill.md 路径引用同步
- [x] **旧 data/reports 存档**：移入 `data/_archive/data_reports_legacy_2026-08-31/`（非删除），确认稳定后可手动删
- [x] **数据源参考文档** `references/data_sources.md`（本日另建，见项目记忆）
- [x] **退役老管线（架构三步第1步）**：company/data_collector/原 formatter（1412 行死代码）移送备份 `_archive/dead_pipeline_2026-08-31/`；瘦身 formatter 只留 `format_shareholder_section`；清 __init__ 导出。子代理审核 P0/P1 清零
- [x] **编排上收（架构三步第2步）**：新建 `xueqiu_finance/pipeline.py` 唯一编排（`_run_step` 通用执行器/三级评论回退/collect/collect_to/print_summary/CLI）；skill collect_data.py 薄化 ~45 行；删死函数 `_fetch_xueqiu_comments_node`（127行）。子代理审核 P0/P1 清零
- [ ] **debug/intermediate 分类在 collect 侧按类分发**（迁移脚本已按类归位旧文件；collect 现仍只写 raw_category）

---

## 新增（2026-08-17 紫光国微采集）— 采集接口可用性改进（✅ 2026-08-24 完成）

> 来源: 紫光国微(002049) 采集踩坑（详见 [采集接口可用性与失败记录](采集接口可用性与失败记录.md)）。
> 实现: 2026-08-24 完成 P1×4+P2×3，回退检查点 commit `4f50a8b`，详见 HISTORY.md。

### 待改进项（按优先级）

- [x] **P1 采集结果记录失败原因**：collect_data.py 7 个采集步骤 try/except 记录 `_errors`（分类：限流/认证/接口失效/网络）；validation.py 新增 `_collect_errors` 汇总到 `_data_quality.errors`；控制台打印"⚠️ 数据源失败"段
- [x] **P1 东财 push2 统一封装**（重试+退避+冷却）：eastmoney/utils.py `_request_with_retry` 指数退避（2/5/10s）+连续3次60s冷却；`request_push2_stock` 补 `invt=2`；新增 `request_datacenter_with_fallback`（F10→datacenter-web v1 开放端点回退）
- [x] **P1 质量门控识别静默失败**：validation.py `_validate_overview` 新增 `fail` 级——price<=0/name空/market_cap None 判 fail（非 partial）；summary 增加 `overview_failed` 标记；控制台 ⚠️ 告警
- [x] **P1 peers 多源回退链显式化**：industry_peers.py `_fetch_peers_financials` 4 级回退（雪球签名→雪球简单cookie→东财 push2+datacenter→已研究报告库提取）；记录 `_source`/`_error`；collect_peers 透传
- [x] **P2 新浪 MD&A 年份覆盖预期管理**：business.py `collect_business_info` 对 announcements 中未出现的年份自动加入 `years_needing_fallback`（走 auto_download_pdf+MinerU）；修正 target_years 对齐年报实际（range(current_year-years, current_year)）；skill.md 明确预期
- [x] **P2 脚本编码统一**：collect_data.py 顶部加 `sys.stdout/stderr.reconfigure(encoding='utf-8')`
- [x] **P2 雪球 cookie 维护提示**：修正 cookie 路径（实际在 `xueqiu_nx/md5__1038_generator/.xueqiu_cookies.txt`，非"附件/xueqiu_cookies.json"）；`_check_xueqiu_cookie` 启动检测（JWT exp + 真实 API 探测 400016）；xueqiu_signed_client.py 新增 `XueqiuCookieError` + `direct_request`（签名失败降级直连 stock.xueqiu.com）
- [ ] **P2 可比公司财务批处理工具**：封装"从 data/reports/*/raw_data.json 提取同行业标的财务 + Tavily 补充"的批处理函数（已实现 `_fetch_peers_from_report_library` 单体提取，独立批处理工具待补）

---

## 新增（2026-08-11）— MinerU v4精准解析API支持 ✅

> 详情见 [HISTORY.md #20260811-01](../docs/HISTORY.md#20260811-01-mineru提取器升级--新增v4精准解析api200mb200页-token支持)

- [x] **mineru_extractor.py 支持 v4精准解析API**（200MB/200页/token）
  - [x] API版本自动选择（auto/v4/v1）+ token多来源加载
  - [x] v4完整流程：file-urls/batch → PUT上传 → extract-results/batch轮询 → zip下载解压
  - [x] v1保留为重命名`_v1_*`，可显式强制
  - [x] 配置新增 token/token_file/api_version/v4限制

### 验证

- [x] 藏格半年报大PDF（22.7MB/150页）MD&A章节：v4一次提取21秒（vs v1拆分5分钟+）
- [x] 关键数字与雪球API交叉验证一致
- [x] v1回退/缓存/显式v1正常

### 遗留（下次）

- [ ] **AH股超200MB超大PDF**：v4单文件限200MB/200页，需确认超大PDF分批策略
- [ ] **FILES.md 仍过时**：待更新

---

## 新增（2026-08-10 铖昌科技采集）— 半年报采集技能改进（待办）

> 来源: 铖昌科技(001270) 2026H1 采集踩坑（详见 [HISTORY.md #20260810-02](../docs/HISTORY.md#20260810-02-铖昌科技2026h1采集踩坑记录--半年报采集效率问题技能改进建议)）。用户将自行更新技能，此处登记待办。

### 待改进项（按优先级）

- [ ] **P1 数据源优先级文档化**：CLAUDE.md/skill 明确"财务数据雪球第一优先"，本次先调东财致中报数据缺失绕路
- [ ] **P1 雪球符号归一化**：XueqiuClient `_request`/`fetch_financial` 直接调用需传 `sz001270`（纯数字返回0条），应在 client 内部归一化或文档注明
- [ ] **P1 半年报采集支持**：collect_data.py 增加 `--report-period mid`（中报），走新浪公告PDF（zqbg）+pdfplumber 提取，避免半年报分析依赖手动链路
- [ ] **P2 单季拆分工具函数**：H1+Q1 → Q2单季（营收/成本/费用/净利 + 单季毛利率正确算法 `1−(单季成本/单季营收)`），半年报分析通用
- [ ] **P2 账龄/附注明细提取**：应收账龄、坏账计提比例等仅存于PDF财务报告附注，API无——封装按关键词定位页码的提取函数
- [ ] **P3 字段命名映射注释**：雪球 `operating_cost`(营业成本) vs `operating_costs`(营业总成本) 易混淆，加中文注释/校验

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
