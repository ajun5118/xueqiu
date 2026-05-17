# 雪球财务数据分析工具

基于雪球网API的A股上市公司财务数据获取与分析工具。

## 核心功能

- 数据获取：利润表、资产负债表、现金流量表、财务指标等
- 行业适配：自动识别银行/证券/保险/一般行业
- 可扩展：模块化设计，可随时追加分析功能

## 快速使用

```python
from xueqiu_finance import XueqiuClient

client = XueqiuClient()
data = client.fetch("sz000001")  # 自动识别行业
data.to_csv("平安银行.csv")
```

## 文档

详细文档位于 `docs/` 目录：
- PLAN.md - 重构设计
- HISTORY.md - 开发历史
- SUMMARY.md - API 注意事项
