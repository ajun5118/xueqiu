"""公司财务数据采集脚本（薄层）

委托 xueqiu_finance.pipeline 的唯一编排 collect_to() 完成采集+保存+摘要，
产出 raw_data.json 供 company-report skill 使用。编排逻辑已上收至 pipeline 包。

用法: python collect_data.py <symbol> [--years 5] [--industry cement]
                              [--output-dir data/reports_v2/raw] [--cache-hours 24]
"""
import sys
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

import argparse
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from xueqiu_finance.pipeline import collect_to


def main() -> None:
    parser = argparse.ArgumentParser(description='公司财务数据采集（薄层，委托 pipeline.collect_to）')
    parser.add_argument('symbol', help='股票代码（如600585）或公司名称（如海螺水泥）')
    parser.add_argument('--years', type=int, default=5, help='分析年数')
    parser.add_argument('--output-dir', default='data/reports_v2/raw', help='输出基目录')
    parser.add_argument('--skip-peers', action='store_true', help='跳过可比公司采集')
    parser.add_argument('--industry', default=None, help='行业标识（如 cement）')
    parser.add_argument('--cache-hours', type=int, default=24, help='缓存有效小时数，0禁用缓存（默认24）')
    parser.add_argument('--pdf', default=None, help='PDF年报目录，启用PDF业务数据补充采集')
    parser.add_argument('--pdf-chapters', default=None, help='PDF提取章节（逗号分隔），默认从配置读取')
    parser.add_argument('--pdf-mineru', action='store_true', help='PDF提取时启用MinerU API回退')
    parser.add_argument('--skip-comments', action='store_true', help='跳过雪球社区评论采集')
    parser.add_argument('--no-pdf-fallback', action='store_true', help='禁用PDF自动下载+MinerU回退（默认启用）')
    args = parser.parse_args()

    path = collect_to(
        args.output_dir, args.symbol,
        years=args.years, industry=args.industry,
        skip_peers=args.skip_peers, skip_comments=args.skip_comments,
        pdf=args.pdf, pdf_chapters=args.pdf_chapters,
        pdf_mineru=args.pdf_mineru, no_pdf_fallback=args.no_pdf_fallback,
        cache_hours=args.cache_hours,
    )
    print(f'\n数据已保存: {path}')


if __name__ == '__main__':
    main()