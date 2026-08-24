#!/usr/bin/env python3
"""
复旦微电(688385)东方财富股吧社区线索扫描

采集约40条最新帖子 → 评分排序 → Top 15 → 结构化分析

输出结构化结果
"""
import sys
import json
import os
from pathlib import Path

# 添加项目根目录到路径
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from xueqiu_finance.collectors.eastmoney.guba_comments import (
    EastMoneyGubaCollector,
    collect_valuable_posts,
    FUNDAMENTAL_KEYWORDS,
    RISK_KEYWORDS,
)

def main():
    symbol = "688385"
    print(f"开始采集复旦微电({symbol})东方财富股吧帖子...")
    print(f"目标: 获取约40条最新帖子 → 评分排序 → 选出Top 15\n")

    # 采集: max_pages=4 约可获取40条帖子
    collector = EastMoneyGubaCollector()
    result = collector.collect_valuable_posts(
        symbol=symbol,
        max_posts=15,  # 最终返回Top 15
        replies_per_post=3,
        max_pages=4,  # 4页约40条帖子
    )

    print(f"采集完成:")
    print(f"  - 原始采集帖子数: {len(result['posts']) + (result.get('total_fetched', 0) - len(result['posts']))}")
    print(f"  - 最终Top 15帖子: {len(result['posts'])}")
    print(f"  - 抓取评论: {sum(len(p['top_comments']) for p in result['posts'])}")
    print(f"  - 整体情感: {result['sentiment']}\n")

    # 打印社区信号
    signals = result['community_signals']
    print(f"热门话题 (Top 5):")
    for topic in signals.get('hot_topics', []):
        print(f"  - {topic['topic']}: {topic['post_count']}篇帖子, {topic['total_reads']}阅读")

    print(f"\n风险提及 (Top 5):")
    for risk in signals.get('risk_mentions', []):
        print(f"  - {risk['risk']}: {risk['mention_count']}次提及, 最高影响力 {risk['max_influ_level']}")

    # 输出JSON保存到文件
    output_dir = PROJECT_ROOT / "data" / "intermediate" / "guba_scan"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_file = output_dir / f"{symbol}_guba_scan_20260812.json"

    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"\n完整数据已保存到: {output_file}")

    # 提取高可信度论断
    print("\n=== Top 15 高价值帖子列表 (按评分排序):\n")
    for i, post in enumerate(result['posts'], 1):
        print(f"{i}. [{post['post_score']:.1f}] {post['title']}")
        print(f"   作者: {post['author']} | 阅读: {post['read_count']} | 评论: {post['comment_count']}")
        if post['top_comments']:
            high_cred = [c for c in post['top_comments'] if c['credibility'] == 'high']
            if high_cred:
                for c in high_cred:
                    print(f"   - [{c['credibility']}] {c['text'][:80]}..." if len(c['text']) > 80 else f"   - [{c['credibility']}] {c['text']}")
        print()

    print(f"\n采集完成! 输出文件: {output_file}")

if __name__ == "__main__":
    main()
