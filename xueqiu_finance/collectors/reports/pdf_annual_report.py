"""年报 PDF 提取器

在通用 PdfExtractor 基础上添加年报特化逻辑：
- 财务报表智能定位（排除审计报告、会计政策章节）
- 财务报表提取（word 坐标法优先 + 续表扩展）
- 主营业务表格提取
"""

import re
import logging
from typing import ClassVar, Optional

import pandas as pd

from xueqiu_finance.config.pdf_config import PDFExtractionConfig
from .pdf_extractor_base import PdfExtractor
from .pdf_table_plumber import (
    PlumberTableExtractor,
    check_quality,
)

logger = logging.getLogger(__name__)


class AnnualReportExtractor(PdfExtractor):
    """年报 PDF 提取器

    继承通用 PdfExtractor，添加年报特化逻辑：
    - 财务报表定位：排除审计报告、会计政策页面
    - 财务报表提取：word 坐标法优先 + 续表扩展
    - 主营业务表格提取

    通用能力（TOC 解析、页面搜索、表格提取）继承自 PdfExtractor。
    """

    # 年报关键业务章节关键词映射
    CHAPTER_KEYWORDS: ClassVar[dict[str, list[str]]] = {
        '管理层讨论与分析': ['管理层讨论', '管理层讨论与分析', '经营情况讨论', '经营情况分析'],
        '风险因素': ['风险', '风险因素', '可能面临的风险'],
        '公司治理': ['公司治理'],
        '重要事项': ['重要事项'],
        '财务报告': ['财务报告', '财务报表', '财务会计报告', '审计报告'],
        '环境和社会责任': ['环境', '社会责任', 'ESG', '环境和社会责任'],
    }

    # 审计报告关键词
    AUDIT_KEYWORDS = ['审计报告', '我们审计了', '注册会计师', '审计意见']

    # 会计政策关键词
    POLICY_KEYWORDS = ['会计政策', '会计估计', '重要会计', '执行上述',
                       '对.*的影响如下', '变更前', '变更后',
                       '追溯调整', '前期差错']

    # 报表核心项目
    STATEMENT_CORE_ITEMS: ClassVar[dict[str, list[str]]] = {
        '合并资产负债表': ['货币资金', '资产总计', '负债合计',
                          '存货', '应收', '固定资产'],
        '合并利润表': ['营业收入', '营业成本', '净利润',
                       '营业利润', '利润总额', '所得税'],
        '合并现金流量表': ['经营活动', '投资活动', '筹资活动',
                           '现金及现金等价物', '现金流量'],
        '母公司资产负债表': ['货币资金', '资产总计', '负债合计'],
        '母公司利润表': ['营业收入', '净利润', '营业利润'],
        '母公司现金流量表': ['经营活动', '投资活动', '筹资活动'],
    }

    # 政策页面核心项目（排除更严格）
    POLICY_CORE_ITEMS: ClassVar[dict[str, list[str]]] = {
        '合并资产负债表': ['资产总计', '负债合计', '所有者权益合计',
                          '股东权益合计', '资产减值损失'],
        '合并利润表': ['营业利润', '利润总额', '净利润',
                       '综合收益总额', '基本每股收益'],
        '合并现金流量表': ['现金及现金等价物', '汇率变动影响',
                           '期初现金', '期末现金'],
        '母公司资产负债表': ['资产总计', '负债合计'],
        '母公司利润表': ['营业利润', '净利润'],
        '母公司现金流量表': ['现金及现金等价物', '期初现金'],
    }

    def find_chapter(self, chapter_key: str,
                     chapters: dict[str, tuple[int, int]] | None = None,
                     keyword_map: Optional[dict[str, list[str]]] = None,
                     ) -> tuple[int, int] | None:
        """按关键词模糊查找章节页码范围（使用年报默认关键词映射）"""
        return super().find_chapter(chapter_key, chapters,
                                    keyword_map=keyword_map or self.CHAPTER_KEYWORDS)

    # ── 财务报表定位（年报特化） ──

    def find_table_pages(self, keywords: list[str],
                         start_page: int = 0,
                         end_page: Optional[int] = None,
                         match_all: bool = True) -> list[int]:
        """搜索包含指定关键词的页面（向后兼容别名）"""
        return self.find_pages_by_keywords(keywords, start_page, end_page, match_all)

    def find_table_pages_fast(self, keywords: list[str],
                              start_ratio: Optional[float] = None,
                              match_all: bool = True) -> list[int]:
        """快速搜索表格页（向后兼容别名）"""
        return self.find_pages_by_keywords_fast(keywords, start_ratio, match_all)

    def find_statement_pages(self, statement_type: str,
                              start_page: int = 0,
                              end_page: Optional[int] = None,
                              max_continuation: int = 5) -> list[int]:
        """智能搜索财务报表页面

        改进：
        1. 数据验证：候选页面必须包含表头关键词
        2. 排除审计报告
        3. 排除会计政策章节
        4. 核心项目验证
        5. 续表扩展
        """
        if not self._pdf:
            raise RuntimeError("PDF未打开，请先调用 open()")

        end = end_page or self.page_count

        # Step 1: 搜索包含标题的候选页面
        candidates = self.find_pages_by_keywords([statement_type], start_page, end, match_all=True)

        if not candidates:
            return []

        # Step 2: 数据验证 — 排除非报表页面
        valid_pages = []
        for page_num in candidates:
            if page_num >= self.page_count:
                continue
            if self._validate_statement_page(page_num, statement_type):
                valid_pages.append(page_num)

        if not valid_pages:
            valid_pages = [p for p in candidates
                           if not self._is_policy_page(p, statement_type)]
            if not valid_pages:
                valid_pages = candidates

        # Step 3: 续表扩展
        last_page = valid_pages[-1]
        continuation_pages = []
        short_title = statement_type.replace('合并', '').replace('母公司', '')

        for offset in range(1, max_continuation + 1):
            next_page = last_page + offset
            if next_page >= end or next_page >= self.page_count:
                break

            text = self._pdf.pages[next_page].extract_text() or ''

            is_continuation = bool(re.search(r'续[表）)]|（续）|\(续\)', text))
            has_similar_title = short_title in text
            has_data = '项目' in text or len(re.findall(r'[\d,]+\.\d{2}', text)) >= 3

            # 利润表续页特征
            profit_continuation_items = [
                '其他综合收益', '综合收益总额', '每股收益',
                '稀释每股收益', '基本每股收益',
                '其他权益工具', '外币报表折算',
            ]
            is_profit_continuation = (
                '利润表' in statement_type
                and any(kw in text for kw in profit_continuation_items)
                and has_data
            )

            # 遇到其他报表标题 → 停止
            other_statements = ['合并利润表', '合并资产负债表', '合并现金流量表',
                                '母公司利润表', '母公司资产负债表', '母公司现金流量表',
                                '所有者权益变动表', '股东权益变动表']
            is_other_statement = any(kw in text for kw in other_statements
                                     if kw != statement_type)

            if self._is_policy_page(next_page, statement_type):
                break

            if is_other_statement:
                if has_data and not self._is_policy_page(next_page, statement_type):
                    continuation_pages.append(next_page)
                break

            if (is_continuation or is_profit_continuation
                    or (has_similar_title and has_data) or has_data):
                continuation_pages.append(next_page)
                last_page = next_page
            elif not has_data:
                break

        result = valid_pages + continuation_pages
        if continuation_pages:
            logger.debug("续表扩展: %s 页面 %s → %s",
                         statement_type, valid_pages, result)

        return result

    def _validate_statement_page(self, page_num: int, statement_type: str) -> bool:
        """验证页面是否是真正的财务报表页面"""
        if page_num >= self.page_count:
            return False

        text = self._pdf.pages[page_num].extract_text() or ''

        # 排除审计报告
        if any(kw in text for kw in self.AUDIT_KEYWORDS):
            logger.debug("排除审计报告页面: %d", page_num)
            return False

        # 排除会计政策
        if self._is_policy_page(page_num, statement_type):
            return False

        # 检查表头特征
        header_kw = ['项目', '附注']
        has_header = any(kw in text for kw in header_kw)

        # 检查数值数据
        amount_patterns = [r'[\d,]+\.\d{2}', r'[\d,]{6,}']
        amount_count = sum(len(re.findall(p, text)) for p in amount_patterns)
        has_amount = amount_count >= 5

        # 检查核心项目
        items = self.STATEMENT_CORE_ITEMS.get(statement_type, [])
        has_core = any(kw in text for kw in items) if items else True

        is_valid = has_amount and (has_header or has_core)

        if not is_valid:
            logger.debug("排除无效报表页面: %d (表头=%s, 数据=%d, 核心=%s)",
                         page_num, has_header, amount_count, has_core)

        return is_valid

    def _is_policy_page(self, page_num: int, statement_type: str) -> bool:
        """判断页面是否是会计政策/会计估计章节"""
        if page_num >= self.page_count:
            return False

        text = self._pdf.pages[page_num].extract_text() or ''

        is_policy = any(kw in text for kw in self.POLICY_KEYWORDS)
        is_adjustment = ('调整前' in text and '调整后' in text
                         and '调整金额' in text)

        if not (is_policy or is_adjustment):
            return False

        # 如果同时有核心项目，可能是真正的报表页面
        core_items = self.POLICY_CORE_ITEMS.get(statement_type, [])
        has_core = any(kw in text for kw in core_items) if core_items else False

        if has_core:
            return False

        logger.debug("排除会计政策页面: %d (类型=%s)", page_num, statement_type)
        return True

    # ── 财务报表提取（年报特化） ──

    def extract_financial_statement(self, statement_type: str,
                                     years: Optional[list[int]] = None) -> Optional[pd.DataFrame]:
        """提取财务报表

        优先使用 word 坐标法（不依赖边框线），回退到传统策略。
        """
        pages = self.find_statement_pages(statement_type)
        if not pages:
            logger.warning("未找到报表: %s", statement_type)
            return None

        wc = PDFExtractionConfig.get_word_coord_config()
        min_cols = wc.get('min_cols_financial', 4)

        # 策略1: word 坐标法
        word_tables = self.extract_tables_by_words(pages)
        if word_tables:
            valid_tables = [df for df in word_tables if len(df.columns) >= min_cols]
            if valid_tables:
                best = max(valid_tables, key=lambda df: len(df))
                logger.info("word坐标法提取%s成功: %d列%d行",
                            statement_type, len(best.columns), len(best))
                return best

            relaxed_tables = [df for df in word_tables if len(df.columns) >= 3]
            if relaxed_tables:
                best = max(relaxed_tables, key=lambda df: len(df))
                logger.info("word坐标法提取%s成功(放宽阈值): %d列%d行",
                            statement_type, len(best.columns), len(best))
                return best

        # 策略2: 传统 pdfplumber 多策略
        extractor = PlumberTableExtractor(self._pdf, self.page_count)
        all_tables = []
        for page_num in pages:
            page = self._pdf.pages[page_num]

            strategies = [
                extractor.detect_columns_from_lines(page),
                {"vertical_strategy": "text", "horizontal_strategy": "text"},
                {},
            ]

            for settings in strategies:
                if settings is None:
                    continue
                try:
                    tables = page.extract_tables(table_settings=settings)
                    from .pdf_table_plumber import table_to_dataframe, process_header
                    for table in tables:
                        df = table_to_dataframe(table)
                        if df is not None and len(df) >= 3:
                            text = ' '.join(str(v) for v in df.iloc[0])
                            if any(kw in text for kw in ['项目', '营业收入', '资产', '现金']):
                                df = process_header(df)
                                all_tables.append((page_num, df))
                                break
                except Exception as e:
                    logger.debug("策略 %s 失败: %s", settings, e)
                    continue

        if not all_tables:
            if word_tables:
                best_word = max(word_tables, key=lambda df: len(df.columns))
                return best_word
            return None

        # 合并跨页表格
        from .pdf_table_plumber import merge_cross_page_tables
        merged = merge_cross_page_tables(all_tables)
        result = merged[0] if merged else None

        # 检查列数，回退 word 坐标法
        if result is not None and len(result.columns) < min_cols and word_tables:
            word_best = max(word_tables, key=lambda df: len(df.columns))
            if len(word_best.columns) > len(result.columns):
                logger.info("传统策略列数不足(%d)，回退word坐标法(%d列)",
                            len(result.columns), len(word_best.columns))
                return word_best

        return result

    def extract_main_business_tables(self) -> list[pd.DataFrame]:
        """提取主营业务相关表格（分行业/分品种/分地区/分销售模式）"""
        pages = self.find_pages_by_keywords(['主营业务'], match_all=False)
        if not pages:
            return []

        all_tables = []
        for page_num in pages:
            page_tables = self.extract_tables([page_num])
            if page_num in page_tables:
                all_tables.extend(page_tables[page_num])

        return all_tables
