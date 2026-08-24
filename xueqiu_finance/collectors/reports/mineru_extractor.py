"""
MinerU提取器 — 封装MinerU精准解析API（v4）+ Agent轻量API（v1）

支持两套API，自动选择：
- **v4 精准解析API**（推荐）：需Token，≤200MB/≤200页，质量更高
- **v1 Agent轻量API**：无需Token，≤10MB/≤20页，IP限频

大PDF处理：
- v4模式：200MB以内直接提交，无需拆分
- v1模式：超过10MB自动用PyPDF2按页拆分后分批提交

MinerU API页码约定: 1-based（第1页=1），与PDF目录页码一致

Token读取优先级:
    1. PDFExtractionConfig中 engines.mineru.token
    2. 环境变量 MINERU_API_TOKEN
    3. 配置文件中指定的 token_file 路径
    4. 默认路径 ~/.mineru_token 或 E:/onedrive/附件/minerU.txt

用法:
    extractor = MinerUExtractor()

    # 提取指定页范围（1-based，与MinerU API一致）
    md = extractor.extract_pages("report.pdf", "1-20")

    # 提取命名章节（0-based页码，与PdfExtractor.locate_chapter_pages一致）
    with PdfExtractor(pdf_path) as ext:
        chapters = ext.locate_chapter_pages()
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
        token: str = None,
        api_version: str = None,
    ):
        if requests is None:
            raise ImportError(
                "MinerUExtractor需要requests库，请安装: pip install requests"
            )
        self.cache_dir = cache_dir or DEFAULT_CACHE_DIR
        self.use_cache = use_cache

        # API版本：参数 > 配置 > 自动判断（有token用v4，无token用v1）
        cfg = self._cfg()
        if api_version:
            self.api_version = api_version
        else:
            self.api_version = cfg.get('api_version', 'auto')

        # Token加载
        self.token = token or self._load_token(cfg)

        # auto模式：有token用v4，无token用v1
        if self.api_version == 'auto':
            self.api_version = 'v4' if self.token else 'v1'

        logger.info(
            "MinerUExtractor初始化: API=%s, token=%s",
            self.api_version, "已配置" if self.token else "未配置",
        )

    @classmethod
    def _cfg(cls) -> dict:
        """获取MinerU引擎配置（从PDFExtractionConfig读取，利用Config自身缓存）"""
        return PDFExtractionConfig.get_engine_config('mineru')

    @staticmethod
    def _load_token(cfg: dict) -> Optional[str]:
        """加载MinerU API Token

        优先级:
        1. 配置中的 token 字段（明文）
        2. 环境变量 MINERU_API_TOKEN
        3. 配置中的 token_file 路径
        4. 默认路径 E:/onedrive/附件/minerU.txt（Windows）
        5. 默认路径 ~/.mineru_token（跨平台）

        token文件格式: 支持纯token文本，或 "token:" 前缀的yaml风格
        """
        # 1. 配置中的明文token
        if cfg.get('token'):
            return cfg['token'].strip()

        # 2. 环境变量
        env_token = os.environ.get('MINERU_API_TOKEN', '').strip()
        if env_token:
            return env_token

        # 3. 配置中的token_file路径
        token_file = cfg.get('token_file', '')
        if not token_file:
            # 4. 默认路径（按优先级尝试）
            candidates = []
            if os.name == 'nt':  # Windows
                candidates.append(r'E:\onedrive\附件\minerU.txt')
            candidates.append(os.path.expanduser('~/.mineru_token'))

            for p in candidates:
                if os.path.exists(p):
                    token_file = p
                    break

        if token_file and os.path.exists(token_file):
            try:
                with open(token_file, 'r', encoding='utf-8') as f:
                    content = f.read().strip()
                # 解析 "token: xxx" 格式
                for line in content.split('\n'):
                    line = line.strip()
                    if line.lower().startswith('token:'):
                        token = line.split(':', 1)[1].strip()
                        if token:
                            logger.info("从文件加载token: %s", token_file)
                            return token
                    elif line and not line.startswith('#') and not line.startswith('http'):
                        # 纯token文本行
                        if len(line) > 20:  # JWT token都很长
                            logger.info("从文件加载token: %s", token_file)
                            return line
            except (OSError, UnicodeDecodeError) as e:
                logger.warning("读取token文件失败: %s", e)

        return None

    def _is_v4(self) -> bool:
        """是否使用v4精准解析API"""
        return self.api_version == 'v4'

    def _get_max_file_size_mb(self) -> int:
        """获取当前API版本的文件大小限制"""
        if self._is_v4():
            return self._cfg().get('v4_max_file_size_mb', 200)
        return self._cfg().get('max_file_size_mb', 10)

    def _get_max_pages_per_batch(self) -> int:
        """获取当前API版本的单批页数限制"""
        if self._is_v4():
            return self._cfg().get('v4_max_pages_per_batch', 200)
        return self._cfg().get('max_pages_per_batch', 20)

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
        max_size_mb = self._get_max_file_size_mb()
        if file_size > max_size_mb * 1024 * 1024:
            logger.error(
                "文件超过%dMB限制 (%.1fMB), API=%s: %s",
                max_size_mb, file_size / 1024 / 1024, self.api_version, pdf_path,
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
        """提取命名章节（自动分批，大PDF自动拆分）

        页码使用0-based（与AnnualReportExtractor.locate_chapter_pages一致），
        内部自动转换为1-based传递给MinerU API。

        对于超过API文件大小限制的大PDF，自动使用PyPDF2按页码拆分为
        小PDF后提交MinerU API，避免整个大文件被拒绝。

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

        # 检查是否需要拆分大PDF
        # v4模式支持200MB/200页，通常无需拆分
        file_size = os.path.getsize(pdf_path)
        max_size_mb = self._get_max_file_size_mb()
        max_pages = self._get_max_pages_per_batch()
        page_count = end_1based - start_1based + 1
        needs_split = (
            file_size > max_size_mb * 1024 * 1024
            or page_count > max_pages
        )

        if needs_split:
            logger.info(
                "PDF超过限制(%.1fMB/%d页 > %dMB/%d页)，按页码拆分后提交MinerU (API=%s)",
                file_size / 1024 / 1024, page_count,
                max_size_mb, max_pages, self.api_version,
            )
            return self._extract_chapter_via_split(
                pdf_path, chapter_name, start_1based, end_1based,
            )

        # 不超限制：直接整段提交
        logger.info(
            "PDF在限制内(%.1fMB/%d页)，直接提交MinerU (API=%s)",
            file_size / 1024 / 1024, page_count, self.api_version,
        )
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

    def _extract_chapter_via_split(
        self,
        pdf_path: str,
        chapter_name: str,
        start_1based: int,
        end_1based: int,
    ) -> Optional[str]:
        """对大PDF按页码拆分后提取章节

        使用PyPDF2将指定页码范围提取为小PDF文件，
        然后对小PDF调用extract_pages()提交MinerU API。

        如果拆分后的小PDF仍超过API文件大小限制，会自动进一步
        缩小批次（逐页拆分），确保每个小PDF都在限制内。

        Args:
            pdf_path: 原始大PDF路径
            chapter_name: 章节名称
            start_1based: 起始页（1-based）
            end_1based: 结束页（1-based，inclusive）

        Returns:
            Markdown字符串，失败返回None
        """
        try:
            from PyPDF2 import PdfReader, PdfWriter
        except ImportError:
            logger.error("大PDF拆分需要PyPDF2库，请安装: pip install PyPDF2")
            return None

        # 分批处理（按API限制分批）
        batches = self._split_page_range(start_1based, end_1based)
        all_md = []
        max_size_mb = self._get_max_file_size_mb()

        # 临时目录
        import tempfile
        tmp_dir = tempfile.mkdtemp(prefix="mineru_split_")

        try:
            reader = PdfReader(pdf_path)
            total_pages = len(reader.pages)
            logger.info("  原PDF共%d页，拆分为%d批", total_pages, len(batches))

            for batch_idx, (s, e) in enumerate(batches):
                actual_end = min(e, total_pages)

                # 拆分为小PDF
                split_path = self._write_split_pdf(
                    reader, s, actual_end, tmp_dir, batch_idx,
                )
                if split_path is None:
                    continue

                split_size = os.path.getsize(split_path)

                # 如果拆分后仍超过大小限制，进一步逐页拆分
                if split_size > max_size_mb * 1024 * 1024:
                    logger.info(
                        "  批次%d: 拆分PDF仍超%.1fMB，进一步逐页拆分",
                        batch_idx + 1, max_size_mb,
                    )
                    sub_md = self._extract_oversized_split(
                        reader, s, actual_end, tmp_dir, batch_idx,
                    )
                    if sub_md:
                        all_md.append(sub_md)
                    # 清理过大的拆分文件
                    os.unlink(split_path)
                    continue

                logger.info(
                    "  批次%d: 页%d-%d → %s (%.1fMB)",
                    batch_idx + 1, s, actual_end,
                    os.path.basename(split_path),
                    split_size / 1024 / 1024,
                )

                # 对小PDF调用MinerU（页码从1开始）
                split_page_range = f"1-{actual_end - s + 1}"
                md = self.extract_pages(split_path, split_page_range)
                if md:
                    all_md.append(md)
                else:
                    logger.warning("  批次%d (页%d-%d) 提取失败，跳过",
                                   batch_idx + 1, s, actual_end)

        except Exception as e:
            logger.error("大PDF拆分提取失败: %s", e)
            return None
        finally:
            # 清理临时文件
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)

        return "\n\n".join(all_md) if all_md else None

    @staticmethod
    def _write_split_pdf(
        reader, start_1based: int, end_1based: int,
        tmp_dir: str, batch_idx: int,
    ) -> Optional[str]:
        """将指定页码范围写入小PDF文件"""
        from PyPDF2 import PdfWriter
        writer = PdfWriter()
        for page_num in range(start_1based - 1, end_1based):  # 0-based
            writer.add_page(reader.pages[page_num])
        split_path = os.path.join(
            tmp_dir, f"split_{batch_idx}_{start_1based}-{end_1based}.pdf"
        )
        with open(split_path, "wb") as f:
            writer.write(f)
        return split_path

    def _extract_oversized_split(
        self,
        reader, start_1based: int, end_1based: int,
        tmp_dir: str, batch_idx: int,
    ) -> Optional[str]:
        """对仍超过大小限制的拆分PDF进一步逐页拆分提取

        从start页开始逐页添加，当累计大小接近限制时提交一次，
        确保每个提交的PDF都在API限制内。
        """
        from PyPDF2 import PdfWriter
        max_size_mb = self._get_max_file_size_mb()
        all_md = []
        sub_idx = 0

        writer = PdfWriter()
        batch_start = start_1based
        current_page = start_1based

        while current_page <= end_1based:
            writer.add_page(reader.pages[current_page - 1])  # 0-based

            # 写入临时文件检查大小
            test_path = os.path.join(
                tmp_dir, f"sub_{batch_idx}_{sub_idx}_test.pdf"
            )
            with open(test_path, "wb") as f:
                writer.write(f)
            test_size = os.path.getsize(test_path)

            # 如果接近限制（留10%余量）或已是最后一页，提交
            if test_size > max_size_mb * 1024 * 1024 * 0.9 or current_page == end_1based:
                # 如果超过限制且不是只有1页，回退1页
                if test_size > max_size_mb * 1024 * 1024 and current_page > batch_start:
                    # 回退：移除刚添加的页，先提交当前批次
                    os.unlink(test_path)
                    # 重新写入不含最后一页的版本
                    writer2 = PdfWriter()
                    for p in range(batch_start - 1, current_page - 1):
                        writer2.add_page(reader.pages[p])
                    test_path2 = os.path.join(
                        tmp_dir, f"sub_{batch_idx}_{sub_idx}_{batch_start}-{current_page-1}.pdf"
                    )
                    with open(test_path2, "wb") as f:
                        writer2.write(f)

                    page_count = current_page - 1 - batch_start + 1
                    logger.info(
                        "    子批%d: 页%d-%d (%.1fMB)",
                        sub_idx + 1, batch_start, current_page - 1,
                        os.path.getsize(test_path2) / 1024 / 1024,
                    )
                    md = self.extract_pages(test_path2, f"1-{page_count}")
                    if md:
                        all_md.append(md)

                    # 从回退的页重新开始
                    batch_start = current_page
                    writer = PdfWriter()
                    writer.add_page(reader.pages[current_page - 1])
                    sub_idx += 1
                else:
                    # 直接提交
                    page_count = current_page - batch_start + 1
                    logger.info(
                        "    子批%d: 页%d-%d (%.1fMB)",
                        sub_idx + 1, batch_start, current_page,
                        test_size / 1024 / 1024,
                    )
                    md = self.extract_pages(test_path, f"1-{page_count}")
                    if md:
                        all_md.append(md)

                    # 重置，开始下一子批
                    batch_start = current_page + 1
                    writer = PdfWriter()
                    sub_idx += 1

            current_page += 1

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

    def _split_page_range(self, start: int, end: int) -> list[tuple[int, int]]:
        """将大页范围按API限制分批"""
        max_pages = self._get_max_pages_per_batch()
        batches = []
        s = start
        while s <= end:
            e = min(s + max_pages - 1, end)
            batches.append((s, e))
            s = e + 1
        return batches

    def _call_api(self, pdf_path: str, page_range: str) -> Optional[str]:
        """调用MinerU API完整流程（根据api_version选择v4或v1）"""
        file_name = os.path.basename(pdf_path)
        logger.info(
            "提交MinerU任务: %s 页%s (API=%s)",
            file_name, page_range, self.api_version,
        )

        if self._is_v4():
            return self._call_v4_api(pdf_path, page_range)
        else:
            return self._call_v1_api(pdf_path, page_range)

    def _call_v1_api(self, pdf_path: str, page_range: str) -> Optional[str]:
        """调用MinerU v1 Agent API完整流程"""
        file_name = os.path.basename(pdf_path)

        # Step 1: 提交任务
        task_info = self._v1_submit_task(page_range, file_name)
        if not task_info or task_info.get("code") != 0:
            logger.error("v1提交失败: %s", task_info)
            return None

        task_id = task_info["data"]["task_id"]
        file_url = task_info["data"]["file_url"]
        logger.info("v1 Task ID: %s", task_id)

        # Step 2: 上传PDF
        if not self._upload_pdf(file_url, pdf_path):
            return None

        # Step 3: 轮询结果
        result = self._v1_poll_result(task_id)
        if not result:
            return None

        # Step 3.5: 检查提取状态
        state = result.get("data", {}).get("state", "unknown")
        if state != "done":
            err_msg = result.get("data", {}).get("err_msg", "unknown")
            logger.error("v1提取未完成: state=%s, err=%s", state, err_msg)
            return None

        # Step 4: 下载Markdown
        return self._v1_download_markdown(result)

    @classmethod
    def _v1_submit_task(cls, page_range: str, file_name: str) -> Optional[dict]:
        """提交v1 Agent API解析任务

        注意: page_range使用1-based页码（已验证MinerU API约定为1-based）。
        """
        cfg = cls._cfg()
        api_base = cfg.get('api_base', 'https://mineru.net')
        try:
            resp = requests.post(
                f"{api_base}/api/v1/agent/parse/file",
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
    def _v1_poll_result(
        cls,
        task_id: str,
    ) -> Optional[dict]:
        """轮询v1 Agent API提取结果"""
        cfg = cls._cfg()
        api_base = cfg.get('api_base', 'https://mineru.net')
        max_wait = cfg.get('timeout', 300)
        interval = cfg.get('poll_interval', 10)

        for i in range(max_wait // interval):
            time.sleep(interval)
            try:
                resp = requests.get(
                    f"{api_base}/api/v1/agent/parse/{task_id}", timeout=30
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
    def _v1_download_markdown(result: dict) -> Optional[str]:
        """下载v1 Agent API的Markdown内容"""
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
    # v4 精准解析API方法
    # 参考文档: https://mineru.net/apiManage/docs
    # 能力: ≤200MB/≤200页/文件, 支持批量, 输出Zip含Markdown
    # 认证: Authorization: Bearer <token>
    # ----------------------------------------------------------
    def _call_v4_api(self, pdf_path: str, page_range: str) -> Optional[str]:
        """调用MinerU v4精准解析API完整流程

        v4流程（本地文件模式）:
        1. POST /api/v4/file-urls/batch 申请上传链接（url_file_source=local）
        2. PUT 上传PDF到签名URL
        3. 上传后自动创建解析任务
        4. GET /api/v4/extract-results/batch/{batch_id} 轮询
        5. 下载Zip结果包，解压提取Markdown
        """
        file_name = os.path.basename(pdf_path)
        api_base = self._cfg().get('api_base', 'https://mineru.net')
        headers = self._v4_headers()

        # Step 1: 申请上传链接
        batch = self._v4_apply_upload(pdf_path, file_name, page_range)
        if not batch:
            return None
        batch_id = batch.get("batch_id", "")
        file_url = batch.get("file_url", "")
        if not batch_id or not file_url:
            logger.error("v4申请上传链接失败: %s", batch)
            return None
        logger.info("v4 batch_id=%s, 上传中...", batch_id)

        # Step 2: 上传PDF
        if not self._upload_pdf(file_url, pdf_path):
            return None

        # Step 3: 轮询批量结果
        result = self._v4_poll_batch(batch_id, file_name)
        if not result:
            return None

        # Step 4: 下载Zip并解压Markdown
        return self._v4_download_markdown(result, file_name)

    def _v4_headers(self) -> dict:
        """v4 API请求头（含Bearer token）"""
        if not self.token:
            logger.warning("v4 API需要token，请配置 MINERU_API_TOKEN 或 token文件")
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.token}",
        }

    def _v4_apply_upload(
        self, pdf_path: str, file_name: str, page_range: str = ""
    ) -> Optional[dict]:
        """v4: 申请本地文件上传链接

        POST /api/v4/file-urls/batch
        files[i].name: 文件名（必填，带后缀）
        files[i].page_ranges: 可选页范围，如 "2,4-6" 或 "2--2"
        响应 data.file_urls: 与files顺序对应的签名PUT上传URL数组
        """
        api_base = self._cfg().get('api_base', 'https://mineru.net')
        file_obj = {
            "name": file_name,
            "is_ocr": self._cfg().get('is_ocr', False),
        }
        # page_ranges仅在有值且不是全量时传（避免传 "1-200" 反而被拒）
        if page_range and page_range != "1-200":
            file_obj["page_ranges"] = page_range

        payload = {
            "files": [file_obj],
            "enable_formula": self._cfg().get('enable_formula', False),
            "enable_table": self._cfg().get('enable_table', True),
            "language": self._cfg().get('language', 'ch'),
            "model_version": self._cfg().get('model', 'vlm'),
        }
        try:
            resp = requests.post(
                f"{api_base}/api/v4/file-urls/batch",
                json=payload,
                headers=self._v4_headers(),
                timeout=60,
            )
            data = resp.json()
            if data.get("code") != 0:
                logger.error("v4申请上传链接失败: %s", data)
                return None
            file_urls = data["data"].get("file_urls", [])
            if not file_urls:
                logger.error("v4响应无file_urls: %s", data)
                return None
            return {
                "batch_id": data["data"].get("batch_id", ""),
                "file_url": file_urls[0],
                "file_id": file_obj["name"],
            }
        except Exception as e:
            logger.error("v4申请上传链接异常: %s", e)
            return None

    def _v4_poll_batch(
        self, batch_id: str, file_name: str
    ) -> Optional[dict]:
        """v4: 轮询批量解析结果

        响应结构: data.extract_result = [{file_name, state, full_zip_url, err_msg, extract_progress}]
        state取值: done/waiting-file/pending/running/failed/converting
        """
        api_base = self._cfg().get('api_base', 'https://mineru.net')
        max_wait = self._cfg().get('timeout', 600)
        interval = self._cfg().get('poll_interval', 10)

        for i in range(max_wait // interval):
            time.sleep(interval)
            try:
                resp = requests.get(
                    f"{api_base}/api/v4/extract-results/batch/{batch_id}",
                    headers=self._v4_headers(),
                    timeout=30,
                )
                data = resp.json()
                elapsed = (i + 1) * interval

                # 批量结果: data.extract_result[{file_name, state, full_zip_url, ...}]
                extract_result = data.get("data", {}).get("extract_result", [])
                # 找到当前文件的对应结果
                target = None
                for item in extract_result:
                    if item.get("file_name") == file_name or len(extract_result) == 1:
                        target = item
                        break
                if target is None:
                    logger.info("[%ds] v4 waiting (结果未就绪)...", elapsed)
                    continue

                state = target.get("state", "unknown")
                progress = target.get("extract_progress", {})
                msg = f"[{elapsed}s] v4 state={state}"
                if progress:
                    done = progress.get("extracted_pages", "?")
                    total = progress.get("total_pages", "?")
                    msg += f" 进度: {done}/{total}"
                logger.info(msg)

                if state == "done":
                    return target
                elif state == "failed":
                    err = target.get("err_msg", "unknown")
                    logger.error("v4提取失败: %s", err)
                    return target
            except Exception as e:
                logger.warning("v4轮询出错: %s", e)

        logger.error("v4超时 (%ds)", max_wait)
        return None

    def _v4_download_markdown(
        self, batch_info: dict, file_name: str
    ) -> Optional[str]:
        """v4: 下载Zip结果包并解压提取Markdown

        v4返回 full_zip_url（结果压缩包），内含 content/xxx.md
        """
        state = batch_info.get("state", "unknown")
        if state != "done":
            logger.error("v4结果未完成: state=%s", state)
            return None

        zip_url = batch_info.get("full_zip_url", "")
        if not zip_url:
            logger.warning("v4无full_zip_url")
            return None

        try:
            resp = requests.get(zip_url, timeout=120)
            if resp.status_code != 200:
                logger.error("v4下载Zip失败: HTTP %d", resp.status_code)
                return None

            # 解压Zip找Markdown
            import io
            import zipfile

            with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
                md_name = None
                for name in zf.namelist():
                    if name.endswith(".md"):
                        md_name = name
                        break
                if not md_name:
                    logger.warning("v4 Zip中未找到Markdown文件: %s", zf.namelist())
                    return None
                content = zf.read(md_name).decode("utf-8")
                logger.info("v4提取完成: %s (%d字符)", md_name, len(content))
                return content
        except Exception as e:
            logger.error("v4下载/解压失败: %s", e)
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
