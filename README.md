# 雪球财务数据工具 (xueqiu-finance)

基于雪球网 API 的 A 股上市公司财务数据获取工具。

## 特性

- **自动行业识别**：根据 `org_type` 自动选择对应字段映射
- **简洁 API**：一行代码获取完整财务数据
- **多行业支持**：一般行业、银行、保险、证券

## 安装

```bash
pip install git+https://github.com/ajun5118/xueqiu-finance.git
```

或直接使用：

```python
import sys
sys.path.append('/path/to/xueqiu')
```

## 快速开始

```python
from xueqiu import XueqiuClient

client = XueqiuClient()

# 获取单只股票数据
data = client.fetch("sz000001")
print(f"{data.name} - 行业类型: {data.org_type}")

# 保存为 CSV
data.to_csv("平安银行.csv")

# 按条件筛选
df = data.extract(year='2020-2024', period='Q4')
```

## API 说明

### XueqiuClient

```python
client = XueqiuClient()
data = client.fetch(
    symbol,           # 股票代码，如 'sz000001'
    report_types=None, # 报表类型，默认全部
    period_type='all', # 报告期：'all', 'Q1', 'Q2', 'Q3', 'Q4'
    count=50          # 返回记录数
)
```

### FinancialData

```python
data.name        # 公司名称
data.org_type    # 行业类型 (1-4)
data.income      # 利润表
data.balance     # 资产负债表
data.cash_flow   # 现金流量表
data.indicator   # 财务指标
data.special     # 特殊指标
data.business    # 经营业绩

# 方法
data.to_dataframe()           # 转为 DataFrame
data.to_csv(path)             # 保存为 CSV
data.extract(year, period)    # 按条件筛选
```

## 行业类型

| org_type | 行业 | 示例 |
|----------|------|------|
| 1 | 一般行业 | 贵州茅台 (sh600519) |
| 2 | 银行 | 平安银行 (sz000001) |
| 3 | 保险 | 中国平安 (sh601318) |
| 4 | 证券 | 中信证券 (sh600030) |

## 项目结构

```
xueqiu/
├── xueqiu/           # 核心模块
│   ├── client.py     # API 客户端
│   ├── models.py     # 数据模型
│   ├── mappings.py   # 字段映射
│   └── mappings/     # 映射文件
├── docs/             # 文档
└── README.md
```

## 文档

- [PLAN.md](docs/PLAN.md) - 重构设计
- [HISTORY.md](docs/HISTORY.md) - 开发历史
- [SUMMARY.md](docs/SUMMARY.md) - API 注意事项

## License

MIT
