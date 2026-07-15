"""
PDF提取对照测试 — 本地pdfplumber vs MinerU API

对同一份PDF分别用本地提取(word坐标法)和MinerU API提取财务报表，
逐行逐列对比，发现差异和问题。

用法:
  python scripts/pdf_compare_test.py                          # 默认海螺水泥2024
  python scripts/pdf_compare_test.py --stock 600585 --year 2024
  python scripts/pdf_compare_test.py --stock 600519 --year 2023  # 茅台
  python scripts/pdf_compare_test.py --all                    # 所有有PDF的公司
  python scripts/pdf_compare_test.py --no-mineru              # 仅本地提取+快照对比
  python scripts/pdf_compare_test.py --only-failed            # 仅测试上次失败的公司
"""

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# Windows控制台UTF-8支持
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

DATA_DIR = PROJECT_ROOT / "data" / "test"
SNAPSHOT_DIR = PROJECT_ROOT / "data" / "test" / "snapshots"
OUTPUT_DIR = PROJECT_ROOT / "data" / "test" / "compare_results"
MINERU_API_BASE = "https://mineru.net"

# 三大报表类型
STATEMENT_TYPES = {
    "balance_sheet": "合并资产负债表",
    "income_statement": "合并利润表",
    "cash_flow": "合并现金流量表",
}

# 上次测试有问题的公司/年份组合
FAILED_CASES = {
    ("600519", 2023): ["balance_sheet"],   # 茅台2023资产负债表仅2列
    ("002594", 2023): ["balance_sheet", "income_statement", "cash_flow"],  # 比亚迪2023提取失败
    ("002594", 2024): [],  # 比亚迪2024 IndexError
    ("600036", 2023): ["balance_sheet"],  # 招商银行InvalidIndexError
    ("688981", 2023): [],  # 中芯国际编码异常
    ("688981", 2024): [],  # 中芯国际编码异常
    ("300750", 2024): [],  # 宁德时代IndexError
}


@dataclass
class RowDiff:
    """单行差异"""
    row_index: int
    local_value: str
    mineru_value: str
    column: str
    diff_type: str  # 'value_mismatch', 'missing_in_local', 'missing_in_mineru'


@dataclass
class StatementCompare:
    """单个报表对比结果"""
    statement_key: str
    statement_title: str
    local_cols: int = 0
    local_rows: int = 0
    mineru_cols: int = 0
    mineru_rows: int = 0
    local_success: bool = False
    mineru_success: bool = False
    local_error: str = ""
    mineru_error: str = ""
    row_diffs: list[RowDiff] = field(default_factory=list)
    local_data: Optional[list] = None
    mineru_data: Optional[list] = None
    summary: str = ""


def normalize_number(s: str) -> str:
    """规范化数字字符串以便比较（去逗号、去空格、统一负号）"""
    if not s or s.strip() in ('', '-', '—', '－'):
        return ''
    s = s.strip().replace(',', '').replace('，', '').replace(' ', '')
    # 统一负号
    s = s.replace('−', '-').replace('－', '-').replace('‐', '-')
    # 去掉括号表示的负数，转为负号
    if s.startswith('(') and s.endswith(')'):
        inner = s[1:-1]
        if inner.replace('.', '').replace('-', '').isdigit():
            s = '-' + inner
    return s


def numbers_match(a: str, b: str) -> bool:
    """判断两个数字字符串是否匹配"""
    na = normalize_number(a)
    nb = normalize_number(b)
    if not na and not nb:
        return True
    if not na or not nb:
        return False
    # 尝试数值比较
    try:
        va = float(na)
        vb = float(nb)
        return abs(va - vb) < max(abs(va), abs(vb), 1) * 0.001  # 0.1%容差
    except (ValueError, ZeroDivisionError):
        pass
    return na == nb


def find_item_row(data: list[list[str]], item_name: str) -> int:
    """在二维数据中查找包含指定项目名的行索引"""
    for i, row in enumerate(data):
        if row and item_name in str(row[0]):
            return i
    return -1


# ── 本地提取 ──

def extract_local(pdf_path: str, statement_type: str) -> Optional[dict]:
    """使用本地pdfplumber(word坐标法)提取"""
    from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor

    try:
        with AnnualReportExtractor(pdf_path) as ext:
            df = ext.extract_financial_statement(statement_type)
            if df is None:
                return None
            return {
                "columns": list(df.columns),
                "rows": [list(row) for _, row in df.iterrows()],
                "col_count": len(df.columns),
                "row_count": len(df),
            }
    except Exception as e:
        return {"error": str(e)}


def extract_local_all_strategies(pdf_path: str, statement_type: str) -> dict:
    """使用所有本地策略提取，返回各策略结果"""
    from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor

    results = {}
    try:
        with AnnualReportExtractor(pdf_path) as ext:
            pages = ext.find_pages_by_title(statement_type)
            results["found_pages"] = pages

            if not pages:
                results["error"] = "未找到报表页面"
                return results

            # word坐标法
            try:
                word_tables = ext.extract_tables_by_words(pages)
                if word_tables:
                    best = max(word_tables, key=lambda df: len(df.columns))
                    results["word_coord"] = {
                        "columns": list(best.columns),
                        "rows": [list(row) for _, row in best.iterrows()],
                        "col_count": len(best.columns),
                        "row_count": len(best),
                    }
                else:
                    results["word_coord"] = None
            except Exception as e:
                results["word_coord"] = {"error": str(e)}

            # 传统策略
            try:
                smart_tables = ext.extract_tables_smart(pages)
                if smart_tables:
                    best = max(smart_tables, key=lambda df: len(df.columns))
                    results["smart"] = {
                        "columns": list(best.columns),
                        "rows": [list(row) for _, row in best.iterrows()],
                        "col_count": len(best.columns),
                        "row_count": len(best),
                    }
                else:
                    results["smart"] = None
            except Exception as e:
                results["smart"] = {"error": str(e)}

            # 最终结果
            try:
                df = ext.extract_financial_statement(statement_type)
                if df is not None:
                    results["final"] = {
                        "columns": list(df.columns),
                        "rows": [list(row) for _, row in df.iterrows()],
                        "col_count": len(df.columns),
                        "row_count": len(df),
                    }
                else:
                    results["final"] = None
            except Exception as e:
                results["final"] = {"error": str(e)}

    except Exception as e:
        results["error"] = str(e)

    return results


# ── MinerU提取 ──

def submit_mineru_task(pdf_path: str, page_range: str) -> Optional[str]:
    """提交MinerU解析任务，返回task_id"""
    import requests

    file_name = os.path.basename(pdf_path)
    resp = requests.post(
        f"{MINERU_API_BASE}/api/v1/agent/parse/file",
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
    result = resp.json()
    if result.get("code") != 0:
        print(f"  ❌ MinerU提交失败: {result}")
        return None

    data = result.get("data", {})
    task_id = data.get("task_id")
    file_url = data.get("file_url")

    # 上传PDF
    file_size = os.path.getsize(pdf_path)
    if file_size > 10 * 1024 * 1024:
        print(f"  ⚠️ PDF超过10MB({file_size/1024/1024:.1f}MB)，MinerU Agent API可能不支持")
        return None

    with open(pdf_path, "rb") as f:
        upload_resp = requests.put(file_url, data=f, timeout=120)
    if upload_resp.status_code != 200:
        print(f"  ❌ 上传失败: HTTP {upload_resp.status_code}")
        return None

    return task_id


def poll_mineru_result(task_id: str, max_wait: int = 300, interval: int = 10) -> Optional[dict]:
    """轮询MinerU结果"""
    import requests

    for i in range(max_wait // interval):
        time.sleep(interval)
        try:
            resp = requests.get(
                f"{MINERU_API_BASE}/api/v1/agent/parse/{task_id}",
                timeout=30,
            )
            result = resp.json()
            state = result.get("data", {}).get("state", "unknown")
            elapsed = (i + 1) * interval

            if state == "done":
                return result
            elif state == "failed":
                err_msg = result.get("data", {}).get("err_msg", "")
                print(f"  ❌ MinerU提取失败: {err_msg}")
                return None
            else:
                print(f"  [{elapsed}s] 等待MinerU... state={state}")
        except Exception as e:
            print(f"  轮询出错: {e}")

    print(f"  ⏰ MinerU超时")
    return None


def download_mineru_markdown(result: dict) -> Optional[str]:
    """下载MinerU提取的Markdown内容"""
    import requests

    md_url = result.get("data", {}).get("markdown_url", "")
    if not md_url:
        return None

    resp = requests.get(md_url, timeout=60)
    return resp.content.decode("utf-8")


def parse_mineru_tables(md_content: str) -> list[dict]:
    """从MinerU Markdown中解析HTML表格"""
    from html.parser import HTMLParser

    class TableParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tables = []
            self.current_table = []
            self.current_row = []
            self.current_cell = ""
            self.in_table = False
            self.in_row = False
            self.in_cell = False

        def handle_starttag(self, tag, attrs):
            if tag == "table":
                self.in_table = True
                self.current_table = []
            elif tag == "tr" and self.in_table:
                self.in_row = True
                self.current_row = []
            elif tag in ("td", "th") and self.in_row:
                self.in_cell = True
                self.current_cell = ""

        def handle_endtag(self, tag):
            if tag == "table":
                if self.current_table:
                    self.tables.append(self.current_table)
                self.in_table = False
            elif tag == "tr":
                if self.current_row:
                    self.current_table.append(self.current_row)
                self.in_row = False
            elif tag in ("td", "th"):
                self.current_row.append(self.current_cell.strip())
                self.in_cell = False

        def handle_data(self, data):
            if self.in_cell:
                self.current_cell += data

    parser = TableParser()
    parser.feed(md_content)
    return parser.tables


def find_mineru_statement(tables: list[list[list[str]]],
                          statement_title: str) -> Optional[list[list[str]]]:
    """在MinerU表格列表中找到指定报表"""
    # 搜索包含报表标题的表格
    target_keywords = statement_title.replace("合并", "").replace("母公司", "")

    for table in tables:
        if not table:
            continue
        # 检查第一行或前几行是否包含关键词
        for row in table[:3]:
            row_text = " ".join(str(c) for c in row)
            if target_keywords in row_text:
                return table

    # 也检查标题周围
    for i, table in enumerate(tables):
        if not table:
            continue
        first_row_text = " ".join(str(c) for c in table[0]) if table else ""
        if any(kw in first_row_text for kw in ["项目", "附注"]):
            # 可能是财务报表的数据部分，检查标题是否在前面
            # 这里简单返回
            pass

    return None


def extract_mineru_statement(md_content: str,
                              statement_title: str) -> Optional[dict]:
    """从MinerU Markdown中提取指定报表"""
    tables = parse_mineru_tables(md_content)
    if not tables:
        return None

    # 查找目标报表
    # 财务报表通常是4列：项目、附注、当年、去年
    target = find_mineru_statement(tables, statement_title)
    if target:
        col_count = max(len(row) for row in target) if target else 0
        return {
            "rows": target,
            "col_count": col_count,
            "row_count": len(target),
            "total_tables_found": len(tables),
        }

    # 如果找不到精确匹配，尝试通过列数和内容特征识别
    for table in tables:
        if not table or len(table) < 5:
            continue
        col_count = max(len(row) for row in table)
        if col_count >= 4:
            first_row = table[0]
            if any("项目" in str(c) for c in first_row):
                return {
                    "rows": table,
                    "col_count": col_count,
                    "row_count": len(table),
                    "total_tables_found": len(tables),
                }

    return {"total_tables_found": len(tables), "error": "未找到匹配的报表"}


def extract_mineru(pdf_path: str, statement_title: str,
                   page_range: Optional[str] = None) -> Optional[dict]:
    """使用MinerU API提取指定报表"""
    import requests

    # 如果没有指定页面范围，先本地查找页面
    if page_range is None:
        from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor
        try:
            with AnnualReportExtractor(pdf_path) as ext:
                pages = ext.find_pages_by_title(statement_title)
                if pages:
                    # MinerU Agent API限制20页
                    start = pages[0] + 1  # 转1-based
                    end = min(pages[-1] + 1, start + 19)  # 最多20页
                    page_range = f"{start}-{end}"
                else:
                    # 搜索整份PDF的财务报表区域（通常在100-130页）
                    page_range = "100-120"
        except Exception:
            page_range = "100-120"

    print(f"  MinerU页面范围: {page_range}")

    # 检查是否有缓存的MinerU结果
    cache_key = f"{Path(pdf_path).stem}_{page_range}"
    cache_path = OUTPUT_DIR / "mineru_cache" / f"{cache_key}.md"
    md_content = None

    if cache_path.exists():
        print(f"  使用缓存的MinerU结果: {cache_path}")
        md_content = cache_path.read_text(encoding="utf-8")
    else:
        # 提交MinerU任务
        print(f"  提交MinerU任务...")
        task_id = submit_mineru_task(pdf_path, page_range)
        if not task_id:
            return {"error": "MinerU提交/上传失败"}

        # 轮询结果
        print(f"  等待MinerU提取完成 (task_id={task_id})...")
        result = poll_mineru_result(task_id)
        if not result:
            return {"error": "MinerU提取超时或失败"}

        # 下载Markdown
        md_content = download_mineru_markdown(result)
        if not md_content:
            return {"error": "MinerU Markdown下载失败"}

        # 缓存
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(md_content, encoding="utf-8")
        print(f"  ✅ MinerU结果已缓存: {cache_path}")

    # 解析报表
    return extract_mineru_statement(md_content, statement_title)


# ── 对比逻辑 ──

def compare_statements(local: Optional[dict],
                       mineru: Optional[dict],
                       statement_key: str,
                       statement_title: str) -> StatementCompare:
    """对比本地和MinerU提取结果"""
    cmp = StatementCompare(
        statement_key=statement_key,
        statement_title=statement_title,
    )

    # 检查提取是否成功
    if local and "error" not in local:
        cmp.local_success = True
        cmp.local_cols = local.get("col_count", 0)
        cmp.local_rows = local.get("row_count", 0)
        cmp.local_data = local.get("rows", [])
    elif local and "error" in local:
        cmp.local_error = local["error"]

    if mineru and "error" not in mineru:
        cmp.mineru_success = True
        cmp.mineru_cols = mineru.get("col_count", 0)
        cmp.mineru_rows = mineru.get("row_count", 0)
        cmp.mineru_data = mineru.get("rows", [])
    elif mineru and "error" in mineru:
        cmp.mineru_error = mineru["error"]

    # 如果两边都成功，逐行对比
    if cmp.local_success and cmp.mineru_success:
        compare_rows(cmp)

    # 生成摘要
    if cmp.local_success and cmp.mineru_success:
        if not cmp.row_diffs:
            cmp.summary = "✅ 完全匹配"
        else:
            cmp.summary = f"⚠️ {len(cmp.row_diffs)}处差异"
    elif cmp.local_success and not cmp.mineru_success:
        cmp.summary = f"🔵 仅本地成功({cmp.local_cols}列×{cmp.local_rows}行)"
    elif not cmp.local_success and cmp.mineru_success:
        cmp.summary = f"🟢 仅MinerU成功({cmp.mineru_cols}列×{cmp.mineru_rows}行)"
    else:
        cmp.summary = "❌ 两者均失败"

    return cmp


def compare_rows(cmp: StatementCompare):
    """逐行对比数据"""
    local_data = cmp.local_data or []
    mineru_data = cmp.mineru_data or []

    # 建立MinerU数据的项目名索引
    mineru_index = {}
    for i, row in enumerate(mineru_data):
        if row:
            key = str(row[0]).strip()
            if key:
                mineru_index[key] = (i, row)

    # 逐行对比本地数据
    for i, local_row in enumerate(local_data):
        if not local_row:
            continue
        item_name = str(local_row[0]).strip()
        if not item_name:
            continue

        # 在MinerU中查找对应行
        mineru_match = None
        # 精确匹配
        if item_name in mineru_index:
            mineru_match = mineru_index[item_name][1]
        else:
            # 模糊匹配：去除空格和标点
            clean_name = re.sub(r'[\s　]', '', item_name)
            for mk, (mi, mr) in mineru_index.items():
                clean_mk = re.sub(r'[\s　]', '', mk)
                if clean_name == clean_mk or clean_name in clean_mk or clean_mk in clean_name:
                    mineru_match = mr
                    break

        if mineru_match is None:
            # 本地有但MinerU没有
            cmp.row_diffs.append(RowDiff(
                row_index=i,
                local_value=item_name,
                mineru_value="",
                column="项目",
                diff_type="missing_in_mineru",
            ))
            continue

        # 逐列对比数值（跳过第0列项目名和第1列附注）
        for col_idx in range(2, min(len(local_row), len(mineru_match))):
            if col_idx >= len(local_row) or col_idx >= len(mineru_match):
                continue
            lv = str(local_row[col_idx]).strip()
            mv = str(mineru_match[col_idx]).strip()

            if not lv and not mv:
                continue  # 都是空

            if not numbers_match(lv, mv):
                cmp.row_diffs.append(RowDiff(
                    row_index=i,
                    local_value=lv,
                    mineru_value=mv,
                    column=f"列{col_idx}",
                    diff_type="value_mismatch",
                ))

    # 检查MinerU有但本地没有的行
    local_keys = set()
    for row in local_data:
        if row:
            key = re.sub(r'[\s　]', '', str(row[0]).strip())
            if key:
                local_keys.add(key)

    for mk, (mi, mr) in mineru_index.items():
        clean_mk = re.sub(r'[\s　]', '', mk)
        if clean_mk and clean_mk not in local_keys:
            cmp.row_diffs.append(RowDiff(
                row_index=mi,
                local_value="",
                mineru_value=mk,
                column="项目",
                diff_type="missing_in_local",
            ))


def get_pdf_files() -> dict[tuple[str, int], str]:
    """获取所有可用的PDF文件"""
    files = {}
    if DATA_DIR.exists():
        for f in DATA_DIR.glob("*.pdf"):
            # 解析文件名: 600585_2024_年报.pdf
            parts = f.stem.split("_")
            if len(parts) >= 2:
                stock_id = parts[0]
                try:
                    year = int(parts[1])
                    files[(stock_id, year)] = str(f)
                except ValueError:
                    pass
    return files


def diagnose_failure(pdf_path: str, stock_id: str, year: int,
                     statement_key: str) -> dict:
    """诊断本地提取失败的原因"""
    statement_title = STATEMENT_TYPES.get(statement_key, statement_key)
    diagnosis = {"statement_key": statement_key, "statement_title": statement_title}

    try:
        from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor

        with AnnualReportExtractor(pdf_path) as ext:
            # Step 1: 能否找到页面
            pages = ext.find_pages_by_title(statement_title)
            diagnosis["found_pages"] = pages

            if not pages:
                # 尝试关键词搜索
                keywords = [statement_title.replace("合并", "")]
                pages2 = ext.find_table_pages_fast(keywords)
                diagnosis["keyword_search_pages"] = pages2

                # 搜索页面文本
                for p in range(min(ext.page_count, 200)):
                    page = ext._pdf.pages[p]
                    text = page.extract_text() or ""
                    if statement_title in text:
                        diagnosis.setdefault("text_search_pages", []).append(p)
                return diagnosis

            # Step 2: word坐标法详情
            try:
                word_tables = ext.extract_tables_by_words(pages)
                if word_tables:
                    diagnosis["word_coord_tables"] = []
                    for df in word_tables:
                        diagnosis["word_coord_tables"].append({
                            "col_count": len(df.columns),
                            "row_count": len(df),
                            "columns": list(df.columns),
                            "first_5_rows": [list(row) for _, row in df.head(5).iterrows()],
                        })
                else:
                    diagnosis["word_coord_tables"] = []
                    # 提取页面words诊断
                    for p in pages[:2]:
                        page = ext._pdf.pages[p]
                        words = page.extract_words(x_tolerance=3, y_tolerance=3)
                        diagnosis.setdefault("page_words_count", {})[p] = len(words)
            except Exception as e:
                diagnosis["word_coord_error"] = str(e)

            # Step 3: 传统策略详情
            try:
                smart_tables = ext.extract_tables_smart(pages)
                if smart_tables:
                    diagnosis["smart_tables"] = []
                    for df in smart_tables:
                        diagnosis["smart_tables"].append({
                            "col_count": len(df.columns),
                            "row_count": len(df),
                            "columns": list(df.columns),
                        })
                else:
                    diagnosis["smart_tables"] = []
            except Exception as e:
                diagnosis["smart_error"] = str(e)

            # Step 4: 最终结果
            try:
                df = ext.extract_financial_statement(statement_title)
                if df is not None:
                    diagnosis["final_result"] = {
                        "col_count": len(df.columns),
                        "row_count": len(df),
                        "columns": list(df.columns),
                        "first_5_rows": [list(row) for _, row in df.head(5).iterrows()],
                    }
                else:
                    diagnosis["final_result"] = None
            except Exception as e:
                diagnosis["final_error"] = str(e)
                import traceback
                diagnosis["final_traceback"] = traceback.format_exc()

    except Exception as e:
        diagnosis["extractor_error"] = str(e)
        import traceback
        diagnosis["extractor_traceback"] = traceback.format_exc()

    return diagnosis


# ── 主逻辑 ──

def run_compare(stock_id: str, year: int, pdf_path: str,
                use_mineru: bool = True,
                diagnose: bool = False) -> list[StatementCompare]:
    """对单个公司年份运行对比测试"""
    print(f"\n{'='*70}")
    print(f"📊 对比测试: {stock_id} {year}年 — {pdf_path}")
    print(f"{'='*70}")

    results = []

    for stmt_key, stmt_title in STATEMENT_TYPES.items():
        print(f"\n── {stmt_title} ({stmt_key}) ──")

        # 本地提取
        print(f"  本地提取中...")
        local_result = extract_local(pdf_path, stmt_title)
        if local_result and "error" not in local_result:
            print(f"  ✅ 本地: {local_result['col_count']}列 × {local_result['row_count']}行")
        elif local_result and "error" in local_result:
            print(f"  ❌ 本地错误: {local_result['error'][:100]}")
        else:
            print(f"  ❌ 本地提取返回None")

        # MinerU提取
        mineru_result = None
        if use_mineru:
            print(f"  MinerU提取中...")
            try:
                mineru_result = extract_mineru(pdf_path, stmt_title)
                if mineru_result and "error" not in mineru_result:
                    print(f"  ✅ MinerU: {mineru_result['col_count']}列 × {mineru_result['row_count']}行 (共找到{mineru_result.get('total_tables_found', '?')}个表格)")
                elif mineru_result and "error" in mineru_result:
                    print(f"  ❌ MinerU错误: {mineru_result['error'][:100]}")
                else:
                    print(f"  ❌ MinerU未找到报表")
            except Exception as e:
                print(f"  ❌ MinerU异常: {e}")
                mineru_result = {"error": str(e)}

        # 对比
        cmp = compare_statements(local_result, mineru_result, stmt_key, stmt_title)
        results.append(cmp)
        print(f"  📋 结论: {cmp.summary}")

        # 如果有问题，进行诊断
        if diagnose or (not cmp.local_success and local_result is None):
            print(f"  🔍 诊断中...")
            diag = diagnose_failure(pdf_path, stock_id, year, stmt_key)
            cmp.metadata = {"diagnosis": diag}
            # 输出诊断摘要
            if "found_pages" in diag:
                print(f"    找到页面: {diag['found_pages']}")
            if "word_coord_error" in diag:
                print(f"    word坐标法错误: {diag['word_coord_error'][:100]}")
            if "final_error" in diag:
                print(f"    最终提取错误: {diag['final_error'][:100]}")
            if "final_traceback" in diag:
                # 提取关键错误行
                for line in diag["final_traceback"].split("\n"):
                    if "Error" in line or "error" in line:
                        print(f"    {line.strip()}")

        # 输出差异详情
        if cmp.row_diffs:
            print(f"  差异详情 (前10条):")
            for diff in cmp.row_diffs[:10]:
                if diff.diff_type == "value_mismatch":
                    print(f"    行{diff.row_index} {diff.column}: 本地='{diff.local_value}' vs MinerU='{diff.mineru_value}'")
                elif diff.diff_type == "missing_in_mineru":
                    print(f"    行{diff.row_index}: 本地有'{diff.local_value}'，MinerU缺失")
                elif diff.diff_type == "missing_in_local":
                    print(f"    行{diff.row_index}: MinerU有'{diff.mineru_value}'，本地缺失")

    return results


def main():
    parser = argparse.ArgumentParser(description="PDF提取对照测试: 本地 vs MinerU")
    parser.add_argument("--stock", default="600585", help="股票代码 (默认600585)")
    parser.add_argument("--year", type=int, default=2024, help="年份 (默认2024)")
    parser.add_argument("--all", action="store_true", help="测试所有有PDF的公司")
    parser.add_argument("--only-failed", action="store_true", help="仅测试上次失败的公司")
    parser.add_argument("--no-mineru", action="store_true", help="不调用MinerU API")
    parser.add_argument("--diagnose", action="store_true", help="对失败案例进行深度诊断")
    parser.add_argument("--output", default=None, help="输出文件路径")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    pdf_files = get_pdf_files()
    if not pdf_files:
        print("❌ 未找到测试PDF文件")
        return

    # 确定测试范围
    test_cases = []
    if args.only_failed:
        for (sid, yr), stmts in FAILED_CASES.items():
            if (sid, yr) in pdf_files:
                test_cases.append((sid, yr, pdf_files[(sid, yr)]))
            else:
                print(f"⚠️ 跳过 {sid} {yr} (PDF不存在)")
    elif args.all:
        for (sid, yr), path in sorted(pdf_files.items()):
            test_cases.append((sid, yr, path))
    else:
        key = (args.stock, args.year)
        if key in pdf_files:
            test_cases.append((args.stock, args.year, pdf_files[key]))
        else:
            print(f"❌ 未找到 {args.stock} {args.year} 的PDF")
            print(f"可用: {list(pdf_files.keys())}")
            return

    print(f"📋 测试范围: {len(test_cases)} 个公司年份组合")
    print(f"📋 MinerU: {'启用' if not args.no_mineru else '禁用'}")

    # 运行对比
    all_results = {}
    for stock_id, year, pdf_path in test_cases:
        results = run_compare(
            stock_id, year, pdf_path,
            use_mineru=not args.no_mineru,
            diagnose=args.diagnose,
        )
        all_results[f"{stock_id}_{year}"] = results

    # 汇总报告
    print(f"\n\n{'='*70}")
    print("📊 对照测试汇总")
    print(f"{'='*70}")

    summary_lines = []
    for key, results in all_results.items():
        print(f"\n{key}:")
        for cmp in results:
            marker = "✅" if "完全匹配" in cmp.summary else "⚠️" if "差异" in cmp.summary else "❌"
            print(f"  {marker} {cmp.statement_title}: {cmp.summary}")
            summary_lines.append(f"{key}|{cmp.statement_key}|{cmp.summary}")

    # 保存结果
    output_path = args.output or str(OUTPUT_DIR / f"compare_{time.strftime('%Y%m%d_%H%M%S')}.json")
    output_data = {}
    for key, results in all_results.items():
        output_data[key] = []
        for cmp in results:
            output_data[key].append({
                "statement_key": cmp.statement_key,
                "statement_title": cmp.statement_title,
                "local_cols": cmp.local_cols,
                "local_rows": cmp.local_rows,
                "mineru_cols": cmp.mineru_cols,
                "mineru_rows": cmp.mineru_rows,
                "local_success": cmp.local_success,
                "mineru_success": cmp.mineru_success,
                "local_error": cmp.local_error,
                "mineru_error": cmp.mineru_error,
                "diff_count": len(cmp.row_diffs),
                "diffs": [
                    {
                        "row_index": d.row_index,
                        "local_value": d.local_value,
                        "mineru_value": d.mineru_value,
                        "column": d.column,
                        "diff_type": d.diff_type,
                    }
                    for d in cmp.row_diffs
                ],
                "summary": cmp.summary,
                "diagnosis": getattr(cmp, 'metadata', {}).get("diagnosis"),
            })

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)
    print(f"\n📁 结果已保存: {output_path}")

    # 保存简明汇总
    summary_path = output_path.replace(".json", "_summary.txt")
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write("PDF提取对照测试汇总\n")
        f.write("=" * 60 + "\n\n")
        for line in summary_lines:
            f.write(line + "\n")
    print(f"📁 汇总已保存: {summary_path}")


if __name__ == "__main__":
    main()
