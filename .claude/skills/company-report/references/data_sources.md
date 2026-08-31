# Company-Report 数据源参考手册（data_sources.md）

> **作用**：10+1 框架报告的**权威数据源参考** — 规划数据从哪来、怎么拿、源之间怎么互相替换、产出格式与保存位置、质量控制。
> **定位**：skill.md 的"数据源 / 反爬注意事项 / MD&A提取管线"知识沉淀在此，skill.md 仅做交互与流程编排，此处存可复用采集经验（见 [[skill-arch-decision-2026-08-29]]：skill 薄委托、可复用逻辑下沉）。
> **维护**：任何源端点/字段/鉴权变化，改本文件对应小节即可，**一处修改，全局生效**。

---

## 0. 总览：报告所需数据 → 来源映射

10+1 框架各章节所需的每类数据，标出其**主源**与**备用（回退）源**。回退链详见【二】。

| 报告章节 | 所需数据 | 主源（第一优先） | 备用源（回退顺序） | 访问级别 |
|----------|---------|-----------------|--------------------|----------|
| §1 公司概况 | 简介、行业、估值指标 | 雪球 F10 `company.json` + `quote.json` | 东财 push2 `stock/get`（行情） | 🟢 雪球免签名 |
| §4 财务深度 | 三大表、指标、杜邦、现金流 | 雪球 `finance/cn/*`（indicator/income/balance/cash_flow） | 东财 datacenter-web `RPT_*` 报表 | 🟢 双免签名 |
| §5 业务经营 | MD&A、产品销量、研发 | 新浪 MD&A HTML | MinerU(PDF年报) → 巨潮 PDF | 🟢 HTML/PDF |
| §2 股东 | 十大股东、股东户数、实际控制人 | 雪球 F10 `top_holders/holders` | 东财 F10 股东数据 | 🟢 |
| §8 资本市场 | 增减持、回购、分红历史 | 雪球 F10 `skholderchg/bonus` | 东财 分红/股东数据 | 🟢 |
| §3 行业分析 | 可比公司 peers | 雪球 `screener/quote/list` | 东财 push2 `ulist` → **报告库提取** → Tavily | 🟢→手动 |
| §7/§9 估值 | PE/PB 历史分位、同行对比 | 雪球 `quote.json`(含分位字段) | 东财 push2 / 历史报告 | 🟢 |
| Phase 1.5 社区线索 | 股吧/社区帖子+评论、作者画像 | **东财股吧 guba** | 雪球社区（Playwright 绕 WAF） | 🟢 / 🔒 |
| 行业外部数据/研报 | 行业景气、政策、量价 | Tavily 搜索 | —（不保证量化） | 🟢 需 API key |

**经验法则**：
- 雪球 是财务+行情+股东+peers 的**第一优先**（免签名，字段最全）。
- 东财 datacenter-web 是财务的**可靠回退**（完全开放无 TLS 检测）。
- Phase 1.5 社区线索以东财股吧为主源，雪球社区作补充（受 WAF 限制）。
- MD&A 优先走网页版，旧年份/质量差自动走 MinerU(PDF)。

---

## 一、数据源规划（从哪里获取）

项目接入的数据源共 7 类。按"报告依赖 + 访问稳健性"排序：

| 优先级 | 数据源 | 域名/入口 | 覆盖的数据 | 访问门槛 | 稳健度 |
|--------|--------|-----------|-----------|----------|--------|
| ⭐ 第一 | **雪球（财务/行情/F10）** | `stock.xueqiu.com` | 财务三大表+指标、F10、行情、peers 主 | 🟢 需有效 `xq` cookie，**免 md5 签名** | 高（cookie 需维护） |
| ⭐ 第一 | **东方财富（datacenter）** | `datacenter-web.eastmoney.com` | 财务报表、业绩摘要、龙虎榜 | 🟢 完全开放，无签名 | 极高 |
| ⭐ 第一 | **东方财富（push2）** | `push2.eastmoney.com` | 行情报价、批量行情、市值 | 🟢 免签名但**限流** | 中高（TLS+限流） |
| 🟢 Phase1.5 | **东方财富股吧 guba** | `guba.eastmoney.com` | 帖子+评论、作者画像 | 🟢 需 Referer+Cookie，无 TLS | 高 |
| 🟢 补充 | **新浪财经** | `finance.sina.com.cn` | MD&A 业务文本 | 🟢 | 中（仅近 3-4 年） |
| 🔄 回退 | **MinerU（PDF 年报）** | 本地 MinerU API | MD&A、风险因素、股东章节 | 🟢 本地服务 | 高（有缓存） |
| 📄 补充 | **巨潮 cninfo** | `www.cninfo.com.cn` | 年报/半年报 PDF 下载 | 🟢 需 orgId+Referer | 高 |
| 🔌 按需 | **Tavily 搜索** | Tavily API | 行业数据、研报摘要 | 🟢 需 API key | 中（外部） |
| 🔒 受限 | **雪球社区（社交）** | `xueqiu.com` | 帖子、评论、用户时间线 | 🔒 **必须 Playwright 浏览器** | 低（WAF） |

---

## 二、获取方式与可替换性（怎么拿 + 谁能顶替谁）

### 2.1 各数据源获取要点

#### 🟢 雪球 `stock.xueqiu.com`（免签名直连）

> 行情/财务/ F10 端点**无需 md5 签名**，纯 requests 带一个形似浏览器的 UA + 有效 `xq_a_token`/`xqat` cookie 即可。

**端点族**（`?symbol=SZ300308&type=all&is_detail=true&count=5`）:

| 端点 | 返回 |
|------|------|
| `/v5/stock/finance/cn/indicator.json` | 主要财务指标（每股收益、ROE、毛利率、营收/净利同比、周转等） |
| `/v5/stock/finance/cn/income.json` | 利润表（营收、成本、净利、归母 `net_profit_atsopc`、投资收益、所得税） |
| `/v5/stock/finance/cn/balance.json` | 资产负债表 |
| `/v5/stock/finance/cn/cash_flow.json` | 现金流量表 |
| `/v5/stock/f10/cn/company.json` | 公司简介、主营业务、所属行业、法人、员工数、实控人 |
| `/v5/stock/f10/cn/top_holders.json` | 十大股东（`items`/`times`/`total`/`quit`） |
| `/v5/stock/f10/cn/holders.json` | 股东户数变化（`items`） |
| `/v5/stock/f10/cn/skholderchg.json` | 高管增减持（`items`） |
| `/v5/stock/f10/cn/bonus.json` | 分红送配（`items`/`addtions`/`allots`） |
| `/v5/stock/f10/cn/skholder.json` | 高管名册 |
| `/v5/stock/capital/longhu.json` | 龙虎榜（`items`/`items_size`） |
| `/v5/stock/batch/quote.json?symbol=...` | 批量报价（`extend=detail`） |
| `/v5/stock/quote.json?symbol=...&extend=detail` | 单股详情（市值、PE、PB、流通股） |
| `/v5/stock/screener/quote/list.json` | peers 行业列表（`type=sha`、`order_by`、`order`） |

**字段约定（英文缩写，勿用中文）**：`revenue` 营业总收入、`operating_costs` 营业成本、`net_profit_atsopc` 归母净利、`contract_liabilities` 合同负债、`ar_and_br` 应收票据+账款、`inventory` 存货、`non_operating_income/payout` 营业外收支。indicator 中值多为 `[值, 同比]` 二元组。

**访问门槛区分（关键）**：
- `400016 遇到错误，请刷新页面或重新登录` = **业务登录校验**（token 缺失/失效），带有效 token 即好，**非 WAF**。
- **110KB 阿里 WAF 挑战页**（`text/html`，含 `aliyun_waf_aa/oo/00` 元标签与 `_waf_bd8ce2ce37` token，HTTP 200）= **必须真实浏览器执行 WAF JS**，纯 requests 无法绕过。

**代码格式**：沪 `SH600519`、深 `SZ300308`、北 `BJ899050`、港 `HK00700`、美 `.AAPL`、基金 `F004685`。

#### 🟢 东方财富 datacenter-web `datacenter-web.eastmoney.com`（完全开放）

> **财务数据最可靠回退**，无 TLS 指纹检测，无需登录。

统一端点 `GET /api/data/v1/get`：

| 参数 | 示例 |
|------|------|
| `reportName` | `RPT_DMSK_FN_INCOME`(利润表) / `RPT_DMSK_FN_BALANCE`(资产负债表) / `RPT_DMSK_FN_CASHFLOW`(现金流) / `RPT_LICO_FN_CPD`(业绩摘要) |
| `columns` | `ALL` |
| `filter` | `(SECURITY_CODE="600519")` |
| `pageNumber` / `pageSize` | `1` / `50` |
| `sortColumns` / `sortTypes` | `NOTICE_DATE` / `-1` |
| `source` / `client` | `WEB` / `WEB` |

**JSONP 处理**：去掉 `callback` 参数即直接返回 JSON；或保留后剥离 `callback_name(...)` 包装。**必须带 `Referer: https://data.eastmoney.com/`**。

**反爬级别实测**：⭐⭐ 无，Python requests 稳定。

#### 🟢 东方财富 push2 `push2.eastmoney.com`（行情，TLS 指纹+限流）

> 单股/批量行情。**会限流**（`RemoteDisconnected`），必须有重试退避 + 批量≥1s 间隔。

- 单股：`GET /api/qt/stock/get?secid=1.600519&fields=f43,...`
- 批量：`GET /api/qt/stock/ulist/get` 或 `clist/get`
- **secid**：`1.`=上海(600/601/603/605/688)，`0.`=深圳(000/002/003/300/301)
- **价格放大**：`f43: 121050` = 1210.50 元（**×100**，除以 100 用）
- 参数：`ut=b2884a393a59ad64002292a3e90d46a5`、push2 行情补 `invt=2`（兼容性差异）
- **TLS/JA3 指纹检测**：`stock/get`、`clist/get` 高频被断连。替代：datacenter 拿个股、push2his 拿 K 线
- 反爬：`rc:102` 或 `RemoteDisconnected` = 被识别限流；用**独立 Session** 或 `curl_cffi`（模拟浏览器 TLS）规避

#### 🟢 东方财富股吧 guba `guba.eastmoney.com`（Phase 1.5 主源）

> 公开 API，无 TLS 检测。**无签名**。

- **帖子列表**：`GET https://guba.eastmoney.com/list,{code}_5.html`（HTML，BeautifulSoup 解析）。帖子项 `.listitem`，标题 `a.title`，作者 `.author a`，阅读 `.read`，评论 `.comment`。过滤指向 `caifuhao.eastmoney.com` 的帖子（无 post_id）。
- **评论**：`POST https://guba.eastmoney.com/api/getData`，`Content-Type: application/x-www-form-urlencoded`，参考请求体见下方附注。
- **结构坑**（项目实测）：`author` 是 **str** 不是 dict；帖子**无 `content` 字段**（只有 `title` + `top_comments`）；计数用 `read_count` / `comment_count`。
- **编码**：Windows 终端需 `sys.stdout.reconfigure(encoding='utf-8')`，否则 GBK 乱码。

#### 🟢 新浪财经（MD&A，优先尝试）

- MD&A 业务文本走新浪 HTML 版，**秒级**返回。
- **预期**：新浪 HTML **通常仅覆盖近 3-4 年年报**，更早年仍缺失 → 自动触发 PDF 回退（MinerU）。
- 已知未决问题：**AH 股 MD&A 提取**（新浪 HTML 不可用 + 年报 PDF 过大超 MinerU 限制）。

#### 🔄 MinerU（PDF 年报，质量回退）

- 触发：新浪质量差（"详见附件"/乱码/截断）、缺早年分、新浪请求失败。
- 走 `auto_download_pdf` + MinerU 提取；**按 PDF hash + 页范围缓存**（`data/intermediate/mineru_cache/`），10–30 秒/年。
- `pdfplumber` 本地提取**不作为** MD&A 回退——对混合文本+表格质量不可靠。

#### 📄 巨潮 cninfo（PDF 补充源）

> 官方公告源，适合兜底下载年报/半年报 PDF。

- 查询：`POST http://www.cninfo.com.cn/new/hisAnnouncement/query`，**必须带** `X-Requested-With: XMLHttpRequest` + `Referer`。
- **分类编码**：`category_ndbg_szsh` 年报、`category_bndbg_szsh` 半年报、`category_yjdbg_szsh` 一季报、`category_sjdbg_szsh` 三季报（多类用 `;` 分隔）。
- **坑①**：股票过滤必须用 `secid`（orgId，如 `gssz0000001`），用 `stock=000001` 返回 0 结果。
- **坑②**：`totalpages=0` ≠ 没数据 — 结果不足一页时 `totalpages=0` 但 `announcements` 有内容，需结合 `totalAnnouncement>0` 判断。
- orgId 查表：`http://www.cninfo.com.cn/new/data/szse_stock.json`（无法由代码推算）。
- PDF 直链：`GET http://static.cninfo.com.cn/{adjunctUrl}`。

#### 🔌 Tavily（行业外部数据/研报）

- 需环境变量 `TAVILY_API_KEY`。
- 只做**定性**佐证：必须注明具体来源名称，**不做定量引用**。
- 搜索触发：`--focus` 需行业外部数据、§3 行业量化支撑不足、Claude 判断需外部佐证。

#### 🔒 雪球社区（xueqiu.com 社交，WAF 保护）

> 5 个接口纯 requests/tls-client **一律返回 WAF 挑战页**，必须 **Playwright + Chrome 执行 WAF JS**。

| 端点 | 说明 |
|------|------|
| `/v4/statuses/user_timeline.json` | 用户时间线 |
| `/statuses/original/timeline.json` | 用户原创长文 |
| `/statuses/original/show.json` | 用户原创展示 |
| `/statuses/v3/comments.json` | 帖子评论 |
| `/query/v1/symbol/search/status.json` | 股票相关帖子搜索 |

- md5 `md5__1038` 签名、SSX 模块、浏览器 cookie、TLS 均**不能单独绕过**；拦的是"请求是否发自浏览器执行态"。同签名同 cookie 浏览器✅、Node/tls-client🔒。
- 工具：`waf_bypass/test_v2/get_comments_v2.mjs`、`user_articles.mjs`；魔改 Chrome 路径已失效，需换系统 Chrome `C:/Program Files/Google/Chrome/Application/chrome.exe`。

---

### 2.2 可替换性：关键数据的回退链（谁能顶替谁）

回退链在 `pipeline.py` 的步骤表/回退链配置中实现。某源挂了/限流时按此顺序降级，每级失败记录 `_error`。

| 数据 | 回退链（第一优先 → …） |
|------|------------------------|
| **财务三大表+指标** | 雪球 `finance/cn` → 东财 datacenter-web `RPT_*` |
| **行情/估值** | 雪球 `quote.json` → 东财 push2 `stock/get`/`ulist` |
| **F10 股东/分红/增减持** | 雪球 `f10/cn` → 东财 F10 数据 |
| **MD&A 业务文本** | 新浪 HTML → MinerU(PDF) → （巨潮 PDF 兜底下载） |
| **peers 同行** | 雪球 screener → 东财 push2 `ulist`（市值/PE/PB） → **报告库提取**（`data/reports_v2/final/*/report.md` 正则） → Tavily（逐家补财务） |
| **股东户数** | 雪球 `holders` → 东财 F10 流通股本数据 |
| **分红（年中+年末合并）** | 雪球 `bonus`（注意：`dividend_fetcher.py` 未合并年中+年末分红 — **待解决**） |
| **社区线索** | 东财股吧 → 雪球社区（Playwright，受限） |
| **行业外部数据** | Tavily（按需，无更高优先级自动回退） |

> ⚠️ **东财 synonyms**：`datacenter.eastmoney.com/.../api/data/get`（无 v1，已失效）与 `emweb.securities.eastmoney.com` 的 F10 接口（返回空）**均不可用**，勿再配置为回退。以东财有效口径为准：datacenter-web v1（开放）+ push2his（K 线）+ push2（行情，限流）。

---

## 三、返回格式与保存位置、方式

### 3.1 返回格式（采集层已规范化）

- **统一 dict**：各 collector 返回规范化 dict（字段为英文缩写），供上游 `pipeline.collect()` 组装，最终序列化为 `raw_data.json`。
- **顶层 keys**（实测）：`symbol` / `stock_id` / `report_date` / `years_requested` / `_xueqiu_cookie_ok` / `overview` / `financial` / `business` / `dividend` / `shareholder` / `peers` / `xueqiu_comments` / `_auto_analysis` / `_data_quality`。
- **子结构**：
  - `financial`：`{symbol, years, metrics, latest_quarter, name, org_type, industry_name}`
  - `overview`：`{symbol, name, price, change_pct, market_cap, circ_market_cap, pe_ttm, pe_dynamic, pb, high, low, pre_close, turnover_rate, industry, _source}`（带 `_source` 标注来源）
  - `shareholder`：`{symbol, name, holder_count, top10, top10_circulate, institutional, actual_controller}`
  - `peers`：`{industry_name, peers[], _source, _error}` — **失败时 `_source`/`_error` 记录原因，而非空且无标注**
- **失败语义**：失败仍返回结构，但内嵌 `_source`/`_error`（异常类型、HTTP 状态、是否限流）。调用方据此区分"数据真空"与"接口失败"。

### 3.2 保存位置（`data/` 三层分类 + 报告产物）

| 目录 | 用途 | 内容 |
|------|------|------|
| `data/reports_v2/raw/<代码>_<公司>/` | **最终采集原始产物** | `raw_data.json`、`*_comments.json` |
| `data/reports_v2/final/<代码>_<公司>/` | **最终报告产物** | `report.md`、导出 pdf、`formatted_report.md`、对比报告（`final/comparison/`） |
| `data/reports_v2/intermediate/<代码>_<公司>/` | 中间/调试产物 | `debug_*.json`、`business_text.txt`、`sections_*.md` |
| `data/raw/pdfs/<代码>/` | 年报 PDF 源文件 | 从新浪/巨潮下载的年度报告 |
| `data/raw/companies/` / `data/raw/screenshots/` | 其他原始 | 公司文件、页面截图 |
| `data/intermediate/mineru_cache/` | MinerU 提取缓存 | 按 PDF hash+页范围 |
| `data/intermediate/mdna/` | MD&A 分段结果 | 各年 MD&A 分段文本 |
| `data/reports/` | **旧扁平结构（备份）** | 迁移前遗留，保留作备份，勿写入新数据 |

> **迁移状态**：`data/reports_v2/` 正在用 `scripts/migrate_reports_structure.py` 从旧 `data/reports/<代码>/` **纯复制迁移**（`_migration_manifest.json` 记对账），老目录留备份。新采集写入与 skill.md 路径引用逐步指向 `reports_v2`。**数据整理用迁移（非破坏），与代码改解耦。**

### 3.3 保存方式（编码/缓存/迁移规范）

- **统一 UTF-8**，Windows 下 `sys.stdout`/`stderr` reconfigure(`utf-8`, `errors='replace'`)，避免 GBK 乱码。
- **MinerU 缓存**：按 文件 hash + 页范围 缓存到 `data/intermediate/mineru_cache/`，重复提取不重算。
- **原始数据与最终报告分离**：原始 JSON 归 `raw/`、中间产物归 `intermediate/`、最终报告归 `final/`，不混放。
- **迁移而非删除**：涉及目录 rename/重组一律用迁移脚本 + 备份 + 对账校验，不原地破坏。

---

## 四、数据质量控制

### 4.1 raw_data.json 的 `_data_quality`（内嵌门控）

每模块独立 status + summary 汇总：

```jsonc
{
  "summary": {
    "overall_status": "ok|partial|fail",
    "financial_ok": true, "overview_ok": true, "overview_failed": false,
    "business_ok": true, "business_pdf_ok": true, "dividend_ok": true, "peers_ok": false,
    "errors": {}, "warnings": ["..."]
  },
  "financial": {"status": "ok|partial", "years_expected": [2021,...], "metrics_missing_years": {}},
  "overview":  {"status": "ok|partial|fail", "has_market_cap": bool, "has_valuation": bool},
  "business":  {"status": "ok|partial", "mdna_years_found": [...], "mdna_years_missing": [], "key_sections": {...}}
}
```

### 4.2 关键门控规则（区分"失败"与"部分"）

| 数据 | 判定 | 处理 |
|------|------|------|
| **overview 行情** | `price<=0` 或 `market_cap is None` | 判 **fail**（**非 partial**）——避免"全 0 静默失败"继续产出残缺报告；`--strict` 时阻断后续 |
| **financial** | 指标缺失、latest_quarter 缺 | status=`partial`，metrics_missing_years 记明细，不阻断 |
| **MD&A/business** | "详见附件"/空内容/乱码/截断 | 自动走 **MinerU 回退**；`--no-pdf` 禁用回退 |
| **peers** | industry_name 空 / peers 空 | 记 `_error`，走回退链，报告标注可比公司数据来源 |
| **关键章节命名** | MD&A 章节名不匹配（如"核心竞争力"缺失、"公司的核心竞争优势"在） | warnings 记入，Claude 据语义归位 |

### 4.3 反爬与健壮性规范

- **push2 限流**：统一请求封装，`RemoteDisconnected`/5xx → 指数退避（2s/5s/10s）重试 3 次；批量调用间隔 ≥1s；连续 3 次失败主动暂停 60s 冷却。
- **雪球 cookie 维护**：collect 启动检测 cookie 文件存在且未过期（约 30 天）；缺失/过期 → **明确提示跳过雪球源**（不静默失败），刷新命令 `node auto_login_v2.js`。刷 token 时注意 `stock.xueqiu.com` 免签名直连是可用的降级，不因签名失败整体放弃。
- **编码**：所有采集脚本顶部统一 UTF-8 reconfigure。
- **认证失败分类**：`400016`（业务登录校验，带 token 即好）vs 110KB WAF 挑战页（需浏览器）— 处理方式不同，勿混淆。

### 4.4 数据源分级标注（报告可信度）

| 级别 | 含义 | 报告标注 |
|------|------|----------|
| Level 0 | 雪球 / 东财 API 实证数据 | 默认不特别标注 |
| Level 1 | 需跨源回退/重算/从报告库提取 | 注明来源（如"据东财 push2 行情 + 各公司 2025 年报"） |
| Level 2 | Tavily 外部搜索结果 | **必须**注明具体来源名称；不做定量引用，仅佐证 |

---

## 附：快速对照表（源 → 一句话用法）

| 你要的数据 | 首选命令/端点 |
|-----------|--------------|
| 财务三大表 | 雪球 `/v5/stock/finance/cn/{indicator,income,balance,cash_flow}.json?symbol={code}&type=all&is_detail=true&count=5` |
| 财务回退 | 东财 `datacenter-web./api/data/v1/get?reportName=RPT_DMSK_FN_{INCOME,BALANCE,CASHFLOW}&filter=(SECURITY_CODE="...")` |
| 行情/市值/PE/PB | 雪球 `/v5/stock/quote.json?symbol=...&extend=detail` |
| 股东/分红/增减持 | 雪球 `/v5/stock/f10/cn/{top_holders,holders,skholderchg,bonus}.json` |
| MD&A | 新浪 HTML → MinerU(PDF) 自动回退 |
| 年报 PDF 兜底 | 巨潮 `hisAnnouncement/query`（orgId + Referer）→ `static.cninfo.com.cn/{adjunctUrl}` |
| peers | 雪球 screener → 东财 push2 ulist → 报告库提取 → Tavily |
| 社区线索 | 东财股吧 guba（HTML list + POST getData） |
| 行业外部数据 | Tavily（`TAVILY_API_KEY`，定性引用） |