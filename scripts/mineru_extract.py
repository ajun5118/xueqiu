"""
MinerU PDF提取器 — 独立脚本

从A股年报PDF中提取各类信息（文本、表格、标题结构），
使用MinerU Agent API（无需Token），支持分批、缓存、结构化输出。

功能:
    - 提取指定页范围的Markdown内容
    - 自动分批处理（每批≤20页，Agent API限制）
    - 本地缓存（PDF hash + 页范围）
    - HTML表格解析为结构化数据
    - 章节定位与提取
    - 多公司批量处理

用法:
    # 提取指定页范围
    python scripts/mineru_extract.py extract data/test/600585_2024_年报.pdf --pages 1-20

    # 提取指定章节（需先定位）
    python scripts/mineru_extract.py extract data/test/600585_2024_年报.pdf --pages 13-22 --chapter "管理层讨论与分析"

    # 解析已缓存的Markdown中的表格
    python scripts/mineru_extract.py parse-tables data/intermediate/mineru_cache/xxx.md

    # 批量提取多公司
    python scripts/mineru_extract.py batch --config batch_config.json

Agent API限制: ≤20页/次, ≤10MB, 无需Token
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

# Windows GBK终端兼容
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

try:
    import requests
except ImportError:
    print("请先安装requests: pip install requests")
    sys.exit(1)

# ============================================================
# 常量
# ============================================================
API_BASE = "https://mineru.net"
MAX_PAGES_PER_BATCH = 20  # Agent API限制
MAX_FILE_SIZE_MB = 10     # Agent API限制
DEFAULT_CACHE_DIR = "data/intermediate/mineru_cache"
POLL_INTERVAL = 10        # 轮询间隔(秒)
POLL_MAX_WAIT = 300       # 最大等待(秒)


# ============================================================
# 数据结构
# ============================================================
@dataclass
class TableInfo:
    """表格信息"""
    index: int              # 表格序号
    rows: int               # 行数
    cols: int               # 列数
    header: list            # 表头
    data: list              # 数据行（二维列表）
    html: str               # 原始HTML
    table_type: str = ""    # 类型: financial/business/other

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
    tables: list = field(default_factory=list)
    heading_count: int = 0
    headings: list = field(default_factory=list)
    markdown: str = ""
    cache_path: str = ""
    elapsed_seconds: float = 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("markdown")  # markdown太大，不包含在dict中
        return d


# ============================================================
# 核心API
# ============================================================
def compute_file_hash(pdf_path: str) -> str:
    """计算PDF文件的MD5哈希（前12位）"""
    h = hashlib.md5()
    with open(pdf_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def parse_page_range(page_range: str) -> tuple:
    """解析页范围字符串 '1-20' -> (1, 20)"""
    parts = page_range.split("-")
    return int(parts[0]), int(parts[1])


def split_page_range(start: int, end: int, batch_size: int = MAX_PAGES_PER_BATCH) -> list:
    """将大页范围分批"""
    batches = []
    s = start
    while s <= end:
        e = min(s + batch_size - 1, end)
        batches.append((s, e))
        s = e + 1
    return batches


def submit_parse_task(page_range: str, file_name: str) -> Optional[dict]:
    """提交MinerU Agent API解析任务"""
    try:
        resp = requests.post(
            f"{API_BASE}/api/v1/agent/parse/file",
            json={
                "file_name": file_name,
                "language": "ch",
                "page_range": page_range,
                "enable_table": True,
                "is_ocr": False,
                "enable_formula": False,
            },
            headers={"Content-Type": "application/json"},
            timeout=30,
        )
        return resp.json()
    except Exception as e:
        print(f"  ❌ 提交任务失败: {e}")
        return None


def upload_pdf(file_url: str, pdf_path: str) -> bool:
    """上传PDF文件到OSS"""
    try:
        with open(pdf_path, "rb") as f:
            resp = requests.put(file_url, data=f, timeout=120)
        return resp.status_code == 200
    except Exception as e:
        print(f"  ❌ 上传失败: {e}")
        return False


def poll_result(task_id: str, max_wait: int = POLL_MAX_WAIT,
                interval: int = POLL_INTERVAL) -> Optional[dict]:
    """轮询提取结果"""
    for i in range(max_wait // interval):
        time.sleep(interval)
        try:
            resp = requests.get(
                f"{API_BASE}/api/v1/agent/parse/{task_id}", timeout=30
            )
            result = resp.json()
            state = result.get("data", {}).get("state", "unknown")
            progress = result.get("data", {}).get("extract_progress", {})
            elapsed = (i + 1) * interval
            status = f"  [{elapsed}s] state={state}"
            if progress:
                done = progress.get("extracted_pages", "?")
                total = progress.get("total_pages", "?")
                status += f"  进度: {done}/{total}"
            print(status)

            if state == "done":
                return result
            elif state == "failed":
                err = result.get("data", {}).get("err_msg", "unknown")
                print(f"  ❌ 提取失败: {err}")
                return result
        except Exception as e:
            print(f"  轮询出错: {e}")

    print("  ⏰ 超时!")
    return None


def download_markdown(result: dict) -> Optional[str]:
    """下载Markdown内容"""
    if not result or result.get("data", {}).get("state") != "done":
        return None

    md_url = result["data"].get("markdown_url", "")
    if not md_url:
        return None

    try:
        resp = requests.get(md_url, timeout=60)
        return resp.content.decode("utf-8")
    except Exception as e:
        print(f"  ❌ 下载Markdown失败: {e}")
        return None


def extract_pages(
    pdf_path: str,
    page_range: str,
    cache_dir: str = DEFAULT_CACHE_DIR,
    use_cache: bool = True,
) -> Optional[str]:
    """从PDF提取指定页范围的Markdown内容

    注意: page_range使用1-based页码（与MinerU API约定一致）。

    Args:
        pdf_path: PDF文件路径
        page_range: 页范围（1-based），如 "1-20"
        cache_dir: 缓存目录
        use_cache: 是否使用缓存

    Returns:
        Markdown字符串，失败返回None
    """
    # 检查文件大小
    file_size = os.path.getsize(pdf_path)
    if file_size > MAX_FILE_SIZE_MB * 1024 * 1024:
        print(f"  ⚠️ 文件超过{MAX_FILE_SIZE_MB}MB限制 ({file_size/1024/1024:.1f}MB)")
        return None

    # 缓存路径
    file_hash = compute_file_hash(pdf_path)
    cache_path = os.path.join(cache_dir, f"{file_hash}_p{page_range}.md")

    # 检查缓存
    if use_cache and os.path.exists(cache_path):
        print(f"  📦 使用缓存: {cache_path}")
        with open(cache_path, "r", encoding="utf-8") as f:
            return f.read()

    # 提交任务
    file_name = os.path.basename(pdf_path)
    print(f"  提交MinerU任务: {file_name} 页{page_range}...")

    task_info = submit_parse_task(page_range, file_name)
    if not task_info or task_info.get("code") != 0:
        print(f"  ❌ 提交失败: {task_info}")
        return None

    task_id = task_info["data"]["task_id"]
    file_url = task_info["data"]["file_url"]
    print(f"  Task ID: {task_id}")

    # 上传PDF
    print(f"  上传PDF...")
    if not upload_pdf(file_url, pdf_path):
        return None

    # 轮询结果
    print(f"  等待提取完成...")
    result = poll_result(task_id)

    # 下载Markdown
    if result:
        md_content = download_markdown(result)
        if md_content:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as f:
                f.write(md_content)
            print(f"  ✅ 提取完成: {len(md_content)}字符 → {cache_path}")
        return md_content

    return None


def extract_pages_batched(
    pdf_path: str,
    start_page: int,
    end_page: int,
    cache_dir: str = DEFAULT_CACHE_DIR,
) -> str:
    """提取大页范围（自动分批）"""
    batches = split_page_range(start_page, end_page)
    if len(batches) == 1:
        page_range = f"{start_page}-{end_page}"
        return extract_pages(pdf_path, page_range, cache_dir) or ""

    # 分批提取并合并
    all_md = []
    for s, e in batches:
        print(f"\n  批次: 页{s}-{e}")
        md = extract_pages(pdf_path, f"{s}-{e}", cache_dir)
        if md:
            all_md.append(md)
        else:
            print(f"  ⚠️ 页{s}-{e}提取失败，跳过")

    return "\n\n".join(all_md)


# ============================================================
# 表格解析
# ============================================================
def classify_table(text: str) -> str:
    """分类表格类型"""
    financial_kw = ["资产", "负债", "利润", "现金流", "所有者权益", "股东权益",
                    "营业收入", "营业成本", "净利润", "毛利"]
    business_kw = ["毛利率", "产能", "研发", "分行业", "分产品", "分地区",
                   "核心竞争力", "期间费用", "成本分析"]

    if any(kw in text for kw in financial_kw):
        return "financial"
    elif any(kw in text for kw in business_kw):
        return "business"
    return "other"


def parse_html_table(html: str) -> TableInfo:
    """解析HTML表格为结构化数据"""
    # 提取所有行
    trs = re.findall(r"<tr>(.*?)</tr>", html, re.DOTALL)
    rows_data = []
    for tr in trs:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.DOTALL)
        cells = [c.strip().replace("\n", " ") for c in tds]
        rows_data.append(cells)

    # 表头和数据
    header = rows_data[0] if rows_data else []
    data = rows_data[1:] if len(rows_data) > 1 else []

    # 列数
    cols = max(len(row) for row in rows_data) if rows_data else 0

    # 分类
    plain_text = re.sub(r"<[^>]+>", " ", html)
    table_type = classify_table(plain_text)

    return TableInfo(
        index=0,  # 调用者设置
        rows=len(rows_data),
        cols=cols,
        header=header,
        data=data,
        html=html,
        table_type=table_type,
    )


def extract_tables(md_content: str) -> list[TableInfo]:
    """从Markdown内容中提取所有表格"""
    # HTML表格
    html_tables = re.findall(r"<table>.*?</table>", md_content, re.DOTALL)
    tables = []
    for i, html in enumerate(html_tables):
        table = parse_html_table(html)
        table.index = i + 1
        tables.append(table)

    return tables


def extract_headings(md_content: str) -> list[dict]:
    """从Markdown内容中提取标题结构"""
    headings = []
    for line in md_content.split("\n"):
        if line.startswith("#"):
            level = len(line.split(" ")[0])
            title = line.lstrip("#").strip()
            if title:
                headings.append({"level": level, "title": title})
    return headings


# ============================================================
# 高层接口
# ============================================================
def extract_and_analyze(
    pdf_path: str,
    page_range: str,
    chapter: str = "",
    cache_dir: str = DEFAULT_CACHE_DIR,
    output_dir: str = "",
) -> ExtractResult:
    """提取并分析PDF内容

    Args:
        pdf_path: PDF文件路径
        page_range: 页范围
        chapter: 章节名称（可选）
        cache_dir: 缓存目录
        output_dir: 输出目录（默认不保存）

    Returns:
        ExtractResult对象
    """
    start_time = time.time()

    md_content = extract_pages(pdf_path, page_range, cache_dir)
    if not md_content:
        return ExtractResult(
            pdf_path=pdf_path, page_range=page_range, chapter=chapter
        )

    # 分析
    tables = extract_tables(md_content)
    headings = extract_headings(md_content)

    result = ExtractResult(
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

    # 保存输出
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        tag = chapter or f"p{page_range}"
        safe_tag = re.sub(r'[\\/:*?"<>|\s]', '_', tag)

        # 保存Markdown
        md_path = os.path.join(output_dir, f"{safe_tag}.md")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(md_content)

        # 保存分析结果
        json_path = os.path.join(output_dir, f"{safe_tag}_analysis.json")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(result.to_dict(), f, ensure_ascii=False, indent=2)

        # 保存表格CSV
        if tables:
            csv_path = os.path.join(output_dir, f"{safe_tag}_tables.csv")
            with open(csv_path, "w", encoding="utf-8") as f:
                for t in tables:
                    f.write(f"# 表格{t.index} ({t.rows}行x{t.cols}列, {t.table_type})\n")
                    # 表头
                    f.write(",".join(f'"{c}"' for c in t.header) + "\n")
                    # 数据
                    for row in t.data:
                        f.write(",".join(f'"{c}"' for c in row) + "\n")
                    f.write("\n")

        result.cache_path = md_path

    return result


# ============================================================
# CLI命令
# ============================================================
def cmd_extract(args):
    """提取PDF内容"""
    pdf_path = args.pdf
    if not os.path.exists(pdf_path):
        print(f"❌ PDF不存在: {pdf_path}")
        return

    output_dir = args.output or ""
    result = extract_and_analyze(
        pdf_path, args.pages, chapter=args.chapter or "",
        cache_dir=args.cache_dir, output_dir=output_dir,
    )

    # 打印摘要
    print(f"\n{'='*50}")
    print(f"📊 提取结果")
    print(f"{'='*50}")
    print(f"  PDF: {pdf_path}")
    print(f"  页范围: {args.pages}")
    if args.chapter:
        print(f"  章节: {args.chapter}")
    print(f"  字符数: {result.char_count}")
    print(f"  表格数: {result.table_count}")
    print(f"  标题数: {result.heading_count}")
    print(f"  耗时: {result.elapsed_seconds}s")

    # 表格分类统计
    if result.tables:
        types = {}
        for t in result.tables:
            tt = t.get("table_type", "other")
            types[tt] = types.get(tt, 0) + 1
        print(f"  表格分类: {types}")

        # 显示前5个表格
        print(f"\n  前5个表格:")
        for t in result.tables[:5]:
            header = " | ".join(c[:20] for c in t.get("header", [])[:5])
            print(f"    表格{t['index']} ({t['rows']}行x{t['cols']}列, {t['table_type']}): {header}")

    if result.cache_path:
        print(f"\n  输出: {result.cache_path}")


def cmd_parse_tables(args):
    """解析已缓存Markdown中的表格"""
    md_path = args.md_file
    if not os.path.exists(md_path):
        print(f"❌ 文件不存在: {md_path}")
        return

    with open(md_path, "r", encoding="utf-8") as f:
        md_content = f.read()

    tables = extract_tables(md_content)
    print(f"找到 {len(tables)} 个表格\n")

    for t in tables:
        print(f"表格{t.index} ({t.rows}行 x {t.cols}列, {t.table_type}):")
        # 表头
        header = " | ".join(c[:30] for c in t.header[:6])
        print(f"  表头: {header}")
        # 数据预览
        if t.data:
            row = t.data[0]
            data = " | ".join(c[:30] for c in row[:6])
            print(f"  数据: {data}")
        print()


def cmd_batch(args):
    """批量提取"""
    config_path = args.config
    if not os.path.exists(config_path):
        print(f"❌ 配置不存在: {config_path}")
        return

    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    results = []
    for item in config.get("tasks", []):
        pdf_path = item["pdf_path"]
        pages = item.get("pages", "1-20")
        chapter = item.get("chapter", "")
        name = item.get("name", os.path.basename(pdf_path))

        print(f"\n{'='*50}")
        print(f"📦 {name} (页{pages})")
        print(f"{'='*50}")

        if not os.path.exists(pdf_path):
            print(f"  ⚠️ 跳过: 文件不存在")
            continue

        result = extract_and_analyze(
            pdf_path, pages, chapter=chapter,
            cache_dir=args.cache_dir,
            output_dir=args.output or "",
        )
        results.append(result.to_dict())

    # 汇总
    print(f"\n{'='*50}")
    print(f"📋 批量提取汇总")
    print(f"{'='*50}")
    for r in results:
        print(f"  {r['pdf_path']} 页{r['page_range']}: "
              f"{r['char_count']}字符, {r['table_count']}表格")

    # 保存汇总
    if args.output:
        summary_path = os.path.join(args.output, "batch_summary.json")
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"\n汇总: {summary_path}")


def cmd_info(args):
    """显示PDF信息和缓存状态"""
    pdf_path = args.pdf
    if not os.path.exists(pdf_path):
        print(f"❌ PDF不存在: {pdf_path}")
        return

    file_hash = compute_file_hash(pdf_path)
    file_size = os.path.getsize(pdf_path) / 1024 / 1024

    print(f"PDF: {pdf_path}")
    print(f"  大小: {file_size:.2f} MB")
    print(f"  哈希: {file_hash}")
    print(f"  API限制: {'✅ 可用' if file_size <= MAX_FILE_SIZE_MB else '❌ 超过10MB限制'}")

    # 检查缓存
    cache_dir = args.cache_dir
    if os.path.exists(cache_dir):
        cached = [f for f in os.listdir(cache_dir) if f.startswith(file_hash)]
        print(f"  缓存: {len(cached)}个文件")
        for c in cached:
            size = os.path.getsize(os.path.join(cache_dir, c))
            print(f"    {c} ({size/1024:.1f}KB)")
    else:
        print(f"  缓存: 无")


# ============================================================
# 主入口
# ============================================================
def main():
    parser = argparse.ArgumentParser(
        description="MinerU PDF提取器 — 从A股年报提取各类信息"
    )
    subparsers = parser.add_subparsers(dest="command")

    # extract 命令
    p_extract = subparsers.add_parser("extract", help="提取PDF内容")
    p_extract.add_argument("pdf", help="PDF文件路径")
    p_extract.add_argument("--pages", required=True, help="页范围 (如 1-20)")
    p_extract.add_argument("--chapter", default="", help="章节名称")
    p_extract.add_argument("--output", "-o", default="", help="输出目录")
    p_extract.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR, help="缓存目录")

    # parse-tables 命令
    p_parse = subparsers.add_parser("parse-tables", help="解析Markdown中的表格")
    p_parse.add_argument("md_file", help="Markdown文件路径")

    # batch 命令
    p_batch = subparsers.add_parser("batch", help="批量提取")
    p_batch.add_argument("--config", required=True, help="批量配置JSON")
    p_batch.add_argument("--output", "-o", default="", help="输出目录")
    p_batch.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR, help="缓存目录")

    # info 命令
    p_info = subparsers.add_parser("info", help="显示PDF信息和缓存状态")
    p_info.add_argument("pdf", help="PDF文件路径")
    p_info.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR, help="缓存目录")

    args = parser.parse_args()

    if args.command == "extract":
        cmd_extract(args)
    elif args.command == "parse-tables":
        cmd_parse_tables(args)
    elif args.command == "batch":
        cmd_batch(args)
    elif args.command == "info":
        cmd_info(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
