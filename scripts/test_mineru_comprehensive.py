"""
MinerU PDF提取综合测试脚本

测试MinerU Agent API从A股年报PDF提取各类信息的能力：
- 文本段落（管理层讨论、风险因素等）
- 财务报表表格（资产负债表、利润表、现金流量表）
- 业务数据表格（分行业/分地区营收、成本分析等）
- 目录结构/标题层级

用法:
    python scripts/test_mineru_comprehensive.py [--pdf PDF_PATH] [--pages PAGE_RANGE]
    python scripts/test_mineru_comprehensive.py --quick   # 快速测试（单一PDF前20页）
    python scripts/test_mineru_comprehensive.py --full    # 完整测试（多公司多章节）
"""

import hashlib
import json
import os
import sys
import time
import argparse
from pathlib import Path
from typing import Optional

# Windows GBK终端兼容：强制UTF-8输出
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

try:
    import requests
except ImportError:
    print("请先安装requests: pip install requests")
    sys.exit(1)

API_BASE = "https://mineru.net"
OUTPUT_DIR = "data/mineru_comprehensive"

# 测试PDF文件 - 不同行业不同规模
TEST_PDFS = {
    "600585": {
        "name": "海螺水泥",
        "path": "data/test/600585_2024_年报.pdf",
        "size_mb": 2.95,
        "key_chapters": {
            "目录+重要提示": "1-12",
            "管理层讨论与分析": "13-22",
            "财务报表(合并资产负债表)": "96-102",
        }
    },
    "600519": {
        "name": "贵州茅台",
        "path": "data/test/600519_2024_年报.pdf",
        "size_mb": 3.56,
        "key_chapters": {
            "目录+重要提示": "1-12",
            "管理层讨论与分析": "13-20",
        }
    },
    "300750": {
        "name": "宁德时代",
        "path": "data/test/300750_2024_年报.pdf",
        "size_mb": 2.07,
        "key_chapters": {
            "目录+重要提示": "1-12",
            "管理层讨论与分析": "13-20",
        }
    },
}

# 验证关键词 - 检查提取内容是否包含关键信息
VALIDATION_KEYWORDS = {
    "目录+重要提示": ["管理层讨论", "财务报表", "董事会报告"],
    "管理层讨论与分析": ["营业收入", "营业成本", "毛利率", "主营业务"],
    "财务报表(合并资产负债表)": ["货币资金", "应收账款", "存货", "流动资产合计", "资产总计"],
}


def compute_file_hash(pdf_path: str) -> str:
    """计算PDF文件的MD5哈希，用于缓存标识"""
    h = hashlib.md5()
    with open(pdf_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def submit_parse_task(page_range: str, file_name: str) -> dict:
    """提交MinerU Agent API解析任务"""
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


def upload_pdf(file_url: str, pdf_path: str) -> bool:
    """上传PDF文件到OSS"""
    file_size = os.path.getsize(pdf_path)
    if file_size > 10 * 1024 * 1024:
        print(f"  ⚠️ 文件超过10MB限制 ({file_size / 1024 / 1024:.1f}MB)")
        return False

    with open(pdf_path, "rb") as f:
        resp = requests.put(file_url, data=f, timeout=120)

    return resp.status_code == 200


def poll_result(task_id: str, max_wait: int = 300, interval: int = 10) -> Optional[dict]:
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
            status_line = f"  [{elapsed}s] state={state}"
            if progress:
                pages_done = progress.get("extracted_pages", "?")
                pages_total = progress.get("total_pages", "?")
                status_line += f"  进度: {pages_done}/{pages_total}"
            print(status_line)

            if state == "done":
                return result
            elif state == "failed":
                err_msg = result.get("data", {}).get("err_msg", "unknown")
                print(f"  ❌ 提取失败: {err_msg}")
                return result
        except Exception as e:
            print(f"  轮询出错: {e}")

    print("  ⏰ 超时!")
    return None


def download_markdown(result: dict, output_path: str) -> Optional[str]:
    """下载Markdown内容"""
    if not result or result.get("data", {}).get("state") != "done":
        return None

    md_url = result["data"].get("markdown_url", "")
    if not md_url:
        print("  无Markdown URL")
        return None

    resp = requests.get(md_url, timeout=60)
    md_content = resp.content.decode("utf-8")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    return md_content


def extract_pages(pdf_path: str, page_range: str, cache_dir: str = OUTPUT_DIR) -> Optional[str]:
    """从PDF提取指定页面范围的Markdown内容（带缓存）"""
    file_hash = compute_file_hash(pdf_path)
    cache_key = f"{file_hash}_p{page_range}"
    cache_path = os.path.join(cache_dir, "cache", f"{cache_key}.md")

    # 检查缓存
    if os.path.exists(cache_path):
        print(f"  📦 使用缓存: {cache_path}")
        with open(cache_path, "r", encoding="utf-8") as f:
            return f.read()

    # 提交任务
    file_name = os.path.basename(pdf_path)
    print(f"  提交MinerU任务: {file_name} 页{page_range}...")
    task_info = submit_parse_task(page_range, file_name)
    if task_info.get("code") != 0:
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
        md_content = download_markdown(result, cache_path)
        if md_content:
            print(f"  ✅ 提取完成: {len(md_content)}字符, 缓存到 {cache_path}")
        return md_content

    return None


def analyze_tables(md_content: str) -> list:
    """分析Markdown中的表格，返回表格信息列表"""
    tables = []
    in_table = False
    table_lines = []
    table_start_line = 0

    for i, line in enumerate(md_content.split("\n")):
        if "<table>" in line or ("<tr>" in line and not in_table):
            in_table = True
            table_lines = [line]
            table_start_line = i
        elif in_table:
            table_lines.append(line)
            if "</table>" in line:
                in_table = False
                full_html = "\n".join(table_lines)
                # 统计行数和列数
                rows = full_html.count("<tr>")
                # 获取第一行的列数
                first_row = full_html.split("<tr>")[1] if "<tr>" in full_html else ""
                cols = first_row.count("<td") + first_row.count("<th")
                tables.append({
                    "line": table_start_line,
                    "rows": rows,
                    "cols": cols,
                    "html_len": len(full_html),
                    "preview": full_html[:200],
                })

    # 也检测 Markdown 管道表格
    in_md_table = False
    md_table_lines = []
    md_table_start = 0
    for i, line in enumerate(md_content.split("\n")):
        if "|" in line and line.strip().startswith("|"):
            if not in_md_table:
                in_md_table = True
                md_table_lines = [line]
                md_table_start = i
            else:
                md_table_lines.append(line)
        else:
            if in_md_table and md_table_lines:
                rows = len(md_table_lines)
                cols = len(md_table_lines[0].split("|")) - 2 if md_table_lines else 0
                tables.append({
                    "line": md_table_start,
                    "rows": rows,
                    "cols": cols,
                    "html_len": sum(len(l) for l in md_table_lines),
                    "preview": md_table_lines[0][:200],
                    "type": "markdown",
                })
            in_md_table = False
            md_table_lines = []

    return tables


def validate_content(md_content: str, chapter_key: str) -> dict:
    """验证提取内容的关键词覆盖"""
    keywords = VALIDATION_KEYWORDS.get(chapter_key, [])
    found = {}
    for kw in keywords:
        count = md_content.count(kw)
        found[kw] = count
    coverage = sum(1 for v in found.values() if v > 0) / len(keywords) * 100 if keywords else 0
    return {"keywords": found, "coverage_pct": round(coverage, 1)}


def analyze_headings(md_content: str) -> list:
    """分析Markdown中的标题结构"""
    headings = []
    for line in md_content.split("\n"):
        if line.startswith("#"):
            level = len(line.split(" ")[0])
            title = line.lstrip("#").strip()
            if title:  # 跳过空标题
                headings.append({"level": level, "title": title[:100]})
    return headings


def run_single_test(pdf_path: str, page_range: str, tag: str, chapter_key: str = "") -> dict:
    """运行单次提取测试并分析结果"""
    print(f"\n{'='*60}")
    print(f"测试: {tag} (页{page_range})")
    print(f"{'='*60}")

    md_content = extract_pages(pdf_path, page_range)
    if not md_content:
        return {"tag": tag, "success": False}

    # 分析内容
    tables = analyze_tables(md_content)
    headings = analyze_headings(md_content)
    validation = validate_content(md_content, chapter_key) if chapter_key else {}

    result = {
        "tag": tag,
        "success": True,
        "char_count": len(md_content),
        "table_count": len(tables),
        "tables": tables[:10],  # 只保存前10个表格信息
        "heading_count": len(headings),
        "headings": headings[:30],
        "validation": validation,
    }

    # 打印摘要
    print(f"\n  📊 结果摘要:")
    print(f"    字符数: {len(md_content)}")
    print(f"    表格数: {len(tables)}")
    print(f"    标题数: {len(headings)}")
    if validation:
        print(f"    关键词覆盖: {validation['coverage_pct']}%")
        for kw, count in validation["keywords"].items():
            marker = "✅" if count > 0 else "❌"
            print(f"      {marker} '{kw}': {count}次")

    # 保存详细结果
    result_dir = os.path.join(OUTPUT_DIR, tag.replace("/", "_").replace(" ", "_"))
    os.makedirs(result_dir, exist_ok=True)

    # 保存原始Markdown
    with open(os.path.join(result_dir, "output.md"), "w", encoding="utf-8") as f:
        f.write(md_content)

    # 保存分析结果
    with open(os.path.join(result_dir, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=str)

    return result


def run_quick_test():
    """快速测试 - 单一PDF前20页"""
    pdf_config = TEST_PDFS["600585"]
    pdf_path = pdf_config["path"]

    if not os.path.exists(pdf_path):
        print(f"❌ 测试PDF不存在: {pdf_path}")
        return

    print("🚀 快速测试模式 - 海螺水泥年报前20页")
    result = run_single_test(
        pdf_path, "1-20", "海螺水泥_目录+MD&A",
        chapter_key="目录+重要提示"
    )

    # 额外测试MD&A章节
    result2 = run_single_test(
        pdf_path, "13-22", "海螺水泥_MD&A",
        chapter_key="管理层讨论与分析"
    )

    # 测试财务报表页
    result3 = run_single_test(
        pdf_path, "96-102", "海螺水泥_财务报表",
        chapter_key="财务报表(合并资产负债表)"
    )

    # 汇总
    print(f"\n{'='*60}")
    print("📋 快速测试汇总")
    print(f"{'='*60}")
    for r in [result, result2, result3]:
        if r["success"]:
            print(f"  ✅ {r['tag']}: {r['char_count']}字符, {r['table_count']}表格, {r['heading_count']}标题")
            if r.get("validation"):
                print(f"     关键词覆盖: {r['validation']['coverage_pct']}%")
        else:
            print(f"  ❌ {r['tag']}: 提取失败")


def run_full_test():
    """完整测试 - 多公司多章节"""
    all_results = []

    for code, config in TEST_PDFS.items():
        pdf_path = config["path"]
        if not os.path.exists(pdf_path):
            print(f"⚠️ 跳过 {config['name']}({code}): PDF不存在")
            continue

        print(f"\n\n{'#'*60}")
        print(f"# {config['name']}({code}) - {config['size_mb']}MB")
        print(f"{'#'*60}")

        for chapter, page_range in config["key_chapters"].items():
            tag = f"{config['name']}_{chapter}"
            result = run_single_test(pdf_path, page_range, tag, chapter_key=chapter)
            result["company"] = config["name"]
            result["code"] = code
            all_results.append(result)

    # 汇总报告
    print(f"\n\n{'='*60}")
    print("📋 完整测试汇总")
    print(f"{'='*60}")

    success_count = sum(1 for r in all_results if r["success"])
    print(f"\n总测试: {len(all_results)}, 成功: {success_count}")

    for r in all_results:
        status = "✅" if r["success"] else "❌"
        info = f"{status} {r.get('company', '')}_{r['tag']}"
        if r["success"]:
            info += f": {r['char_count']}字符, {r['table_count']}表格"
            if r.get("validation"):
                info += f", 覆盖{r['validation']['coverage_pct']}%"
        print(f"  {info}")

    # 保存汇总
    summary_path = os.path.join(OUTPUT_DIR, "summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2, default=str)
    print(f"\n汇总保存到: {summary_path}")


def run_custom_test(pdf_path: str, page_range: str):
    """自定义测试"""
    if not os.path.exists(pdf_path):
        print(f"❌ PDF不存在: {pdf_path}")
        return

    tag = f"custom_{os.path.basename(pdf_path)}_p{page_range}"
    result = run_single_test(pdf_path, page_range, tag)

    if result["success"]:
        print(f"\n✅ 自定义测试完成: {result['char_count']}字符, {result['table_count']}表格")


def main():
    parser = argparse.ArgumentParser(description="MinerU PDF提取综合测试")
    parser.add_argument("--quick", action="store_true", help="快速测试（单一PDF）")
    parser.add_argument("--full", action="store_true", help="完整测试（多公司多章节）")
    parser.add_argument("--pdf", type=str, help="自定义PDF路径")
    parser.add_argument("--pages", type=str, default="1-20", help="页面范围（如1-20）")

    args = parser.parse_args()

    print("=" * 60)
    print("MinerU PDF提取综合测试")
    print("=" * 60)
    print(f"输出目录: {OUTPUT_DIR}")
    print(f"API: {API_BASE}")
    print()

    if args.quick:
        run_quick_test()
    elif args.full:
        run_full_test()
    elif args.pdf:
        run_custom_test(args.pdf, args.pages)
    else:
        # 默认快速测试
        print("未指定模式，默认快速测试。使用 --quick/--full/--pdf 选择模式。")
        run_quick_test()


if __name__ == "__main__":
    main()
