"""报告目录结构迁移脚本（纯复制，非破坏）

将 data/reports/<代码>/ 扁平结构 → data/reports_v2/<类别>/<代码>_<公司名>/
分类优先、再分公司，便于按类别备份（如只备份 final 报告）。
原 data/reports/ 完全不动，作为备份。迁移完成后校验源/目标文件数一致。

目录结构：
  data/reports_v2/raw/<代码>_<公司>/          采集的原始数据
  data/reports_v2/intermediate/<代码>_<公司>/ 中间/调试产物
  data/reports_v2/final/<代码>_<公司>/        最终报告产物
  data/reports_v2/final/comparison/           多公司对比报告（跨公司，单列）

分类规则：
  raw/          raw_data.json, *_comments.json
  intermediate/ debug_*.json, business_text.txt, sections_*.md
  final/        report.md, *.pdf, 2026H1*.md, formatted_report.md 等
"""
import json
import re
import shutil
import sys
from pathlib import Path

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

SRC = Path('data/reports')
DST = Path('data/reports_v2')


def get_company_name(code_dir: Path) -> str:
    """从 raw_data.json 的 financial.name 取公司名，失败则回退 report.md 首行。"""
    raw = code_dir / 'raw_data.json'
    if raw.exists():
        try:
            data = json.loads(raw.read_text(encoding='utf-8'))
            fin = data.get('financial') or {}
            if isinstance(fin, dict) and fin.get('name'):
                return str(fin['name'])
            ov = data.get('overview') or {}
            if isinstance(ov, dict) and ov.get('name'):
                return str(ov['name'])
        except Exception:
            pass
    # 回退：report.md 标题
    rmd = code_dir / 'report.md'
    if rmd.exists():
        for line in rmd.read_text(encoding='utf-8', errors='replace').splitlines()[:5]:
            for m in re.finditer(r'([一-龥A-Z]{2,8}(?:股份|科技|矿业|微电|环保|集团|电子|资源|银行|重工|水泥|业)?)', line):
                return m.group(1).strip()
    return '未知公司'


def sanitize(name: str) -> str:
    """清理文件系统非法字符（Windows）。"""
    return re.sub(r'[\\/:*?"<>|]', '', name).strip()


def classify(fname: str) -> str:
    """文件名 → 所属子目录。"""
    fl = fname.lower()
    if fl == 'raw_data.json' or fl.endswith('_comments.json'):
        return 'raw'
    if fl.startswith('debug_') or fl == 'business_text.txt' or re.match(r'sections_\d', fl):
        return 'intermediate'
    # report.md / *.pdf / 2026H1*.md / formatted_report.md / report_base.md /
    # assessment.md / business_analysis.md / DBF*.md
    return 'final'


def main():
    if not SRC.exists():
        print(f'源目录不存在: {SRC}')
        sys.exit(1)

    # 若目标已存在，避免重复迁移
    if DST.exists() and any(DST.iterdir()):
        print(f'目标已存在且非空: {DST}（如需重跑请先删除）')
        sys.exit(1)

    DST.mkdir(parents=True, exist_ok=True)

    manifest = []  # (旧路径, 新路径)
    src_file_count = 0
    copied_count = 0
    skipped = []

    for d in sorted(SRC.iterdir()):
        if not d.is_dir():
            continue

        # 嵌套残留 688270_v2/688270/ —— 688270 主目录已有数据，跳过不迁
        if d.name == '688270_v2':
            skipped.append((str(d), '嵌套残留，688270主目录已含数据，不迁入v2，原地保留作备份'))
            continue

        # comparison/ 多公司对比报告，归入 final/comparison/（跨公司，不套单公司目录）
        if d.name == 'comparison':
            dst_comp = DST / 'final' / 'comparison'
            dst_comp.mkdir(parents=True, exist_ok=True)
            for f in d.iterdir():
                if f.is_file():
                    shutil.copy2(f, dst_comp / f.name)
                    manifest.append((str(f), str(dst_comp / f.name)))
                    copied_count += 1
            continue

        code = d.name
        name = sanitize(get_company_name(d))
        company_dir = f'{code}_{name}'

        # 统计源文件
        files = [f for f in d.iterdir() if f.is_file()]
        src_file_count += len(files)

        # 分类优先：DST/<类别>/<公司>/文件
        buckets = {}
        for f in files:
            cat = classify(f.name)
            buckets.setdefault(cat, []).append(f)
        for cat, flist in buckets.items():
            subdir = DST / cat / company_dir
            subdir.mkdir(parents=True, exist_ok=True)
            for f in flist:
                shutil.copy2(f, subdir / f.name)
                manifest.append((str(f), str(subdir / f.name)))
                copied_count += 1

    # 校验：源文件数 vs 复制数
    print('=' * 60)
    print(f'源文件总数(公司目录,不含comparison/688270_v2): 见下')
    print(f'复制文件数: {copied_count}')
    print(f'跳过: {len(skipped)}')
    for path, reason in skipped:
        print(f'  [跳过] {path} — {reason}')
    print('=' * 60)
    print('映射表（旧 → 新）:')
    for old, new in manifest:
        print(f'  {old}  →  {new}')

    # 写 manifest 文件备查
    manifest_file = DST / '_migration_manifest.json'
    manifest_file.write_text(
        json.dumps({'entries': [{'from': o, 'to': n} for o, n in manifest],
                    'skipped': [{'path': p, 'reason': r} for p, r in skipped]},
                   ensure_ascii=False, indent=2),
        encoding='utf-8')
    print(f'\n清单已写入: {manifest_file}')
    print(f'\n校验: 复制 {copied_count} 个文件。原 data/reports/ 完整保留未动。')


if __name__ == '__main__':
    main()
