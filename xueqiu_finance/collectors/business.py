"""业务数据采集函数

从新浪财经MD&A、PDF年报采集业务信息。
"""
import re
import logging
from pathlib import Path
from datetime import date
from typing import Optional

logger = logging.getLogger(__name__)


# ============================================================
# MD&A 质量检查与 MinerU 自动回退
# ============================================================

# 默认PDF缓存目录（相对项目根）
_DEFAULT_PDF_CACHE = Path(__file__).resolve().parent.parent.parent / 'data' / 'raw' / 'pdfs'

_ATTACHMENT_PATTERNS = [
    '详见附件', '以PDF为准', '公告内容详见',
    '详见PDF', '请查阅PDF', '请查看PDF',
    '公告内容见附件', '详细内容见附件',
]


def check_mdna_quality(text: str) -> str:
    """检查MD&A文本质量，返回质量标记

    规则预筛：
    - 空文本或长度 < 100 → 'empty'
    - 包含"详见附件"等标记 → 'fallback'（需要回退）
    - 非中文字符占比 > 30%（乱码检测） → 'fallback'
    - 正常中文文本 → 'pass'

    注：此函数只做规则判断，不做Claude质量评估。
    Claude评估由调用方在收到返回后自行决定。

    Args:
        text: MD&A文本内容

    Returns:
        'pass' — 质量合格
        'fallback' — 质量差，需要回退
        'empty' — 无内容
    """
    if not text or not text.strip():
        return 'empty'

    text = text.strip()

    # 长度检查
    if len(text) < 100:
        return 'empty'

    # 检查"详见附件"等标记（A+H股公司常见）
    for pattern in _ATTACHMENT_PATTERNS:
        if pattern in text:
            return 'fallback'

    # 乱码检测：非中文字符占比过高
    chinese_chars = len(re.findall(r'[一-鿿㐀-䶿]', text))
    non_chinese_ratio = 1 - chinese_chars / len(text)
    if non_chinese_ratio > 0.30:
        return 'fallback'

    return 'pass'


def find_pdf_for_year(pdf_dir: str, stock_id: str, year: int) -> Optional[str]:
    """根据年份在目录中查找对应的PDF年报文件

    查找模式（按优先级）：
    1. {pdf_dir}/{stock_id}_{year}_*年报*.pdf
    2. {pdf_dir}/{stock_id}_{year}_*.pdf
    3. {pdf_dir}/*{stock_id}*{year}*.pdf（宽松匹配）

    Args:
        pdf_dir: PDF年报目录路径
        stock_id: 股票代码（纯数字，如 '600585'）
        year: 年份（如 2024）

    Returns:
        PDF文件绝对路径，未找到返回 None
    """
    pdf_dir_path = Path(pdf_dir)
    if not pdf_dir_path.exists():
        logger.info("PDF目录不存在: %s", pdf_dir)
        return None

    year_str = str(year)

    # 模式1: 标准命名 {stock_id}_{year}_*年报*.pdf
    candidates = list(pdf_dir_path.glob(f'{stock_id}_{year_str}_*年报*.pdf'))
    # 模式2: {stock_id}_{year}_*.pdf
    if not candidates:
        candidates = list(pdf_dir_path.glob(f'{stock_id}_{year_str}_*.pdf'))

    # 模式3: 宽松匹配 *{stock_id}*{year}*.pdf
    if not candidates:
        for f in pdf_dir_path.glob('*.pdf'):
            if stock_id in f.name and year_str in f.name:
                candidates.append(f)

    # 去重并取第一个
    seen = {}
    for c in candidates:
        resolved = str(c.resolve())
        if resolved not in seen:
            seen[resolved] = c

    if seen:
        # 按文件名排序，优先选择含"年报"的文件
        sorted_paths = sorted(
            seen.keys(),
            key=lambda p: (0 if '年报' in p else 1, p),
        )
        result = sorted_paths[0]
        logger.info("找到 %s 年PDF: %s", year_str, result)
        return result

    logger.info("未找到 %s 的 %s 年PDF年报", stock_id, year_str)
    return None


def auto_download_pdf(stock_id: str, year: int,
                       save_dir: Optional[str] = None,
                       report_type: str = 'ndbg') -> Optional[str]:
    """从新浪财经自动下载指定年份的年报PDF

    流程：
    1. 获取新浪公告列表
    2. 按年份匹配年报公告（跳过H股公告）
    3. 获取PDF下载链接
    4. 下载PDF到本地缓存目录
    5. 返回本地路径

    Args:
        stock_id: 股票代码（纯数字，如 '600585'）
        year: 年份（如 2023）
        save_dir: PDF保存目录。默认使用 data/raw/pdfs/{stock_id}/
        report_type: 公告类型（ndbg=年报）

    Returns:
        PDF本地绝对路径，下载失败返回 None
    """
    from xueqiu_finance.collectors.reports.web_extractor import SinaBulletinFetcher

    fetcher = SinaBulletinFetcher()
    announcements = fetcher.get_announcement_list(stock_id, report_type=report_type)
    if not announcements:
        logger.warning("PDF自动下载: 未找到 %s 的公告列表", stock_id)
        return None

    # 按年匹配，优先A股（跳过H股标题）
    candidates = [a for a in announcements
                  if a.year == year and not (a.title and 'H股' in a.title)]
    if not candidates:
        logger.warning("PDF自动下载: 未找到 %s 年 %s 的公告", year, stock_id)
        return None

    ann = candidates[0]  # 取第一个匹配的
    logger.info("PDF自动下载: 找到 %s 年公告 [%s] %s", year, ann.ann_id, ann.title)

    # 获取PDF URL
    pdf_url = fetcher.get_pdf_url(ann.ann_id)
    if not pdf_url:
        logger.warning("PDF自动下载: 公告 %s 无PDF链接", ann.ann_id)
        return None

    logger.info("PDF自动下载: URL=%s", pdf_url)

    # 确定保存路径
    if save_dir:
        save_path = Path(save_dir)
    else:
        save_path = _DEFAULT_PDF_CACHE / stock_id
    save_path.mkdir(parents=True, exist_ok=True)

    # 从URL提取文件名，统一命名格式
    url_filename = pdf_url.split('/')[-1]
    if not url_filename.lower().endswith('.pdf'):
        url_filename = f'{stock_id}_{year}_年报.pdf'

    pdf_path = save_path / url_filename
    if pdf_path.exists() and pdf_path.stat().st_size > 0:
        logger.info("PDF自动下载: 已存在 %s", pdf_path)
        return str(pdf_path.resolve())

    # 下载
    import requests
    try:
        resp = requests.get(pdf_url,
                            headers={'User-Agent': 'Mozilla/5.0'},
                            timeout=120)
        resp.raise_for_status()
        pdf_path.write_bytes(resp.content)
        logger.info("PDF自动下载: 已保存 %s (%.1fMB)",
                    pdf_path, len(resp.content) / 1024 / 1024)
        return str(pdf_path.resolve())
    except Exception as e:
        logger.error("PDF自动下载失败 [%s/%s]: %s", stock_id, year, e)
        # 清理不完整文件
        if pdf_path.exists():
            pdf_path.unlink(missing_ok=True)
        return None


def extract_mdna_via_mineru(pdf_path: str, year: str) -> Optional[dict]:
    """通过MinerU提取MD&A章节内容

    流程：
    1. 使用 AnnualReportExtractor 的 TOC 定位 MD&A 章节页码
    2. 使用 MinerUExtractor 提取高质量 Markdown 内容
    3. 解析标题结构和表格，构建与 MDnAExtractor 兼容的 section 结构

    缓存由 MinerUExtractor 内部按 PDF hash+页范围管理。

    Args:
        pdf_path: PDF年报文件绝对路径
        year: 年份（仅用于日志和标识）

    Returns:
        与 MDnAExtractor.extract()['data'] 格式兼容的 dict:
        {section_name: {'text': str, 'tables': list, 'level': int}}
        提取失败返回 None
    """
    from xueqiu_finance.collectors.reports.mineru_extractor import MinerUExtractor
    from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor

    # MinerU可识别的MD&A章节名列表（按优先级）
    CHAPTER_NAMES = [
        '管理层讨论与分析',
        '董事会报告',
        '经营情况讨论与分析',
        '经营分析',
        '报告期内主要经营',
        '主营业务分析',
        '公司主要业务',
    ]

    try:
        # Step 1: TOC定位章节页码
        with AnnualReportExtractor(pdf_path) as ext:
            chapters = ext.locate_chapter_pages()
            if not chapters:
                logger.info("PDF[%s] %s: 无目录信息，尝试本地pdfplumber提取", year, pdf_path)
                return _extract_mdna_local(pdf_path, year, None)

            chapter_name = None
            chapter_range = None
            for ch_name in CHAPTER_NAMES:
                chapter_range = ext.find_chapter(ch_name, chapters)
                if chapter_range is not None:
                    chapter_name = ch_name
                    logger.info("PDF[%s]: TOC定位章节 '%s' → 页%d-%d",
                                year, ch_name, chapter_range[0], chapter_range[1])
                    break

            if chapter_range is None:
                logger.info("PDF[%s]: TOC中未找到MD&A相关章节，尝试本地pdfplumber提取", year)
                return _extract_mdna_local(pdf_path, year, None)

            start_page, end_page = chapter_range

        # Step 2: MinerU提取
        mineru = MinerUExtractor()
        md_content = mineru.extract_chapter(
            pdf_path, chapter_name, start_page, end_page,
        )
        if not md_content or len(md_content.strip()) < 100:
            logger.info("PDF[%s]: MinerU返回内容过少或无内容，尝试本地提取", year)
            return _extract_mdna_local(pdf_path, year, chapter_range)

        # Step 3: 构建结构化结果
        section_text = md_content.strip()
        result = {}
        tables_data = []

        # 解析表格
        tables = mineru.parse_tables(md_content)
        if tables:
            tables_data = [
                {
                    'title': f'表格{t.index}',
                    'headers': t.header,
                    'rows': t.data,
                }
                for t in tables
            ]

        # 尝试从Markdown中解析标题结构
        headings = mineru.parse_headings(md_content)

        # 按标题拆分内容
        if headings:
            lines = md_content.split('\n')
            current_title = '概述'
            current_lines = []
            heading_levels = {}

            for line in lines:
                if line.startswith('#'):
                    if current_lines:
                        text = '\n'.join(current_lines).strip()
                        if text:
                            if current_title not in result:
                                result[current_title] = {
                                    'text': text,
                                    'tables': [],
                                    'level': heading_levels.get(current_title, 1),
                                }
                            else:
                                result[current_title]['text'] += '\n' + text
                        current_lines = []

                    # 提取标题
                    level = len(line.split(' ')[0])
                    title = line.lstrip('#').strip()
                    if title:
                        current_title = title
                        heading_levels[current_title] = level
                else:
                    current_lines.append(line)

            # 最后一个标题后的内容
            if current_lines:
                text = '\n'.join(current_lines).strip()
                if text:
                    if current_title not in result:
                        result[current_title] = {
                            'text': text,
                            'tables': [],
                            'level': heading_levels.get(current_title, 1),
                        }
                    else:
                        result[current_title]['text'] += '\n' + text

        # 标题解析失败或无结果时，全部放入"概述"
        if not result:
            result['概述'] = {
                'text': section_text,
                'tables': [],
                'level': 0,
            }

        # 将表格放入"概述"章节（或第一个章节）
        if tables_data:
            first_key = next(iter(result))
            result[first_key]['tables'] = tables_data

        logger.info("PDF[%s]: MinerU提取成功 %d字 %d个表格 %d个子章节",
                    year, len(section_text), len(tables_data), len(result))
        return result

    except Exception as e:
        logger.warning("MinerU提取MD&A失败 [%s]: %s", year, e)

    # MinerU失败时，回退到本地pdfplumber提取
    logger.info("PDF[%s]: MinerU失败，尝试本地pdfplumber提取MD&A", year)
    return _extract_mdna_local(pdf_path, year, chapter_range)


def _extract_mdna_local(pdf_path: str, year: str,
                        chapter_range: tuple[int, int] | None = None) -> Optional[dict]:
    """本地pdfplumber提取MD&A章节内容（MinerU API不可用时的回退方案）

    当MinerU API因文件大小限制或其他原因失败时，使用pdfplumber直接提取
    指定页码范围的文本内容。

    Args:
        pdf_path: PDF年报文件绝对路径
        year: 年份（仅用于日志和标识）
        chapter_range: (起始页, 结束页) 0-based，None则尝试自动定位

    Returns:
        与 MDnAExtractor.extract()['data'] 格式兼容的 dict:
        {section_name: {'text': str, 'tables': list, 'level': int}}
        提取失败返回 None
    """
    from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor

    try:
        # 如果没有章节范围，尝试自动定位
        if chapter_range is None:
            with AnnualReportExtractor(pdf_path) as ext:
                chapters = ext.locate_chapter_pages()
                if not chapters:
                    logger.info("PDF[%s] 本地提取: 无目录信息", year)
                    return None

                CHAPTER_NAMES = [
                    '管理层讨论与分析', '董事会报告',
                    '经营情况讨论与分析', '经营分析',
                ]
                for ch_name in CHAPTER_NAMES:
                    chapter_range = ext.find_chapter(ch_name, chapters)
                    if chapter_range is not None:
                        logger.info("PDF[%s] 本地提取: 定位章节 '%s' → 页%d-%d",
                                    year, ch_name, chapter_range[0], chapter_range[1])
                        break

                if chapter_range is None:
                    logger.info("PDF[%s] 本地提取: 未找到MD&A章节", year)
                    return None

        start_page, end_page = chapter_range

        # 使用pdfplumber提取文本
        import pdfplumber
        all_text = []
        with pdfplumber.open(pdf_path) as pdf:
            for i in range(start_page, min(end_page + 1, len(pdf.pages))):
                page = pdf.pages[i]
                text = page.extract_text() or ''
                if text.strip():
                    all_text.append(text.strip())

        if not all_text:
            logger.info("PDF[%s] 本地提取: 指定页范围无文本", year)
            return None

        full_text = '\n\n'.join(all_text)
        if len(full_text) < 100:
            logger.info("PDF[%s] 本地提取: 内容过少 (%d字)", year, len(full_text))
            return None

        # 按标题拆分内容
        result = {}
        current_title = '概述'
        current_lines = []

        # 常见MD&A子标题模式
        heading_patterns = [
            re.compile(r'^([一二三四五六七八九十]+[、.．]\s*.+)'),  # 一、xxx
            re.compile(r'^(\d+[、.．]\s*.+)'),  # 1、xxx 或 1.xxx
            re.compile(r'^((?:报告期|经营|行业|核心|资产|投资|发展|风险|计划|展望)[^，。；\n]{2,30})$'),  # 关键词标题
        ]

        for line in full_text.split('\n'):
            is_heading = False
            for pattern in heading_patterns:
                m = pattern.match(line.strip())
                if m:
                    # 保存前一个标题的内容
                    if current_lines:
                        text = '\n'.join(current_lines).strip()
                        if text:
                            if current_title not in result:
                                result[current_title] = {'text': text, 'tables': [], 'level': 1}
                            else:
                                result[current_title]['text'] += '\n' + text
                        current_lines = []
                    current_title = m.group(1).strip()
                    is_heading = True
                    break
            if not is_heading:
                current_lines.append(line)

        # 最后一个标题后的内容
        if current_lines:
            text = '\n'.join(current_lines).strip()
            if text:
                if current_title not in result:
                    result[current_title] = {'text': text, 'tables': [], 'level': 1}
                else:
                    result[current_title]['text'] += '\n' + text

        # 无标题拆分结果时，全部放入"概述"
        if not result:
            result['概述'] = {'text': full_text, 'tables': [], 'level': 0}

        logger.info("PDF[%s] 本地提取成功: %d字, %d个子章节",
                    year, len(full_text), len(result))
        return result

    except Exception as e:
        logger.warning("PDF[%s] 本地提取失败: %s", year, e)
        return None


def collect_business_info(
    symbol: str,
    years: int,
    industry: str = None,
    pdf_dir: str = None,
    use_mineru_fallback: bool = True,
) -> dict:
    """采集多年MD&A业务信息，按章节汇总

    按章节聚合多年数据，方便Claude跨年对比分析。
    支持通过MinerU自动回退补充附件-only年份或低质量年份。

    Args:
        symbol: 股票代码
        years: 分析年数
        industry: 行业标识（如 'cement'），用于章节标题映射
        pdf_dir: PDF年报本地目录路径。提供后启用MinerU自动回退查找。
        use_mineru_fallback: 是否启用MinerU自动回退（默认启用）。
            仅当 pdf_dir 提供且存在对应年份PDF文件时有效。

    Returns:
        {
            'sections': {章节名: {年份: 内容文本}},
            'extracted': {章节名: {年份: 结构化数据}},
            'quality': {年份: 'pass'|'fallback'|'empty'},  # 新增
            'attachment_only_years': [...],  # 仅PDF附件的年份
            'mineru_fallback': {年份: 'mineru'},  # 新增：MinerU补充的年份
            'notes': [...],  # 新增：处理备注
            'note': '...',  # 兼容旧版
        }
    """
    from xueqiu_finance.collectors.reports.web_extractor import SinaBulletinFetcher
    from xueqiu_finance.collectors.reports.mdna_extractor import MDnAExtractor

    stock_id = re.sub(r'[^0-9]', '', symbol)
    fetcher = SinaBulletinFetcher()

    # 获取年报列表
    announcements = fetcher.get_announcement_list(stock_id, report_type='ndbg')
    if not announcements:
        return {'error': '未找到年报公告'}

    # 取最近N年年报（动态计算，避免硬编码）
    # 年报以"上一年"为最近（如2026年发布的是2025年报，2026年报未出），
    # 故最近年报年 = current_year - 1，向前取 years 年，使 earliest 年对齐财务数据
    current_year = date.today().year
    target_years = list(range(current_year - years, current_year))
    target_anns = [a for a in announcements if a.year in target_years]
    if not target_anns:
        target_anns = announcements[:years]

    # 过滤H股公告（A+H股公司如比亚迪会同时有A股和H股公告，
    # H股公告无HTML版年报，只有"公告内容详见附件"）
    seen_years = set()
    filtered_anns = []
    for ann in sorted(target_anns, key=lambda a: a.title or ''):
        # 跳过H股公告（标题含"H股"）
        if ann.title and 'H股' in ann.title:
            continue
        # 同一年多个公告时只保留第一个（通常是A股版）
        if ann.year in seen_years:
            continue
        seen_years.add(ann.year)
        filtered_anns.append(ann)

    if not filtered_anns:
        filtered_anns = target_anns[:years]

    # 提取每年的MD&A
    extractor = MDnAExtractor()

    # 按章节汇总：{章节名: {年份: 内容文本}}
    section_data = {}
    extracted_data = {}
    attachment_only_years = []  # 新浪只有PDF附件、无HTML的年份

    for ann in filtered_anns[:years]:
        ann_id = ann.ann_id
        ann_year = str(ann.year or '')
        if not ann_id:
            continue

        mdna = extractor.extract(ann_id, industry=industry)
        if mdna.get('error'):
            # 检查是否为"公告内容详见附件"的情况
            if '详见附件' in mdna.get('error', ''):
                attachment_only_years.append(ann_year)
            continue

        data = mdna.get('data', {})
        for section_name, section_content in data.items():
            text = section_content.get('text', '').strip()
            tables = section_content.get('tables', [])

            # 构建完整内容（文本 + 表格摘要）
            full_content = text
            if tables:
                for t in tables:
                    table_title = t.get('title', '')
                    if table_title:
                        full_content += f'\n【表格: {table_title}】'
                    headers = t.get('headers', [])
                    if headers:
                        full_content += '\n' + ' | '.join(str(h) for h in headers)
                    for row in t.get('rows', []):
                        full_content += '\n' + ' | '.join(str(c) for c in row)
                    full_content += '\n'

            if not full_content.strip():
                continue

            if section_name not in section_data:
                section_data[section_name] = {}
            section_data[section_name][ann_year] = full_content.strip()

            # 附加行业特定的结构化提取数据
            ext = section_content.get('extracted')
            if ext:
                if section_name not in extracted_data:
                    extracted_data[section_name] = {}
                extracted_data[section_name][ann_year] = ext

    # ============================================================
    # 质量检查（规则预筛）
    # ============================================================
    quality_map = {}          # {年份: 'pass'|'fallback'|'empty'}
    years_needing_fallback = set()

    for ann in filtered_anns[:years]:
        ann_year = str(ann.year or '')
        if not ann_year:
            continue

        # 附件-only年份：确定无HTML内容
        if ann_year in attachment_only_years:
            quality_map[ann_year] = 'empty'
            years_needing_fallback.add(ann_year)
            continue

        # 有提取内容的年份：汇总所有章节文本做质量检查
        year_texts = []
        for section_name, years_data in section_data.items():
            if ann_year in years_data:
                year_texts.append(years_data[ann_year])

        full_text = '\n'.join(year_texts)
        quality = check_mdna_quality(full_text)
        quality_map[ann_year] = quality
        if quality in ('fallback', 'empty'):
            years_needing_fallback.add(ann_year)

    # 新浪 HTML 通常只保留近 3-4 年，更早年份的公告不在 announcement_list 返回 →
    # 这些年份无内容也无公告，自动加入 MinerU 回退（走 auto_download_pdf + 提取）
    years_with_anns = {str(a.year) for a in filtered_anns if a.year}
    for ty in target_years:
        ty_str = str(ty)
        if ty_str not in years_with_anns and ty_str not in quality_map:
            quality_map[ty_str] = 'empty'
            years_needing_fallback.add(ty_str)
            logger.info("新浪无 %s 年HTML年报，自动触发PDF+MinerU回退", ty_str)

    # ============================================================
    # MinerU自动回退
    # ============================================================
    mineru_fallback_info = {}  # {年份: 'mineru'}
    notes = []

    if use_mineru_fallback and years_needing_fallback:
        logger.info("触发MinerU自动回退 (%d个年份需要补充)", len(years_needing_fallback))
        for year_str in sorted(years_needing_fallback):
            try:
                year_int = int(year_str)
            except ValueError:
                continue

            # 优先从指定目录查找，否则自动下载
            pdf_path = None
            if pdf_dir:
                pdf_path = find_pdf_for_year(pdf_dir, stock_id, year_int)

            if not pdf_path:
                logger.info("自动下载 %s %s 年年报PDF...", stock_id, year_str)
                pdf_path = auto_download_pdf(stock_id, year_int)
                if pdf_path:
                    logger.info("自动下载成功: %s", pdf_path)

            if not pdf_path:
                logger.info("%s年: 无可用PDF，跳过MinerU回退", year_str)
                continue

            mineru_data = extract_mdna_via_mineru(pdf_path, year_str)
            if not mineru_data:
                continue

            # 将MinerU结果合并到 section_data
            sections_added = 0
            for section_name, content in mineru_data.items():
                text = content.get('text', '').strip()
                tables = content.get('tables', [])

                # 构建完整内容（文本 + 表格摘要），与新浪格式一致
                full_content = text
                if tables:
                    for t in tables:
                        table_title = t.get('title', '')
                        if table_title:
                            full_content += f'\n【表格: {table_title}】'
                        headers = t.get('headers', [])
                        if headers:
                            full_content += '\n' + ' | '.join(str(h) for h in headers)
                        for row in t.get('rows', []):
                            full_content += '\n' + ' | '.join(str(c) for c in row)
                        full_content += '\n'

                if full_content.strip():
                    if section_name not in section_data:
                        section_data[section_name] = {}
                    section_data[section_name][year_str] = full_content.strip()
                    sections_added += 1

            if sections_added > 0:
                mineru_fallback_info[year_str] = 'mineru'
                notes.append(f'{year_str}年MD&A通过MinerU补充')
                # 更新质量标记
                quality_map[year_str] = 'pass'
                # 从attachment_only_years中移除
                if year_str in attachment_only_years:
                    attachment_only_years.remove(year_str)

    # ============================================================
    # 构建结果
    # ============================================================
    result = {
        'sections': section_data,
        'extracted': extracted_data,
        'quality': quality_map,
    }

    # 保持旧字段兼容
    if attachment_only_years:
        result['attachment_only_years'] = attachment_only_years
        has_fallback = bool(mineru_fallback_info)
        if not has_fallback:
            result['note'] = (
                f'新浪财经对{",".join(attachment_only_years)}年年报'
                '仅提供PDF附件，无HTML版，MD&A需通过--pdf参数补充'
            )

    # 新增字段
    if mineru_fallback_info:
        result['mineru_fallback'] = mineru_fallback_info
    if notes:
        result['notes'] = notes

    return result


def extract_business_chapter(
    pdf_path: str,
    chapter_name: str | None = None,
    use_mineru: bool = False,
) -> dict | None:
    """从PDF年报提取指定业务章节内容

    组合 TOC定位 + pdfplumber文本提取 + 可选MinerU回退。

    流程:
    1. AnnualReportExtractor.locate_chapter_pages() → find_chapter() 定位章节
    2. pdfplumber提取文本（快，本地）
    3. 如 use_mineru=True 且 pdfplumber文本低于质量阈值 → MinerU回退
    4. MinerU返回时: parse_tables() 提取结构化表格

    Args:
        pdf_path: PDF年报文件路径
        chapter_name: 章节名，支持模糊匹配（如'风险'匹配'风险因素'）。
            None时使用配置中的默认章节。
        use_mineru: 是否使用MinerU API回退（pdfplumber质量不佳时）

    Returns:
        {'chapter': str, 'pages': str, 'text': str,
         'tables': list[dict], 'source': str} 或 None
    """
    from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor
    from xueqiu_finance.config.pdf_config import PDFExtractionConfig

    # 从配置读取默认值
    biz_config = PDFExtractionConfig.get_business_extraction_config()
    if chapter_name is None:
        chapter_name = biz_config.get('default_chapter', '管理层讨论与分析')
    quality_threshold = biz_config.get('text_quality_threshold', 500)

    try:
        with AnnualReportExtractor(pdf_path) as ext:
            # Step 1: 定位章节页码
            chapters = ext.locate_chapter_pages()
            if not chapters:
                logger.info("PDF未解析到目录，无法定位章节: %s", chapter_name)
                return None

            page_range = ext.find_chapter(chapter_name, chapters)
            if page_range is None:
                logger.info("PDF中未找到章节: %s", chapter_name)
                return None

            start_page, end_page = page_range
            pages_str = f"{start_page + 1}-{end_page + 1}"  # 显示用1-based

            # Step 2: pdfplumber提取文本（快，本地）
            text_parts = []
            for i in range(start_page, end_page + 1):
                if i < len(ext._pdf.pages):
                    page_text = ext._pdf.pages[i].extract_text() or ''
                    text_parts.append(page_text)

            text = '\n'.join(text_parts).strip()

            # Step 3: pdfplumber质量不佳且启用MinerU → 回退
            source = 'pdfplumber'
            tables = []

            if len(text) < quality_threshold and use_mineru:
                from xueqiu_finance.collectors.reports.mineru_extractor import MinerUExtractor
                mineru = MinerUExtractor()
                md_content = mineru.extract_chapter(
                    pdf_path, chapter_name, start_page, end_page,
                )
                if md_content and len(md_content) > len(text):
                    text = md_content
                    source = 'mineru'
                    # Step 4: MinerU返回时提取结构化表格
                    table_infos = mineru.parse_tables(md_content)
                    for idx, t in enumerate(table_infos, 1):
                        tables.append({
                            'title': f'表格{idx}',
                            'headers': t.header,
                            'rows': t.data,
                        })

        return {
            'chapter': chapter_name,
            'pages': pages_str,
            'text': text,
            'tables': tables,
            'source': source,
        }

    except Exception as e:
        logger.warning("提取PDF章节失败 [%s]: %s", chapter_name, e)
        return None


def collect_pdf_business_data(
    symbol: str,
    years: int,
    pdf_dir: str,
    chapters: list[str] | None = None,
    use_mineru: bool = False,
) -> dict:
    """从PDF年报提取业务数据

    对每个年份的PDF年报，提取指定章节内容，按章节聚合多年数据。
    返回格式与 collect_business_info() 的 sections 一致，方便合并使用。

    Args:
        symbol: 股票代码（标准化后，如 sh600585）
        years: 分析年数
        pdf_dir: PDF年报目录
        chapters: 要提取的章节列表。None时使用配置默认章节。
        use_mineru: 是否启用MinerU回退

    Returns:
        {'sections': {章节名: {年份: content}}, 'errors': [...]}
    """
    from xueqiu_finance.config.pdf_config import PDFExtractionConfig

    # 从配置读取默认章节
    if chapters is None:
        biz_config = PDFExtractionConfig.get_business_extraction_config()
        default_chapter = biz_config.get('default_chapter', '管理层讨论与分析')
        chapters = [default_chapter]

    stock_id = re.sub(r'[^0-9]', '', symbol)
    pdf_dir_path = Path(pdf_dir)

    # 查找PDF文件: 目录下所有含stock_id的PDF文件
    pdf_files = {}
    if pdf_dir_path.exists():
        for pdf_file in pdf_dir_path.glob(f'{stock_id}_*.pdf'):
            # 从文件名提取年份（匹配4位数字）
            m = re.search(r'(\d{4})', pdf_file.name)
            if m:
                year = m.group(1)
                pdf_files[year] = str(pdf_file)

    if not pdf_files:
        return {'sections': {}, 'errors': [f'未在{pdf_dir}中找到{stock_id}的PDF年报']}

    # 动态计算目标年份
    current_year = date.today().year
    target_years = [str(y) for y in range(current_year - years + 1, current_year + 1)]

    # 对每个年份、每个章节提取
    sections = {}  # {章节名: {年份: content}}
    errors = []

    for year in target_years:
        pdf_path = pdf_files.get(year)
        if not pdf_path:
            errors.append(f'{year}年未找到PDF年报')
            continue

        for chapter_name in chapters:
            result = extract_business_chapter(pdf_path, chapter_name, use_mineru)
            if result is None:
                errors.append(f'{year}年PDF未找到章节"{chapter_name}"')
                continue

            content = result['text']
            if not content:
                errors.append(f'{year}年PDF章节"{chapter_name}"内容为空')
                continue

            if chapter_name not in sections:
                sections[chapter_name] = {}
            sections[chapter_name][year] = content

    return {'sections': sections, 'errors': errors if errors else []}
