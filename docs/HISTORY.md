# 开发历史记录

## 2026-05-17 项目重命名

### 已完成

1. **重命名项目**
   - GitHub 仓库名：xueqiu-finance
   - Python 包名：xueqiu_finance

2. **更新文档**
   - README.md：更新安装方式和导入示例
   - CLAUDE.md：更新导入示例
   - FILES.md：更新项目结构

### 新版用法

```python
from xueqiu_finance import XueqiuClient

client = XueqiuClient()
data = client.fetch("sz000001")  # 自动识别行业
data.to_csv("平安银行.csv")
```

---

## 2026-05-17 重构完成

### 已完成

1. **Step 1: 合并 Mapping 文件**
   - 创建 `xueqiu/mappings/` 目录
   - 合并 20 个 mapping 文件为 4 个行业文件
   - 按报表类型组织：income/balance/cash_flow/indicator/special

2. **Step 2-6: 创建核心模块**
   - config.py: API URLs、Headers、行业类型映射
   - mappings.py: Mapping 加载器，支持按 org_type 加载
   - models.py: ReportData、BusinessData、FinancialData 数据类
   - client.py: XueqiuClient 入口类
   - __init__.py: 导出主要类和函数

3. **Step 7: 清理旧代码**
   - 将 finance/ 目录移至 _backup/

4. **Step 8: 测试验证**
   - 导入测试：成功
   - 数据获取：平安银行(org_type=2)正确识别
   - DataFrame 转换：成功
   - CSV 保存：成功
   - extract 筛选：成功
   - 多行业测试：银行/一般/证券/保险全部正确识别

5. **Step 9: 更新文档**
   - FILES.md：更新项目结构
   - HISTORY.md：记录重构完成

### 新版用法

```python
from xueqiu_finance import XueqiuClient

client = XueqiuClient()
data = client.fetch("sz000001")  # 自动识别行业
data.to_csv("平安银行.csv")
```

### 改进对比

| 改进项 | 旧版 | 新版 |
|--------|------|------|
| 入口类数量 | 4个 | 1个 |
| 获取数据代码行数 | 6行 | 1行 |
| Mapping 文件数量 | 20个 | 4个 |
| 行业识别 | 手动/无 | 自动(org_type) |

---

## 2026-05-17 项目分析与重构规划

### 已完成工作

1. **项目结构分析**
   - 扫描所有文件，识别核心模块 `xueqiu_data.py`（476行，4个类）
   - 发现散落的测试文件：test.py, test2.py, test3.py, special_down_test.py
   - 识别 mapping 目录结构：20个JSON文件，按行业和报表类型命名

2. **API数据结构分析**
   - 编写 debug_api.py 测试脚本
   - 发现关键字段：`org_type`（行业标识符）
   - 确认 org_type 映射：1=一般行业, 2=银行, 3=保险, 4=证券

3. **Mapping文件分析**
   - 格式：`{"field_key": ["中文名", "类型"]}`
   - 类型值：standard/pct/currency/day/num/title
   - 当前问题：mapping文件未被代码使用，字段映射硬编码在代码中

4. **问题识别**
   - 代码结构混乱：单文件476行包含4个类
   - 职责不清：Data类既存数据又做转换还做提取
   - 硬编码：路径、字段映射写死在代码中
   - 行业识别缺失：未利用org_type自动选择mapping

5. **重构计划制定**
   - 设计新结构：6个模块文件 + 4个mapping文件
   - 简化API：从4个类简化为1个XueqiuClient入口
   - 核心改进：利用org_type自动选择行业mapping

### 失败/不可行方案

1. ~~手动维护行业映射表~~ - API已提供org_type，无需手动维护

### 待执行

- Step 1-9：按PLAN.md执行重构（含测试验证）

---

## 2026-05-17 API参数分析补充

### 已完成

1. **type参数测试**
   - `all`: 全部报告期（默认）
   - `Q1`: 仅一季报
   - `Q2`: 仅中报
   - `Q3`: 仅三季报
   - `Q4`: 仅年报
   - `Annual`: 同 all

2. **count参数测试**
   - 默认50，最大约50
   - 返回从最新开始，按时间倒序

3. **更新文档**
   - SUMMARY.md：添加type/count参数说明
   - PLAN.md：更新fetch方法支持period_type和count参数

### 默认值确定

| 参数 | 默认值 | 说明 |
|------|--------|------|
| type | 'all' | 全部报告期 |
| count | 50 | 最近50期 |
| report_types | 全部6种 | income/balance/cash_flow/indicator/business/special |

---

## 2026-05-17 文档管理规则更新

### 已完成

1. **新增文档管理规则**
   - 临时文件及时删除
   - 旧文件移至 `_backup/` 目录
   - 新增 FILES.md 文件结构说明文档

2. **创建目录**
   - `_backup/` - 旧文件备份目录

3. **更新 CLAUDE.md**
   - 添加 FILES.md 到文档管理表
   - 添加项目整洁规则

4. **创建 FILES.md**
   - 记录当前项目结构
   - 说明各文件用途和状态

### 待执行

- Step 1-9：按PLAN.md执行重构（含测试验证）

---

## 2026-05-17 项目定位调整

### 已完成

1. **项目定位**
   - 调整为"数据分析工具"
   - 强调模块化设计，支持后续扩展

2. **更新文档**
   - CLAUDE.md：精简，添加可扩展性说明
   - FILES.md：简化结构，添加扩展说明

3. **删除冗余**
   - 删除 FEATURES.md（无需单独文件）

### 设计原则

- 模块化：新功能可独立添加模块/目录
- 简洁：只保留必要文档，无过度设计

### 待执行

- Step 1-9：按PLAN.md执行重构（含测试验证）

---

## 2026-05-17 数据目录可配置

### 已完成

1. **设计更新**
   - 数据目录支持外部配置
   - 通过环境变量 `XUEQIU_DATA_DIR` 设置
   - 默认使用项目内 `xueqiu/data/` 目录

2. **更新文档**
   - PLAN.md：更新 config.py 设计，添加配置说明章节
   - SUMMARY.md：添加数据目录配置说明

### 配置方式

```bash
# 环境变量
export XUEQIU_DATA_DIR=/data/stock

# 代码设置
import os
os.environ['XUEQIU_DATA_DIR'] = 'D:/stock_data'
```

### 待执行

- Step 1-9：按PLAN.md执行重构（含测试验证）
