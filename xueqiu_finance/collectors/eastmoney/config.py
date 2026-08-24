"""东方财富 API 配置

包含 API URL、请求头、reportName 映射、股票代码市场ID等。
"""


# ========== API URLs ==========

# datacenter（F10财务分析，数据完整带同比）
DATACENTER_SEC_URL = 'https://datacenter.eastmoney.com/securities/api/data/get'

# datacenter-web（旧接口，字段不完整，保留兼容）
DATACENTER_URL = 'https://datacenter-web.eastmoney.com/api/data/v1/get'

# push2：实时行情、板块列表、个股详情
PUSH2_LIST_URL = 'https://push2.eastmoney.com/api/qt/clist/get'
PUSH2_STOCK_URL = 'https://push2.eastmoney.com/api/qt/stock/get'

# push2his：K线历史、分时数据
PUSH2HIS_KLINE_URL = 'https://push2his.eastmoney.com/api/qt/stock/kline/get'
PUSH2HIS_TRENDS_URL = 'https://push2his.eastmoney.com/api/qt/stock/trends2/get'

# emweb：股东数据、分红数据、公司概况
EMWEB_SHAREHOLDER_URL = 'https://emweb.securities.eastmoney.com/PC_HSF10/ShareholderResearch/PageAjax'
EMWEB_DIVIDEND_URL = 'https://emweb.securities.eastmoney.com/PC_HSF10/BonusFinancing/PageAjax'


# ========== 请求头 ==========

DATACENTER_SEC_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://emweb.securities.eastmoney.com/',
    'Accept': 'application/json, text/plain, */*',
}

DATACENTER_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://data.eastmoney.com/',
    'Accept': 'application/json, text/plain, */*',
}

PUSH2_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://quote.eastmoney.com/',
    'Accept': 'application/json, text/plain, */*',
}

EMWEB_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://emweb.securities.eastmoney.com/',
    'Accept': 'application/json, text/plain, */*',
}


# ========== reportName 映射（F10完整数据，带同比） ==========

REPORT_NAME_MAP = {
    'income': 'RPT_F10_FINANCE_GINCOME',          # 利润表
    'balance': 'RPT_F10_FINANCE_GBALANCE',        # 资产负债表
    'cashflow': 'RPT_F10_FINANCE_GCASHFLOW',      # 现金流量表
    'indicator': 'RPT_F10_FINANCE_MAINFINADATA',  # 主要财务指标
    'income_ratio': 'RPT_F10_FINANCE_GRATIO',     # 利润表占比
    'dupont': 'RPT_F10_FINANCE_DUPONT',           # 杜邦分析
}

# sty参数：控制返回字段集
STYLE_MAP = {
    'income': 'APP_F10_GINCOME',
    'balance': 'F10_FINANCE_GBALANCE',
    'cashflow': 'APP_F10_GCASHFLOW',
    'indicator': 'APP_F10_MAINFINADATA',
    'income_ratio': 'ALL',
    'dupont': 'ALL',
}

# 报告期类型代码
DATE_TYPE_MAP = {
    'annual': '001',    # 年报
    'semi': '002',      # 中报（半年度）
    'q1': '003',        # 一季报
    'q3': '004',        # 三季报
}

# datacenter-web v1 开放端点 reportName 映射（完全开放、无反爬，作 F10 datacenter_sec 失效时的回退）
# 参考 eastmoney_api_reference.md §4.5：SECURITY_CODE 过滤，columns=ALL
DATACENTER_V1_REPORT_MAP = {
    'income': 'RPT_DMSK_FN_INCOME',        # 利润表
    'balance': 'RPT_DMSK_FN_BALANCE',      # 资产负债表
    'cashflow': 'RPT_DMSK_FN_CASHFLOW',    # 现金流量表
    'indicator': 'RPT_LICO_FN_CPD',        # 业绩报表（主要财务指标摘要）
}


# ========== 市场ID ==========

MARKET_ID = {
    '6': 1,   # 6开头 = 沪市
    '0': 0,   # 0开头 = 深市
    '3': 0,   # 3开头 = 深市（创业板）
    '8': 0,
    '4': 0,
}

# K线周期代码
KLINE_PERIOD_MAP = {
    'daily': 101,
    'weekly': 102,
    'monthly': 103,
}

# 复权类型
FQ_TYPE_MAP = {
    'none': 0,
    'before': 1,
    'after': 2,
}


# ========== 行情字段编号 ==========

QUOTE_FIELDS = {
    'f2': '最新价', 'f3': '涨跌幅', 'f4': '涨跌额',
    'f5': '成交量(手)', 'f6': '成交额', 'f7': '振幅',
    'f8': '换手率', 'f9': '动态市盈率', 'f10': '量比',
    'f12': '代码', 'f14': '名称', 'f15': '最高',
    'f16': '最低', 'f17': '今开', 'f18': '昨收',
    'f20': '总市值', 'f21': '流通市值', 'f23': '市净率',
    'f62': '主力净流入', 'f115': '市盈率(静)', 'f152': '60日涨跌幅',
}

QUOTE_FIELDS_STR = ','.join(QUOTE_FIELDS.keys())

MARKET_FILTER = {
    'sh_a': 'm:1+t:2,m:1+t:23',
    'sz_a': 'm:0+t:6,m:0+t:80',
    'all_a': 'm:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23',
    'industry': 'm:90+t:2+f:!50',
    'concept': 'm:90+t:3+f:!50',
}


# ========== 请求间隔 ==========

REQUEST_DELAY = 0.5