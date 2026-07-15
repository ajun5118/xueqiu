"""新浪财经公告数据提取模块

设计原则：
1. 分层设计：Fetcher(获取) + Extractor(提取) + Cache(缓存)
2. 异步并发：提高请求速度
3. 配置化：提取规则可配置
4. 通用性：支持不同行业、不同报告类型
"""
import aiohttp
import asyncio
import requests
from bs4 import BeautifulSoup
import re
import json
from pathlib import Path
from typing import List, Dict, Optional, Any, Callable
from dataclasses import dataclass, field
from functools import lru_cache
import time
import copy


# ============ 数据模型 ============

@dataclass
class Announcement:
    """公告信息"""
    stock_id: str
    ann_id: str
    title: str
    year: Optional[int] = None
    report_type: str = 'ndbg'  # ndbg=年报, zqbg=中报
    pdf_url: Optional[str] = None


@dataclass
class FinancialTable:
    """财务数据表格"""
    name: str  # 表格名称/类型
    headers: List[str]
    rows: List[List[str]]
    year_columns: Dict[int, int] = field(default_factory=dict)  # 年份到列索引的映射


# ============ 配置 ============

class ExtractConfig:
    """提取配置"""

    # 财务指标关键词（用于识别表格）
    FINANCIAL_KEYWORDS = ['营业收入', '净利润', '利润总额', '总资产', '净资产']

    # 产品关键词（按行业配置）
    PRODUCT_KEYWORDS = {
        'cement': ['水泥', '熟料', '骨料', '机制砂', '混凝土'],
        'steel': ['钢材', '钢板', '钢管', '线材', '螺纹钢'],
        'chemical': ['尿素', '甲醇', '乙烯', '聚丙烯'],
        'coal': ['原煤', '精煤', '焦煤', '动力煤'],
        'nonferrous': ['铜', '铝', '锌', '铅', '镍'],
        'default': ['产量', '销量', '生产量', '销售量']
    }

    # 成本关键词
    COST_KEYWORDS = ['单位成本', '元/吨', '成本构成', '原材料', '燃料']

    # 年份匹配正则
    YEAR_PATTERN = r'(20\d{2})'


# ============ 公告获取器 ============

class SinaBulletinFetcher:
    """新浪公告获取器（支持同步和异步）"""

    BASE_URL = 'https://money.finance.sina.com.cn'
    DETAIL_URL = 'https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php'

    def __init__(self, use_cache: bool = True, cache_dir: str = None):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        }
        self.use_cache = use_cache
        self.cache_dir = Path(cache_dir or '.cache/sina')
        if use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

        # 同步session
        self._session: Optional[requests.Session] = None

    @property
    def session(self) -> requests.Session:
        """懒加载session"""
        if self._session is None:
            self._session = requests.Session()
            self._session.headers.update(self.headers)
        return self._session

    def _get_cache_path(self, key: str) -> Path:
        """获取缓存文件路径"""
        return self.cache_dir / f'{key}.html'

    def _load_cache(self, key: str) -> Optional[str]:
        """加载缓存"""
        if not self.use_cache:
            return None
        path = self._get_cache_path(key)
        if path.exists():
            # 检查缓存时间（24小时有效）
            if time.time() - path.stat().st_mtime < 86400:
                return path.read_text(encoding='utf-8')
        return None

    def _save_cache(self, key: str, content: str):
        """保存缓存"""
        if not self.use_cache:
            return
        self._get_cache_path(key).write_text(content, encoding='utf-8')

    def get_announcement_list(self, stock_id: str, report_type: str = 'ndbg') -> List[Announcement]:
        """获取公告列表

        Args:
            stock_id: 股票代码（6位数字）
            report_type: 报告类型 (ndbg/zqbg/yjdbg/sjdbg)

        Returns:
            公告列表
        """
        cache_key = f'list_{stock_id}_{report_type}'
        cached = self._load_cache(cache_key)

        if cached:
            data = json.loads(cached)
            return [Announcement(**item) for item in data]

        url = f'{self.BASE_URL}/corp/go.php/vCB_Bulletin/stockid/{stock_id}/page_type/{report_type}.phtml'
        resp = self.session.get(url, timeout=10)
        resp.encoding = 'gb2312'

        soup = BeautifulSoup(resp.text, 'html.parser')
        announcements = []

        for link in soup.find_all('a', href=re.compile(r'vCB_AllBulletinDetail')):
            href = link.get('href', '')
            text = link.get_text(strip=True)

            # 提取公告ID
            id_match = re.search(r'[&?]id=(\d+)', href)
            ann_id = id_match.group(1) if id_match else None

            # 提取年份
            year_match = re.search(ExtractConfig.YEAR_PATTERN, text)
            year = int(year_match.group(1)) if year_match else None

            if ann_id:
                announcements.append(Announcement(
                    stock_id=stock_id,
                    ann_id=ann_id,
                    title=text,
                    year=year,
                    report_type=report_type
                ))

        # 缓存结果
        self._save_cache(cache_key, json.dumps([a.__dict__ for a in announcements]))

        return announcements

    def fetch_page(self, ann_id: str) -> str:
        """获取公告页面HTML

        Args:
            ann_id: 公告ID

        Returns:
            HTML内容
        """
        cache_key = f'page_{ann_id}'
        cached = self._load_cache(cache_key)
        if cached:
            return cached

        url = f'{self.DETAIL_URL}?id={ann_id}'
        resp = self.session.get(url, timeout=30)
        resp.encoding = 'utf-8'

        html = resp.text
        self._save_cache(cache_key, html)
        return html

    async def fetch_page_async(self, ann_id: str, session: aiohttp.ClientSession) -> str:
        """异步获取公告页面"""
        cache_key = f'page_{ann_id}'
        cached = self._load_cache(cache_key)
        if cached:
            return cached

        url = f'{self.DETAIL_URL}?id={ann_id}'
        async with session.get(url) as resp:
            html = await resp.text()

        self._save_cache(cache_key, html)
        return html

    async def fetch_pages_batch(self, ann_ids: List[str]) -> Dict[str, str]:
        """批量异步获取页面

        Args:
            ann_ids: 公告ID列表

        Returns:
            {ann_id: html}
        """
        connector = aiohttp.TCPConnector(limit=5)  # 并发限制
        async with aiohttp.ClientSession(headers=self.headers, connector=connector) as session:
            tasks = [self.fetch_page_async(ann_id, session) for ann_id in ann_ids]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            return {ann_id: r for ann_id, r in zip(ann_ids, results) if not isinstance(r, Exception)}

    def get_pdf_url(self, ann_id: str) -> Optional[str]:
        """获取PDF下载链接"""
        html = self.fetch_page(ann_id)

        # 查找PDF链接
        pdf_pattern = re.compile(r'http://file\.finance\.sina\.com\.cn[^\s]*\.PDF', re.I)
        match = pdf_pattern.search(html)
        return match.group(0) if match else None


# ============ 数据提取器 ============

class TableExtractor:
    """表格数据提取器"""

    def __init__(self, industry: str = 'default'):
        self.industry = industry
        self.product_keywords = ExtractConfig.PRODUCT_KEYWORDS.get(industry,
                                        ExtractConfig.PRODUCT_KEYWORDS['default'])

    def parse_html(self, html: str) -> BeautifulSoup:
        """解析HTML"""
        return BeautifulSoup(html, 'html.parser')

    def find_all_tables(self, soup: BeautifulSoup) -> List[FinancialTable]:
        """提取所有有意义的数据表格"""
        tables = []

        for table in soup.find_all('table'):
            rows = table.find_all('tr')
            if len(rows) < 3 or len(rows) > 200:
                continue

            ft = self._parse_table(table)
            if ft and self._is_valid_table(ft):
                tables.append(ft)

        return tables

    def _parse_table(self, table) -> Optional[FinancialTable]:
        """解析单个表格"""
        rows = table.find_all('tr')
        if len(rows) < 2:
            return None

        # 解析表头
        header_row = rows[0]
        headers = [cell.get_text(strip=True).replace('\n', ' ')[:30]
                   for cell in header_row.find_all(['td', 'th'])]

        # 提取年份列
        year_columns = {}
        for i, h in enumerate(headers):
            match = re.search(ExtractConfig.YEAR_PATTERN, h)
            if match:
                year_columns[int(match.group(1))] = i

        # 解析数据行
        data_rows = []
        for row in rows[1:20]:  # 最多取20行
            cells = [cell.get_text(strip=True).replace('\n', ' ')[:50]
                     for cell in row.find_all(['td', 'th'])]
            if cells and any(c for c in cells):
                data_rows.append(cells)

        if not data_rows:
            return None

        # 确定表格名称
        first_cell = data_rows[0][0] if data_rows else ''
        name = self._classify_table(first_cell, headers, data_rows)

        return FinancialTable(
            name=name,
            headers=headers,
            rows=data_rows,
            year_columns=year_columns
        )

    def _classify_table(self, first_cell: str, headers: List[str], rows: List[List[str]]) -> str:
        """分类表格类型（使用统一分类器 + web_extractor前缀映射 + 兜底）"""
        from xueqiu_finance.collectors.reports.table_classifier import classify_table

        # 构造匹配文本
        text = first_cell + ' ' + ' '.join(headers[:5])
        all_text = text + ' ' + ' '.join(' '.join(r[:3]) for r in rows[:5])

        # 使用统一分类器获取规范类型
        canonical_type = classify_table(text=all_text, title=first_cell,
                                        headers=headers, rows=rows)

        # 映射到web_extractor的前缀格式（保持下游检查兼容）
        # 下游检查: ft.name.startswith('财务-'), ft.name.startswith('产品-'), ft.name == '成本分析'
        if canonical_type in ('三大报表', '主要财务指标', '资产负债',
                              '现金流量', '损益项目'):
            for kw in ExtractConfig.FINANCIAL_KEYWORDS:
                if kw in text:
                    return f'财务-{kw}'
            return canonical_type

        if canonical_type in ('主营业务分品种', '产品收入成本'):
            for kw in self.product_keywords:
                if kw in all_text:
                    return f'产品-{kw}'
            # 产品收入成本但无行业产品关键词 → 检查是否为财务指标
            for kw in ExtractConfig.FINANCIAL_KEYWORDS:
                if kw in text:
                    return f'财务-{kw}'
            return canonical_type

        # 成本分析等类型直接使用规范类型名
        if canonical_type == '成本分析':
            return '成本分析'

        # 兜底: 统一分类器返回'其他'时，回退到原始关键词检查
        # 确保净利润/利润总额/总资产/净资产/营业收入等财务指标不丢失
        if canonical_type == '其他':
            for kw in ExtractConfig.FINANCIAL_KEYWORDS:
                if kw in text:
                    return f'财务-{kw}'
            for kw in self.product_keywords:
                if kw in all_text:
                    return f'产品-{kw}'
            for kw in ExtractConfig.COST_KEYWORDS:
                if kw in all_text:
                    return '成本分析'
            if '项目' in first_cell or first_cell in ['序号', '编号']:
                return '数据表'
            return '其他'

        # 其他规范类型直接使用
        if '项目' in first_cell or first_cell in ['序号', '编号']:
            return '数据表'

        return canonical_type

    def _is_valid_table(self, ft: FinancialTable) -> bool:
        """判断表格是否有效（包含数据）"""
        # 至少有2行数据
        if len(ft.rows) < 2:
            return False

        # 至少有数字数据
        has_number = False
        for row in ft.rows:
            for cell in row:
                if re.search(r'\d{2,}', cell):
                    has_number = True
                    break

        return has_number

    def extract_financial_indicators(self, tables: List[FinancialTable]) -> Dict[str, Dict[int, float]]:
        """提取财务指标

        Returns:
            {'营业收入': {2024: 91029615000, 2023: ...}, ...}
        """
        result = {}

        for ft in tables:
            if not ft.name.startswith('财务-'):
                continue

            # 找到指标列（通常是第一列）
            for row in ft.rows:
                if len(row) < 2:
                    continue

                indicator = row[0]
                if len(indicator) > 25 or indicator in ['', '项目', '合计']:
                    continue

                # 提取各年份数值
                values = {}
                for year, col_idx in ft.year_columns.items():
                    if col_idx < len(row):
                        num = self._parse_number(row[col_idx])
                        if num is not None:
                            values[year] = num

                if values:
                    # 简化指标名称
                    short_name = indicator.split('(')[0].strip()
                    result[short_name] = values

        return result

    def extract_product_data(self, tables: List[FinancialTable]) -> List[Dict]:
        """提取产品数据

        Returns:
            [{'产品': '水泥', '数据类型': '产量', '单位': '万吨', '值': {...}}, ...]
        """
        result = []

        for ft in tables:
            if not ft.name.startswith('产品-'):
                continue

            for row in ft.rows:
                product_info = self._parse_product_row(row, ft.year_columns)
                if product_info:
                    result.append(product_info)

        return result

    def _parse_product_row(self, row: List[str], year_columns: Dict[int, int]) -> Optional[Dict]:
        """解析产品数据行"""
        if len(row) < 2:
            return None

        product_name = row[0]

        # 检查是否是产品名称
        is_product = any(kw in product_name for kw in self.product_keywords)
        if not is_product:
            return None

        # 提取数值
        values = {}
        for year, col_idx in year_columns.items():
            if col_idx < len(row):
                num = self._parse_number(row[col_idx])
                if num is not None:
                    values[year] = num

        return {
            '产品': product_name,
            '值': values
        }

    # ============ 章节定位提取 ============

    # 年报章节编号映射
    CHAPTER_NUMBERS = {
        '公司简介': '二', '主要财务指标': '二',
        '管理层讨论': '三', '经营情况': '三',
        '董事会报告': '四',
        '公司治理': '五',
        '环境': '六', '社会责任': '六',
        '重要事项': '七',
        '股份变动': '八', '股东': '八',
        '债券': '九',
        '财务报表': '十', '财务报告': '十',
    }

    def locate_chapter(self, soup: BeautifulSoup, chapter_name: str) -> Optional[BeautifulSoup]:
        """定位章节内容

        Args:
            soup: BeautifulSoup对象
            chapter_name: 章节关键词，如"管理层讨论"、"财务报表"

        Returns:
            章节内容的BeautifulSoup片段
        """
        # 查找章节编号
        chapter_num = self.CHAPTER_NUMBERS.get(chapter_name, chapter_name)

        # 匹配章节标题：如"三、管理层讨论与分析"
        pattern = re.compile(rf'{chapter_num}[、．.]\s*.*?{chapter_name}', re.DOTALL)

        # 在所有文本节点中查找章节标题
        for tag in soup.find_all(string=pattern):
            # 从标题元素开始，收集到下一个同级章节标题之前的所有内容
            parent = tag.find_parent()
            if not parent:
                continue

            chapter_content = []
            sibling = parent.find_next_sibling()

            while sibling:
                # 检查是否到达下一个章节标题
                sibling_text = sibling.get_text(strip=True)
                if re.match(r'[一二三四五六七八九十]+[、．.]', sibling_text):
                    break
                chapter_content.append(sibling)
                sibling = sibling.find_next_sibling()

            if chapter_content:
                # 创建一个包装元素
                wrapper = soup.new_tag('div')
                for elem in chapter_content:
                    wrapper.append(copy.copy(elem))
                return wrapper

        return None

    def extract_by_chapter(self, soup: BeautifulSoup, chapter_name: str) -> Dict[str, Any]:
        """按章节定位提取数据

        Args:
            soup: BeautifulSoup对象
            chapter_name: 章节关键词

        Returns:
            {'tables': [...], 'text_data': {...}}
        """
        chapter = self.locate_chapter(soup, chapter_name)
        if not chapter:
            return {'tables': [], 'text_data': {}}

        # 提取章节内的表格
        tables = self.find_all_tables(chapter)

        # 提取章节内的文本数据
        text = chapter.get_text()
        text_data = self.extract_product_sales_from_text(text)

        return {'tables': tables, 'text_data': text_data}

    # ============ 文本销量数据提取 ============

    # 销量提取正则模式
    SALES_PATTERNS = {
        '销量': [
            r'销量[为约达].*?([\d.]+)\s*(万吨|亿吨|吨)',
            r'销售量[为约达].*?([\d.]+)\s*(万吨|亿吨|吨)',
            r'销售.*?([\d.]+)\s*(万吨|亿吨|吨)',
        ],
        '产量': [
            r'产量[为约达].*?([\d.]+)\s*(万吨|亿吨|吨)',
            r'生产量[为约达].*?([\d.]+)\s*(万吨|亿吨|吨)',
            r'生产.*?([\d.]+)\s*(万吨|亿吨|吨)',
        ],
        '销售收入': [
            r'销售收入[为约达].*?([\d.]+)\s*(亿元|万元|元)',
            r'实现收入.*?([\d.]+)\s*(亿元|万元|元)',
        ],
        '同比变化': [
            r'同比(增长|下降|增加|减少|上升|下滑).*?([\d.]+)\s*%',
            r'较上年(增长|下降|增加|减少).*?([\d.]+)\s*%',
        ],
    }

    def extract_product_sales_from_text(self, text: str) -> Dict[str, Any]:
        """从文本提取销量数据

        年报中产品销量数据常在"管理层讨论与分析"章节的文本段落中，
        而非表格格式。此方法使用正则匹配提取。

        Args:
            text: 文本内容

        Returns:
            {'销量': [{'值': 2.68, '单位': '亿吨', '同比': -6.05}], ...}
        """
        results = {}

        for category, patterns in self.SALES_PATTERNS.items():
            items = []
            for pattern in patterns:
                for match in re.finditer(pattern, text):
                    item = self._parse_sales_match(match, category)
                    if item and item not in items:
                        items.append(item)
            if items:
                results[category] = items

        # 尝试提取产品+销量组合（如"水泥熟料销量为2.68亿吨"）
        product_sales = self._extract_product_sales_pairs(text)
        if product_sales:
            results['产品销量'] = product_sales

        return results

    def _parse_sales_match(self, match: re.Match, category: str) -> Optional[Dict]:
        """解析正则匹配结果"""
        groups = match.groups()
        if category == '同比变化':
            direction = groups[0]
            value = float(groups[1])
            if direction in ('下降', '减少', '下滑'):
                value = -value
            return {'值': value, '方向': direction}
        elif len(groups) >= 2:
            try:
                value = float(groups[0])
                unit = groups[1]
                # 统一转换为万吨
                value_wan = self._convert_to_wan(value, unit)
                return {'值': value, '单位': unit, '万吨': value_wan}
            except ValueError:
                return None
        return None

    def _convert_to_wan(self, value: float, unit: str) -> float:
        """将单位统一转换为万吨"""
        if unit == '亿吨':
            return value * 10000
        elif unit == '万吨':
            return value
        elif unit == '吨':
            return value / 10000
        return value

    def _extract_product_sales_pairs(self, text: str) -> List[Dict]:
        """提取"产品+销量"组合

        示例文本：
        "本集团水泥熟料自产品销量为2.68亿吨，同比下降6.05%"
        """
        results = []
        # 匹配：产品名 + 销量 + 数值 + 单位
        pair_pattern = re.compile(
            r'([一-龥]{2,10}?)'  # 产品名
            r'(?:自产品)?销量[为约达]'     # 销量关键词
            r'.*?([\d.]+)\s*(万吨|亿吨|吨)'  # 数值+单位
        )

        for match in pair_pattern.finditer(text):
            product = match.group(1)
            # 过滤非产品名
            if product in ('本集团', '本公司', '公司', '集团', '全年', '报告期'):
                continue
            value = float(match.group(2))
            unit = match.group(3)
            value_wan = self._convert_to_wan(value, unit)

            # 尝试提取同比
            yoy = None
            remaining = text[match.end():match.end() + 50]
            yoy_match = re.search(r'同比(增长|下降).*?([\d.]+)\s*%', remaining)
            if yoy_match:
                yoy_val = float(yoy_match.group(2))
                if yoy_match.group(1) == '下降':
                    yoy_val = -yoy_val
                yoy = yoy_val

            results.append({
                '产品': product,
                '值': value,
                '单位': unit,
                '万吨': value_wan,
                '同比%': yoy
            })

        return results

    # ============ 产品收入成本表格提取 ============

    def extract_product_revenue_table(self, tables: List[FinancialTable]) -> Optional[Dict]:
        """提取产品收入成本表格

        查找"主营业务分品种情况"表格，提取各产品的收入、成本、毛利率。

        Returns:
            {'产品1': {'营业收入': {2024: xxx}, '营业成本': {2024: xxx}, '毛利率': {2024: xxx}}, ...}
        """
        # 查找包含"主营业务"和"分品种"的表格
        target_table = None
        for ft in tables:
            all_text = ' '.join(ft.headers) + ' ' + ' '.join(' '.join(r) for r in ft.rows[:3])
            if '主营业务' in all_text and ('分品种' in all_text or '分产品' in all_text):
                target_table = ft
                break

        if not target_table:
            # 备选：查找包含产品关键词和"毛利率"的表格
            for ft in tables:
                all_text = ' '.join(ft.headers)
                if '毛利率' in all_text:
                    has_product = any(kw in ' '.join(r[0] for r in ft.rows[:5])
                                     for kw in self.product_keywords)
                    if has_product:
                        target_table = ft
                        break

        if not target_table:
            return None

        # 解析表格
        result = {}
        # 确定列含义
        col_map = self._map_revenue_columns(target_table.headers)

        for row in target_table.rows:
            if len(row) < 3:
                continue
            product_name = row[0].strip()
            # 检查是否是产品行
            is_product = any(kw in product_name for kw in self.product_keywords)
            if not is_product and product_name not in ('合计', '小计'):
                continue

            product_data = {}
            for field, col_idx in col_map.items():
                if col_idx is not None and col_idx < len(row):
                    num = self._parse_number(row[col_idx])
                    if num is not None:
                        product_data[field] = num

            if product_data:
                result[product_name] = product_data

        return result if result else None

    def _map_revenue_columns(self, headers: List[str]) -> Dict[str, Optional[int]]:
        """映射表头到字段名

        Returns:
            {'营业收入': col_idx, '营业成本': col_idx, '毛利率': col_idx}
        """
        col_map = {'营业收入': None, '营业成本': None, '毛利率': None}

        for i, h in enumerate(headers):
            h = h.strip()
            if '营业收入' in h or '收入' in h:
                if col_map['营业收入'] is None:
                    col_map['营业收入'] = i
            elif '营业成本' in h or '成本' in h:
                if col_map['营业成本'] is None:
                    col_map['营业成本'] = i
            elif '毛利率' in h:
                col_map['毛利率'] = i

        return col_map

    # ============ 成本分析表格提取 ============

    # 成本项关键词
    COST_ITEM_KEYWORDS = ['原材料', '燃料', '动力', '折旧', '人工', '工资', '其他']

    def extract_cost_analysis(self, tables: List[FinancialTable]) -> Optional[Dict]:
        """提取成本分析表格

        查找包含"单位成本"或"元/吨"的表格，提取成本构成项及各年份数据。

        Returns:
            {'原材料': {'2024单位成本': 36.49, '2023单位成本': 39.18, ...}, ...}
        """
        target_table = None

        for ft in tables:
            all_text = ' '.join(ft.headers) + ' ' + ' '.join(' '.join(r) for r in ft.rows[:3])
            # 查找成本分析表格
            if '单位成本' in all_text or '元/吨' in all_text or '成本构成' in all_text:
                target_table = ft
                break

        if not target_table:
            # 备选：查找 name 为"成本分析"的表格
            for ft in tables:
                if ft.name == '成本分析':
                    target_table = ft
                    break

        if not target_table:
            return None

        result = {}
        # 映射列含义
        col_map = self._map_cost_columns(target_table.headers)

        for row in target_table.rows:
            if len(row) < 3:
                continue
            item_name = row[0].strip()

            # 检查是否是成本项
            is_cost_item = any(kw in item_name for kw in self.COST_ITEM_KEYWORDS)
            if not is_cost_item and item_name not in ('合计', '小计', '单位成本'):
                continue

            item_data = {}
            for field, col_idx in col_map.items():
                if col_idx is not None and col_idx < len(row):
                    num = self._parse_number(row[col_idx])
                    if num is not None:
                        item_data[field] = num

            if item_data:
                result[item_name] = item_data

        return result if result else None

    def _map_cost_columns(self, headers: List[str]) -> Dict[str, Optional[int]]:
        """映射成本表格列名到字段

        Returns:
            {'单位成本': col_idx, '同比增减': col_idx, ...}
            也支持按年份的列名如 '2024年单位成本'
        """
        col_map = {}

        for i, h in enumerate(headers):
            h = h.strip()
            # 按年份列提取
            year_match = re.search(ExtractConfig.YEAR_PATTERN, h)
            if year_match:
                year = year_match.group(1)
                if '成本' in h or '元/吨' in h:
                    col_map[f'{year}单位成本'] = i
                elif '增减' in h or '同比' in h or '变化' in h:
                    col_map[f'{year}同比'] = i
                else:
                    col_map[year] = i
            elif '单位成本' in h or '元/吨' in h:
                col_map['单位成本'] = i
            elif '增减' in h or '同比' in h:
                col_map['同比增减'] = i

        return col_map

    def _parse_number(self, text: str) -> Optional[float]:
        """解析数字"""
        text = text.replace(',', '').replace('%', '').strip()
        try:
            return float(text)
        except ValueError:
            return None


# ============ 高层接口 ============

class SinaReportAnalyzer:
    """新浪公告数据分析器（高层接口）"""

    def __init__(self, industry: str = 'default', use_cache: bool = True):
        self.fetcher = SinaBulletinFetcher(use_cache=use_cache)
        self.extractor = TableExtractor(industry=industry)

    def get_available_reports(self, stock_id: str) -> List[Announcement]:
        """获取可用的报告列表"""
        return self.fetcher.get_announcement_list(stock_id)

    def extract_from_announcement(self, ann_id: str) -> Dict[str, Any]:
        """从单个公告提取数据

        Args:
            ann_id: 公告ID

        Returns:
            {
                'financial': {...},       # 财务指标
                'products': [...],        # 产品表格数据
                'product_sales': {...},    # 文本中的产品销量
                'product_revenue': {...},  # 产品收入成本表格
                'tables': [...],
                'pdf_url': ...
            }
        """
        html = self.fetcher.fetch_page(ann_id)
        soup = self.extractor.parse_html(html)
        tables = self.extractor.find_all_tables(soup)

        # 基础提取
        financial = self.extractor.extract_financial_indicators(tables)
        products = self.extractor.extract_product_data(tables)

        # 按章节提取管理层讨论与分析
        chapter_data = self.extractor.extract_by_chapter(soup, '管理层讨论')

        # 从全文提取销量文本数据
        full_text = soup.get_text()
        product_sales = self.extractor.extract_product_sales_from_text(full_text)

        # 提取产品收入成本表格
        product_revenue = self.extractor.extract_product_revenue_table(tables)

        return {
            'financial': financial,
            'products': products,
            'product_sales': product_sales,
            'product_revenue': product_revenue,
            'tables': tables,
            'chapter_data': chapter_data,
            'pdf_url': self.fetcher.get_pdf_url(ann_id)
        }

    def extract_from_pdf(self, ann_id: str, save_dir: str = None) -> Dict[str, Any]:
        """下载PDF并提取数据

        新浪财经的年报详情页内容以PDF嵌入，HTML页面无实质数据。
        此方法下载PDF后使用pdfplumber提取表格和文本数据。

        Args:
            ann_id: 公告ID
            save_dir: PDF保存目录，None则使用缓存目录

        Returns:
            {
                'financial': {...},
                'product_sales': {...},
                'product_revenue': {...},
                'cost_analysis': {...},
                'tables': [DataFrame, ...],
                'pdf_path': str
            }
        """
        from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor

        # 获取PDF链接
        pdf_url = self.fetcher.get_pdf_url(ann_id)
        if not pdf_url:
            return {'error': '无法获取PDF链接', 'financial': {}, 'product_sales': {},
                    'product_revenue': None, 'cost_analysis': None,
                    'tables': [], 'pdf_path': None}

        # 下载PDF
        pdf_path = self._download_pdf(pdf_url, save_dir)
        if not pdf_path:
            return {'error': 'PDF下载失败', 'financial': {}, 'product_sales': {},
                    'product_revenue': None, 'cost_analysis': None,
                    'tables': [], 'pdf_path': None}

        # 使用pdfplumber提取数据
        with AnnualReportExtractor(pdf_path) as extractor:
            # 查找关键词相关页面 - 扩大搜索范围
            all_keywords = (
                self.extractor.product_keywords
                + ['营业收入', '净利润', '销量', '成本', '产量', '库存']
                + ['分品种', '分产品', '毛利率', '主营业务']
                + ['单位成本', '元/吨', '成本构成']
            )
            pages = extractor.find_table_pages(all_keywords)

            # 使用智能表格提取（自动处理行丢失和跨页合并）
            tables = extractor.extract_tables_smart(pages) if pages else []

            # 提取文本中的销量数据
            product_sales = {}
            if pages:
                text = self._extract_text_from_pages(extractor, pages)
                product_sales = self.extractor.extract_product_sales_from_text(text)

            # 提取产品收入成本表格
            product_revenue = self._extract_product_revenue_from_pdf(tables)

            # 提取成本分析表格
            cost_analysis = self._extract_cost_analysis_from_pdf(tables)

            # 提取财务指标
            financial = self._extract_financial_from_pdf(tables)

        return {
            'financial': financial,
            'product_sales': product_sales,
            'product_revenue': product_revenue,
            'cost_analysis': cost_analysis,
            'tables': tables,
            'pdf_path': str(pdf_path)
        }

    def _download_pdf(self, pdf_url: str, save_dir: str = None) -> Optional[Path]:
        """下载PDF文件

        Args:
            pdf_url: PDF下载链接
            save_dir: 保存目录

        Returns:
            下载后的文件路径
        """
        # 从URL提取文件名
        filename = pdf_url.split('/')[-1]
        if not filename.lower().endswith('.pdf'):
            filename += '.pdf'

        # 确定保存路径
        if save_dir:
            save_path = Path(save_dir)
        else:
            save_path = self.fetcher.cache_dir / 'pdf'
        save_path.mkdir(parents=True, exist_ok=True)

        pdf_path = save_path / filename

        # 已存在则跳过
        if pdf_path.exists() and pdf_path.stat().st_size > 0:
            return pdf_path

        # 下载
        try:
            resp = requests.get(pdf_url, headers=self.fetcher.headers, timeout=60)
            resp.raise_for_status()
            pdf_path.write_bytes(resp.content)
            return pdf_path
        except Exception as e:
            return None

    def _extract_text_from_pages(self, extractor, pages: List[int]) -> str:
        """从PDF页面提取文本"""
        extractor.open()
        texts = []
        for page_num in pages:
            if page_num <= len(extractor._pdf.pages):
                page = extractor._pdf.pages[page_num - 1]
                text = page.extract_text() or ''
                texts.append(text)
        return '\n'.join(texts)

    def _extract_product_revenue_from_pdf(self, tables: list) -> Optional[Dict]:
        """从PDF表格提取产品收入成本数据

        直接从AnnualReportExtractor返回的DataFrame中查找分品种表格，
        支持识别子标题行（如"主营业务分品种情况"）。
        """
        for df in tables:
            if df.empty or len(df) < 3:
                continue
            all_text = ' '.join(str(c) for c in df.columns) + ' '
            for val in df.values.flatten()[:20]:
                all_text += str(val) + ' '

            # 匹配包含"分品种"或"分产品"的表格
            if '分品种' in all_text or '分产品' in all_text:
                return self._parse_product_revenue_df(df)

        return None

    def _parse_product_revenue_df(self, df) -> Dict:
        """解析产品收入成本DataFrame

        年报PDF表格结构特点：
        - 子标题行如"主营业务分品种情况"占整行，无数据
        - 表头行如"分品种|营业收入|毛利率..."包含换行符
        - 数据行如"建材行业-42.5级水泥|52,364,881|24.34..."
        """
        result = {}

        # 标准化列名：清理换行符
        col_names = [str(c).replace('\n', ' ').strip() for c in df.columns]

        # 映射列名到字段类型
        col_map = self._map_revenue_columns(col_names)

        for _, row in df.iterrows():
            # 第一列作为产品名
            product_name = str(row.iloc[0]).replace('\n', ' ').strip()

            # 跳过子标题行（如"主营业务分品种情况"，整行只有第一列有值）
            has_data = False
            for i in range(1, len(row)):
                val = str(row.iloc[i]).strip()
                if val and val != '' and val != 'None':
                    try:
                        float(val.replace(',', '').replace('%', '').replace('个百分点', '').strip())
                        has_data = True
                        break
                    except ValueError:
                        if val not in ('', 'None'):
                            has_data = True
                            break

            if not has_data:
                continue  # 子标题行，跳过

            # 检查是否是产品行
            is_product = any(kw in product_name for kw in self.extractor.product_keywords)
            if not is_product and product_name not in ('合计', '小计'):
                continue

            product_data = {}
            for field, col_indices in col_map.items():
                for idx in col_indices:
                    if idx < len(row):
                        val = str(row.iloc[idx]).replace(',', '').strip()
                        # 处理"百分点"等中文描述
                        if '上升' in val:
                            val = val.replace('上升', '').replace('个百分点', '').strip()
                            try:
                                product_data[field + '_同比'] = float(val)
                            except ValueError:
                                pass
                        elif '下降' in val:
                            val = val.replace('下降', '').replace('个百分点', '').strip()
                            try:
                                product_data[field + '_同比'] = -float(val)
                            except ValueError:
                                pass
                        else:
                            try:
                                num = float(val)
                                product_data[field] = num
                            except ValueError:
                                pass

            if product_data:
                # 简化产品名
                short_name = product_name.split('-')[-1].strip() if '-' in product_name else product_name
                result[short_name] = product_data

        return result

    def _map_revenue_columns(self, col_names: List[str]) -> Dict[str, List[int]]:
        """映射列名到字段类型

        Returns:
            {'营业收入': [1, 4], '营业成本': [2, 5], '毛利率': [3, 6]}
            同一字段可能有当年和同比两列
        """
        col_map = {'营业收入': [], '营业成本': [], '毛利率': []}

        for i, name in enumerate(col_names):
            if '营业收入' in name:
                col_map['营业收入'].append(i)
            elif '营业成本' in name:
                col_map['营业成本'].append(i)
            elif '毛利率' in name:
                col_map['毛利率'].append(i)

        return col_map

    def _extract_cost_analysis_from_pdf(self, tables: list) -> Optional[Dict]:
        """从PDF表格提取成本分析数据

        查找包含"单位成本"或"元/吨"的表格，
        提取成本构成项（原材料、燃料及动力、折旧等）。
        """
        cost_keywords = ['单位成本', '元/吨', '成本构成']
        cost_item_keywords = ['原材料', '燃料', '动力', '折旧', '人工', '工资', '其他']

        for df in tables:
            if df.empty or len(df) < 3:
                continue
            all_text = ' '.join(str(c) for c in df.columns) + ' '
            for val in df.values.flatten()[:20]:
                all_text += str(val) + ' '

            # 匹配成本分析表格
            if not any(kw in all_text for kw in cost_keywords):
                continue

            return self._parse_cost_analysis_df(df, cost_item_keywords)

        return None

    def _parse_cost_analysis_df(self, df, cost_item_keywords: List[str]) -> Dict:
        """解析成本分析DataFrame"""
        result = {}

        # 标准化列名
        col_names = [str(c).replace('\n', ' ').strip() for c in df.columns]

        # 映射列名到字段
        col_map = self._map_cost_df_columns(col_names)

        for _, row in df.iterrows():
            item_name = str(row.iloc[0]).replace('\n', ' ').strip()

            # 检查是否是成本项
            is_cost_item = any(kw in item_name for kw in cost_item_keywords)
            if not is_cost_item and item_name not in ('合计', '小计', '单位成本'):
                continue

            item_data = {}
            for field, col_idx in col_map.items():
                if col_idx < len(row):
                    val = str(row.iloc[col_idx]).replace(',', '').strip()
                    try:
                        num = float(val)
                        item_data[field] = num
                    except ValueError:
                        pass

            if item_data:
                result[item_name] = item_data

        return result

    def _map_cost_df_columns(self, col_names: List[str]) -> Dict[str, int]:
        """映射成本分析表格列名"""
        col_map = {}

        for i, name in enumerate(col_names):
            if i == 0:
                continue
            # 按年份列提取
            year_match = re.search(ExtractConfig.YEAR_PATTERN, name)
            if year_match:
                year = year_match.group(1)
                if '成本' in name or '元/吨' in name:
                    col_map[f'{year}单位成本'] = i
                elif '增减' in name or '同比' in name or '变化' in name:
                    col_map[f'{year}同比'] = i
                else:
                    col_map[year] = i
            elif '单位成本' in name or '元/吨' in name:
                col_map['单位成本'] = i
            elif '增减' in name or '同比' in name:
                col_map['同比增减'] = i

        return col_map

    def _extract_financial_from_pdf(self, tables: list) -> Dict[str, Dict[int, float]]:
        """从PDF表格提取财务指标"""
        result = {}

        for df in tables:
            if df.empty:
                continue
            all_text = ' '.join(str(c) for c in df.columns)
            for val in df.values.flatten():
                all_text += ' ' + str(val)

            # 匹配主要财务指标表
            if not any(kw in all_text for kw in ['营业收入', '净利润', '总资产']):
                continue

            col_names = [str(c) for c in df.columns]
            for _, row in df.iterrows():
                indicator = str(row.iloc[0]).strip()
                if len(indicator) > 25 or indicator in ('', '项目', '合计'):
                    continue

                values = {}
                for i, col in enumerate(col_names):
                    if i == 0:
                        continue
                    # 提取年份
                    year_match = re.search(r'(20\d{2})', col)
                    if year_match:
                        year = int(year_match.group(1))
                        val = row.iloc[i]
                        try:
                            num = float(str(val).replace(',', '').replace('%', ''))
                            values[year] = num
                        except (ValueError, AttributeError):
                            pass

                if values:
                    short_name = indicator.split('(')[0].strip()
                    result[short_name] = values

        return result

    def to_dataframe(self, data: Dict, indicator: str = '营业收入') -> 'pd.DataFrame':
        """将提取的数据转为DataFrame

        Args:
            data: extract_from_announcement返回的数据
            indicator: 指标名称

        Returns:
            DataFrame
        """
        import pandas as pd

        if indicator not in data.get('financial', {}):
            return pd.DataFrame()

        values = data['financial'][indicator]
        df = pd.DataFrame([values], index=[indicator]).T
        df.columns = [indicator]
        return df


# ============ 使用示例 ============

if __name__ == '__main__':
    import pandas as pd

    # 示例：提取海螺水泥年报数据
    analyzer = SinaReportAnalyzer(industry='cement', use_cache=True)

    # 1. 获取可用报告
    print('海螺水泥可用年报:')
    reports = analyzer.get_available_reports('600585')
    for r in reports[:5]:
        print(f'  {r.year}: {r.title} (ID: {r.ann_id})')

    # 2. 提取单个报告数据
    if reports:
        latest = reports[0]
        print(f'\n提取 {latest.year} 年报数据:')
        data = analyzer.extract_from_announcement(latest.ann_id)

        print('\n财务指标:')
        for key, values in data['financial'].items():
            if len(key) < 20:
                print(f'  {key}: {values}')

        if data['products']:
            print('\n产品数据:')
            for p in data['products'][:3]:
                print(f'  {p}')