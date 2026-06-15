# 任务清单

> 当前阶段: Phase 1 - 基础架构
> 日期: 2026-06-15
> 负责人: Claude
>
> **历史记录编号规则**: `YYYYMMDD-NN`，参见 [DOCS_GUIDE.md](DOCS_GUIDE.md#historymd)

---

## 进行中 🔄

无

---

## 待开始 ⬜

无

---

## 已完成 ✅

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

### 任务 1.7: 迁移雪球网采集器
- **描述**: 将现有东方财富采集器迁移到新架构
- **完成时间**: 2026-06-15
- **产出**:
  - `collectors/eastmoney/client.py`: EastMoneyClient 继承 DataCollector，实现 fetch/fetch_batch/validate
  - `collectors/eastmoney/models.py`: 添加 to_dict()/from_dict() 序列化方法（含 QuoteData 英文 key 统一）
  - `collectors/eastmoney/__init__.py`: 自动注册 EastMoneyClient 到 CollectorRegistry
  - `collectors/__init__.py`: 更新导出，移除重复注册
  - `tests/collectors/test_eastmoney.py`: 单元测试（88 passed）
- **验收标准**:
  - ✅ 继承 DataCollector 抽象基类
  - ✅ 实现 fetch/fetch_batch/validate 抽象方法
  - ✅ 集成 StorageManager（可选注入，存储失败不中断采集）
  - ✅ 向后兼容：所有原方法签名不变
  - ✅ 注册到 CollectorRegistry
  - ✅ 有单元测试（88 passed，11 个测试类）
  - ✅ 审核方式: 子代理独立审核通过，2 中 + 4 低问题已修复（详见 HISTORY.md 编号 20260615-10）

### 任务 1.7: 迁移雪球网采集器
- **描述**: 将现有雪球网采集器迁移到新架构
- **完成时间**: 2026-06-15
- **产出**:
  - `collectors/xueqiu.py`: XueqiuClient 继承 DataCollector，实现 fetch/fetch_batch/validate
  - `models/financial.py`: 添加 to_dict()/from_dict() 序列化方法
  - `collectors/__init__.py`: 自动注册 XueqiuClient 到 CollectorRegistry
  - `reports/data_collector.py`: 更新 fetch→fetch_financial 调用
  - `client.py`: 弃用警告（lazy __getattr__ 方式）
  - `tests/collectors/test_xueqiu.py`: 单元测试（55 passed）
- **验收标准**:
  - ✅ 继承 DataCollector 抽象基类
  - ✅ 实现 fetch/fetch_batch/validate 抽象方法
  - ✅ 集成 StorageManager（可选注入，存储失败不中断采集）
  - ✅ 向后兼容：fetch_financial()/fetch_all() 保留原版签名
  - ✅ 注册到 CollectorRegistry
  - ✅ 消费方（reports/data_collector.py）已更新
  - ✅ 旧 client.py 有弃用警告
  - ✅ 有单元测试（55 passed，8 个测试类）
  - ✅ 审核方式: 子代理独立审核通过，3 个问题已修复（详见 HISTORY.md 编号 20260615-09）

### 任务 1.6: 实现 StorageManager
- **描述**: 管理三层存储的协调器
- **完成时间**: 2026-06-15
- **产出**:
  - `storage/manager.py`: StorageManager 实现
  - `storage/__init__.py`: 导出 StorageManager
  - `tests/storage/test_manager.py`: 单元测试（63 passed）
  - 更新根包 `__init__.py` 导出 StorageManager
- **验收标准**:
  - ✅ 提供 get_company_path, get_industry_path, get_report_path, get_source_path 方法
  - ✅ 自动创建目录
  - ✅ 有单元测试（63 passed）
  - ✅ 审核方式: 子代理独立审核通过，4 个建议项已修复（详见 HISTORY.md 编号 20260615-08）

### 任务 1.5: 实现 FileStore（基于文件系统）
- **描述**: 基于文件系统的存储实现
- **完成时间**: 2026-06-15
- **产出**:
  - `storage/file_store.py`: FileStore 实现
  - `storage/__init__.py`: 导出 FileStore
  - `tests/storage/test_file_store.py`: 单元测试（50 passed, 3 skipped）
  - 更新根包 `__init__.py` 导出 FileStore
- **验收标准**:
  - ✅ 支持 JSON/CSV/Parquet 格式
  - ✅ 支持元数据存储（created_at、updated_at、format、用户自定义）
  - ✅ 有单元测试（50 passed）
  - ✅ 审核方式: 子代理独立审核通过，发现 13 个问题并全部修复（详见 HISTORY.md 编号 20260615-07）

### 任务 1.4: 实现 DataStore 抽象基类
- **描述**: 定义数据存储的抽象基类
- **完成时间**: 2026-06-15
- **产出**:
  - `storage/base.py`: DataStore 抽象基类
  - `storage/__init__.py`: 导出 DataStore
  - `tests/storage/test_base.py`: 单元测试（14 个测试用例）
  - 更新根包 `__init__.py` 导出 DataStore
- **验收标准**:
  - ✅ 定义抽象方法: save/load/exists/delete/list
  - ✅ 有完整的 docstring
  - ✅ 审核方式: 子代理独立审核通过（附建议），已修复建议项（详见 HISTORY.md 编号 20260615-07）

### 任务 1.3: 实现 CollectorRegistry 注册表
- **描述**: 实现采集器注册表，支持注册和获取
- **完成时间**: 2026-06-15
- **产出**:
  - `collectors/registry.py`: CollectorRegistry 注册表
  - `tests/collectors/test_registry.py`: 单元测试（21 个测试用例）
  - 更新 `collectors/__init__.py` 导出 CollectorRegistry 和 RawData
  - 更新根包 `__init__.py` 导出 CollectorRegistry 和 RawData
- **验收标准**:
  - ✅ 支持 register/get/list/unregister/clear/create/items 方法
  - ✅ 线程安全（使用 threading.Lock）
  - ✅ 有单元测试（单例、注册、获取、列举、注销、清空、创建实例、迭代、线程安全）
  - ✅ 审核方式: 子代理独立审核，发现 12 个问题并全部修复（详见 HISTORY.md 编号 20260615-07）

### 任务 1.2: 实现 DataCollector 抽象基类
- **描述**: 定义数据采集器的抽象基类
- **完成时间**: 2026-06-15
- **产出**:
  - `collectors/base.py`: DataCollector 抽象基类、DataFetchError 异常
  - 抽象方法: fetch, fetch_batch, validate
  - 辅助方法: fetch_with_validate, get_info
  - 完整 docstring 和类型注解
  - 更新 `collectors/__init__.py` 导出基类和 DataFetchError
  - 更新根包 `__init__.py` 导出基类（兼容旧版 DataCollector 重命名为 ReportDataCollector）
  - `tests/collectors/test_base.py`: 单元测试（13 个测试用例）
- **验收标准**:
  - ✅ 定义抽象方法: fetch, fetch_batch, validate
  - ✅ 有完整的 docstring
  - ✅ 审核方式: 子代理独立审核，发现 13 个问题并全部修复（详见 HISTORY.md 编号 20260615-07）

### 任务 1.1: 重构目录结构
- **描述**: 按照 SPEC.md 定义，重构项目目录结构
- **完成时间**: 2026-06-15
- **产出**: 
  - 新目录结构：collectors/, storage/, processing/, analysis/, reports/, api/, models/, utils/, config/, skills/, data/
  - 核心模块迁移：client→collectors/xueqiu, models→models/financial, eastmoney→collectors/eastmoney, report→reports/
  - 导入路径更新：所有模块使用新架构下的绝对导入路径
  - 验证通过：所有模块导入测试通过

### 任务 0.1: 制定 SPEC.md
- **描述**: 编写项目规格说明书
- **完成时间**: 2026-06-12
- **产出**: docs/spec.md

### 任务 0.2: 制定文档体系
- **描述**: 设计项目文档体系，编写 DOCS_GUIDE.md
- **完成时间**: 2026-06-12
- **产出**: docs/DOCS_GUIDE.md

### 任务 0.3: 制定 PLAN.md
- **描述**: 编写开发计划
- **完成时间**: 2026-06-12
- **产出**: docs/PLAN.md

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
- **描述**: 现有代码测试覆盖率较低
- **影响**: 迁移后难以验证功能完整性
- **解决方案**: 迁移过程中同步补充测试
