# Phase 2.3/2.4 修订方案：公司基本情况分析 — 开放信息采集

## Context

**修正定位**: 项目目标不是"财报分析报告"，而是"公司基本情况分析"。业务分析和财务分析并重。

**核心设计理念**:
1. **开放信息源** — 雪球、东方财富、年报PDF、招股说明书、雪球用户文章等，不局限于Sina/PDF
2. **采集脚本可扩展** — 随时添加新数据源脚本，如雪球用户评论、新闻等
3. **先大纲后深入** — Claude先快速收集概览→列出分析大纲→用户确认→深入采集
4. **PDF默认管理层讨论** — 也可指定其他章节

## 实现方案

### Step 1: 新增 `extract_business_chapter()` — PDF业务章节提取高层接口

**文件**: `collect_data.py`（跟其他collect_*函数放一起）

```python
def extract_business_chapter(
    pdf_path: str,
    chapter_name: str = '管理层讨论与分析',
    use_mineru: bool = False,
) -> dict | None:
    """从PDF年报提取指定业务章节内容

    组合 TOC定位 + pdfplumber文本提取 + 可选MinerU回退。

    Args:
        pdf_path: PDF年报文件路径
        chapter_name: 章节名，支持模糊匹配（如'风险'匹配'风险因素'）
        use_mineru: 是否使用MinerU API回退（pdfplumber质量不佳时）

    Returns:
        {'chapter': str, 'pages': str, 'text': str,
         'tables': list[dict], 'source': str} 或 None
    """
```

**流程**:
1. `AnnualReportExtractor(pdf_path)` → `locate_chapter_pages()` → `find_chapter(chapter_name)`
2. pdfplumber提取文本（快，本地）
3. 如 `use_mineru=True` 且 pdfplumber文本<500字符 → MinerU回退
4. MinerU返回时：`parse_tables()` 提取结构化表格
5. 返回统一格式

### Step 2: 新增 `collect_pdf_business_data()` — PDF业务数据采集

**文件**: `collect_data.py`

```python
# 默认提取的章节
PDF_DEFAULT_CHAPTERS = ['管理层讨论与分析']

def collect_pdf_business_data(
    symbol: str,
    years: int,
    pdf_dir: str,
    chapters: list[str] = None,
    use_mineru: bool = False,
) -> dict:
    """从PDF年报提取业务数据

    Args:
        symbol: 股票代码
        years: 分析年数
        pdf_dir: PDF年报目录
        chapters: 要提取的章节列表，默认['管理层讨论与分析']
        use_mineru: 是否启用MinerU回退

    Returns:
        {'sections': {章节名: {年份: content}}, 'errors': [...]}
    """
```

**设计要点**:
- 返回格式与 `collect_business_info()` 的 `sections` 一致：`{章节名: {年份: 内容}}`
- 方便后续合并或独立使用
- PDF文件查找: `{pdf_dir}/{stock_id}_*年报.pdf`

### Step 3: 修改 `main()` — 添加 `--pdf` 参数

```python
parser.add_argument('--pdf', default=None,
    help='PDF年报目录，启用PDF业务数据补充采集')
parser.add_argument('--pdf-chapters', default=None,
    help='PDF提取章节（逗号分隔），默认"管理层讨论与分析"')
parser.add_argument('--pdf-mineru', action='store_true',
    help='PDF提取时启用MinerU API回退')
```

**在main()流程中**:
- Step 3.5: 如指定 `--pdf`，调用 `collect_pdf_business_data()`
- 结果存入 `result['business_pdf']`
- 数据质量校验纳入PDF覆盖信息

### Step 4: 更新 `skill.md`

关键修改:
1. 定位修正: "公司基本情况分析"而非纯"财务分析"
2. 信息源说明: 开放系统，可扩展
3. 添加 `--pdf`、`--pdf-chapters`、`--pdf-mineru` 参数
4. 说明 `business_pdf` 数据格式和使用方式

### Step 5: 更新文档

- TASK.md: 标记2.3、2.4完成
- HISTORY.md: 记录本次工作
- next.md: 更新衔接信息

## 关键设计决策

1. **PDF数据独立key `business_pdf`**: 保持数据来源可追溯，Claude可区分Sina和PDF数据
   - 格式与 `business.sections` 一致，方便合并使用

2. **默认只提取管理层讨论**: 按用户要求，默认提取最核心的章节
   - 通过 `--pdf-chapters` 可指定其他章节（如"风险因素,核心竞争力"）

3. **MinerU默认关闭**: pdfplumber对文本章节提取通常够用，MinerU是可选回退
   - 通过 `--pdf-mineru` 显式启用

4. **开放信息源理念反映在文档中**: skill.md描述的是"公司基本情况分析"
   - 数据采集脚本是可扩展的工具集
   - 未来可随时添加新的collect_*函数和数据源

## 复用的现有代码

- `AnnualReportExtractor.locate_chapter_pages()` → pdf_extractor.py:84
- `AnnualReportExtractor.find_chapter()` → pdf_extractor.py:355
- `MinerUExtractor.extract_chapter()` → mineru_extractor.py:182
- `MinerUExtractor.parse_tables()` → mineru_extractor.py:239
- `AnnualReportExtractor.CHAPTER_KEYWORDS` → pdf_extractor.py:346

## 验证方式

1. 带PDF参数采集:
   ```bash
   python .claude/skills/company-report/scripts/collect_data.py 600585 --pdf data/test --cache-hours 0
   ```

2. 指定章节+MinerU:
   ```bash
   python .claude/skills/company-report/scripts/collect_data.py 600585 --pdf data/test --pdf-chapters "管理层讨论与分析,风险因素" --pdf-mineru --cache-hours 0
   ```

3. 不带PDF（行为不变）:
   ```bash
   python .claude/skills/company-report/scripts/collect_data.py 600585 --cache-hours 0
   ```

4. pytest 4/4 通过
