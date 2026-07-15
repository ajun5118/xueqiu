"""管理层讨论与分析章节提取器

从新浪财经年报网页版提取"管理层讨论与分析"章节，
解析为结构化JSON。

章节识别策略：
1. 通用：用编号+正则模式识别章节层级
   - L1: （一）（二）（三）... → 一级章节
   - L2: 1、2、3、... → 二级章节
   - L3: （1）（2）（3）... → 三级章节
   - 特殊: 20XX年展望 → 展望章节
   - 风险: 含"风险/压力"关键词 → 风险因素
2. 行业配置（可选）：将原始标题映射到规范名称

新浪财经年报HTML的特点：
- 章节标题和正文常在同一个<p>标签中
  例如 <p>（一）水泥行业概况2024年，中国水泥行业...</p>
- 每个<p>标签可能只包含几个字（数字、短语）
- 表格在 <div class="table-wrap"><table> 中
- 网页编码为 gb2312

章节拆分功能：
- split_by_sections(): 将 MD&A 文本按子章节拆分为独立文件
- merge_across_years(): 将同章节名的多年内容合并
- SECTION_NORMALIZE: 不同公司章节标题的归一化映射
"""
import re
import json
import requests
from bs4 import BeautifulSoup, Tag
from typing import Optional, List, Tuple, Dict
from pathlib import Path

# ========== 编号+正则模式：通用章节识别 ==========

# 一级章节: （一）（二）（三）...（编号后必须紧跟中文）
L1_RE = re.compile(r'[（(]([一二三四五六七八九十]+)[）)]\s*(?=[一-鿿])')

# 二级章节: 1、2、3、...（编号后必须紧跟中文，排除"4%,"这类误匹配）
L2_RE = re.compile(r'(\d+)[、．.]\s*(?=[一-鿿])')

# 三级章节: （1）（2）（3）...（编号后必须紧跟中文或数字+中文）
L3_RE = re.compile(r'[（(](\d+)[）)]\s*(?=[一-鿿\d])')

# 展望章节: 2025年展望、2026年展望
OUTLOOK_RE = re.compile(r'(20\d{2})\s*年?\s*(展望|发展展望|未来展望)')

# 风险因素: 含"风险/压力"关键词
RISK_RE = re.compile(r'^(\d*[、．.]\s*)(.{2,20}?风险|.{2,20}?压力|.{2,20}?波动风险|.{2,20}?政策压力)')

# 中文数字映射
CN_NUM = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
          '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}

# 表格子标题模式
SUB_TABLE_TITLE_RE = re.compile(
    r'(主营业务分\w+情况|按\w+编制的\w+项目\w*|财务费用（.*）|于\d{4}年\d+月\d+日)'
)

# ========== 章节归一化映射 ==========
# 不同公司的 MD&A 子章节标题有差异，映射到统一规范名称
SECTION_NORMALIZE: Dict[str, str] = {
    '行业概况': '行业概况与市场环境',
    '行业发展状况': '行业概况与市场环境',
    '市场环境分析': '行业概况与市场环境',
    '行业竞争格局': '行业概况与市场环境',
    '行业发展与市场竞争': '行业概况与市场环境',
    '行业情况和竞争格局': '行业概况与市场环境',
    '行业基本情况和竞争格局': '行业概况与市场环境',
    '行业周期性特点': '行业概况与市场环境',
    '市场环境与行业格局': '行业概况与市场环境',
    '主营业务分析': '主营业务分析',
    '经营情况讨论与分析': '主营业务分析',
    '收入分析': '主营业务分析',
    '成本分析': '主营业务分析',
    '主营业务经营情况': '主营业务分析',
    '经营情况分析': '主营业务分析',
    '报告期内主要经营情况': '主营业务分析',
    '主营业务收入和成本': '主营业务分析',
    '营业收入分析': '主营业务分析',
    '营业成本分析': '主营业务分析',
    '利润分析': '主营业务分析',
    '期间费用分析': '主营业务分析',
    '费用分析': '主营业务分析',
    '可能面对的风险': '风险因素',
    '风险因素': '风险因素',
    '风险与对策': '风险因素',
    '可能面对的风险及应对措施': '风险因素',
    '经营风险': '风险因素',
    '风险分析': '风险因素',
    '公司面临的风险和应对措施': '风险因素',
    '未来发展展望': '未来发展展望',
    '公司发展战略': '未来发展展望',
    '发展展望': '未来发展展望',
    '未来展望': '未来发展展望',
    '公司未来发展的展望': '未来发展展望',
    '发展战略': '未来发展展望',
    '发展规划': '未来发展展望',
    '业务展望': '未来发展展望',
    '2024年展望': '未来发展展望',
    '2025年展望': '未来发展展望',
    '2026年展望': '未来发展展望',
    '核心竞争力分析': '核心竞争力',
    '核心竞争力': '核心竞争力',
    '公司的核心竞争力': '核心竞争力',
    '核心优势': '核心竞争力',
    '研发投入': '研发与创新',
    '研发创新': '研发与创新',
    '技术研发': '研发与创新',
    '研发情况': '研发与创新',
    '技术与研发': '研发与创新',
    '产销量情况分析表': '产销量情况',
    '产销量情况': '产销量情况',
    '主要销售客户及主要供应商情况': '客户与供应商',
    '主要供应商情况': '客户与供应商',
    '主要客户情况': '客户与供应商',
    '资产构成重大变动情况': '资产与负债',
    '资产及负债状况': '资产与负债',
    '资产负债情况': '资产与负债',
    '投资状况': '投资状况',
    '对外股权投资': '投资状况',
    '重大资产和股权出售': '投资状况',
    '公司治理': '公司治理',
    '治理结构': '公司治理',
    '利润分配': '分红情况',
    '利润分配政策': '分红情况',
    '分红情况': '分红情况',
}


def normalize_section_title(raw_title: str) -> str:
    """将原始章节标题归一化为规范名称

    先精确匹配，再包含匹配。无匹配返回原始标题。

    Args:
        raw_title: 原始章节标题

    Returns:
        规范章节名称
    """
    if raw_title in SECTION_NORMALIZE:
        return SECTION_NORMALIZE[raw_title]
    for key, canonical in SECTION_NORMALIZE.items():
        if key in raw_title or raw_title in key:
            return canonical
    return raw_title


def split_by_sections(
    text: str,
    source: str = 'auto',
) -> Dict[str, str]:
    """将 MD&A 文本按子章节拆分为 {章节名: 文本}

    支持 source='markdown'（MinerU输出）、'dict'（extract()输出）、'auto'（自动检测）

    Args:
        text: 输入文本（Markdown 字符串或 JSON 字符串）
        source: 输入来源类型

    Returns:
        {归一化章节名: 章节文本, ...}
    """
    if source == 'auto':
        try:
            data = json.loads(text) if isinstance(text, str) else text
            if isinstance(data, dict) and 'data' in data:
                result = _split_from_dict(data)
                if result:
                    return result
        except (json.JSONDecodeError, TypeError):
            pass
        return _split_from_markdown(text)
    if source == 'dict':
        data = json.loads(text) if isinstance(text, str) else text
        return _split_from_dict(data)
    return _split_from_markdown(text)


def _split_from_dict(data: dict) -> Dict[str, str]:
    """从 extract() 结构化 dict 拆分"""
    sections = {}
    for raw_name, content in (data.get('data', {}) if isinstance(data, dict) else {}).items():
        if not isinstance(content, dict):
            continue
        canonical = normalize_section_title(raw_name)
        text_part = content.get('text', '') or ''
        tables_text = ''
        for tbl in content.get('tables', []):
            if isinstance(tbl, dict):
                title = tbl.get('title', '')
                headers = ' | '.join(tbl.get('headers', []))
                rows_text = '\n'.join(' | '.join(row) for row in tbl.get('rows', []))
                if title:
                    tables_text += f'\n**{title}**\n'
                if headers:
                    tables_text += f'\n| {headers} |\n'
                if rows_text:
                    tables_text += f'| {rows_text}\n'
        combined = (text_part + tables_text).strip()
        if combined:
            if canonical in sections:
                sections[canonical] += '\n\n' + combined
            else:
                sections[canonical] = combined
    return sections


def _split_from_markdown(text: str) -> Dict[str, str]:
    """从 MinerU Markdown 按 ## ~ ###### 标题拆分"""
    sections = {}
    current_section = '概述'
    current_text = []
    for line in text.split('\n'):
        heading_match = re.match(r'^(#{2,6})\s+(.+)$', line.strip())
        if heading_match:
            prev = '\n'.join(current_text).strip()
            if prev:
                canonical = normalize_section_title(current_section)
                merger(sections, canonical, prev)
            current_section = heading_match.group(2).strip()
            current_text = []
            continue
        current_text.append(line)
    remaining = '\n'.join(current_text).strip()
    if remaining:
        canonical = normalize_section_title(current_section)
        merger(sections, canonical, remaining)
    return sections


def merger(d: Dict[str, str], key: str, value: str) -> None:
    """合并文本到字典中，同键时追加而非覆盖"""
    if key in d:
        d[key] += '\n\n' + value
    else:
        d[key] = value


def merge_across_years(
    year_sections: Dict[int, Dict[str, str]],
) -> Dict[str, Dict[int, str]]:
    """跨年份合并同章节名的内容

    Returns {章节名: {年份: 文本, ...}, ...}
    """
    merged: Dict[str, Dict[int, str]] = {}
    for year, sections in year_sections.items():
        for section_name, text in sections.items():
            merged.setdefault(section_name, {})[year] = text
    return merged


def save_section_files(
    sections: Dict[str, str],
    output_dir: str,
    year: int = 0,
) -> List[str]:
    """将拆分后的章节保存为独立文件"""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    saved = []
    for idx, (section_name, text) in enumerate(sections.items(), 1):
        safe_name = re.sub(r'[\\/:*?"<>|]', '_', section_name)[:30]
        filename = f'{idx:02d}_{safe_name}.md'
        if year:
            filename = f'{idx:02d}_{safe_name}_{year}.md'
        header = f'# {section_name}（{year}年）\n\n' if year else f'# {section_name}\n\n'
        (out / filename).write_text(header + text, encoding='utf-8')
        saved.append(str(out / filename))
    return saved


def save_merged_section_files(
    merged: Dict[str, Dict[int, str]],
    output_dir: str,
) -> List[str]:
    """将跨年合并后的章节保存为文件"""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    saved = []
    for section_name, year_texts in merged.items():
        safe_name = re.sub(r'[\\/:*?"<>|]', '_', section_name)[:30]
        years = sorted(year_texts.keys())
        yrs = f'{years[0]}-{years[-1]}'
        content = f'# {section_name}（{yrs}年合并）\n\n---\n\n'
        for y in years:
            content += f'## {y}年\n\n{year_texts[y]}\n\n---\n\n'
        fp = out / f'merged_{safe_name}_{yrs}.md'
        fp.write_text(content, encoding='utf-8')
        saved.append(str(fp))
    return saved


class MDnAExtractor:
    """管理层讨论与分析(MD&A)章节提取器"""

    DETAIL_URL = 'https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php'

    def __init__(self, use_cache: bool = True, cache_dir: str = None):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        }
        self.use_cache = use_cache
        self.cache_dir = Path(cache_dir or '.cache/sina')
        if use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    def fetch_page(self, ann_id: str) -> str:
        """获取年报详情页HTML"""
        if self.use_cache:
            cache_path = self.cache_dir / f'mdna_{ann_id}.html'
            if cache_path.exists():
                return cache_path.read_text(encoding='utf-8')

        url = f'{self.DETAIL_URL}?id={ann_id}'
        resp = requests.get(url, headers=self.headers, timeout=30)
        resp.encoding = 'gb2312'
        html = resp.text

        if self.use_cache:
            cache_path = self.cache_dir / f'mdna_{ann_id}.html'
            cache_path.write_text(html, encoding='utf-8')
        return html

    # 章节定位关键词：不同公司可能使用不同的章节标题
    CHAPTER_KEYWORDS = [
        '管理层讨论与分析',      # 标准格式（海螺水泥等）
        '董事会报告',            # 万科等公司使用
        '经营情况讨论与分析',    # 一些公司使用
        '经营分析',              # 简化格式
        '报告期内主要经营',      # 立讯精密等使用
        '公司主要业务',          # 欧派家居等使用
        '主营业务分析',          # 部分公司使用
    ]

    # 特殊结束标记：遇到这些章节标题时停止
    CHAPTER_END_EXTRAS = ['重要事项', '公司治理', '财务报表', '股份变动']

    # 目录特征：用于跳过目录元素
    TOC_PATTERNS = [
        r'…{3,}',           # 省略号连接符（目录特征）
        r'\.{4,}',          # 连续点号
        r'目\s*录',         # "目录"字样
    ]

    def _is_toc_element(self, elem: Tag) -> bool:
        """检测元素是否为目录（Table of Contents）

        目录特征：
        1. 包含多个章节标题（一、二、三...）用省略号连接
        2. 是 table-wrap 且包含目录特征
        """
        if elem.name != 'div':
            return False

        text = elem.get_text(strip=True)
        if not text:
            return False

        # 检查目录特征
        for pattern in self.TOC_PATTERNS:
            if re.search(pattern, text):
                return True

        # 检查是否包含多个章节编号（如"一、...二、...三、..."）
        chapter_nums = re.findall(r'[一二三四五六七八九十]+[、．.]', text)
        if len(chapter_nums) >= 3:
            return True

        return False

    # 章节标题匹配的严格模式：关键词紧跟在编号或"第X节"之后
    # 格式1: "三、管理层讨论与分析"
    # 格式2: "第三节管理层讨论与分析"
    # 格式3: "第三节 管理层讨论与分析"
    # 排除引用格式："三、重大风险提示...管理层讨论与分析..."
    STRICT_TITLE_RE = re.compile(
        r'^(?:'
        r'第([一二三四五六七八九十]+)节\s*'           # "第三节" + 可选空格（捕获编号）
        r'|'
        r'([一二三四五六七八九十]+)[、．.\s]'          # "三、" 编号（捕获编号）
        r')'
        r'\s*(管理层讨论与分析|董事会报告|经营情况讨论与分析|经营分析|报告期内主要经营|公司主要业务|主营业务分析)'
    )

    # 宽松匹配：任何位置包含关键词（需验证收集到足够内容）
    LOOSE_TITLE_RE = re.compile(
        r'(管理层讨论与分析|董事会报告|经营情况讨论与分析|经营分析|报告期内主要经营|公司主要业务|主营业务分析)'
    )

    def _locate_chapter(self, content: Tag) -> Optional[list]:
        """定位管理层讨论与分析/董事会报告章节的所有子元素

        支持多种章节标题格式，按优先级尝试：
        1. 严格模式：编号后紧跟关键词的标题行（如"三、管理层讨论与分析"或"第三节管理层讨论与分析"）
        2. 宽松模式：段落中包含关键词，从该段落开始收集（需验证内容量）
        """
        # 策略1：严格匹配（编号+关键词紧邻）
        result = self._locate_chapter_strict(content)
        if result:
            return result

        # 策略2：宽松匹配（关键词出现在段落任何位置）
        result = self._locate_chapter_loose(content)
        if result:
            return result

        return None

    # 中文数字到阿拉伯数字的映射
    CN_NUM = {
        "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
        "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
        "十一": 11, "十二": 12, "十三": 13, "十四": 14, "十五": 15,
    }

    # 目录行特征：章节标题后跟省略号/点号+页码
    TOC_LINE_RE = re.compile(r'[…\.]{3,}\s*\d+\s*$')

    def _is_toc_line(self, text: str) -> bool:
        """检测单行文本是否为目录条目

        目录特征：标题后跟省略号/点号+页码，如：
        "第三节管理层讨论与分析 ...... 15"
        """
        return bool(self.TOC_LINE_RE.search(text))

    def _locate_chapter_strict(self, content: Tag) -> Optional[list]:
        """策略1：严格匹配——编号后紧跟关键词的标题行

        避免误匹配"三、重大风险提示...管理层讨论与分析..."这类引用关键词的段落。
        真正的章节标题格式：
        - "三、管理层讨论与分析"
        - "第三节管理层讨论与分析"
        """
        elements = []
        in_chapter = False
        chapter_num = None

        for child in content.children:
            if not isinstance(child, Tag):
                continue
            text = child.get_text(strip=True)
            if not text:
                continue

            # 跳过目录元素（div块）和目录行（p标签含省略号+页码）
            if not in_chapter and (self._is_toc_element(child) or self._is_toc_line(text)):
                continue

            if not in_chapter:
                m = self.STRICT_TITLE_RE.match(text)
                if m:
                    # group(1): "第X节"格式, group(2): "X、"格式
                    chapter_num = m.group(1) or m.group(2)
                    in_chapter = True
                continue

            # 检查是否到达下一个大章节
            should_break = self._check_chapter_end(text, chapter_num)
            if should_break:
                break

            elements.append(child)

        # 验证收集到足够内容（避免误匹配后收集到极少量内容）
        if elements and len(elements) >= 3:
            return elements
        return None

    def _locate_chapter_loose(self, content: Tag) -> Optional[list]:
        """策略2：宽松匹配——段落中包含关键词

        当严格匹配失败时使用。需验证收集到足够内容量，
        以避免误匹配首页引用关键词的段落。
        """
        elements = []
        in_chapter = False
        chapter_num = None

        for child in content.children:
            if not isinstance(child, Tag):
                continue
            text = child.get_text(strip=True)
            if not text:
                continue

            # 跳过目录元素和目录行
            if not in_chapter and (self._is_toc_element(child) or self._is_toc_line(text)):
                continue

            if not in_chapter:
                if self.LOOSE_TITLE_RE.search(text):
                    # 尝试提取编号
                    num_match = re.match(r'^([一二三四五六七八九十]+)[、．.\s]', text)
                    if num_match:
                        chapter_num = num_match.group(1)
                    in_chapter = True
                    # 将该段落也加入（可能包含重要内容）
                    elements.append(child)
                continue

            # 检查是否到达下一个大章节
            should_break = self._check_chapter_end(text, chapter_num)
            if should_break:
                break

            elements.append(child)

        # 宽松模式需验证内容量：至少20个元素，否则可能误匹配
        if elements and len(elements) >= 20:
            return elements
        return None

    def _check_chapter_end(self, text: str, chapter_num: Optional[str]) -> bool:
        """检查是否到达章节结束位置

        区分章节内部子标题和真正的下一个大章节：
        - "第X节"格式 → 一定是新大章节，结束
        - "X、"格式 → 仅当编号大于当前章节编号时才结束
          （如当前是"三"，遇到"四、"可能是新章节，但"一、"是内部子标题）
        """
        if len(text) < 50:
            # "第X节"格式的新章节（如"第四节公司治理"）→ 一定结束
            section_match = re.match(r'^第[一二三四五六七八九十]+节', text)
            if section_match:
                return True
            # 编号格式的新章节（如"四、..."）
            if chapter_num:
                num_match = re.match(r'^([一二三四五六七八九十]+)[、．.\s]', text)
                if num_match:
                    next_num = num_match.group(1)
                    # 仅当新编号 > 当前章节编号时才判定为章节结束
                    # （如当前"三"，遇到"四、"可能结束，但"一、"是内部子标题）
                    cur_val = self.CN_NUM.get(chapter_num, 0)
                    next_val = self.CN_NUM.get(next_num, 0)
                    if next_val > cur_val and next_val - cur_val == 1:
                        return True
        # 结束关键词
        for end_kw in self.CHAPTER_END_EXTRAS:
            if text.startswith(end_kw):
                return True
        return False

    # ========== 编号+正则：章节标题检测 ==========

    @staticmethod
    def _extract_title_portion(text: str, max_len: int = 30) -> str:
        """提取编号后的标题文本（到下一个编号标记或句号为止）"""
        # 遇到下一个编号标记或句号则停止
        stop_re = re.compile(r'[（(][一二三四五六七八九十\d]+[）)]|^\d+[、．.]|。|；')
        m = stop_re.search(text)
        if m and m.start() > 0:
            return text[:m.start()].strip()
        # 取前 max_len 个字符
        return text[:max_len].strip()

    def _find_title_in_text(self, text: str, industry: str = None) -> list:
        """通过编号+正则模式检测章节标题

        Args:
            text: 待检测文本
            industry: 行业标识（如 'cement'），用于标题映射

        Returns:
            [(start, end, raw_title, level, canonical_name), ...]
        """
        from xueqiu_finance.analysis.mdna_config import MDnAConfig

        found = []

        # 1. 展望章节（优先检测，避免被 L2 误匹配）
        for m in OUTLOOK_RE.finditer(text):
            raw_title = m.group(0)
            canonical = '展望'
            # 尝试行业映射
            if industry:
                mapping = MDnAConfig.map_title(raw_title, industry)
                if mapping:
                    canonical = mapping[1]
            found.append((m.start(), m.end(), raw_title, 4, canonical))

        # 2. 风险因素
        for m in RISK_RE.finditer(text):
            raw_title = m.group(0)
            found.append((m.start(), m.end(), raw_title, 4, '风险因素'))

        # 3. 一级章节: （一）（二）...
        for m in L1_RE.finditer(text):
            after = text[m.end():]
            title_portion = self._extract_title_portion(after)
            end_pos = m.end() + len(title_portion)
            raw_title = text[m.start():end_pos]

            level = 1
            canonical = title_portion if title_portion else f'第{m.group(1)}部分'

            # 行业映射
            if industry:
                mapping = MDnAConfig.map_title(raw_title, industry)
                if mapping:
                    level, canonical = mapping

            found.append((m.start(), end_pos, raw_title, level, canonical))

        # 4. 二级章节: 1、2、...
        for m in L2_RE.finditer(text):
            after = text[m.end():]
            title_portion = self._extract_title_portion(after)
            end_pos = m.end() + len(title_portion)
            raw_title = text[m.start():end_pos]

            level = 2
            canonical = title_portion if title_portion else f'第{m.group(1)}项'

            if industry:
                mapping = MDnAConfig.map_title(raw_title, industry)
                if mapping:
                    level, canonical = mapping

            found.append((m.start(), end_pos, raw_title, level, canonical))

        # 5. 三级章节: （1）（2）...
        for m in L3_RE.finditer(text):
            after = text[m.end():]
            title_portion = self._extract_title_portion(after)
            end_pos = m.end() + len(title_portion)
            raw_title = text[m.start():end_pos]

            level = 3
            canonical = title_portion if title_portion else f'({m.group(1)})'

            if industry:
                mapping = MDnAConfig.map_title(raw_title, industry)
                if mapping:
                    level, canonical = mapping

            found.append((m.start(), end_pos, raw_title, level, canonical))

        # 按位置排序，去重叠
        found.sort(key=lambda x: x[0])
        result = []
        last_end = 0
        for start, end, raw_title, level, canonical in found:
            if start >= last_end:
                result.append((start, end, raw_title, level, canonical))
                last_end = end

        return result

    # ========== 表格解析（保持不变） ==========

    @staticmethod
    def _calc_total_cols(rows) -> int:
        """计算表格的总列数（考虑colspan后的最大列数）"""
        max_cols = 0
        for row in rows:
            cols = sum(int(cell.get('colspan', 1)) for cell in row.find_all(['td', 'th']))
            max_cols = max(max_cols, cols)
        return max_cols

    def _parse_table(self, table: Tag) -> list[dict]:
        """解析HTML表格，自动在子标题行处拆分为多个逻辑表格"""
        rows = table.find_all('tr')
        if not rows:
            return [{'title': '', 'headers': [], 'rows': [], 'type': '其他', 'notes': []}]

        total_cols = self._calc_total_cols(rows)
        rowspan_tracker = {}

        all_rows = []
        for row in rows:
            cells = []
            colspans = []
            raw_cells = row.find_all(['td', 'th'])
            raw_idx = 0
            col_idx = 0

            while col_idx < total_cols:
                if col_idx in rowspan_tracker and rowspan_tracker[col_idx][0] > 0:
                    remaining, occupied_text = rowspan_tracker[col_idx]
                    cells.append('')
                    colspans.append(1)
                    rowspan_tracker[col_idx] = (remaining - 1, occupied_text)
                    col_idx += 1
                else:
                    if raw_idx < len(raw_cells):
                        cell = raw_cells[raw_idx]
                        text = cell.get_text(strip=True).replace('\n', ' ')
                        text = re.sub(r'\s+', ' ', text)
                        cs = int(cell.get('colspan', 1))
                        rs = int(cell.get('rowspan', 1))

                        cells.append(text)
                        colspans.append(cs)

                        if rs > 1:
                            for offset in range(cs):
                                rowspan_tracker[col_idx + offset] = (rs - 1, text)

                        col_idx += cs
                        raw_idx += 1
                    else:
                        cells.append('')
                        colspans.append(1)
                        col_idx += 1

            if any(c.strip() for c in cells):
                all_rows.append((cells, colspans))

        if not all_rows:
            return [{'title': '', 'headers': [], 'rows': [], 'type': '其他', 'notes': []}]

        sub_tables = self._split_sub_tables(all_rows)
        results = []
        for sub_rows in sub_tables:
            result = self._parse_sub_table_rows(sub_rows)
            if not result['rows']:
                continue
            results.append(result)
        if not results:
            results = [self._parse_sub_table_rows(all_rows)]
        return results

    def _split_sub_tables(self, all_rows: list) -> list[list]:
        """在子标题行处拆分行列表为多个子表格"""
        sub_groups = []
        current = []

        for row in all_rows:
            cells = row[0]
            is_sub_title = False
            if len(cells) <= 2:
                text = ' '.join(cells).strip()
                if text and not re.search(r'[\d,]+\.?\d', text):
                    if SUB_TABLE_TITLE_RE.search(text) or len(text) <= 25:
                        is_sub_title = True

            if is_sub_title and current:
                sub_groups.append(current)
                current = [row]
            else:
                current.append(row)

        if current:
            sub_groups.append(current)

        if len(sub_groups) <= 1:
            return [all_rows]

        return sub_groups

    def _parse_sub_table_rows(self, rows: list) -> dict:
        """解析单个子表格的行数据"""
        if not rows:
            return {'title': '', 'headers': [], 'rows': [], 'type': '其他', 'notes': []}

        title = ''
        data_start = 0
        first_cells = rows[0][0]
        first_text = ' '.join(first_cells)
        if len(first_cells) <= 2 and not re.search(r'[\d,]+\.?\d', first_text):
            title = first_text
            data_start = 1

        headers_cells, headers_colspans = rows[data_start] if data_start < len(rows) else ([], [])

        if data_start + 1 < len(rows):
            next_cells, next_colspans = rows[data_start + 1]
            next_text = ' '.join(next_cells)
            has_data = re.search(r'[\d,]+\.?\d*%', next_text)
            has_year = re.search(r'20\d{2}', next_text)
            has_unit = any(kw in next_text for kw in ['千元', '元/吨', '比重', '单位成本', '金额'])
            if (has_year or has_unit) and not has_data:
                expanded_h = self._expand_row(headers_cells, headers_colspans)
                expanded_n = self._expand_row(next_cells, next_colspans)
                merged = []
                for h, n in zip(expanded_h, expanded_n):
                    if not n:
                        merged.append(h)
                    elif not h or h == n:
                        merged.append(n)
                    else:
                        merged.append(f'{h}({n})')
                headers_cells = merged
                data_start += 1

        data_rows_raw = rows[data_start + 1:] if data_start + 1 < len(rows) else []
        result_rows = [row[0] for row in data_rows_raw if any(c.strip() for c in row[0])]

        return {
            'title': title,
            'headers': headers_cells,
            'rows': result_rows,
            'type': self._classify_table(title, headers_cells, result_rows),
            'notes': [],
        }

    @staticmethod
    def _expand_row(cells: list, colspans: list) -> list:
        """展开带colspan的行"""
        expanded = []
        for cell, cs in zip(cells, colspans):
            expanded.extend([cell] * cs)
        return expanded

    @staticmethod
    def _classify_table(title: str, headers: list, rows: list) -> str:
        """分类表格类型（使用统一分类器）"""
        from .table_classifier import classify_table
        # MDnA有title+headers+rows，构造全文用于匹配
        all_text = title + ' ' + ' '.join(headers) + ' '
        all_text += ' '.join(' '.join(r) for r in rows[:3]) if rows else ''
        return classify_table(text=all_text, title=title, headers=headers, rows=rows)

    # ========== 段落合并与章节识别 ==========

    def _merge_paragraphs(self, elements: list, industry: str = None) -> list:
        """将<p>元素合并为逻辑段落，识别章节标题，关联表格标题和注释

        Args:
            elements: MD&A 章节内的 HTML 子元素
            industry: 行业标识，用于标题映射

        Returns:
            [('title', raw_title, level, canonical_name), ...]
            [('text', content), ...]
            [('table', table_data), ...]
        """
        merged = []
        buffer_parts = []

        def flush_buffer():
            if buffer_parts:
                text = ''.join(buffer_parts)
                if text.strip():
                    merged.append(('text', text.strip()))
                buffer_parts.clear()

        i = 0
        while i < len(elements):
            elem = elements[i]
            i += 1

            # 处理 <div>（含表格）
            if elem.name == 'div':
                table = elem.find('table')
                if table:
                    flush_buffer()
                    sub_tables = self._parse_table(table)

                    # 跨页表格合并
                    last_table_data = None
                    last_table_idx = None
                    for back in range(len(merged) - 1, -1, -1):
                        if merged[back][0] == 'table':
                            last_table_data = merged[back][1]
                            last_table_idx = back
                            break
                        if merged[back][0] == 'text' and len(merged[back][1]) <= 20:
                            continue
                        break

                    if (last_table_data is not None and sub_tables
                            and not sub_tables[0]['title']
                            and len(sub_tables[0].get('headers', [])) == len(last_table_data.get('headers', []))):
                        last_table_data['rows'].extend(sub_tables[0]['rows'])
                        last_table_data['type'] = self._classify_table(
                            last_table_data['title'], last_table_data['headers'], last_table_data['rows'])
                        if last_table_idx is not None:
                            merged = merged[:last_table_idx + 1] + merged[last_table_idx + 1:]
                            while len(merged) > last_table_idx + 1 and merged[last_table_idx + 1][0] == 'text' and len(merged[last_table_idx + 1][1]) <= 20:
                                merged.pop(last_table_idx + 1)
                        sub_tables = sub_tables[1:]

                    # 只对最后一个子表收集注释
                    for idx, table_data in enumerate(sub_tables):
                        if idx == len(sub_tables) - 1:
                            notes = []
                            while i < len(elements):
                                next_elem = elements[i]
                                if next_elem.name != 'p':
                                    break
                                next_text = next_elem.get_text(strip=True)
                                if not next_text:
                                    i += 1
                                    continue
                                if re.match(r'^((附)?注[：:]|Note[：:]?\s*)', next_text):
                                    notes.append(next_text)
                                    i += 1
                                    continue
                                if notes and re.match(r'^\d+[、．.]\s*', next_text):
                                    titles_check = self._find_title_in_text(next_text, industry)
                                    if not titles_check:
                                        notes.append(next_text)
                                        i += 1
                                        continue
                                break
                            table_data['notes'] = notes
                        merged.append(('table', table_data))
                else:
                    text = elem.get_text(strip=True)
                    if text:
                        buffer_parts.append(text)
                continue

            if elem.name != 'p':
                continue

            text = elem.get_text(strip=True)
            if not text:
                continue

            # 查找标题位置
            titles = self._find_title_in_text(text, industry)

            if not titles:
                # 纯正文段落
                buffer_parts.append(text)
                continue

            # 有标题，需要拆分
            last_pos = 0
            for title_start, title_end, raw_title, level, canonical in titles:
                # 标题前的正文
                before = text[last_pos:title_start]
                if before:
                    buffer_parts.append(before)
                    flush_buffer()

                # 标题本身（作为标记）
                flush_buffer()
                merged.append(('title', raw_title, level, canonical))

                last_pos = title_end

            # 最后一个标题后的正文
            after = text[last_pos:]
            if after:
                buffer_parts.append(after)

        flush_buffer()

        # 后处理：将表格前最后一个短文本段作为表格标题
        merged = self._attach_table_titles(merged)
        return merged

    def _attach_table_titles(self, segments: list) -> list:
        """后处理：表格前的文本段末尾的短句作为表格标题"""
        result = []
        i = 0
        while i < len(segments):
            seg = segments[i]
            if seg[0] == 'table' and result and result[-1][0] == 'text':
                table_data = seg[1]
                if not table_data['title'] or len(table_data['title']) <= 2:
                    prev_text = result[-1][1]
                    title = self._split_table_title(prev_text)
                    if title:
                        result.pop()
                        remaining = prev_text[:-len(title)].strip()
                        if remaining:
                            result.append(('text', remaining))
                        table_data = table_data.copy()
                        table_data['title'] = title
                        seg = ('table', table_data)
            result.append(seg)
            i += 1
        return result

    @staticmethod
    def _split_table_title(text: str) -> str:
        """从文本末尾拆分出表格标题"""
        for sep in ['。', '；']:
            last_sep = text.rfind(sep)
            if last_sep >= 0 and last_sep < len(text) - 1:
                candidate = text[last_sep + 1:].strip()
                if candidate and len(candidate) <= 30 and not re.match(r'^[\d,.\s%]+$', candidate):
                    return candidate

        if len(text) <= 40 and not re.search(r'[\d,]+\.?\d*%', text):
            return text

        return ''

    # ========== 动态扁平结构构建 ==========

    def _build_structure(self, segments: list) -> dict:
        """将段落和表格构建为扁平的章节结构

        Returns:
            {section_name: {'text': str, 'tables': list, 'level': int}}
        """
        structure = {}
        current_section = None

        for seg in segments:
            seg_type = seg[0]

            if seg_type == 'title':
                _, raw_title, level, canonical_name = seg
                section_name = canonical_name
                if section_name not in structure:
                    structure[section_name] = {'text': '', 'tables': [], 'level': level}
                current_section = section_name
                continue

            # 首个标题前的内容归入"概述"
            if current_section is None:
                current_section = '概述'
                if current_section not in structure:
                    structure[current_section] = {'text': '', 'tables': [], 'level': 0}

            if seg_type == 'text':
                structure[current_section]['text'] += seg[1] + '\n'
            elif seg_type == 'table':
                structure[current_section]['tables'].append(seg[1])

        return structure

    # ========== 行业特定数据提取（配置驱动） ==========

    @staticmethod
    def _extract_yoy(text: str, pos: int) -> Optional[float]:
        """提取同比增长率"""
        remaining = text[pos:pos + 60]
        match = re.search(r'同比(?:增长|下降|增加|减少|上升|下滑).*?([\d.]+)\s*%', remaining)
        if match:
            val = float(match.group(1))
            if any(kw in match.group() for kw in ['下降', '减少', '下滑']):
                val = -val
            return val
        return None

    @staticmethod
    def _convert_to_wan(value: float, unit: str) -> float:
        """单位转换为万吨"""
        if unit == '亿吨': return value * 10000
        if unit == '万吨': return value
        if unit == '吨': return value / 10000
        return value

    def _extract_structured_data(self, text: str, industry: str) -> dict:
        """根据行业配置，从文本中提取结构化数据

        Args:
            text: 章节文本
            industry: 行业标识

        Returns:
            {'sales': [...], 'revenue': [...], 'margin': [...]}
        """
        from xueqiu_finance.analysis.mdna_config import MDnAConfig

        extractors = MDnAConfig.get_extractors(industry)
        if not extractors:
            return {}

        result = {}
        for category, patterns in extractors.items():
            category_data = []
            for extractor_def in patterns:
                pattern = extractor_def.get('pattern', '')
                try:
                    compiled = re.compile(pattern)
                except re.error:
                    continue

                for match in compiled.finditer(text):
                    entry = {}
                    if 'data_type' in extractor_def:
                        entry['类型'] = extractor_def['data_type']
                    if 'product' in extractor_def:
                        entry['产品'] = extractor_def['product']
                    if 'name' in extractor_def:
                        entry['指标'] = extractor_def['name']

                    # 提取值
                    try:
                        value = float(match.group(1))
                    except (ValueError, IndexError):
                        continue
                    entry['值'] = value

                    # 销量/收入类：提取单位和同比
                    if category in ('sales', 'revenue'):
                        try:
                            unit = match.group(2)
                            entry['单位'] = unit
                        except IndexError:
                            unit = ''
                        if category == 'sales':
                            entry['万吨'] = self._convert_to_wan(value, unit)
                        yoy = self._extract_yoy(text, match.end())
                        entry['同比%'] = yoy

                    # 毛利率类：提取同比变动百分点
                    if category == 'margin':
                        remaining = text[match.end():match.end() + 50]
                        pp_match = re.search(
                            r'(?:同比|较上年(?:同期)?)(?:下降|上升|增加|减少).*?([\d.]+)\s*个百分点',
                            remaining
                        )
                        if pp_match:
                            yoy_pp = float(pp_match.group(1))
                            if any(kw in pp_match.group() for kw in ['下降', '减少', '下滑']):
                                yoy_pp = -yoy_pp
                            entry['同比变动百分点'] = yoy_pp

                    category_data.append(entry)

            if category_data:
                result[category] = category_data

        return result

    def _dedup(self, data_list: list) -> list:
        """去重"""
        seen = set()
        unique = []
        for item in data_list:
            sig = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if sig not in seen:
                seen.add(sig)
                unique.append(item)
        return unique

    # ========== 主入口 ==========

    def extract(self, ann_id: str, industry: str = None) -> dict:
        """提取管理层讨论与分析章节

        Args:
            ann_id: 新浪财经公告ID
            industry: 行业标识（如 'cement'），用于章节标题映射
                      None 则使用通用编号模式识别，不映射标题

        Returns:
            {
                'ann_id': str,
                'title': str,
                'chapter': '管理层讨论与分析',
                'data': {section_name: {'text': str, 'tables': list, 'level': int, ...}}
            }
        """
        html = self.fetch_page(ann_id)
        soup = BeautifulSoup(html, 'html.parser')
        content = soup.find('div', id='content')

        if not content:
            return {'error': '未找到年报内容', 'ann_id': ann_id}

        # 检测"公告内容详见附件"的情况（A+H股公司常见）
        content_text = content.get_text(strip=True)
        if '详见附件' in content_text and len(content_text) < 50:
            return {'error': '公告内容详见附件，新浪财经无HTML版年报', 'ann_id': ann_id}

        elements = self._locate_chapter(content)
        if not elements:
            return {'error': '未找到管理层讨论与分析章节', 'ann_id': ann_id}

        title_tag = soup.find('title')
        title_text = title_tag.get_text() if title_tag else ''

        segments = self._merge_paragraphs(elements, industry=industry)
        structure = self._build_structure(segments)

        # 行业特定数据提取
        if industry:
            for section_name, section_data in structure.items():
                text = section_data.get('text', '')
                if text:
                    extracted = self._extract_structured_data(text, industry)
                    if extracted:
                        # 去重
                        for key, items in extracted.items():
                            extracted[key] = self._dedup(items)
                        section_data['extracted'] = extracted

        return {
            'ann_id': ann_id,
            'title': title_text,
            'chapter': '管理层讨论与分析',
            'data': structure,
        }

    def save_json(self, data: dict, output_path: str) -> str:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        return str(path)


if __name__ == '__main__':
    extractor = MDnAExtractor()
    result = extractor.extract('10804743', industry='cement')
    output = extractor.save_json(result, 'data/海螺水泥_2024_管理层讨论与分析.json')
    print(f'已保存到: {output}')
