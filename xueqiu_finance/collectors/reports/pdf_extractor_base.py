"""通用 PDF 表格提取器

不做任何业务假设，适用于任意 PDF 的表格和章节提取。
提供 TOC 解析、页面搜索、表格提取（pdfplumber + word坐标法）等通用能力。

年报特化逻辑（审计报告排除、三大报表验证等）在 pdf_annual_report.py 中。
"""

import re
import logging
from typing import ClassVar, Optional

import pandas as pd
import pdfplumber

from xueqiu_finance.config.pdf_config import PDFExtractionConfig
from .pdf_table_plumber import PlumberTableExtractor, check_quality
from .pdf_table_words import WordCoordTableExtractor

logger = logging.getLogger(__name__)


class PdfExtractor:
    """通用 PDF 表格提取器

    不做任何业务假设，适用于任意 PDF 的表格和章节提取。
    年报特化逻辑见 AnnualReportExtractor（pdf_annual_report.py）。
    """

    def __init__(self, pdf_path: str):
        self.pdf_path = pdf_path
        self._pdf = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *args):
        self.close()

    def open(self):
        """打开 PDF 文件"""
        self._pdf = pdfplumber.open(self.pdf_path)
        return self

    def close(self):
        """关闭 PDF 文件"""
        if self._pdf:
            self._pdf.close()
            self._pdf = None

    @property
    def page_count(self) -> int:
        """PDF 总页数"""
        return len(self._pdf.pages) if self._pdf else 0

    # ── 目录(TOC)解析 ──

    # 中文数字映射
    _CN_NUM = {
        '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
        '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
        '十一': 11, '十二': 12, '十三': 13, '十四': 14, '十五': 15,
    }

    # 目录条目正则（4种常见格式）
    _TOC_RE_A = re.compile(
        r'第([一二三四五六七八九十百]+)(?:[章节部]|部分)\s+(.+?)[\s.…·—]{3,}\s*(\d{1,3})\s*$'
    )
    _TOC_RE_B = re.compile(
        r'([一二三四五六七八九十]+)、\s*(.+?)[\s.…·—]{3,}\s*(\d{1,3})\s*$'
    )
    _TOC_RE_C = re.compile(
        r'^(\d{1,3})\s+第([一二三四五六七八九十百]+)(?:[章节部]|部分)\s+(.+)$'
    )
    # 格式D: "33 管理层讨论与分析" — 页码在前，无章节号（紫金矿业等AH股年报格式）
    _TOC_RE_D = re.compile(
        r'^(\d{1,3})\s+([一-鿿][一-鿿\w、（）()]+?)\s*$'
    )
    # 排除模式（备查文件等干扰项）
    _TOC_SKIP = re.compile(r'备查文件')

    def locate_chapter_pages(self, max_toc_pages: int = 10,
                             toc_patterns: Optional[list[re.Pattern]] = None,
                             skip_patterns: Optional[list[re.Pattern]] = None,
                             ) -> dict[str, tuple[int, int]]:
        """解析 PDF 目录页，定位各章节的页码范围

        Args:
            max_toc_pages: 最大扫描页数
            toc_patterns: 自定义目录正则列表，None 使用内置默认
            skip_patterns: 自定义排除正则列表，None 使用内置默认

        Returns:
            {章节名: (起始页, 结束页)}，页码为 0-based
        """
        if not self._pdf:
            raise RuntimeError("PDF未打开，请先调用 open()")

        toc_re_list = toc_patterns or [self._TOC_RE_A, self._TOC_RE_B, self._TOC_RE_C, self._TOC_RE_D]
        skip_re_list = skip_patterns or [self._TOC_SKIP]

        # Step 1: 定位目录页
        toc_pages = self._find_toc_pages(max_toc_pages, skip_re_list)
        if not toc_pages:
            logger.info("未找到目录页")
            return {}

        # Step 2: 提取目录文本
        toc_text = self._extract_toc_text(toc_pages, max_toc_pages, skip_re_list)
        if not toc_text:
            logger.info("目录页无有效文本")
            return {}

        # Step 3: 解析目录条目
        entries = self._parse_toc_entries(toc_text, toc_re_list, skip_re_list)
        if not entries:
            logger.info("目录中未解析到章节条目")
            return {}

        # Step 4: 计算页码范围
        page_offset = self._detect_page_offset(entries, toc_pages)
        chapters = self._compute_chapter_ranges(entries, self.page_count, page_offset)

        logger.info("TOC解析: 找到%d个章节", len(chapters))
        for name, (start, end) in chapters.items():
            logger.debug("  %s: 第%d页~第%d页", name, start, end)

        return chapters

    def find_chapter(self, chapter_key: str,
                     chapters: dict[str, tuple[int, int]] | None = None,
                     keyword_map: Optional[dict[str, list[str]]] = None,
                     ) -> tuple[int, int] | None:
        """按关键词模糊查找章节页码范围

        Args:
            chapter_key: 章节关键词
            chapters: 已解析的章节 dict，None 则自动调用 locate_chapter_pages()
            keyword_map: 自定义关键词映射，None 使用内置默认

        Returns:
            (起始页, 结束页) 或 None
        """
        if chapters is None:
            chapters = self.locate_chapter_pages()

        # 1. 精确匹配
        if chapter_key in chapters:
            return chapters[chapter_key]

        # 2. 关键词映射模糊匹配
        _default_keyword_map = {
            '管理层讨论与分析': ['管理层讨论', '管理层讨论与分析', '经营情况讨论', '经营情况分析'],
            '风险因素': ['风险', '风险因素', '可能面临的风险'],
            '公司治理': ['公司治理'],
            '重要事项': ['重要事项'],
            '财务报告': ['财务报告', '财务报表', '财务会计报告', '审计报告'],
            '环境和社会责任': ['环境', '社会责任', 'ESG', '环境和社会责任'],
        }
        kw_map = keyword_map or _default_keyword_map
        keywords = kw_map.get(chapter_key, [chapter_key])
        for kw in keywords:
            for ch_name, page_range in chapters.items():
                if kw in ch_name:
                    return page_range

        return None

    # ── TOC 内部方法 ──

    def _find_toc_pages(self, max_pages: int,
                        skip_re_list: list[re.Pattern]) -> list[int]:
        """定位目录页"""
        toc_pages = []
        for i in range(min(max_pages, self.page_count)):
            text = self._pdf.pages[i].extract_text() or ''
            if '目录' not in text and '目 录' not in text:
                continue
            chapter_count = (
                len(re.findall(r'第[一二三四五六七八九十百]+[章节部]', text))
                + len(re.findall(r'第[一二三四五六七八九十百]+部分', text))
                + len(re.findall(r'[一二三四五六七八九十]+、', text))
            )
            # 也识别 "33 管理层讨论与分析" 格式（页码+标题，无章节号前缀）
            format_d_count = len(re.findall(r'^\d{1,3}\s+[一-鿿]', text, re.MULTILINE))
            chapter_count += format_d_count
            if chapter_count < 2:
                if any(skip_re.search(text) for skip_re in skip_re_list):
                    continue
                continue
            toc_pages.append(i)
        return toc_pages

    def _extract_toc_text(self, toc_pages: list[int], max_pages: int,
                           skip_re_list: list[re.Pattern]) -> str:
        """提取目录文本，合并跨页目录"""
        start_page = toc_pages[0]
        lines = []

        for i in range(start_page, min(start_page + 5, max_pages, self.page_count)):
            text = self._pdf.pages[i].extract_text() or ''

            if any(skip_re.search(text) for skip_re in skip_re_list) and i > start_page:
                break

            if i > start_page:
                chapter_count = (
                    len(re.findall(r'第[一二三四五六七八九十百]+[章节部]', text))
                    + len(re.findall(r'第[一二三四五六七八九十百]+部分', text))
                    + len(re.findall(r'[一二三四五六七八九十]+、', text))
                    + len(re.findall(r'^\d{1,3}\s+[一-鿿]', text, re.MULTILINE))
                )
                if chapter_count == 0:
                    break

            lines.append(text)

        return '\n'.join(lines)

    def _parse_toc_entries(self, toc_text: str,
                            toc_re_list: list[re.Pattern],
                            skip_re_list: list[re.Pattern]) -> list[tuple[str, int]]:
        """解析目录文本，提取章节条目"""
        entries = []
        seen_titles = set()

        for line in toc_text.split('\n'):
            line = line.strip()
            if not line or len(line) < 4:
                continue
            if any(skip_re.search(line) for skip_re in skip_re_list):
                continue

            title = None
            page = None

            # 按顺序尝试每个正则（与原逻辑一致）
            # 格式A: "第三节 管理层讨论与分析 ... 11"
            if len(toc_re_list) > 0:
                m = toc_re_list[0].match(line)
                if m:
                    title = m.group(2).strip()
                    page = int(m.group(3))

            # 格式B: "三、管理层讨论与分析………… 13"
            if not title and len(toc_re_list) > 1:
                m = toc_re_list[1].match(line)
                if m:
                    title = m.group(2).strip()
                    page = int(m.group(3))

            # 格式C: "18 第三章 管理层讨论与分析"
            if not title and len(toc_re_list) > 2:
                m = toc_re_list[2].match(line)
                if m:
                    page = int(m.group(1))
                    title = m.group(3).strip()

            # 格式D: "33 管理层讨论与分析" — 页码在前，无章节号
            if not title and len(toc_re_list) > 3:
                m = toc_re_list[3].match(line)
                if m:
                    page = int(m.group(1))
                    title = m.group(2).strip()

            if title and page:
                title = re.sub(r'\s*\d+\s*$', '', title).strip()
                title = re.sub(r'\s*/\s*\d+', '', title).strip()
                if len(title) >= 2 and title not in seen_titles:
                    seen_titles.add(title)
                    entries.append((title, page))

        entries.sort(key=lambda x: x[1])
        return entries

    def _detect_page_offset(self, entries: list[tuple[str, int]],
                            toc_pages: list[int] | None = None) -> int:
        """自动检测 TOC 页码与 PDF 物理页码的偏移量"""
        if not entries:
            return 0

        toc_end = max(toc_pages) + 1 if toc_pages else 5

        for title, toc_page in entries[:5]:
            search_text = title[:4]
            if len(search_text) < 2:
                continue

            expected_physical = toc_page - 1
            search_start = max(toc_end, expected_physical - 2)
            search_end = min(self.page_count, expected_physical + 30)

            for i in range(search_start, search_end):
                page_text = self._pdf.pages[i].extract_text() or ''
                if search_text in page_text:
                    offset = i - toc_page + 1
                    if offset != 0:
                        logger.debug("页码偏移检测: '%s' TOC=%d, 实际=%d, 偏移=%d",
                                     title, toc_page, i, offset)
                    return offset

        return 0

    @staticmethod
    def _compute_chapter_ranges(entries: list[tuple[str, int]],
                                 total_pages: int = 0,
                                 page_offset: int = 0) -> dict[str, tuple[int, int]]:
        """根据目录条目计算每个章节的页码范围"""
        if not entries:
            return {}

        chapters = {}
        for i, (title, page_1based) in enumerate(entries):
            start = page_1based - 1 + page_offset
            if i + 1 < len(entries):
                end = entries[i + 1][1] - 2 + page_offset
            else:
                end = total_pages - 1 if total_pages > 0 else start
            if end < start:
                end = start
            start = max(0, min(start, total_pages - 1)) if total_pages > 0 else start
            end = max(0, min(end, total_pages - 1)) if total_pages > 0 else end
            chapters[title] = (start, end)

        return chapters

    # ── 页面搜索 ──

    def find_pages_by_keywords(self, keywords: list[str],
                                start_page: int = 0,
                                end_page: Optional[int] = None,
                                match_all: bool = True) -> list[int]:
        """搜索包含指定关键词的页面

        Args:
            keywords: 关键词列表
            start_page: 起始页码（0-based）
            end_page: 结束页码
            match_all: True=所有关键词都出现(AND), False=任一关键词出现(OR)
        """
        if not self._pdf:
            raise RuntimeError("PDF未打开，请先调用 open()")

        end = end_page or self.page_count
        matched = []

        for i in range(start_page, min(end, self.page_count)):
            text = self._pdf.pages[i].extract_text() or ""
            if match_all:
                if all(kw in text for kw in keywords):
                    matched.append(i)
            else:
                if any(kw in text for kw in keywords):
                    matched.append(i)

        return matched

    def find_pages_by_title(self, title: str,
                             start_page: int = 0,
                             end_page: Optional[int] = None) -> list[int]:
        """按标题搜索页面"""
        return self.find_pages_by_keywords([title], start_page, end_page, match_all=True)

    def find_pages_by_keywords_fast(self, keywords: list[str],
                                     start_ratio: Optional[float] = None,
                                     match_all: bool = True) -> list[int]:
        """快速搜索页面（从 PDF 中间开始搜索）"""
        if start_ratio is None:
            start_ratio = PDFExtractionConfig.get_threshold('search_start_ratio', 0.3)
        start = int(self.page_count * start_ratio)
        return self.find_pages_by_keywords(keywords, start_page=start, match_all=match_all)

    # ── 表格提取（委托到子模块） ──

    def extract_tables(self, pages: list[int],
                       table_settings: Optional[dict] = None) -> dict[int, list[pd.DataFrame]]:
        """从指定页面提取表格（基础方法，不合并跨页）"""
        return PlumberTableExtractor(self._pdf, self.page_count).extract_tables(pages, table_settings)

    def extract_tables_merged(self, pages: list[int],
                              table_settings: Optional[dict] = None) -> list[pd.DataFrame]:
        """提取表格并自动合并跨页表格"""
        return PlumberTableExtractor(self._pdf, self.page_count).extract_tables_merged(pages, table_settings)

    def extract_tables_smart(self, pages: list[int],
                             table_settings: Optional[dict] = None) -> list[pd.DataFrame]:
        """智能提取表格（自动选择最佳提取策略）"""
        extractor = PlumberTableExtractor(self._pdf, self.page_count)
        pages = sorted(pages)
        candidates = []

        # 策略1：线条策略
        result = extractor.extract_tables_merged(pages, table_settings)
        if result and check_quality(result):
            max_cols = max(len(df.columns) for df in result)
            candidates.append(('lines', result, max_cols))

        # 策略2：文本策略
        text_settings = {"vertical_strategy": "text", "horizontal_strategy": "text"}
        result = extractor.extract_tables_merged(pages, text_settings)
        if result and check_quality(result):
            max_cols = max(len(df.columns) for df in result)
            candidates.append(('text', result, max_cols))

        # 策略3：混合策略
        mixed_settings = {"vertical_strategy": "lines", "horizontal_strategy": "text"}
        result = extractor.extract_tables_merged(pages, mixed_settings)
        if result and check_quality(result):
            max_cols = max(len(df.columns) for df in result)
            candidates.append(('mixed', result, max_cols))

        # 策略4：word坐标法
        word_result = self.extract_tables_by_words(pages)
        if word_result and check_quality(word_result):
            max_cols = max(len(df.columns) for df in word_result)
            candidates.append(('word_coord', word_result, max_cols))

        if not candidates:
            if result:
                return result
            return word_result if word_result else []

        best = max(candidates, key=lambda x: x[2])
        return best[1]

    def extract_tables_by_words(self, pages: list[int],
                                 col_thresholds: Optional[list[float]] = None) -> list[pd.DataFrame]:
        """使用 word 坐标法从指定页面提取表格"""
        return WordCoordTableExtractor(self._pdf, self.page_count).extract_tables_by_words(pages, col_thresholds)

    def extract_by_keywords(self, keywords: list[str],
                            table_settings: Optional[dict] = None,
                            start_ratio: Optional[float] = None,
                            match_all: bool = True) -> list[pd.DataFrame]:
        """按关键词搜索并提取表格"""
        if start_ratio is None:
            start_ratio = PDFExtractionConfig.get_threshold('search_start_ratio', 0.3)
        pages = self.find_pages_by_keywords_fast(keywords, start_ratio, match_all)
        if not pages:
            logger.info("未找到包含关键词 %s 的页面", keywords)
            return []

        logger.info("在 %d 个页面找到关键词 %s", len(pages), keywords)
        return self.extract_tables_smart(pages, table_settings)

    # ── 导出 ──

    def to_excel(self, tables: list[pd.DataFrame], output_path: str,
                 sheet_prefix: str = "表格") -> None:
        """将提取的表格保存为 Excel"""
        PlumberTableExtractor(self._pdf, self.page_count).to_excel(tables, output_path, sheet_prefix)
