# 项目特性与注意事项汇总

## API特点

### 雪球财务数据API

| 接口 | URL | 说明 |
|------|-----|------|
| income | `/v5/stock/finance/cn/income.json` | 利润表 |
| balance | `/v5/stock/finance/cn/balance.json` | 资产负债表 |
| cash_flow | `/v5/stock/finance/cn/cash_flow.json` | 现金流量表 |
| indicator | `/v5/stock/finance/cn/indicator.json` | 财务指标 |
| business | `/v5/stock/finance/cn/business.json` | 经营业绩明细 |
| special | `/v5/stock/finance/cn/special_indicator.json` | 特殊行业指标 |

### 请求参数

```python
params = {
    'symbol': 'sz000001',  # 股票代码
    'type': 'all',         # 报告期类型（见下表）
    'is_detail': 'true',
    'count': '50',         # 返回记录数（默认50）
}
```

### type 参数（报告期筛选）

| type值 | 说明 | 返回示例 |
|--------|------|----------|
| `all` | 全部报告期（默认） | 2026一季报, 2025年报, 2025三季报, ... |
| `Q1` | 仅一季报 | 2026一季报, 2025一季报, 2024一季报, ... |
| `Q2` | 仅中报 | 2025中报, 2024中报, 2023中报, ... |
| `Q3` | 仅三季报 | 2025三季报, 2024三季报, ... |
| `Q4` | 仅年报 | 2025年报, 2024年报, ... |
| `Annual` | 同 all | 全部报告期 |

### count 参数（记录数）

- 默认值：50
- 最大值：约50（API限制）
- 返回：从最新报告期开始，按时间倒序
- 示例：count=10 返回最近10期报告

### 返回结构

```json
{
  "data": {
    "quote_name": "平安银行",   // 公司名称
    "org_type": 2,              // 行业标识 ★关键
    "currency": "CNY",
    "list": [
      {
        "report_name": "2026一季报",
        "field_name": [value, growth_rate]  // 值和增长率
      }
    ]
  }
}
```

## 行业类型 org_type

| org_type | 行业 | 特殊报表字段 |
|----------|------|-------------|
| 1 | 一般行业 | 标准财务报表 |
| 2 | 银行 | 存贷款、拨备、资本充足率等 |
| 3 | 保险 | 内含价值、偿付能力等 |
| 4 | 证券 | 客户资金、净资本等 |

## Mapping文件格式

```json
{
  "field_key": ["中文名称", "数据类型"]
}
```

数据类型：
- `standard` - 标准数值
- `title` - 标题/合计行
- `pct` - 百分比
- `currency` - 货币金额
- `day` - 天数
- `num` - 次数/比率

## 报告期解析

| report_name | period |
|-------------|--------|
| 2024一季报 | Q1 |
| 2024中报 | Q2 |
| 2024三季报 | Q3 |
| 2024年报 | Q4/Annual |

## Cookie获取

访问任意雪球页面自动获取：
```
https://xueqiu.com/snowman/S/SH600019/detail
```

## 注意事项

1. **请求间隔**：批量请求需间隔1秒，防止被封
2. **Cookie有效期**：单次会话有效，无需持久化
3. **数据格式**：字段值为 `[value, growth_rate]` 数组
4. **行业判断**：必须用org_type，不能手动判断
5. **默认参数**：type='all', count=50，获取全部报告期最近50期
6. **数据目录**：可通过环境变量 `XUEQIU_DATA_DIR` 配置外部路径