# -*- coding: utf-8 -*-
"""PDF提取全面测试脚本

多公司、多年度的PDF表格提取测试，采用基准快照逐行验证：
1. 首次运行：提取三大报表全量数据，保存为基准快照（JSON）
2. 后续运行：与基准快照逐行逐列对比，任何差异即报告

用法:
  python scripts/pdf_extraction_test.py                    # 全量测试
  python scripts/pdf_extraction_test.py --company 600585   # 指定公司
  python scripts/pdf_extraction_test.py --year 2024        # 指定年份
  python scripts/pdf_extraction_test.py --download-only    # 仅下载PDF
  python scripts/pdf_extraction_test.py --update-snapshot  # 重新生成快照
  python scripts/pdf_extraction_test.py --no-download      # 不下载，仅测试本地PDF
"""

import sys
import io
import json
import argparse
import logging
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional

# 确保项目根目录在 Python 路径中
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import yaml
import pandas as pd

# Windows 控制台 UTF-8 输出
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

# ── 项目路径（已在文件顶部定义 PROJECT_ROOT） ──
CONFIG_DIR = PROJECT_ROOT / 'xueqiu_finance' / 'config'
DATA_DIR = PROJECT_ROOT / 'data' / 'test'
DATA_ROOT = PROJECT_ROOT / 'data'  # 也搜索 data/ 根目录的PDF
SNAPSHOT_DIR = PROJECT_ROOT / 'data' / 'test_snapshots'
RESULTS_DIR = PROJECT_ROOT / 'data' / 'test_results'


# ══════════════════════════════════════════════════════════════
# 数据结构
# ══════════════════════════════════════════════════════════════

@dataclass
class TestResult:
    """单次测试结果"""
    stock_id: str
    year: int
    company_name: str
    industry: str
    statement_key: str       # balance_sheet / income_statement / cash_flow
    statement_title: str     # 合并资产负债表 等
    status: str = 'PENDING'  # PASS / PARTIAL / FAIL / ERROR / NO_SNAPSHOT
    col_count: int = 0
    row_count: int = 0
    items_found: list = field(default_factory=list)
    items_missing: list = field(default_factory=list)
    snapshot_diff: dict = field(default_factory=dict)
    error: str = ''
    duration_ms: int = 0


@dataclass
class StatementSnapshot:
    """报表快照：完整行列数据"""
    stock_id: str
    year: int
    statement_key: str
    statement_title: str
    col_count: int
    row_count: int
    columns: list            # 列名列表
    rows: list               # 每行数据 [[val1, val2, ...], ...]
    created_at: str = ''


# ══════════════════════════════════════════════════════════════
# 配置加载
# ══════════════════════════════════════════════════════════════

def load_test_config() -> dict:
    """加载测试公司配置"""
    config_path = CONFIG_DIR / 'test_companies.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def get_required_items(statement_type: dict, industry: str) -> list[str]:
    """获取行业对应的必检项目"""
    items_config = statement_type.get('required_items', {})
    return items_config.get(industry, items_config.get('default', []))


# ══════════════════════════════════════════════════════════════
# PDF下载
# ══════════════════════════════════════════════════════════════

def find_existing_pdf(stock_id: str, year: int) -> Optional[Path]:
    """在多个目录中查找已有的PDF文件

    搜索顺序: data/test/ → data/ 根目录
    严格匹配文件名: {stock_id}_{year}_年报.pdf
    """
    candidates = [
        DATA_DIR / f"{stock_id}_{year}_年报.pdf",
        DATA_ROOT / f"{stock_id}_{year}_年报.pdf",
    ]
    for path in candidates:
        if path.exists() and path.stat().st_size > 0:
            return path
    return None


def ensure_test_pdf(stock_id: str, year: int, data_dir: Path,
                    delay: float = 0.5, timeout: int = 60) -> Optional[Path]:
    """确保测试PDF存在，缺失则从新浪财经下载

    搜索优先级: 本地已有 → 新浪下载
    下载后保存到 data/test/ 目录。

    Args:
        stock_id: 股票代码
        year: 年份
        data_dir: PDF存储目录
        delay: 下载间隔（秒）
        timeout: 单个PDF下载超时

    Returns:
        PDF文件路径，失败返回None
    """
    # 先在多个目录搜索已有的PDF
    existing = find_existing_pdf(stock_id, year)
    if existing:
        logger.info("  ✓ 本地已有: %s", existing.name)
        # 如果文件不在标准目录，复制一份到 data/test/
        target = data_dir / f"{stock_id}_{year}_年报.pdf"
        if existing != target and not target.exists():
            import shutil
            shutil.copy2(existing, target)
            logger.info("  ✓ 复制到: %s", target.name)
        return existing

    logger.info("  ↓ 下载: %s_%d_年报.pdf", stock_id, year)
    target_path = data_dir / f"{stock_id}_{year}_年报.pdf"

    try:
        from xueqiu_finance.collectors.reports.web_extractor import (
            SinaBulletinFetcher,
            SinaReportAnalyzer,
        )

        fetcher = SinaBulletinFetcher(use_cache=True)
        announcements = fetcher.get_announcement_list(stock_id, report_type='ndbg')

        # 查找目标年份的公告（优先A股简体中文版）
        # 排除规则：英文版、港股版、中英双语版
        target_ann = None
        for ann in announcements:
            if ann.year == year:
                title = ann.title or ''
                # 排除非A股简体中文版公告
                if any(kw in title for kw in ['英文', 'English', '港股', 'H股', '双语', '中英文']):
                    continue
                # 优先选择标题含"年度报告"或"年报"的A股版
                if '年报' in title or '年度报告' in title:
                    target_ann = ann
                    break
        # 如果没找到标准A股版，找第一个非排除的
        if not target_ann:
            for ann in announcements:
                if ann.year == year:
                    title = ann.title or ''
                    if any(kw in title for kw in ['英文', 'English', '港股', 'H股', '双语', '中英文']):
                        continue
                    target_ann = ann
                    break
        # 最后回退到第一个匹配的
        if not target_ann:
            for ann in announcements:
                if ann.year == year:
                    target_ann = ann
                    break

        if not target_ann:
            logger.warning("  ✗ 未找到公告: %s 年报 %d", stock_id, year)
            return None

        # 获取PDF URL
        pdf_url = fetcher.get_pdf_url(target_ann.ann_id)
        if not pdf_url:
            logger.warning("  ✗ 未获取PDF链接: %s %d", stock_id, year)
            return None

        # 下载
        analyzer = SinaReportAnalyzer(industry='default')
        downloaded = analyzer._download_pdf(pdf_url, save_dir=str(data_dir))

        if downloaded and downloaded.exists():
            # 重命名为标准格式
            if downloaded != target_path:
                downloaded.rename(target_path)
            logger.info("  ✓ 下载完成: %s (%.1f MB)",
                        target_path.name, target_path.stat().st_size / 1024 / 1024)
            time.sleep(delay)  # 防限流
            return target_path
        else:
            logger.warning("  ✗ 下载失败: %s %d", stock_id, year)
            return None

    except Exception as e:
        logger.warning("  ✗ 下载异常: %s %d — %s", stock_id, year, e)
        return None


# ══════════════════════════════════════════════════════════════
# 提取验证器
# ══════════════════════════════════════════════════════════════

class ExtractionVerifier:
    """PDF表格提取验证器"""

    def __init__(self, snapshot_dir: Path, update_snapshot: bool = False):
        self.snapshot_dir = snapshot_dir
        self.update_snapshot = update_snapshot

    def verify_financial_statement(self, pdf_path: str, stock_id: str,
                                   year: int, company_name: str, industry: str,
                                   statement_type: dict) -> TestResult:
        """验证单个财务报表提取

        流程:
        1. 使用 extract_financial_statement() 提取
        2. 检查结构完整性（列数、必检项目）
        3. 加载或生成基准快照
        4. 逐行逐列对比

        Args:
            pdf_path: PDF文件路径
            stock_id: 股票代码
            year: 年份
            company_name: 公司名称
            industry: 行业标识
            statement_type: 报表类型配置（来自test_companies.yaml）
        """
        key = statement_type['key']
        title = statement_type['title']
        alt_titles = statement_type.get('alt_titles', [])
        required = get_required_items(statement_type, industry)

        result = TestResult(
            stock_id=stock_id, year=year, company_name=company_name,
            industry=industry, statement_key=key, statement_title=title,
        )

        t0 = time.time()

        try:
            from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor

            with AnnualReportExtractor(pdf_path) as ext:
                # 尝试主标题和备选标题
                df = None
                used_title = title
                for t in [title] + alt_titles:
                    pages = ext.find_pages_by_title(t)
                    if pages:
                        df = ext.extract_financial_statement(t)
                        used_title = t
                        break

            if df is None:
                result.status = 'FAIL'
                result.error = f'未找到报表: {title}'
                result.duration_ms = int((time.time() - t0) * 1000)
                return result

            result.col_count = len(df.columns)
            result.row_count = len(df)

            # 检查必检项目
            first_col = df.iloc[:, 0].astype(str).str.strip()
            for item in required:
                if any(item in val for val in first_col):
                    result.items_found.append(item)
                else:
                    result.items_missing.append(item)

            # 生成当前快照
            current = StatementSnapshot(
                stock_id=stock_id, year=year,
                statement_key=key, statement_title=used_title,
                col_count=result.col_count, row_count=result.row_count,
                columns=[str(c) for c in df.columns],
                rows=[[str(v) for v in row] for row in df.values],
                created_at=datetime.now().isoformat(),
            )

            # 对比基准快照
            snapshot_path = self._snapshot_path(stock_id, year, key)
            if snapshot_path.exists() and not self.update_snapshot:
                # 加载基准快照
                baseline = self._load_snapshot(snapshot_path)
                diff = self._compare_snapshots(baseline, current)
                result.snapshot_diff = diff

                if diff['match']:
                    result.status = 'PASS'
                else:
                    result.status = 'PARTIAL' if diff['structural_match'] else 'FAIL'
            else:
                # 无快照或更新模式：保存当前结果为快照
                self._save_snapshot(snapshot_path, current)
                result.status = 'NO_SNAPSHOT'

        except Exception as e:
            result.status = 'ERROR'
            result.error = str(e)
            logger.debug("异常详情:", exc_info=True)

        result.duration_ms = int((time.time() - t0) * 1000)
        return result

    def verify_main_business(self, pdf_path: str, stock_id: str,
                             year: int, company_name: str,
                             industry: str) -> TestResult:
        """验证主营业务表格提取"""
        result = TestResult(
            stock_id=stock_id, year=year, company_name=company_name,
            industry=industry, statement_key='main_business',
            statement_title='主营业务',
        )

        t0 = time.time()

        try:
            from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor

            with AnnualReportExtractor(pdf_path) as ext:
                tables = ext.extract_main_business_tables()

            if not tables:
                result.status = 'FAIL'
                result.error = '未找到主营业务表格'
                result.duration_ms = int((time.time() - t0) * 1000)
                return result

            result.col_count = max(len(t.columns) for t in tables) if tables else 0
            result.row_count = sum(len(t) for t in tables)

            # 检查子表类型
            sub_types = ['分行业', '分产品', '分品种', '分地区', '分销售模式']
            for t in tables:
                if len(t) == 0:
                    continue
                text = ' '.join(str(v) for v in t.iloc[0] if pd.notna(v))
                for st in sub_types:
                    if st in text and st not in result.items_found:
                        result.items_found.append(st)

            # 生成快照（多表合并为一个快照）
            all_rows = []
            for i, t in enumerate(tables):
                all_rows.append([f'=== 表格{i+1}: {len(t)}行 x {len(t.columns)}列 ==='])
                all_rows.append([str(c) for c in t.columns])
                for _, row in t.iterrows():
                    all_rows.append([str(v) for v in row])

            current = StatementSnapshot(
                stock_id=stock_id, year=year,
                statement_key='main_business', statement_title='主营业务',
                col_count=result.col_count, row_count=result.row_count,
                columns=['combined'],
                rows=all_rows,
                created_at=datetime.now().isoformat(),
            )

            snapshot_path = self._snapshot_path(stock_id, year, 'main_business')
            if snapshot_path.exists() and not self.update_snapshot:
                baseline = self._load_snapshot(snapshot_path)
                diff = self._compare_snapshots(baseline, current)
                result.snapshot_diff = diff
                result.status = 'PASS' if diff['match'] else 'PARTIAL'
            else:
                self._save_snapshot(snapshot_path, current)
                result.status = 'NO_SNAPSHOT'

        except Exception as e:
            result.status = 'ERROR'
            result.error = str(e)

        result.duration_ms = int((time.time() - t0) * 1000)
        return result

    # ── 快照管理 ──

    def _snapshot_path(self, stock_id: str, year: int, key: str) -> Path:
        """快照文件路径"""
        return self.snapshot_dir / f"{stock_id}_{year}_{key}.json"

    def _save_snapshot(self, path: Path, snapshot: StatementSnapshot):
        """保存快照到JSON"""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(asdict(snapshot), f, ensure_ascii=False, indent=2)

    def _load_snapshot(self, path: Path) -> StatementSnapshot:
        """从JSON加载快照"""
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return StatementSnapshot(**data)

    def _compare_snapshots(self, baseline: StatementSnapshot,
                           current: StatementSnapshot) -> dict:
        """逐行逐列对比两个快照

        返回:
            {
                'match': bool,              # 完全匹配
                'structural_match': bool,   # 结构匹配（行列数一致）
                'col_diff': {...},          # 列差异
                'row_diff': {...},          # 行差异
                'value_diffs': [...]        # 数值差异详情
            }
        """
        diff = {
            'match': True,
            'structural_match': True,
            'col_diff': {},
            'row_diff': {},
            'value_diffs': [],
        }

        # 结构对比
        if baseline.col_count != current.col_count:
            diff['structural_match'] = False
            diff['match'] = False
            diff['col_diff'] = {
                'baseline': baseline.col_count,
                'current': current.col_count,
            }

        if baseline.row_count != current.row_count:
            diff['structural_match'] = False
            diff['match'] = False
            diff['row_diff'] = {
                'baseline': baseline.row_count,
                'current': current.row_count,
            }

        # 列名对比
        if baseline.columns != current.columns:
            diff['match'] = False
            diff['col_diff']['names'] = {
                'baseline': baseline.columns,
                'current': current.columns,
            }

        # 逐行逐列数值对比
        if baseline.rows and current.rows:
            max_rows = max(len(baseline.rows), len(current.rows))
            for i in range(min(len(baseline.rows), len(current.rows))):
                b_row = baseline.rows[i]
                c_row = current.rows[i]
                max_cols = max(len(b_row), len(c_row))
                for j in range(min(len(b_row), len(c_row))):
                    b_val = b_row[j].strip()
                    c_val = c_row[j].strip()
                    if b_val != c_val:
                        diff['match'] = False
                        diff['value_diffs'].append({
                            'row': i,
                            'col': j,
                            'baseline': b_val,
                            'current': c_val,
                        })

            # 限制差异详情数量（避免输出过长）
            if len(diff['value_diffs']) > 50:
                diff['value_diffs_truncated'] = True
                diff['value_diffs'] = diff['value_diffs'][:50]

        return diff

    def verify_keyword_table(self, pdf_path: str, stock_id: str,
                             year: int, company_name: str, industry: str,
                             table_config: dict) -> TestResult:
        """验证按关键词搜索的表格提取

        测试 extract_by_keywords() 方法，适用于年报中除三大报表外的
        其他表格（主要财务指标、分行业、分地区、期间费用等）。

        Args:
            pdf_path: PDF文件路径
            stock_id: 股票代码
            year: 年份
            company_name: 公司名称
            industry: 行业标识
            table_config: 表格配置（来自test_companies.yaml other_tables节）
        """
        key = table_config['key']
        title = table_config['title']
        keywords = table_config['keywords']
        match_all = table_config.get('match_all', False)
        min_cols = table_config.get('min_cols', 3)

        result = TestResult(
            stock_id=stock_id, year=year, company_name=company_name,
            industry=industry, statement_key=key, statement_title=title,
        )

        t0 = time.time()

        try:
            from xueqiu_finance.collectors.reports.pdf_extractor import AnnualReportExtractor

            with AnnualReportExtractor(pdf_path) as ext:
                # 使用 start_ratio=0 从头搜索（子表格可能在年报前15%的章节中）
                tables = ext.extract_by_keywords(
                    keywords=keywords,
                    match_all=match_all,
                    start_ratio=0.0,
                )

            if not tables:
                # 某些表格不一定存在（如银行业没有分行业表），不算FAIL
                result.status = 'FAIL'
                result.error = f'未找到表格: {title}'
                result.duration_ms = int((time.time() - t0) * 1000)
                return result

            # 选列数最多的表格
            best = max(tables, key=lambda t: len(t.columns))
            result.col_count = len(best.columns)
            result.row_count = len(best)

            # 检查列数是否达标
            if result.col_count < min_cols:
                result.status = 'FAIL'
                result.error = f'列数不足: {result.col_count} < {min_cols}'
                result.duration_ms = int((time.time() - t0) * 1000)
                return result

            # 生成快照
            all_rows = []
            for i, t in enumerate(tables):
                all_rows.append([f'=== 表格{i+1}: {len(t)}行 x {len(t.columns)}列 ==='])
                all_rows.append([str(c) for c in t.columns])
                for _, row in t.iterrows():
                    all_rows.append([str(v) for v in row])

            current = StatementSnapshot(
                stock_id=stock_id, year=year,
                statement_key=key, statement_title=title,
                col_count=result.col_count, row_count=result.row_count,
                columns=['combined'],
                rows=all_rows,
                created_at=datetime.now().isoformat(),
            )

            snapshot_path = self._snapshot_path(stock_id, year, key)
            if snapshot_path.exists() and not self.update_snapshot:
                baseline = self._load_snapshot(snapshot_path)
                diff = self._compare_snapshots(baseline, current)
                result.snapshot_diff = diff
                result.status = 'PASS' if diff['match'] else 'PARTIAL'
            else:
                self._save_snapshot(snapshot_path, current)
                result.status = 'NO_SNAPSHOT'

        except Exception as e:
            result.status = 'ERROR'
            result.error = str(e)

        result.duration_ms = int((time.time() - t0) * 1000)
        return result


# ══════════════════════════════════════════════════════════════
# 结果收集器
# ══════════════════════════════════════════════════════════════

class TestResultCollector:
    """测试结果收集与汇总"""

    def __init__(self):
        self.results: list[TestResult] = []

    def record(self, result: TestResult):
        self.results.append(result)

    def summary(self) -> str:
        """生成汇总报告"""
        lines = []
        lines.append("=" * 70)
        lines.append("PDF提取测试汇总报告")
        lines.append("=" * 70)

        # 按公司分组
        companies = {}
        for r in self.results:
            key = f"{r.stock_id} {r.company_name}"
            companies.setdefault(key, []).append(r)

        for company_key, results in companies.items():
            lines.append(f"\n{company_key}")
            lines.append("-" * 50)

            # 按年份分组
            by_year = {}
            for r in results:
                by_year.setdefault(r.year, []).append(r)

            for year in sorted(by_year):
                year_results = by_year[year]
                for r in year_results:
                    status_icon = {
                        'PASS': '✅', 'PARTIAL': '⚠️', 'FAIL': '❌',
                        'ERROR': '💥', 'NO_SNAPSHOT': '📸',
                    }.get(r.status, '?')

                    stmt_name = r.statement_title
                    col_info = f"{r.col_count}列{r.row_count}行"

                    line = f"  {year} | {status_icon} {r.status:12s} | {stmt_name:12s} | {col_info}"
                    if r.items_missing:
                        line += f" | 缺项: {','.join(r.items_missing[:3])}"
                    if r.snapshot_diff and not r.snapshot_diff.get('match', True):
                        nd = len(r.snapshot_diff.get('value_diffs', []))
                        line += f" | 差异: {nd}处"
                    if r.error:
                        line += f" | {r.error[:40]}"
                    lines.append(line)

        # 总体统计
        lines.append("\n" + "=" * 70)
        total = len(self.results)
        passed = sum(1 for r in self.results if r.status == 'PASS')
        partial = sum(1 for r in self.results if r.status == 'PARTIAL')
        failed = sum(1 for r in self.results if r.status == 'FAIL')
        errors = sum(1 for r in self.results if r.status == 'ERROR')
        no_snap = sum(1 for r in self.results if r.status == 'NO_SNAPSHOT')

        lines.append(f"总计: {total} 项测试")
        lines.append(f"  ✅ PASS: {passed}  ⚠️ PARTIAL: {partial}  ❌ FAIL: {failed}  💥 ERROR: {errors}  📸 快照生成: {no_snap}")

        # 按报表类型统计
        by_type = {}
        for r in self.results:
            by_type.setdefault(r.statement_key, []).append(r)
        lines.append("\n按报表类型:")
        for key in sorted(by_type):
            type_results = by_type[key]
            type_pass = sum(1 for r in type_results if r.status == 'PASS')
            lines.append(f"  {key}: {type_pass}/{len(type_results)} PASS")

        # 失败详情
        failed_results = [r for r in self.results if r.status in ('FAIL', 'ERROR')]
        if failed_results:
            lines.append("\n失败详情:")
            for r in failed_results:
                lines.append(f"  {r.stock_id} {r.year} {r.statement_key}: {r.error}")

        # 差异详情
        diff_results = [r for r in self.results
                       if r.snapshot_diff and not r.snapshot_diff.get('match', True)]
        if diff_results:
            lines.append("\n快照差异:")
            for r in diff_results:
                diff = r.snapshot_diff
                lines.append(f"  {r.stock_id} {r.year} {r.statement_key}:")
                if diff.get('col_diff'):
                    lines.append(f"    列差异: {diff['col_diff']}")
                if diff.get('row_diff'):
                    lines.append(f"    行差异: {diff['row_diff']}")
                if diff.get('value_diffs'):
                    for vd in diff['value_diffs'][:5]:
                        lines.append(f"    [{vd['row']},{vd['col']}] "
                                     f"'{vd['baseline']}' → '{vd['current']}'")
                    if len(diff['value_diffs']) > 5:
                        lines.append(f"    ... 还有 {len(diff['value_diffs'])-5} 处差异")

        lines.append("=" * 70)
        return '\n'.join(lines)

    def to_json(self, output_path: Path):
        """导出JSON结果"""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            'generated_at': datetime.now().isoformat(),
            'total': len(self.results),
            'results': [asdict(r) for r in self.results],
        }
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info("结果已保存: %s", output_path)


# ══════════════════════════════════════════════════════════════
# 测试运行器
# ══════════════════════════════════════════════════════════════

class PDFTestRunner:
    """PDF提取测试运行器"""

    def __init__(self, download: bool = True, update_snapshot: bool = False,
                 company_filter: str = None, year_filter: int = None):
        self.config = load_test_config()
        self.verifier = ExtractionVerifier(SNAPSHOT_DIR, update_snapshot)
        self.collector = TestResultCollector()
        self.download = download
        self.company_filter = company_filter
        self.year_filter = year_filter

    def run(self):
        """执行全部测试"""
        companies = self.config['companies']
        statement_types = self.config['statement_types']

        for company in companies:
            stock_id = company['stock_id']
            name = company['name']
            industry = company['industry']

            # 公司过滤
            if self.company_filter and stock_id != self.company_filter:
                continue

            logger.info("\n%s (%s) — %s", name, stock_id, industry)

            for year in company['years']:
                # 年份过滤
                if self.year_filter and year != self.year_filter:
                    continue

                # 确保PDF可用
                if self.download:
                    pdf_path = ensure_test_pdf(
                        stock_id, year, DATA_DIR,
                        delay=self.config['download']['delay_seconds'],
                        timeout=self.config['download']['timeout'],
                    )
                else:
                    pdf_path = find_existing_pdf(stock_id, year)
                    if not pdf_path:
                        pdf_path = DATA_DIR / f"{stock_id}_{year}_年报.pdf"

                if not pdf_path or not pdf_path.exists():
                    logger.warning("  ✗ 跳过: %s %d — PDF不可用", stock_id, year)
                    continue

                logger.info("  测试: %s %d (%.1f MB)",
                            stock_id, year,
                            pdf_path.stat().st_size / 1024 / 1024)

                # 三大报表测试
                for stmt in statement_types:
                    result = self.verifier.verify_financial_statement(
                        str(pdf_path), stock_id, year, name, industry, stmt,
                    )
                    self.collector.record(result)
                    self._print_result(result)

                # 主营业务表测试
                mb_result = self.verifier.verify_main_business(
                    str(pdf_path), stock_id, year, name, industry,
                )
                self.collector.record(mb_result)
                self._print_result(mb_result)

                # 其他表格测试（主要财务指标、分行业、分地区等）
                other_tables = self.config.get('other_tables', [])
                for tbl in other_tables:
                    tbl_result = self.verifier.verify_keyword_table(
                        str(pdf_path), stock_id, year, name, industry, tbl,
                    )
                    self.collector.record(tbl_result)
                    self._print_result(tbl_result)

    def download_only(self):
        """仅下载PDF，不运行测试"""
        companies = self.config['companies']

        for company in companies:
            stock_id = company['stock_id']
            name = company['name']

            if self.company_filter and stock_id != self.company_filter:
                continue

            logger.info("%s (%s)", name, stock_id)

            for year in company['years']:
                if self.year_filter and year != self.year_filter:
                    continue

                ensure_test_pdf(
                    stock_id, year, DATA_DIR,
                    delay=self.config['download']['delay_seconds'],
                    timeout=self.config['download']['timeout'],
                )

    def _print_result(self, result: TestResult):
        """打印单条测试结果"""
        status_icon = {
            'PASS': '✅', 'PARTIAL': '⚠️', 'FAIL': '❌',
            'ERROR': '💥', 'NO_SNAPSHOT': '📸',
        }.get(result.status, '?')

        stmt = result.statement_title
        info = f"{result.col_count}列{result.row_count}行"

        line = f"    {status_icon} {result.status:8s} | {stmt:14s} | {info}"
        if result.items_missing:
            line += f" | 缺: {','.join(result.items_missing[:3])}"
        if result.error:
            line += f" | {result.error[:50]}"

        print(line)

    def print_summary(self):
        """打印汇总报告"""
        print(self.collector.summary())

    def save_results(self):
        """保存JSON结果"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_path = RESULTS_DIR / f"pdf_extraction_results_{timestamp}.json"
        self.collector.to_json(output_path)


# ══════════════════════════════════════════════════════════════
# 主入口
# ══════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description='PDF提取全面测试 — 多公司多年度基准快照验证',
    )
    parser.add_argument('--download-only', action='store_true',
                        help='仅下载PDF，不运行测试')
    parser.add_argument('--no-download', action='store_true',
                        help='不下载PDF，仅测试本地已有文件')
    parser.add_argument('--update-snapshot', action='store_true',
                        help='重新生成基准快照（覆盖已有快照）')
    parser.add_argument('--company', type=str, default=None,
                        help='只测试指定公司（股票代码）')
    parser.add_argument('--year', type=int, default=None,
                        help='只测试指定年份')

    args = parser.parse_args()

    runner = PDFTestRunner(
        download=not args.no_download,
        update_snapshot=args.update_snapshot,
        company_filter=args.company,
        year_filter=args.year,
    )

    if args.download_only:
        runner.download_only()
        return

    print("=" * 70)
    print("PDF提取全面测试")
    print(f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if args.update_snapshot:
        print("模式: 重新生成基准快照")
    print("=" * 70)

    runner.run()
    runner.print_summary()
    runner.save_results()


if __name__ == '__main__':
    main()
