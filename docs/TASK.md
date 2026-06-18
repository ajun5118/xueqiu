# 任务清单

> 当前阶段: Phase 2 - 公司报告模块 → PDF资料提取改进
> 日期: 2026-06-18
> 负责人: Claude
>
> **历史记录编号规则**: `YYYYMMDD-NN`，参见 [DOCS_GUIDE.md](DOCS_GUIDE.md#historymd)

---

## 进行中 🔄

（无）

---

## 待开始 ⬜

### 问题: 中芯国际(688981) PDF编码异常
- **描述**: pdfplumber无法正确解码中芯国际年报PDF的中文文字，全部乱码
- **优先级**: P2
- **解决方案**: 需要OCR(MinerU)处理，或等待Step 4(MinerU集成)

### 问题: 比亚迪(002594) 2023年报提取失败
- **描述**: 关键词搜索能找到页面但提取返回空，2024年正常
- **优先级**: P2

### 问题: IndexError: single positional indexer is out-of-bounds
- **描述**: 比亚迪2024和宁德时代2024的某些表格提取后报错
- **优先级**: P2
- **位置**: 可能是pdf_extractor.py中某个iloc调用对空DataFrame操作

### 问题: 茅台2023资产负债表仅2列
- **描述**: 利润表和现金流量表4列正常，但资产负债表只提取了2列
- **优先级**: P2

### 问题: 招商银行2023资产负债表InvalidIndexError
- **描述**: pd.concat列名重复问题，部分场景仍有残留
- **优先级**: P2

### 任务 2.8: 改进跨页表格合并
- **描述**: 增强 pdf_extractor.py 的合并逻辑
- **优先级**: P1

### 任务 2.9: 改进财务报表提取
- **描述**: 增强 pdf_extractor.py 的提取逻辑
- **优先级**: P1

### 任务 2.10: 添加单元测试
- **描述**: 为 Phase 2 新增代码添加单元测试
- **优先级**: P1

---

## 已完成 ✅

### Step 1.8: PDF提取多公司多年度全面测试 + bug修复
- **描述**: 创建全面测试框架，对7家公司17份PDF进行多维度提取测试，发现并修复多个bug
- **优先级**: P0（验证提取引擎鲁棒性）
- **完成时间**: 2026-06-18
- **产出**:
  - `xueqiu_finance/config/test_companies.yaml`: 7家测试公司配置（YAML驱动）
  - `scripts/pdf_extraction_test.py`: 全面测试脚本（基准快照逐行验证）
  - 测试覆盖：7家公司17份PDF × 10项测试 ≈ 170个测试用例
  - 修复 `extract_financial_statement()` DataFrame真值歧义bug
  - 修复 `_merge_cross_page_tables()` pd.concat列名重复导致InvalidIndexError
  - 修复 `_align_for_concat()` 列名对齐问题
  - 修复 `ensure_test_pdf()` 优先下载中文版（排除英文版）
  - 修复子表格搜索 `start_ratio=0.3` 跳过早前页面的问题
- **验收标准**:
  - ✅ 7家公司17份PDF测试运行完成
  - ✅ 海螺水泥/中国石化/茅台/宁德时代：三大报表+子表格提取成功
  - ✅ 4个现有pytest测试回归通过
  - ✅ 92个基准快照已生成
  - ⚠️ 中芯国际：PDF编码异常，需OCR/MinerU
  - ⚠️ 比亚迪2023：提取失败，待调查
  - ⚠️ 招商银行：银行业特殊格式部分不兼容

### Step 1.5: word坐标法表格提取 — 验证与实施
- **描述**: 基于 pdfplumber extract_words() 的坐标信息提取无边框表格，解决财务报表缺列问题
- **优先级**: P0（影响核心功能）
- **依赖**: Step 1（配置体系）已完成
- **完成时间**: 2026-06-17
- **产出**:
  - `pdf_extractor.py`: 新增 10+ 方法（extract_tables_by_words、_extract_table_by_words、_filter_header_footer、_group_words_by_y、_detect_column_boundaries、_assign_to_column、_merge_continuation_rows、_filter_footer_rows、_rows_to_dataframe、_detect_word_header_end、_merge_word_header）
  - 增强 `extract_tables_smart()`: 所有策略执行后选最佳结果
  - 重写 `extract_financial_statement()`: word法优先，传统法回退
  - `pdf_extraction.yaml`: 新增 word_coord 配置节 + table_footer 关键词
  - `pdf_config.py`: 新增 get_word_coord_config() + get_table_footer_keywords()
  - `pdf_collector.py`: extract_tables → extract_tables_smart
- **验收标准**:
  - ✅ 三大报表4列完整提取（资产负债表、利润表、现金流量表）
  - ✅ 3份年报（2023/2024/2025）均验证通过
  - ✅ 现有4个PDF测试通过
  - ✅ 全量回归 361 passed
  - ✅ 子代理审核通过，P0-P2 修复（10项）
  - ✅ 配置驱动（所有阈值/关键词外置到YAML）

### Step 1: 配置体系设计与实现
- **描述**: 创建YAML配置文件和加载器，迁移pdf_extractor.py硬编码值
- **完成时间**: 2026-06-17
- **产出**:
  - `xueqiu_finance/config/pdf_extraction.yaml` — 完整YAML配置
  - `xueqiu_finance/config/pdf_config.py` — PDFExtractionConfig 加载器
  - 修改 `pdf_extractor.py` — 所有硬编码值迁移到配置
  - 更新 `config/__init__.py` 导出
- **验收标准**:
  - ✅ YAML配置文件包含5类关键词、正则模式、6个阈值、章节定义、表格分类、引擎配置
  - ✅ PDFExtractionConfig 遵循 MDnAConfig/IndicatorConfig 模式
  - ✅ 向后兼容别名（HEADER_KEYWORDS等）仍可导入
  - ✅ 所有4个PDF测试通过
  - ✅ 子代理独立审核通过，P1-P4全部修复

### Step 0: 实验MinerU API效果
- **描述**: 评估MinerU Agent API的PDF提取效果
- **完成时间**: 2026-06-17
- **产出**:
  - `docs/mineru_evaluation.md` — 详细评估报告
  - `scripts/test_mineru_api.py` — 更新的测试脚本
  - `data/mineru_test/` — MinerU提取结果（3批）
- **验收标准**:
  - ✅ 三批测试完成（1-20页、13-32页、102-109页）
  - ✅ 对比MinerU vs pdfplumber，确认MinerU为主引擎
  - ✅ 财务报表：MinerU 4列完整 vs pdfplumber仅2列

### 任务 2.7: 实现报告缓存管理
- **描述**: 实现 ReportCache，将 ExtractedReport 缓存到 StorageManager.processed 层
- **完成时间**: 2026-06-16
- **产出**:
  - `collectors/reports/cache.py`: ReportCache 类（get/put/is_fresh/invalidate）
  - 缓存键格式: `{stock_id}_{year}_{report_type}`
  - 支持过期检查（max_age_days）和自动清理
  - 更新 `collectors/reports/__init__.py` 导出
- **验收标准**:
  - ✅ get/put/is_fresh/invalidate 方法完整实现
  - ✅ 过期检查 + 自动清理过期文件
  - ✅ check_freshness 参数控制是否检查新鲜度
  - ✅ _normalize_symbol 修复 lstrip 语义错误
  - ✅ invalidate 修复 UnboundLocalError
  - ✅ 审核方式: 子代理独立审核，发现 2 个功能 bug 并修复

### 任务 2.6: 实现 PdfReportCollector 适配器
- **描述**: 将 AnnualReportExtractor 适配到 ReportCollector 接口
- **完成时间**: 2026-06-16
- **产出**:
  - `collectors/reports/pdf_collector.py`: PdfReportCollector（name='pdf_report'）
  - 扫描本地 PDF 文件列表、提取表格和文本
  - 更新 `collectors/reports/__init__.py` 导出
- **验收标准**:
  - ✅ 继承 ReportCollector 抽象基类
  - ✅ 实现 4 个抽象方法
  - ✅ 使用 pdfplumber 直接操作而非访问私有属性
  - ✅ 审核方式: 子代理独立审核通过

### 任务 2.5: 实现 SinaReportCollector 适配器
- **描述**: 将 SinaBulletinFetcher + SinaReportAnalyzer + MDnAExtractor 适配到 ReportCollector 接口
- **完成时间**: 2026-06-16
- **产出**:
  - `collectors/reports/sina_collector.py`: SinaReportCollector（name='sina_report'）
  - 内部组件懒加载（fetcher/analyzer/mdna_extractor）
  - 更新 `collectors/reports/__init__.py` 导出
- **验收标准**:
  - ✅ 继承 ReportCollector 抽象基类
  - ✅ 实现 4 个抽象方法
  - ✅ 懒加载内部组件
  - ✅ 底层组件仍可独立使用
  - ✅ 审核方式: 子代理独立审核通过

### 任务 2.4: 实现 ReportCollector 抽象基类
- **描述**: 创建公司报告采集器的抽象基类
- **完成时间**: 2026-06-16
- **产出**:
  - `collectors/reports/base.py`: ReportCollector ABC
  - 4 个抽象方法: get_report_list, fetch_report, extract_tables, extract_text
  - 辅助方法: get_info, __repr__
  - `__init__` 中验证 name 属性（修复 __init_subclass__ bug）
  - 更新 `collectors/reports/__init__.py` 导出
- **验收标准**:
  - ✅ 定义 4 个抽象方法
  - ✅ 子类不实现所有方法时抛出 TypeError
  - ✅ name 验证移至 __init__（修复审核发现的 bug）
  - ✅ 审核方式: 子代理独立审核通过

### 任务 2.3: 实现 ReportDocument 数据模型
- **描述**: 创建报告文档和提取结果的数据模型
- **完成时间**: 2026-06-16
- **产出**:
  - `models/report.py`: ReportDocument + ExtractedReport 数据类
  - ReportDocument: is_local(), get_extractor(), to_dict(), from_dict()
  - ExtractedReport: get_section(), search_tables(), to_dict(), from_dict()
  - 更新 `models/__init__.py` 导出
- **验收标准**:
  - ✅ 字段与 SPEC.md 一致（额外添加 ann_id 字段，合理扩展）
  - ✅ 序列化/反序列化往返一致
  - ✅ get_extractor 使用延迟导入避免循环依赖
  - ✅ 审核方式: 子代理独立审核通过

### 任务 2.2: 修复 analysis/ 模块
- **描述**: 将 YAML 配置文件复制到 analysis/，使其成为规范分析层
- **完成时间**: 2026-06-16
- **产出**:
  - 复制 YAML 文件到 analysis/（general/bank/insurance/securities/mdna_cement）
  - 复制 mdna_config.py 到 analysis/
  - 更新 collectors/reports/mdna_extractor.py 的 MDnAConfig 导入路径
  - indicators/ 子模块改为兼容性重导出垫片
  - 更新 analysis/__init__.py 添加 MDnAConfig 导出
  - 更新根包 __init__.py 添加 MDnAConfig 导出
- **验收标准**:
  - ✅ IndicatorConfig.load(1) 从 analysis/ 返回非空数据
  - ✅ MDnAConfig.load('cement') 从 analysis/ 返回非空数据
  - ✅ indicators/ 作为兼容性垫片正常工作
  - ✅ 审核方式: 子代理独立审核通过

### 任务 2.1: 解决 reports/data_collector.py 命名冲突
- **描述**: 将 DataCollector 重命名为 CompanyDataAggregator
- **完成时间**: 2026-06-16
- **产出**:
  - `reports/data_collector.py`: DataCollector → CompanyDataAggregator
  - 修复硬编码年份 2025 → date.today().year
  - 更新 reports/__init__.py（添加向后兼容别名）
  - 更新 reports/company.py 使用新类名
  - 更新根包 __init__.py 导出
- **验收标准**:
  - ✅ 命名冲突已解决
  - ✅ 向后兼容别名 DataCollector = CompanyDataAggregator
  - ✅ 硬编码年份已修复
  - ✅ 审核方式: 子代理独立审核通过

### 任务 2.0: 清理遗留重复代码
- **描述**: 删除 Phase 1 迁移后遗留的所有重复/过时文件
- **完成时间**: 2026-06-16
- **产出**:
  - 删除根级遗留文件: sina_extractor.py, pdf_extractor.py, mdna_extractor.py, sina_bulletin.py
  - 删除旧 report/ 目录（已被 reports/ 取代）
  - 删除旧 eastmoney/ 根目录（已被 collectors/eastmoney/ 取代）
  - 删除根级存根: client.py, models.py, mappings.py, config.py
  - 更新 tests/test_pdf_extractor.py 的导入路径
  - 更新 .claude/skills/company-report/scripts/collect_data.py 的导入路径
- **验收标准**:
  - ✅ 所有重复文件已删除
  - ✅ 无残留的旧路径导入
  - ✅ python -c "import xueqiu_finance" 成功
  - ✅ pytest 361 passed
  - ✅ 审核方式: 子代理独立审核通过

### 任务 1.9: 迁移新浪财经采集器
- **描述**: 将现有新浪财经采集器迁移到新架构
- **完成时间**: 2026-06-15
- **产出**:
  - `collectors/sina.py`: SinaCollector 继承 DataCollector，实现 fetch/fetch_batch/validate
  - 通过 `data_type` 参数选择数据类型（all/mdna/product/bulletin/pdf）
  - 内部组合 SinaBulletinFetcher + SinaReportAnalyzer + MDnAExtractor（懒加载）
  - 可选集成 StorageManager（构造时注入，存储失败不中断采集）
  - 注册到 CollectorRegistry
  - 消除重复的 SinaBulletinFetcher（删除简化版 sina_bulletin.py，统一使用 web_extractor 中的增强版）
  - 更新 reports/data_collector.py 的 API 适配（page_type→report_type，dict→dataclass 属性）
  - `tests/collectors/test_sina.py`: 单元测试（52 passed）
- **验收标准**:
  - ✅ 继承 DataCollector 抽象基类
  - ✅ 实现 fetch/fetch_batch/validate 抽象方法
  - ✅ 集成 StorageManager（可选注入，存储失败不中断采集）
  - ✅ 向后兼容：get_announcement_list/fetch_page/extract_mdna/extract_product 保留原版签名
  - ✅ 注册到 CollectorRegistry
  - ✅ 消除重复代码（sina_bulletin.py 删除，统一使用增强版）
  - ✅ 有单元测试（52 passed，11 个测试类）
  - ✅ 审核方式: 子代理独立审核通过（详见 HISTORY.md 编号 20260615-11）

---

## 阻塞中 🚫

无

---

## 新发现/问题

### 问题 1: 现有代码的依赖关系复杂
- **描述**: 现有模块之间存在循环依赖风险
- **影响**: 迁移时需要特别注意
- **解决方案**: 先理清依赖关系，再逐步迁移

### 问题 2: 测试覆盖率不足
- **描述**: Phase 2 新增代码缺少单元测试
- **影响**: 难以验证功能完整性
- **解决方案**: 任务 2.10 补充测试
