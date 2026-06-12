# 指标配置系统

按行业/公司类型配置分析指标，支持灵活扩展。

## 配置文件格式

```yaml
# indicators/general.yaml - 一般行业
盈利能力:
  - name: 毛利率
    formula: gross_selling_rate
    source: indicator
  - name: 净利率
    formula: net_selling_rate
    source: indicator
  - name: ROE
    formula: roe
    source: indicator

偿债能力:
  - name: 资产负债率
    formula: debt_asset_rate
    source: indicator
  - name: 流动比率
    formula: current_ratio
    source: indicator

成长能力:
  - name: 营收增长率
    formula: total_revenue_growth
    type: calculated
  - name: 净利润增长率
    formula: net_profit_growth
    type: calculated
```

## 使用方式

```python
from xueqiu_finance.indicators import IndicatorCalculator

# 获取数据
client = XueqiuClient()
data = client.fetch("sz000001")

# 计算指标
calc = IndicatorCalculator(data)
metrics = calc.calculate()  # 自动根据 org_type 选择配置

# 按类别获取
profit = calc.get_category("盈利能力")
debt = calc.get_category("偿债能力")
```
