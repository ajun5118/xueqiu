# 下次会话信息

> **上次工作**: 2026-06-21 全面验证 + 基准快照更新 + 多公司测试（编号 20260621-02）

## 当前状态

PDF提取器 word 坐标法对**标准格式年报**（海螺水泥、贵州茅台）提取效果优秀，数据正确性通过会计恒等式验证。

## 待办事项（优先级排序）

### P1: 迁移 extract_by_keywords 到 word 坐标法
- 当前 `extract_by_keywords` 仍使用旧 pdfplumber 引擎，导致期间费用等报表提取失败
- 需要：将关键词搜索与 word 坐标法表格提取结合

### P2: 复杂排版PDF适配
- **比亚迪**: 列名含报表标题文字、利润表项目名拆到多行
- **宁德时代**: 列边界检测失败（9列）、合并单元格导致数据重复
- **中芯国际**: 利润表/现金流量表关键项目未找到
- 修复方向：改进列边界检测、合并单元格识别、多行项目名合并逻辑

### P3: 研发投入表格提取
- 海螺水泥年报中"研发投入"表格未找到
- 可能需要调整关键词或表格检测逻辑

## 验证基线

- pytest: 4/4 passed ✅
- 快照测试（海螺水泥2024）: 8/10 PASS
- 会计恒等式: 资产总计 = 负债+权益 = 254,635,243,900 ✅
- P2旧问题（列名空字符串、续行残留）: 已自然修复 ✅

## 关键文件

| 文件 | 说明 |
|------|------|
| `xueqiu_finance/collectors/reports/pdf_extractor.py` | PDF提取器主文件 |
| `xueqiu_finance/collectors/reports/word_table_extractor.py` | Word坐标法表格提取 |
| `scripts/pdf_extraction_test.py` | 全面测试脚本 |
| `data/test_snapshots/` | 基准快照目录（8个文件） |
| `tests/test_pdf_extractor.py` | pytest测试 |
