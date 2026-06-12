"""生成标准格式财务报表Excel

中国石化(600028) 2019-2025年年报
直接使用 to_dataframe() 输出的中文列名。
"""
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter

# ============================
# 样式定义
# ============================
TITLE_FONT = Font(name='微软雅黑', size=14, bold=True)
ITEM_FONT = Font(name='微软雅黑', size=10)
ITEM_FONT_BOLD = Font(name='微软雅黑', size=10, bold=True)
NUM_FONT = Font(name='微软雅黑', size=10)
NUM_FONT_NEG = Font(name='微软雅黑', size=10, color='FF0000')
HEADER_FONT = Font(name='微软雅黑', size=10, bold=True, color='FFFFFF')

THIN_BORDER = Border(
    left=Side(style='thin', color='D9D9D9'),
    right=Side(style='thin', color='D9D9D9'),
    top=Side(style='thin', color='D9D9D9'),
    bottom=Side(style='thin', color='D9D9D9')
)

ALIGN_LEFT = Alignment(horizontal='left', vertical='center', indent=1)
ALIGN_CENTER = Alignment(horizontal='center', vertical='center')
ALIGN_RIGHT = Alignment(horizontal='right', vertical='center')

HEADER_FILL = PatternFill(start_color='2F5496', end_color='2F5496', fill_type='solid')
SECTION_FILL = PatternFill(start_color='D6E4F0', end_color='D6E4F0', fill_type='solid')
SUBTOTAL_FILL = PatternFill(start_color='E2EFDA', end_color='E2EFDA', fill_type='solid')

FMT_YI = '#,##0.00'
FMT_PCT = '0.00"%"'
FMT_EPS = '0.000'

# ============================
# 读取数据（使用中文列名的CSV）
# ============================
df_income = pd.read_csv('sinopec_full_income.csv', encoding='utf-8-sig')
df_balance = pd.read_csv('sinopec_full_balance.csv', encoding='utf-8-sig')
df_cashflow = pd.read_csv('sinopec_full_cashflow.csv', encoding='utf-8-sig')
df_indicators = pd.read_csv('sinopec_full_indicators.csv', encoding='utf-8-sig')

years = sorted(df_income['报告期'].apply(lambda x: str(x)[:4]).unique().tolist())
year_cols = [f'{y}年' for y in years]

def build_year_index(df):
    """构建 {年份: {中文字段: 值}} 索引"""
    idx = {}
    for _, row in df.iterrows():
        yr = str(row.get('报告期', ''))[:4]
        idx[yr] = row.to_dict()
    return idx

income_idx = build_year_index(df_income)
balance_idx = build_year_index(df_balance)
cashflow_idx = build_year_index(df_cashflow)
indicators_idx = build_year_index(df_indicators)

# ============================
# 报表结构：用中文列名匹配
# ============================
# (项目名, CSV列名, 单位, 是否加粗, 行类型)
# 列名直接从 to_dataframe() 输出的中文列名

INCOME_STRUCTURE = [
    ('一、营业总收入', '营业总收入', 'yi', True, 'section'),
    ('      其中：营业收入', '营业收入', 'yi', False, 'data'),
    ('  减：营业总成本', '营业总成本', 'yi', True, 'data'),
    ('      其中：营业成本', '营业成本', 'yi', False, 'data'),
    ('          税金及附加', '税金及附加', 'yi', False, 'data'),
    ('          销售费用', '销售费用', 'yi', False, 'data'),
    ('          管理费用', '管理费用', 'yi', False, 'data'),
    ('          研发费用', '研发费用', 'yi', False, 'data'),
    ('          财务费用', '财务费用', 'yi', False, 'data'),
    ('  加：其他收益', '其他收益', 'yi', False, 'data'),
    ('      投资收益', '投资收益', 'yi', False, 'data'),
    ('      其中：对联营合营企业投资收益', '对联营合营企业投资收益', 'yi', False, 'data'),
    ('      公允价值变动收益', '公允价值变动收益', 'yi', False, 'data'),
    ('      信用减值损失', '信用减值损失', 'yi', False, 'data'),
    ('      资产减值损失', '资产减值损失', 'yi', False, 'data'),
    ('      资产处置收益', '资产处置收益', 'yi', False, 'data'),
    ('二、营业利润', '营业利润', 'yi', True, 'subtotal'),
    ('  加：营业外收入', '营业外收入', 'yi', False, 'data'),
    ('  减：营业外支出', '营业外支出', 'yi', False, 'data'),
    ('三、利润总额', '利润总额', 'yi', True, 'subtotal'),
    ('  减：所得税费用', '所得税费用', 'yi', False, 'data'),
    ('四、净利润', '净利润', 'yi', True, 'subtotal'),
    ('      归属于母公司所有者的净利润', '归母净利润', 'yi', True, 'data'),
    ('      少数股东损益', '少数股东损益', 'yi', False, 'data'),
    ('五、其他综合收益', '其他综合收益', 'yi', True, 'section'),
    ('      归属母公司其他综合收益', '归母其他综合收益', 'yi', False, 'data'),
    ('六、综合收益总额', '综合收益总额', 'yi', True, 'subtotal'),
    ('      归属母公司综合收益总额', '归母综合收益总额', 'yi', False, 'data'),
    ('      少数股东综合收益总额', '少数股东综合收益总额', 'yi', False, 'data'),
    ('七、每股收益', None, None, True, 'section'),
    ('      基本每股收益(元)', '基本每股收益', 'eps', False, 'data'),
    ('      稀释每股收益(元)', '稀释每股收益', 'eps', False, 'data'),
]

BALANCE_STRUCTURE = [
    ('资产', None, None, True, 'section_header'),
    ('  流动资产：', None, None, True, 'section'),
    ('      货币资金', '货币资金', 'yi', False, 'data'),
    ('      交易性金融资产', '交易性金融资产', 'yi', False, 'data'),
    ('      衍生金融资产', '衍生金融资产', 'yi', False, 'data'),
    ('      应收票据', '应收票据', 'yi', False, 'data'),
    ('      应收账款', '应收账款', 'yi', False, 'data'),
    ('      应收款项融资', '应收款项融资', 'yi', False, 'data'),
    ('      预付款项', '预付款项', 'yi', False, 'data'),
    ('      其他应收款', '其他应收款', 'yi', False, 'data'),
    ('      其中：应收股利', '应收股利', 'yi', False, 'data'),
    ('            应收利息', '应收利息', 'yi', False, 'data'),
    ('      存货', '存货', 'yi', False, 'data'),
    ('      合同资产', '合同资产', 'yi', False, 'data'),
    ('      持有至到期投资', '持有至到期投资', 'yi', False, 'data'),
    ('      一年内到期的非流动资产', '一年内到期的非流动资产', 'yi', False, 'data'),
    ('      其他流动资产', '其他流动资产', 'yi', False, 'data'),
    ('  流动资产合计', '流动资产合计', 'yi', True, 'subtotal'),
    ('  非流动资产：', None, None, True, 'section'),
    ('      长期应收款', '长期应收款', 'yi', False, 'data'),
    ('      长期股权投资', '长期股权投资', 'yi', False, 'data'),
    ('      其他权益工具投资', '其他权益工具投资', 'yi', False, 'data'),
    ('      其他非流动金融资产', '其他非流动金融资产', 'yi', False, 'data'),
    ('      投资性房地产', '投资性房地产', 'yi', False, 'data'),
    ('      固定资产', '固定资产', 'yi', False, 'data'),
    ('      在建工程', '在建工程', 'yi', False, 'data'),
    ('      固定资产清理', '固定资产清理', 'yi', False, 'data'),
    ('      使用权资产', '使用权资产', 'yi', False, 'data'),
    ('      无形资产', '无形资产', 'yi', False, 'data'),
    ('      开发支出', '开发支出', 'yi', False, 'data'),
    ('      商誉', '商誉', 'yi', False, 'data'),
    ('      长期待摊费用', '长期待摊费用', 'yi', False, 'data'),
    ('      递延所得税资产', '递延所得税资产', 'yi', False, 'data'),
    ('      其他非流动资产', '其他非流动资产', 'yi', False, 'data'),
    ('  非流动资产合计', '非流动资产合计', 'yi', True, 'subtotal'),
    ('资产总计', '总资产', 'yi', True, 'subtotal'),
    ('', None, None, False, 'blank'),
    ('负债', None, None, True, 'section_header'),
    ('  流动负债：', None, None, True, 'section'),
    ('      短期借款', '短期借款', 'yi', False, 'data'),
    ('      交易性金融负债', '交易性金融负债', 'yi', False, 'data'),
    ('      衍生金融负债', '衍生金融负债', 'yi', False, 'data'),
    ('      应付票据', '应付票据', 'yi', False, 'data'),
    ('      应付账款', '应付账款', 'yi', False, 'data'),
    ('      预收款项', '预收款项', 'yi', False, 'data'),
    ('      合同负债', '合同负债', 'yi', False, 'data'),
    ('      应付职工薪酬', '应付职工薪酬', 'yi', False, 'data'),
    ('      应交税费', '应交税费', 'yi', False, 'data'),
    ('      其他应付款', '其他应付款', 'yi', False, 'data'),
    ('      其中：应付股利', '应付股利', 'yi', False, 'data'),
    ('            应付利息', '应付利息', 'yi', False, 'data'),
    ('      一年内到期的非流动负债', '一年内到期的非流动负债', 'yi', False, 'data'),
    ('      其他流动负债', '其他流动负债', 'yi', False, 'data'),
    ('  流动负债合计', '流动负债合计', 'yi', True, 'subtotal'),
    ('  非流动负债：', None, None, True, 'section'),
    ('      长期借款', '长期借款', 'yi', False, 'data'),
    ('      应付债券', '应付债券', 'yi', False, 'data'),
    ('      租赁负债', '租赁负债', 'yi', False, 'data'),
    ('      长期应付款', '长期应付款', 'yi', False, 'data'),
    ('      递延收益', '递延收益', 'yi', False, 'data'),
    ('      递延所得税负债', '递延所得税负债', 'yi', False, 'data'),
    ('      其他非流动负债', '其他非流动负债', 'yi', False, 'data'),
    ('  非流动负债合计', '非流动负债合计', 'yi', True, 'subtotal'),
    ('负债合计', '总负债', 'yi', True, 'subtotal'),
    ('', None, None, False, 'blank'),
    ('所有者权益', None, None, True, 'section_header'),
    ('      股本', '股本', 'yi', False, 'data'),
    ('      资本公积', '资本公积', 'yi', False, 'data'),
    ('      减：库存股', '库存股', 'yi', False, 'data'),
    ('      其他综合收益', '其他综合收益', 'yi', False, 'data'),
    ('      专项储备', '专项储备', 'yi', False, 'data'),
    ('      盈余公积', '盈余公积', 'yi', False, 'data'),
    ('      未分配利润', '未分配利润', 'yi', False, 'data'),
    ('      归属母公司所有者权益', '归属母公司所有者权益', 'yi', True, 'data'),
    ('      少数股东权益', '少数股东权益', 'yi', False, 'data'),
    ('股东权益合计', '股东权益合计', 'yi', True, 'subtotal'),
    ('负债和股东权益合计', '负债和股东权益合计', 'yi', True, 'subtotal'),
]

CASHFLOW_STRUCTURE = [
    ('一、经营活动产生的现金流量', None, None, True, 'section'),
    ('      销售商品、提供劳务收到的现金', '销售商品收到现金', 'yi', False, 'data'),
    ('      收到的税费返还', '收到的税费返还', 'yi', False, 'data'),
    ('      收到其他与经营活动有关的现金', '收到其他与经营活动有关现金', 'yi', False, 'data'),
    ('  经营活动现金流入小计', '经营活动现金流入小计', 'yi', False, 'data'),
    ('      购买商品、接受劳务支付的现金', '购买商品接受劳务支付的现金', 'yi', False, 'data'),
    ('      支付给职工以及为职工支付的现金', '支付给职工的现金', 'yi', False, 'data'),
    ('      支付的各项税费', '支付的各项税费', 'yi', False, 'data'),
    ('      支付其他与经营活动有关的现金', '支付其他与经营活动有关现金', 'yi', False, 'data'),
    ('  经营活动现金流出小计', '经营活动现金流出小计', 'yi', False, 'data'),
    ('经营活动现金流量净额', '经营活动现金流量净额', 'yi', True, 'subtotal'),
    ('二、投资活动产生的现金流量', None, None, True, 'section'),
    ('      收回投资收到的现金', '收回投资收到的现金', 'yi', False, 'data'),
    ('      取得投资收益收到的现金', '取得投资收益收到的现金', 'yi', False, 'data'),
    ('      处置固定资产、无形资产和其他长期资产收回的现金净额', '处置长期资产收到的现金', 'yi', False, 'data'),
    ('      处置子公司及其他营业单位收到的现金净额', '处置子公司收到的现金净额', 'yi', False, 'data'),
    ('      收到其他与投资活动有关的现金', '收到其他与投资活动有关现金', 'yi', False, 'data'),
    ('  投资活动现金流入小计', '投资活动现金流入小计', 'yi', False, 'data'),
    ('      购建固定资产、无形资产和其他长期资产支付的现金', '购建长期资产支付的现金', 'yi', False, 'data'),
    ('      投资支付的现金', '投资支付的现金', 'yi', False, 'data'),
    ('      支付其他与投资活动有关的现金', '支付其他与投资活动有关现金', 'yi', False, 'data'),
    ('  投资活动现金流出小计', '投资活动现金流出小计', 'yi', False, 'data'),
    ('投资活动现金流量净额', '投资活动现金流量净额', 'yi', True, 'subtotal'),
    ('三、筹资活动产生的现金流量', None, None, True, 'section'),
    ('      吸收投资收到的现金', '吸收投资收到的现金', 'yi', False, 'data'),
    ('      其中：子公司吸收少数股东投资收到的现金', '子公司吸收少数股东投资', 'yi', False, 'data'),
    ('      取得借款收到的现金', '取得借款收到的现金', 'yi', False, 'data'),
    ('      发行债券收到的现金', '发行债券收到的现金', 'yi', False, 'data'),
    ('      收到其他与筹资活动有关的现金', '收到其他与筹资活动有关现金', 'yi', False, 'data'),
    ('  筹资活动现金流入小计', '筹资活动现金流入小计', 'yi', False, 'data'),
    ('      偿还债务支付的现金', '偿还债务支付的现金', 'yi', False, 'data'),
    ('      分配股利、利润或偿付利息支付的现金', '分配股利、利润或偿付利息支付的现金', 'yi', False, 'data'),
    ('      其中：子公司支付给少数股东的股利、利润', '子公司支付给少数股东股利', 'yi', False, 'data'),
    ('      支付其他与筹资活动有关的现金', '支付其他与筹资活动有关现金', 'yi', False, 'data'),
    ('  筹资活动现金流出小计', '筹资活动现金流出小计', 'yi', False, 'data'),
    ('筹资活动现金流量净额', '筹资活动现金流量净额', 'yi', True, 'subtotal'),
    ('四、汇率变动对现金的影响', '汇率变动对现金的影响', 'yi', False, 'data'),
    ('五、现金及现金等价物净增加额', '现金及现金等价物净增加额', 'yi', True, 'subtotal'),
    ('  加：期初现金及现金等价物余额', '期初现金及现金等价物余额', 'yi', False, 'data'),
    ('  期末现金及现金等价物余额', '期末现金及现金等价物余额', 'yi', False, 'data'),
]

INDICATOR_STRUCTURE = [
    ('每股指标', None, None, True, 'section_header'),
    ('      基本每股收益(元)', '基本每股收益', 'raw', False, 'data'),
    ('      每股净资产(元)', '每股净资产', 'raw', False, 'data'),
    ('      每股经营现金流(元)', '每股经营现金流', 'raw', False, 'data'),
    ('盈利能力', None, None, True, 'section_header'),
    ('      加权净资产收益率(%)', '加权净资产收益率(%)', 'pct', False, 'data'),
    ('      销售毛利率(%)', '销售毛利率(%)', 'pct', False, 'data'),
    ('      销售净利率(%)', '销售净利率(%)', 'pct', False, 'data'),
    ('      总资产净利率(%)', '总资产净利率(%)', 'pct', False, 'data'),
    ('成长能力', None, None, True, 'section_header'),
    ('      营收同比增长(%)', '营收同比增长(%)', 'pct', False, 'data'),
    ('      净利润同比增长(%)', '净利润同比增长(%)', 'pct', False, 'data'),
    ('      扣非净利润同比增长(%)', '扣非净利润同比增长(%)', 'pct', False, 'data'),
    ('偿债能力', None, None, True, 'section_header'),
    ('      资产负债率(%)', '资产负债率(%)', 'pct', False, 'data'),
    ('      流动比率', '流动比率', 'raw', False, 'data'),
    ('      速动比率', '速动比率', 'raw', False, 'data'),
    ('营运能力', None, None, True, 'section_header'),
    ('      存货周转率(次)', '存货周转率', 'raw', False, 'data'),
    ('      应收账款周转率(次)', '应收账款周转率', 'raw', False, 'data'),
    ('      营业周期(天)', '营业周期(天)', 'raw', False, 'data'),
]

# ============================
# 写入工作表
# ============================

def write_sheet(ws, title, structure, data_idx):
    # 标题
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(years)+1)
    c = ws.cell(row=1, column=1, value=title)
    c.font = TITLE_FONT
    c.alignment = ALIGN_CENTER

    # 表头
    for col_idx, val in enumerate(['项目'] + year_cols):
        c = ws.cell(row=2, column=col_idx+1, value=val)
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
        c.alignment = ALIGN_CENTER
        c.border = THIN_BORDER

    # 数据行
    row_num = 3
    for item_name, col_name, unit, is_bold, row_type in structure:
        if row_type == 'blank':
            row_num += 1
            continue

        # 项目名
        c = ws.cell(row=row_num, column=1, value=item_name)
        c.font = ITEM_FONT_BOLD if is_bold else ITEM_FONT
        c.alignment = ALIGN_LEFT
        c.border = THIN_BORDER
        if row_type == 'section_header':
            c.fill = SECTION_FILL
        elif row_type == 'subtotal':
            c.fill = SUBTOTAL_FILL

        # 数值
        for i, yr in enumerate(years):
            c = ws.cell(row=row_num, column=i+2)
            c.border = THIN_BORDER
            c.alignment = ALIGN_RIGHT

            if col_name is None:
                if row_type == 'section_header':
                    c.fill = SECTION_FILL
                continue

            yr_data = data_idx.get(yr, {})
            raw_val = yr_data.get(col_name)

            if raw_val is None or str(raw_val) == '' or str(raw_val) == 'nan':
                continue

            try:
                v = float(raw_val)
            except (ValueError, TypeError):
                c.value = raw_val
                continue

            if unit == 'yi':
                c.value = round(v / 1e8, 2)
                c.number_format = FMT_YI
            elif unit == 'pct':
                c.value = round(v, 2)
                c.number_format = FMT_PCT
            elif unit == 'eps':
                c.value = round(v, 3)
                c.number_format = FMT_EPS
            else:
                c.value = v

            c.font = NUM_FONT_NEG if isinstance(c.value, (int, float)) and c.value < 0 else NUM_FONT
            if row_type == 'subtotal':
                c.fill = SUBTOTAL_FILL
            elif row_type == 'section_header':
                c.fill = SECTION_FILL

        row_num += 1

    # 列宽
    ws.column_dimensions['A'].width = 36
    for i in range(len(years)):
        ws.column_dimensions[get_column_letter(i+2)].width = 16
    ws.freeze_panes = 'B3'


wb = Workbook()

ws1 = wb.active
ws1.title = '利润表'
write_sheet(ws1, '中国石化(600028) 利润表（亿元）', INCOME_STRUCTURE, income_idx)

ws2 = wb.create_sheet('资产负债表')
write_sheet(ws2, '中国石化(600028) 资产负债表（亿元）', BALANCE_STRUCTURE, balance_idx)

ws3 = wb.create_sheet('现金流量表')
write_sheet(ws3, '中国石化(600028) 现金流量表（亿元）', CASHFLOW_STRUCTURE, cashflow_idx)

ws4 = wb.create_sheet('核心财务指标')
write_sheet(ws4, '中国石化(600028) 核心财务指标', INDICATOR_STRUCTURE, indicators_idx)

output_path = '中国石化_财务报表_2019-2025.xlsx'
wb.save(output_path)
print(f'Saved: {output_path}')
