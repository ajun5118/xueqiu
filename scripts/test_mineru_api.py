"""
MinerU Agent API 测试脚本 - 评估PDF提取效果

使用MinerU Agent轻量API（无需Token）处理测试PDF，
评估目录/章节识别和表格提取质量。

Agent API限制: ≤20页, ≤10MB, 无需Token

安装依赖: pip install requests
"""

import json
import time
import os
import sys

try:
    import requests
except ImportError:
    print("请先安装requests: pip install requests")
    sys.exit(1)

PDF_PATH = r"E:\onedrive\stock\xueqiu\data\test\600585_2024_年报.pdf"
API_BASE = "https://mineru.net"
OUTPUT_DIR = "data/mineru_test"

# 测试页面范围：目录+MD&A章节（年报1-28页覆盖目录和第三节）
TEST_PAGE_RANGES = [
    ("目录+MD&A开头", "1-20"),       # 目录+第三节前半段
    ("MD&A续+董事会报告", "13-32"),   # 第三节主体+第四节开头
]


def submit_parse_task(page_range, file_name="600585_2024_annual_report.pdf"):
    """提交Agent API解析任务（带page_range）"""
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


def upload_pdf(file_url, pdf_path):
    """上传PDF文件到OSS

    注意: OSS签名URL对Content-Type敏感，上传时不设置Content-Type，
    让requests自动处理，避免签名不匹配。
    """
    file_size = os.path.getsize(pdf_path)
    print(f"  PDF文件大小: {file_size / 1024 / 1024:.2f} MB")

    if file_size > 10 * 1024 * 1024:
        print("  ⚠️ 文件超过Agent API的10MB限制！")
        return False

    with open(pdf_path, "rb") as f:
        resp = requests.put(file_url, data=f, timeout=120)

    if resp.status_code == 200:
        print(f"  上传成功: HTTP {resp.status_code}")
        return True
    else:
        print(f"  上传失败: HTTP {resp.status_code}")
        print(f"  错误信息: {resp.text[:500]}")
        return False


def poll_result(task_id, max_wait=300, interval=10):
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
            print(f"  [{elapsed}s] state={state}", end="")
            if progress:
                pages_done = progress.get("extracted_pages", "?")
                pages_total = progress.get("total_pages", "?")
                print(f"  进度: {pages_done}/{pages_total}", end="")
            print()

            if state == "done":
                md_url = result["data"].get("markdown_url", "")
                zip_url = result["data"].get("full_zip_url", "")
                print(f"  ✅ 提取完成!")
                print(f"  Markdown URL: {md_url[:80]}...")
                if zip_url:
                    print(f"  ZIP URL: {zip_url[:80]}...")
                return result
            elif state == "failed":
                err_msg = result.get("data", {}).get("err_msg", "")
                err_code = result.get("data", {}).get("err_code", "")
                print(f"  ❌ 提取失败: [{err_code}] {err_msg}")
                return result
        except Exception as e:
            print(f"  轮询出错: {e}")

    print("  ⏰ 超时!")
    return None


def download_and_analyze(result, tag, output_dir=OUTPUT_DIR):
    """下载并分析MinerU提取结果"""
    if not result or result.get("data", {}).get("state") != "done":
        print("  无可下载的结果")
        return None

    tag_dir = os.path.join(output_dir, tag)
    os.makedirs(tag_dir, exist_ok=True)

    md_content = None

    # 下载Markdown
    md_url = result["data"].get("markdown_url", "")
    if md_url:
        print(f"  下载Markdown...")
        try:
            resp = requests.get(md_url, timeout=60)
            md_content = resp.content.decode("utf-8")

            md_path = os.path.join(tag_dir, "mineru_output.md")
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(md_content)
            print(f"  ✅ Markdown已保存: {md_path} ({len(md_content)} 字符)")
        except Exception as e:
            print(f"  下载Markdown失败: {e}")

    # 下载ZIP（Agent API可能不返回zip_url）
    zip_url = result["data"].get("full_zip_url", "")
    if zip_url:
        print(f"  下载ZIP包...")
        try:
            resp = requests.get(zip_url, timeout=60)
            zip_data = resp.content

            zip_path = os.path.join(tag_dir, "mineru_output.zip")
            with open(zip_path, "wb") as f:
                f.write(zip_data)
            print(f"  ✅ ZIP已保存: {zip_path} ({len(zip_data)} 字节)")

            import zipfile

            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(tag_dir)
                print(f"  解压文件: {zf.namelist()}")

                for name in zf.namelist():
                    if "content_list" in name:
                        content = json.loads(zf.read(name))
                        analyze_content_list(content, tag_dir)
                        break
        except Exception as e:
            print(f"  下载/解压ZIP失败: {e}")

    if md_content:
        analyze_markdown(md_content, tag)

    return md_content


def analyze_markdown(md_content, tag):
    """分析Markdown输出中的章节和表格"""
    print(f"\n{'='*60}")
    print(f"📊 Markdown内容分析 [{tag}]")
    print(f"{'='*60}")

    # 检查标题层级
    headings = []
    for line in md_content.split("\n"):
        if line.startswith("#"):
            level = len(line.split(" ")[0])
            title = line.lstrip("#").strip()
            headings.append((level, title))

    print(f"\n找到 {len(headings)} 个标题:")
    for level, title in headings[:50]:
        indent = "  " * (level - 1)
        print(f"  {indent}H{level}: {title[:80]}")
    if len(headings) > 50:
        print(f"  ... 还有 {len(headings) - 50} 个标题")

    # 检查表格
    tables = []
    in_table = False
    table_lines = []
    for line in md_content.split("\n"):
        if "|" in line and line.strip().startswith("|"):
            if not in_table:
                in_table = True
                table_lines = []
            table_lines.append(line)
        else:
            if in_table and table_lines:
                tables.append(table_lines)
                table_lines = []
            in_table = False
    if table_lines:
        tables.append(table_lines)

    print(f"\n找到 {len(tables)} 个表格")
    for i, tbl in enumerate(tables[:20]):
        rows = len(tbl)
        cols = len(tbl[0].split("|")) - 2 if tbl else 0
        header = tbl[0].strip() if tbl else ""
        print(f"  表格{i+1}: {rows}行 x {cols}列, 表头: {header[:80]}")
    if len(tables) > 20:
        print(f"  ... 还有 {len(tables) - 20} 个表格")

    # 检查关键词出现
    key_terms = [
        "管理层讨论", "业务与技术", "风险因素", "主营业务",
        "合并利润表", "合并资产负债表", "合并现金流量表",
        "附注", "第三节", "分行业", "分品种", "分地区",
        "核心竞争力", "成本分析", "期间费用", "营业收入",
        "营业成本", "毛利率",
    ]
    print(f"\n关键术语出现次数:")
    for term in key_terms:
        count = md_content.count(term)
        marker = "✅" if count > 0 else "❌"
        print(f"  {marker} '{term}': {count}次")


def analyze_content_list(content_list, output_dir):
    """分析content_list.json中的结构化内容"""
    print(f"\n{'='*60}")
    print(f"📊 Content List JSON 分析")
    print(f"{'='*60}")

    type_counts = {}
    tables = []
    headings = []

    for item in content_list:
        t = item.get("type", "unknown")
        type_counts[t] = type_counts.get(t, 0) + 1

        if t == "table":
            tables.append(item)
        elif t == "text":
            level = item.get("text_level", 0)
            if level and level > 0:
                headings.append((level, item.get("text", "")))

    print(f"\n内容类型统计:")
    for t, c in sorted(type_counts.items()):
        print(f"  {t}: {c}")

    print(f"\n标题层级 (text_level > 0): {len(headings)}个")
    for level, text in headings[:50]:
        indent = "  " * (level - 1)
        print(f"  {indent}L{level}: {text[:80]}")
    if len(headings) > 50:
        print(f"  ... 还有 {len(headings) - 50} 个标题")

    print(f"\n表格数量: {len(tables)}")
    for i, tbl in enumerate(tables[:15]):
        caption = tbl.get("table_caption", [])
        page = tbl.get("page_idx", "?")
        bbox = tbl.get("bbox", [])
        html_body = tbl.get("table_body", "")
        html_len = len(html_body)
        print(f"  表格{i+1}: page={page}, caption={caption}, bbox={bbox}, HTML长度={html_len}")

    if tables:
        # 保存第一个表格的HTML示例
        sample_path = os.path.join(output_dir, "table_sample.html")
        html_sample = tables[0].get("table_body", "")
        with open(sample_path, "w", encoding="utf-8") as f:
            f.write(html_sample)
        print(f"\n  表格HTML示例已保存到: {sample_path}")
        print(f"  前200字符: {html_sample[:200]}")

    # 保存完整content_list
    cl_path = os.path.join(output_dir, "content_list.json")
    with open(cl_path, "w", encoding="utf-8") as f:
        json.dump(content_list, f, ensure_ascii=False, indent=2)
    print(f"\n  完整content_list已保存到: {cl_path}")


def run_test(page_range, tag):
    """运行一次MinerU API测试"""
    print(f"\n{'='*60}")
    print(f"测试: {tag} (页面范围: {page_range})")
    print(f"{'='*60}")

    if not os.path.exists(PDF_PATH):
        print(f"❌ PDF文件不存在: {PDF_PATH}")
        return None

    # Step 1: 提交解析任务（含page_range）
    print(f"\nStep 1: 提交解析任务 (page_range={page_range})...")
    task_info = submit_parse_task(page_range)
    if task_info.get("code") != 0:
        print(f"❌ 提交失败: {task_info}")
        return None

    task_id = task_info["data"]["task_id"]
    file_url = task_info["data"]["file_url"]
    print(f"  Task ID: {task_id}")

    # Step 2: 上传PDF
    print(f"\nStep 2: 上传PDF文件...")
    if not upload_pdf(file_url, PDF_PATH):
        print("❌ 上传失败，跳过")
        return None

    # Step 3: 轮询结果
    print(f"\nStep 3: 等待提取完成...")
    result = poll_result(task_id, max_wait=300, interval=10)

    # Step 4: 下载并分析
    if result:
        print(f"\nStep 4: 下载并分析结果...")
        return download_and_analyze(result, tag)

    return None


def compare_with_pdfplumber():
    """对比MinerU vs pdfplumber的表格提取效果"""
    print(f"\n{'='*60}")
    print("📊 pdfplumber 对比测试")
    print(f"{'='*60}")

    try:
        import pdfplumber
    except ImportError:
        print("pdfplumber未安装，跳过对比")
        return

    with pdfplumber.open(PDF_PATH) as pdf:
        # 测试MD&A区域的表格（第13-20页）
        print("\npdfplumber提取第13-20页表格:")
        total_tables = 0
        for i in range(12, 20):
            page = pdf.pages[i]
            tables = page.extract_tables()
            if tables:
                for j, tbl in enumerate(tables):
                    total_tables += 1
                    rows = len(tbl)
                    cols = max(len(row) for row in tbl) if tbl else 0
                    # 取第一行作为表头
                    header = tbl[0] if tbl else []
                    header_str = " | ".join(str(c)[:15] for c in header if c)
                    print(f"  第{i+1}页 表格{j+1}: {rows}行 x {cols}列")
                    print(f"    表头: {header_str[:100]}")

        print(f"\npdfplumber共找到 {total_tables} 个表格")


def main():
    print("=" * 60)
    print("MinerU Agent API 测试 - PDF提取效果评估")
    print("=" * 60)
    print(f"测试PDF: {PDF_PATH}")
    print(f"输出目录: {OUTPUT_DIR}")
    print()

    # 先做pdfplumber对比
    compare_with_pdfplumber()

    # 分批测试MinerU
    results = {}
    for tag, page_range in TEST_PAGE_RANGES:
        md_content = run_test(page_range, tag)
        if md_content:
            results[tag] = md_content

    # 汇总评估
    print(f"\n{'='*60}")
    print("📋 评估总结")
    print(f"{'='*60}")
    print(f"\n完成测试: {len(results)}/{len(TEST_PAGE_RANGES)}")
    for tag, md in results.items():
        print(f"  {tag}: {len(md)} 字符")

    if results:
        print("\n💡 下一步:")
        print("  1. 查看输出文件: data/mineru_test/")
        print("  2. 对比MinerU和pdfplumber的表格质量")
        print("  3. 评估是否需要使用Precision API测试更多页面")


if __name__ == "__main__":
    main()
