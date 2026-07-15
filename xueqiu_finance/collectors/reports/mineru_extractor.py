"""
MinerU提取器 — 封装MinerU Agent API，支持分批提取和本地缓存

MinerU Agent API提供高质量的PDF解析能力，特别适合：
- 复杂排版表格（合并单元格、跨页表格）
- 图文混排章节（管理层讨论、风险因素等）
- pdfplumber提取效果不佳时的回退方案

API限制: ≤20页/次, ≤10MB, 无需Token
MinerU API页码约定: 1-based（第1页=1），与PDF目录页码一致

用法:
    extractor = MinerUExtractor()

    # 提取指定页范围（1-based，与MinerU API一致）
    md = extractor.extract_pages("report.pdf", "1-20")

    # 提取命名章节（0-based页码，与AnnualReportExtractor.locate_chapter_pages一致）
    # AnnualReportExtractor返回0-based，可直接传入无需转换
    with AnnualReportExtractor(pdf_path) as are:
        chapters = are.locate_chapter_pages()
        start, end = chapters["管理层讨论与分析"]  # 0-based
    md = extractor.extract_chapter(pdf_path, "管理层讨论与分析", start, end)

    # 解析表格
    tables = extractor.parse_tables(md)

    # 提取并分析（一步到位）
    result = extractor.extract_and_analyze("report.pdf", "1-20")
"""

import hashlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field, asdict
from typing import Optional

try:
    import requests
except ImportError:
    requests = None  # type: ignore

from xueqiu_finance.config.pdf_config import PDFExtractionConfig

logger = logging.getLogger(__name__)

# ============================================================
# 本地路径默认值（不属于引擎配置，不从YAML读取）
# ============================================================
DEFAULT_CACHE_DIR = "data/intermediate/mineru_cache"


# ============================================================
# 数据结构
# ============================================================
@dataclass
class TableInfo:
    """表格信息"""
    index: int                  # 表格序号
    rows: int                   # 行数
    cols: int                   # 列数
    header: list[str]           # 表头单元格
    data: list[list[str]]       # 数据行（二维列表）
    table_type: str = ""        # 类型: YAML分类规则定义的中文类型名，未匹配为'其他'

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ExtractResult:
    """提取结果"""
    pdf_path: str
    page_range: str
    chapter: str = ""
    char_count: int = 0
    table_count: int = 0
    tables: list[dict] = field(default_factory=list)
    heading_count: int = 0
    headings: list[dict] = field(default_factory=list)
    markdown: str = ""
    cache_path: str = ""
    elapsed_seconds: float = 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("markdown")  # 太大，不包含在dict中
        return d


# ============================================================
# MinerU提取器
# ============================================================
class MinerUExtractor:
    """MinerU Agent API提取器

    封装MinerU Agent API的submit/poll/download模式，
    支持分批处理、本地缓存、表格解析。

    Attributes:
        cache_dir: 缓存目录路径
        use_cache: 是否使用缓存
    """

    def __init__(
        self,
        cache_dir: str = None,
        use_cache: bool = True,
    ):
        if requests is None:
            raise ImportError(
                "MinerUExtractor需要requests库，请安装: pip install requests"
            )
        self.cache_dir = cache_dir or DEFAULT_CACHE_DIR
        self.use_cache = use_cache

    @classmethod
    def _cfg(cls) -> dict:
        """获取MinerU引擎配置（从PDFExtractionConfig读取，利用Config自身缓存）"""
        return PDFExtractionConfig.get_engine_config('mineru')

    # ----------------------------------------------------------
    # 核心提取方法
    # ----------------------------------------------------------
    def extract_pages(
        self,
        pdf_path: str,
        page_range: str,
    ) -> Optional[str]:
        """从PDF提取指定页范围的Markdown内容

        注意: page_range使用1-based页码（第1页=1），与MinerU API约定一致。
        如需从AnnualReportExtractor的0-based页码转换，请使用extract_chapter()。

        Args:
            pdf_path: PDF文件路径
            page_range: 页范围（1-based），如 "1-20"

        Returns:
            Markdown字符串，失败返回None
        """
        # 检查文件
        if not os.path.exists(pdf_path):
            logger.error("PDF文件不存在: %s", pdf_path)
            return None

        file_size = os.path.getsize(pdf_path)
        max_size_mb = self._cfg().get('max_file_size_mb', 10)
        if file_size > max_size_mb * 1024 * 1024:
            logger.error(
                "文件超过%dMB限制 (%.1fMB): %s",
                max_size_mb, file_size / 1024 / 1024, pdf_path
            )
            return None

        # 缓存检查
        cache_path = self._get_cache_path(pdf_path, page_range)
        if self.use_cache and os.path.exists(cache_path):
            try:
                with open(cache_path, "r", encoding="utf-8") as f:
                    content = f.read()
                logger.info("使用缓存: %s", cache_path)
                return content
            except (OSError, UnicodeDecodeError) as e:
                logger.warning("缓存读取失败，重新提取: %s", e)

        # API调用
        md_content = self._call_api(pdf_path, page_range)
        if md_content is None:
            return None

        # 保存缓存
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            f.write(md_content)
        logger.info("提取完成: %d字符 → %s", len(md_content), cache_path)

        return md_content

    def extract_chapter(
        self,
        pdf_path: str,
        chapter_name: str,
        start_page: int,
        end_page: int,
    ) -> Optional[str]:
        """提取命名章节（自动分批）

        页码使用0-based（与AnnualReportExtractor.locate_chapter_pages一致），
        内部自动转换为1-based传递给MinerU API。

        Args:
            pdf_path: PDF文件路径
            chapter_name: 章节名称（用于缓存标识和日志）
            start_page: 起始页（0-based，与AnnualReportExtractor一致）
            end_page: 结束页（0-based，inclusive）

        Returns:
            Markdown字符串，失败返回None

        示例:
            with AnnualReportExtractor(pdf_path) as ext:
                chapters = ext.locate_chapter_pages()
                start, end = chapters["管理层讨论与分析"]  # 0-based
            md = extractor.extract_chapter(pdf_path, "管理层讨论与分析", start, end)
        """
        # 0-based → 1-based（MinerU API使用1-based页码）
        start_1based = start_page + 1
        end_1based = end_page + 1
        logger.info(
            "提取章节 '%s': 页%d-%d (0-based) → %d-%d (1-based)",
            chapter_name, start_page, end_page, start_1based, end_1based,
        )

        # 分批处理
        batches = self._split_page_range(start_1based, end_1based)
        if len(batches) == 1:
            page_range = f"{start_1based}-{end_1based}"
            return self.extract_pages(pdf_path, page_range)

        # 多批次合并
        all_md = []
        for s, e in batches:
            page_range = f"{s}-{e}"
            logger.info("  批次: 页%s", page_range)
            md = self.extract_pages(pdf_path, page_range)
            if md:
                all_md.append(md)
            else:
                logger.warning("  页%s提取失败，跳过", page_range)

        return "\n\n".join(all_md) if all_md else None

    # ----------------------------------------------------------
    # 分析方法
    # ----------------------------------------------------------
    def parse_tables(self, md_content: str) -> list[TableInfo]:
        """从Markdown内容中解析所有表格

        Args:
            md_content: MinerU输出的Markdown内容

        Returns:
            TableInfo列表
        """
        html_tables = re.findall(r"<table>.*?</table>", md_content, re.DOTALL)
        tables = []
        for i, html in enumerate(html_tables):
            table = self._parse_html_table(html)
            table.index = i + 1
            tables.append(table)
        return tables

    def parse_headings(self, md_content: str) -> list[dict]:
        """从Markdown内容中提取标题结构

        Args:
            md_content: MinerU输出的Markdown内容

        Returns:
            [{"level": int, "title": str}, ...]
        """
        headings = []
        for line in md_content.split("\n"):
            if line.startswith("#"):
                level = len(line.split(" ")[0])
                title = line.lstrip("#").strip()
                if title:
                    headings.append({"level": level, "title": title})
        return headings

    def extract_and_analyze(
        self,
        pdf_path: str,
        page_range: str,
        chapter: str = "",
    ) -> ExtractResult:
        """提取并分析PDF内容（一步到位）

        Args:
            pdf_path: PDF文件路径
            page_range: 页范围
            chapter: 章节名称（可选）

        Returns:
            ExtractResult对象
        """
        start_time = time.time()

        md_content = self.extract_pages(pdf_path, page_range)
        if not md_content:
            return ExtractResult(
                pdf_path=pdf_path, page_range=page_range, chapter=chapter
            )

        tables = self.parse_tables(md_content)
        headings = self.parse_headings(md_content)

        return ExtractResult(
            pdf_path=pdf_path,
            page_range=page_range,
            chapter=chapter,
            char_count=len(md_content),
            table_count=len(tables),
            tables=[t.to_dict() for t in tables],
            heading_count=len(headings),
            headings=headings,
            markdown=md_content,
            elapsed_seconds=round(time.time() - start_time, 1),
        )

    # ----------------------------------------------------------
    # 内部方法
    # ----------------------------------------------------------
    def _get_cache_path(self, pdf_path: str, page_range: str) -> str:
        """计算缓存路径"""
        file_hash = self._compute_file_hash(pdf_path)
        return os.path.join(self.cache_dir, f"{file_hash}_p{page_range}.md")

    @staticmethod
    def _compute_file_hash(pdf_path: str) -> str:
        """计算PDF文件MD5哈希（前12位）"""
        h = hashlib.md5()
        with open(pdf_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()[:12]

    @classmethod
    def _split_page_range(cls, start: int, end: int) -> list[tuple[int, int]]:
        """将大页范围分批"""
        max_pages = cls._cfg().get('max_pages_per_batch', 20)
        batches = []
        s = start
        while s <= end:
            e = min(s + max_pages - 1, end)
            batches.append((s, e))
            s = e + 1
        return batches

    def _call_api(self, pdf_path: str, page_range: str) -> Optional[str]:
        """调用MinerU Agent API完整流程"""
        file_name = os.path.basename(pdf_path)
        logger.info("提交MinerU任务: %s 页%s", file_name, page_range)

        # Step 1: 提交任务
        task_info = self._submit_task(page_range, file_name)
        if not task_info or task_info.get("code") != 0:
            logger.error("提交失败: %s", task_info)
            return None

        task_id = task_info["data"]["task_id"]
        file_url = task_info["data"]["file_url"]
        logger.info("Task ID: %s", task_id)

        # Step 2: 上传PDF
        if not self._upload_pdf(file_url, pdf_path):
            return None

        # Step 3: 轮询结果
        result = self._poll_result(task_id)
        if not result:
            return None

        # Step 3.5: 检查提取状态
        state = result.get("data", {}).get("state", "unknown")
        if state != "done":
            err_msg = result.get("data", {}).get("err_msg", "unknown")
            logger.error("提取未完成: state=%s, err=%s", state, err_msg)
            return None

        # Step 4: 下载Markdown
        return self._download_markdown(result)

    @classmethod
    def _submit_task(cls, page_range: str, file_name: str) -> Optional[dict]:
        """提交Agent API解析任务

        注意: page_range使用1-based页码（已验证MinerU API约定为1-based）。
        """
        cfg = cls._cfg()
        api_base = cfg.get('api_base', 'https://mineru.net')
        api_version = cfg.get('api_version', 'v1')
        try:
            resp = requests.post(
                f"{api_base}/api/{api_version}/agent/parse/file",
                json={
                    "file_name": file_name,
                    "language": cfg.get('language', 'ch'),
                    "page_range": page_range,
                    "enable_table": cfg.get('enable_table', True),
                    "is_ocr": cfg.get('is_ocr', False),
                    "enable_formula": cfg.get('enable_formula', False),
                },
                headers={"Content-Type": "application/json"},
                timeout=30,
            )
            return resp.json()
        except Exception as e:
            logger.error("提交任务失败: %s", e)
            return None

    @staticmethod
    def _upload_pdf(file_url: str, pdf_path: str) -> bool:
        """上传PDF到OSS"""
        try:
            with open(pdf_path, "rb") as f:
                resp = requests.put(file_url, data=f, timeout=120)
            if resp.status_code == 200:
                return True
            logger.error("上传失败: HTTP %d", resp.status_code)
            return False
        except Exception as e:
            logger.error("上传失败: %s", e)
            return False

    @classmethod
    def _poll_result(
        cls,
        task_id: str,
    ) -> Optional[dict]:
        """轮询提取结果"""
        cfg = cls._cfg()
        api_base = cfg.get('api_base', 'https://mineru.net')
        api_version = cfg.get('api_version', 'v1')
        max_wait = cfg.get('timeout', 300)
        interval = cfg.get('poll_interval', 10)

        for i in range(max_wait // interval):
            time.sleep(interval)
            try:
                resp = requests.get(
                    f"{api_base}/api/{api_version}/agent/parse/{task_id}", timeout=30
                )
                result = resp.json()
                state = result.get("data", {}).get("state", "unknown")
                progress = result.get("data", {}).get("extract_progress", {})
                elapsed = (i + 1) * interval

                msg = f"[{elapsed}s] state={state}"
                if progress:
                    done = progress.get("extracted_pages", "?")
                    total = progress.get("total_pages", "?")
                    msg += f" 进度: {done}/{total}"
                logger.info(msg)

                if state == "done":
                    return result
                elif state == "failed":
                    err = result.get("data", {}).get("err_msg", "unknown")
                    logger.error("提取失败: %s", err)
                    return result
            except Exception as e:
                logger.warning("轮询出错: %s", e)

        logger.error("超时 (%ds)", max_wait)
        return None

    @staticmethod
    def _download_markdown(result: dict) -> Optional[str]:
        """下载Markdown内容"""
        if not result or result.get("data", {}).get("state") != "done":
            return None

        md_url = result["data"].get("markdown_url", "")
        if not md_url:
            logger.warning("无Markdown URL")
            return None

        try:
            resp = requests.get(md_url, timeout=60)
            return resp.content.decode("utf-8")
        except Exception as e:
            logger.error("下载Markdown失败: %s", e)
            return None

    # ----------------------------------------------------------
    # 表格解析内部方法
    # ----------------------------------------------------------
    @staticmethod
    def _parse_html_table(html: str) -> TableInfo:
        """解析HTML表格为结构化数据

        同时处理<td>和<th>标签（MinerU输出使用<td>，但部分PDF可能包含<th>）。
        """
        trs = re.findall(r"<tr>(.*?)</tr>", html, re.DOTALL)
        rows_data = []
        for tr in trs:
            # 同时匹配<td>和<th>标签
            cells_raw = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.DOTALL)
            cells = [c.strip().replace("\n", " ") for c in cells_raw]
            rows_data.append(cells)

        header = rows_data[0] if rows_data else []
        data = rows_data[1:] if len(rows_data) > 1 else []
        cols = max(len(row) for row in rows_data) if rows_data else 0

        # 分类
        plain_text = re.sub(r"<[^>]+>", " ", html)
        table_type = MinerUExtractor._classify_table(plain_text, header, data)

        return TableInfo(
            index=0,  # 调用者设置
            rows=len(rows_data),
            cols=cols,
            header=header,
            data=data,
            table_type=table_type,
        )

    @staticmethod
    def _classify_table(text: str, headers: list = None, rows: list = None) -> str:
        """分类表格类型（使用统一分类器）"""
        from .table_classifier import classify_table
        return classify_table(text=text, headers=headers, rows=rows)
