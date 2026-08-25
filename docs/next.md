# 下次会话信息

> **上次工作**: 2026-08-25 — 雷电微力(301050)深度研究（聚焦营收下降）+ report-reviewer审核修正
>
> **今日完成（2026-08-25）**:
> - ✅ **雷电微力(301050)深度研究报告完成**，聚焦营收下降根因（`data/reports/301050/report.md`，10+1框架）
>   - 核心结论：营收2024见顶11.80亿→2025年7.40亿(-37.2%)→2026H1仅0.683亿(-85.22%)；下降根因=行业周期订单减少+长验收周期+当期交付验收空窗；2026H1亏-0.915亿几乎全由1.03亿减值放大，但剔除减值后主业亦微亏约-387万（非微利，已按15%税率修正）
>   - 拐点信号积累：合同负债+10%、存货备货、应收回款-33%、2026获新订单；财务底子厚（货币9.9亿/有息负债0.3亿/负债率18.2%/经营现金流正）
>   - 同行对比：市值70亿/PB2.32为相控阵四强最低（铖昌/臻镭/国博为已研究资料+东财PUSH2实时）
>   - report-reviewer审核：发现1项关键推算错误（剔除减值净利漏所得税）已修正通过
> - ✅ 研究记录已追加 RESEARCH.md（20260825-01）
> - ✅ 本会话技能运行正常：collect_data.py采集完整、东方财富股吧线索成功、雪球资产负债表/利润表明细可用、东财PUSH2获取同行实时行情（f43/f20/f167等字段）

**前期（2026-08-24）— 采集层改进（P1×4+P2×3）**:
> - ✅ 采集接口可用性改进全 7 项（来源：紫光国微踩坑记录 + xueqiu_nx WAF逆向 + eastmoney API参考）
> - ✅ P1-1 失败原因记录：collect_data.py 7步记 `_errors`（分类限流/认证/接口失效），validation.py 汇总到 `_data_quality.errors`，控制台"⚠️ 数据源失败"段
> - ✅ P1-2 push2 重试退避冷却（2/5/10s+连续3次60s冷却）+ datacenter-web v1 开放端点回退（F10失效时）+ `invt=2` 补齐
> - ✅ P1-3 overview 静默失败识别：price=0/name空/market_cap None 判 `fail`（非 partial）+ ⚠️ 告警
> - ✅ P1-4 peers 多源回退链：雪球签名→雪球简单cookie→东财push2+datacenter→已研究报告库提取，记 `_source`/`_error`
> - ✅ P2-5 新浪旧年份 MD&A 自动触发 PDF+MinerU 回退；修正 target_years 对齐年报实际
> - ✅ P2-6 collect_data.py UTF-8 编码统一
> - ✅ P2-7 雪球 cookie 维护：修正路径（实际在 xueqiu_nx/.../.xueqiu_cookies.txt）+ `XueqiuCookieError` + `direct_request`（签名失败降级直连 stock.xueqiu.com）+ 启动 API 探测（查 400016）
> - ✅ skill.md 文档同步（数据源表/反爬注意事项/采集能力表/Phase3/MD&A说明）
> - ✅ 回退检查点 commit `4f50a8b`（改进前快照，不满意可 `git reset --hard 4f50a8b`）
> - ✅ 雪球 cookie 刷新：auto_login_v2.js 改用魔改 Chrome（`E:/chromedownload/win/Chrome-bin/chrome.exe`），登录成功 userId=4774554225，有效期至 2026-09-10
> - ✅ **skill 纳入版本控制**：原 `.gitignore`（`CLAUDE.md` 要求）忽略整个 `.claude/*`，导致 skill.md/collect_data.py/references 全未追踪。已改为 `!.claude/skills/` + `!.claude/agents/`（`__pycache__`/`*.pyc` 仍排除），本地提交 `8e29e48`（14 文件/2213 行）。**推送待网络恢复**：`git push origin master` 遇 GitHub 443 被阻（curl 28，连接超时），需代理/VPN 开启后自行 `git push`
>
> **关键纠正**：失败记录/TASK.md 里 cookie 路径 `E:\onedrive\附件\xueqiu_cookies.json` 是错的（不存在）；实际在 `E:/onedrive/xueqiu_nx/md5__1038_generator/.xueqiu_cookies.txt`。真实失效根因是 JWT 过期/WAF session 失效（400016）。
>
> **验证状态**：单元测试全过（overview fail/push2冷却/cookie异常/错误归类）；真实API验证（datacenter v1 茅台922亿/雪球直连茅台1304元）；端到端 collect_data.py 600519 跑通7步无崩溃。target_years 修复后 2021 旧年份回退待最终确认（Bash 分类器限流未跑完最后一步）。
>
> **前期完成 (2026-08-17)**: 紫光国微(002049)全面覆盖深度研究（report-reviewer审核通过）
> - ✅ Phase 1 需求理解：紫光国微（半导体/特种IC军工+智能安全芯片）深度研究，用户选择全面覆盖
> - ✅ Phase 1.5 社区线索扫描：东方财富股吧采集50帖，中报（8/14披露）/筹码分散/机构动向/存储+305%为热点，整体情绪positive但分歧大
> - ✅ Phase 2 数据采集：财务五年完整 + MD&A 2021(MinerU补采)+2022-2025 + 2026H1中报 + peers 9家手动 + 股权结构 + 行业搜索
> - ✅ Phase 3 质量控制：核心数据全部合格；overview/peers 因接口失效手动补采
> - ✅ Phase 4 报告生成：完整10+1框架报告 `data/reports/002049/report.md`
> - ✅ Phase 4.5 自动审核：report-reviewer 全部关键推算验证通过，无问题发现
> - ✅ 文档更新：RESEARCH.md 追加研究记录、next.md 更新状态
>
> **核心结论（紫光国微）**:
> - **国内特种IC（军工IC）绝对龙头**：货架产品超800品种，毛利率常年70%上下；2026H1特种IC 18.09亿(+23.19%)，宇航FPGA打开商业航天新增长点
> - **三元结构**：特种IC(52.5%)+智能安全芯片(40.9%，全球SIM卡第一但+0.96%承压)+石英晶体(5.6%，AI算力+27.78%)；三大板块毛利率齐降
> - **FPGA在体外**：参股紫光同创29.2%不并表（国产FPGA市占第一），国产FPGA市占率2023年15%→2026年预计25%，行业涨价10-20%
> - **无实控人**：紫光集团2022年破产重整后智路+建广入主；2025年12月筹划收购瑞能半导（功率半导体）深交所审核中
> - **财务**：强周期（2021-22高峰26.32亿→2024腰斩11.79亿→2025恢复14.37亿+21.86%）；2026H1净利7.98亿(+15.29%)、扣非7.08亿(+8.35%)；应收账款56亿占总资产28.73%是主要隐患
> - **估值**：PE 36.1/PB 4.07为军工半导体可比公司中最低（复旦微78.9/臻镭130/铖昌163/国科微194倍）
>
> **前期完成 (2026-08-12)**:
> - ✅ **复旦微电(688385)深度研究**（全面覆盖，report-reviewer审核通过）
>   - 国产FPGA龙头，2025年FPGA收入13.16亿占比35.3%；研发强度25-34%；2025年净利2.32亿(-59.42%主因研发核销)
>   - 报告: `data/reports/688385/report.md`；2021年MD&A自动触发MinerU回退成功
>
> **前期完成 (2026-08-11)**:
> - ✅ **MinerU提取器升级v4精准解析API**（`mineru_extractor.py`）— 200MB/200页/token支持，大PDF无需拆分（藏格22.7MB/150页 21秒提取完）
> - ✅ token自动加载（默认 `E:\onedrive\附件\minerU.txt`，也可配置/环境变量）；API版本自动选择（auto→v4/v1回退）
> - ✅ **藏格矿业(000408) 2026半年报深度分析**（`data/reports/000408/2026H1_半年报分析.md`）
> - ✅ 标准流程SOP文档（`docs/半年报分析标准流程.md`）
>
> **前期完成**:
> - ✅ **铖昌科技(001270) 2026H1深度剖析报告**（report-reviewer审核通过）
> - ✅ **国产CIS三强对比深化报告**（2026-08-02）
> - ✅ **格科微/思特威/韦尔股份**深度报告（10+1框架）
> - ✅ 雪球cookie修复（playwright MCP）；industry_peers.py 半导体映射改进
>
> **关键发现（cninfo下载）**:
> - 巨潮资讯网API：无签名，只需 X-Requested-With + Referer 头；股票过滤用secid(orgId)；半年报分类编码 category_bndbg_szsh
> - 脚本路径: `E:/onedrive/js_reverse/sites/cninfo.com.cn/scripts/cninfo_downloader.py`
>
> **关键发现（MinerU大PDF提取）**:
> - **v4精准解析API（已升级）**: ≤200MB/200页/token，大PDF直接整份提取无需拆分；token自动加载
>
> **关键发现（采集接口）**:
> - 东财 datacenter/emweb/F10 财务接口近期不可用（连接失败/空返回），雪球API需登录cookie且cookie文件缺失
> - **push2.eastmoney.com 行情接口稳定可用**（ulist.np/get 批量+stock/get 单只）→ peers/overview 手动补采方案已验证
> - 可比公司财务数据可从已研究报告中提取 + Tavily搜索补充

## 当前状态

### 当前阶段: Phase 1 — 等待新任务

### 使用阶段 — 公司研究（核心目的）

用 company-report skill 做公司/行业/主题深度研究。研究记录见 [RESEARCH.md](RESEARCH.md)。

- **上次完成**: 雷电微力(301050) — ✅ 完成（2026-08-25，聚焦营收下降，report-reviewer审核修正通过）
- **前期完成**: 紫光国微(002049) — ✅ 完成（2026-08-17，审核通过）
- **最近前期**: 复旦微电(688385) — ✅ 完成（2026-08-12，审核通过）
- **研究待办**: 西部矿业(601168) §11-13 玉龙铜矿成本修正（RESEARCH.md 已标注）

### 开发阶段 — 工具构建与维护

v2.1 重构已完成（Phase A-F ✅），当前为问题修复。任务清单见 [TASK.md](TASK.md)。

**待解决问题（延续）**:
1. **同业peers采集（部分解决）** — 已落地：半导体行业映射（S2701+S2703）+ relevant.json 回退链；遗留：科创板公司无行业归属的根因在雪球侧
2. **AH股MD&A提取问题（✅ 大部分解决）** — v4精准解析API支持200MB/200页，紫金矿业等大PDF现在可整份提取；遗留：超200MB/200页的罕见超大PDF需分批
3. **分红合并逻辑** — `dividend_fetcher.py` 未合并年中+年末分红
4. **雪球Cookie维护** — 已修复（playwright MCP 方案），约30天后续刷新
5. **FILES.md 过时** — 严重过时，待更新
6. **cninfo集成** — 新发现cninfo下载API，可考虑集成到采集器（替代新浪PDF，解决AH股PDF问题）
7. **推送已恢复** — 远端 master 已与本地上次会话全部 17 提交同步（含 `bf8f07c` 采集层改进 / `8e29e48` skill纳入版本控制 / `a17732a` next.md 同步）
8. **子代理审核已补 ✅** — validation 质量门控 + eastmoney push2 重试封装已子代理独立审核，均无 P0/P1；validation 的 P2（price 非数字型判 fail）已修并 7 边界用例通过；utils.py 的 3 项 P2（线程安全/冗余导入/延迟导入）属低优先级未改（详见 HISTORY.md 20260824-01）

### 下次建议

- **下次会话第一步**：雷电微力(301050)深度研究已完成闭环（审核修正通过）；可进入研究新公司 / 深化雷电微力 / 处理 TASK.md 遗留项
- **雷电微力可深化方向**：① 新增订单→验收→收入确认的传导节奏跟踪（季度营收是否止跌）；② 卫星互联网/星上相控阵订单落地进度；③ 应收账龄与坏账计提是否见顶；④ 与铖昌/臻镭/国博的相控阵板块景气共振分析；⑤ 存货11亿的去化与周转
- **技能复用要点（已验证可用）**：collect_data.py 采集雷电微力全量数据（含雪球资产负债表/利润表/现金表明细应收存货合同负债）；东方财富股吧线索脚本复用 `EastMoneyGubaCollector`；东财 PUSH2 `request_push2_stock(f43,f20,f116,f167...)` 可取现价/市值/净资产；peers 缺失时从已研究报告库提取 + PUSH2 补齐
- **紫光国微可深化方向**：① 瑞能半导收购进展跟踪（深交所审核结果）；② 紫光同创（参股29.2%）是否IPO/并表；③ 与复旦微电FPGA双雄对比（体内特种FPGA vs 体外紫光同创 vs 复旦微）；④ 应收账款专项（56亿占总资产28.73%的回款节奏/账龄）
- 复旦微电可做FPGA技术专题深化（已追加§11附注，含FPGA原理/架构/与CPU-GPU-ASIC对比/技术难度/国内外竞争格局）
- 西部矿业(601168) §11-13 玉龙铜矿成本修正
- 验证AH股超200MB超大PDF的v4分批策略（TASK.md 遗留项）
- 更新FILES.md（严重过时）
- 藏格矿业可做完整10+1框架报告 + report-reviewer审核（本次为简化版快速分析）
- 同步PLAN.md — 标记Phase F完成
- **开发侧遗留**：东财 datacenter/emweb/F10 财务接口失效，建议排查修复（影响peers自动采集）；雪球cookie文件缺失（`E:\onedrive\附件\xueqiu_cookies.json`），需刷新
