# 分册 04：PDF 提取

> 对应目录：`xueqiu_finance/collectors/reports/`
> 最后更新：2026-06-23

---

## 1. 定位

PDF 提取是采集层的特殊子模块，聚焦于**年报 PDF 中的业务数据**，而非财务报表。

**提取什么**：
- 管理层讨论与分析（MD&A）
- 公司战略与发展规划
- 风险因素
- 核心竞争力
- 产品产销数据、分行业/分地区收入
- 财报附注中的重要信息

**不提取什么**：
- 三大财务报表 — 从雪球/东方财富 API 获取，更快更准
- 审计报告 — 无分析价值

---

## 2. 提取流程

```
用户: /company-report 600585 --pdf
     │
     ▼
1. 定位章节
   AnnualReportExtractor.locate_chapter_pages()
   → 解析PDF目录页，返回 {章节名: (起始页, 结束页)}
     │
     ▼
2. 选择工具
   ├── 本地优先: pdfplumber extract_text() / extract_tables_by_words()
   │   快（秒级），适合纯文本章节
   │
   └── MinerU回退: MinerUExtractor.extract_chapter()
       慢（分钟级），但准确率高，适合复杂排版
     │
     ▼
3. 质量判断
   本地提取结果 → 文本长度/完整性检查
   质量不佳 → 自动回退MinerU
     │
     ▼
4. 返回结构化内容
   {year: {chapter: markdown_content}}
```

---

## 3. 核心类

### 3.1 PdfExtractor（通用 PDF 提取器）

**文件**：`collectors/reports/pdf_extractor_base.py`（437行）

通用 PDF 表格提取器，零业务假设，适用于任意 PDF。提供：
- 生命周期管理（open/close/context manager）
- TOC 章节定位（支持自定义正则和排除模式）
- 页面搜索（find_pages_by_keywords 等）
- 表格提取（委托到 PlumberTableExtractor + WordCoordTableExtractor）

```python
class PdfExtractor:
    def locate_chapter_pages(self, max_toc_pages=10,
                             toc_patterns=None, skip_patterns=None) -> dict[str, tuple[int, int]]:
        """解析PDF目录，返回 {章节名: (起始页, 结束页)}（0-based）"""

    def find_chapter(self, chapter_key, chapters=None,
                     keyword_map=None) -> tuple[int, int] | None:
        """按关键词模糊查找章节页码范围"""

    def find_pages_by_keywords(self, keywords, ...) -> list[int]:
        """搜索包含指定关键词的页面"""

    def extract_tables_smart(self, pages, ...) -> list[pd.DataFrame]:
        """智能提取表格（4策略：线条+文本+混合+word坐标法）"""
```

### 3.2 AnnualReportExtractor（年报 PDF 提取器）

**文件**：`collectors/reports/pdf_annual_report.py`（355行）

继承 `PdfExtractor`，添加年报特化逻辑：
- 财务报表智能定位（排除审计报告、会计政策章节）
- 财务报表提取（word 坐标法优先 + 续表扩展）
- 主营业务表格提取

```python
class AnnualReportExtractor(PdfExtractor):
    CHAPTER_KEYWORDS = {...}       # 年报章节关键词
    STATEMENT_CORE_ITEMS = {...}  # 报表核心项目
    AUDIT_KEYWORDS = [...]        # 审计报告关键词
    POLICY_KEYWORDS = [...]       # 会计政策关键词

    def find_statement_pages(self, statement_type, ...) -> list[int]:
        """智能搜索财务报表页面（年报特化：排除审计/政策）"""

    def extract_financial_statement(self, statement_type, years=None) -> Optional[pd.DataFrame]:
        """提取财务报表（word坐标法优先+续表扩展）"""
```

### 3.3 底层提取器

| 类 | 文件 | 行数 | 职责 |
|---|------|------|------|
| `PlumberTableExtractor` | `pdf_table_plumber.py` | 756 | pdfplumber 表格提取 + 26个纯函数 |
| `WordCoordTableExtractor` | `pdf_table_words.py` | 1124 | word 坐标法提取 + 18个纯函数 |
| `TableDataParser` | `pdf_table_parser.py` | 155 | 表格数据解析器 |

**门面文件**：`pdf_extractor.py`（26行）重导出 `AnnualReportExtractor`、`PdfExtractor`、`TableDataParser` 及向后兼容常量。

**word 坐标法原理**（由 WordCoordTableExtractor 实现）：
1. `pdfplumber.extract_words()` 获取每个文字的精确 (x, y) 坐标
2. 按 y 坐标分行（移动平均减少误差）
3. 按 x 间隙聚类检测列边界
4. 将 word 分配到列，合并为行
5. 续行合并 + 脚注过滤 + 多行表头合并
6. 转为 DataFrame

**word 坐标法优势**：不依赖边框线，无边框的"项目"列和"上年数"列也能提取。

**已知限制**：
- 银行/保险等特殊行业报表格式差异大
- 比亚迪5列、宁德时代续表不完整等特定公司问题
- 大型PDF（>10MB）需分页拆分后提取

### 3.4 MinerUExtractor（MinerU 云端提取器）

**文件**：`collectors/reports/mineru_extractor.py`（524行）

```python
class MinerUExtractor:
    """MinerU Agent API提取器"""

    def extract_pages(self, pdf_path: str, page_range: str) -> str:
        """提取指定页范围，返回Markdown"""

    def extract_chapter(self, pdf_path: str, chapter_name: str,
                        start_page: int, end_page: int) -> str:
        """提取命名章节（自动分批）"""

    def parse_tables(self, markdown_content: str) -> List[Dict]:
        """HTML表格→结构化数据"""

    def extract_and_analyze(self, pdf_path: str, chapter_name: str,
                            start_page: int, end_page: int) -> Dict:
        """一步到位：提取+表格分类"""
```

**API 模式**：submit → poll → download

**限制**：
- 每次请求 ≤ 20页（Agent API 限制）
- 文件大小 ≤ 10MB
- 无需 Token（免费服务）

**缓存**：按 PDF hash + 页范围缓存结果到本地。

**分批**：>20页的章节自动拆分为多次请求。

**表格分类**：financial（财务报表）/ business（业务数据）/ other（其他）。

### 3.3 其他报告模块

| 类 | 文件 | 职责 |
|---|------|------|
| `ReportCollector` | `reports/base.py` | 报告采集器基类 |
| `PdfReportCollector` | `reports/pdf_collector.py` | PDF报告下载和提取 |
| `SinaReportCollector` | `reports/sina_collector.py` | 新浪报告采集 |
| `SinaBulletinFetcher` | `reports/web_extractor.py` | 新浪公告获取（同步+异步） |
| `SinaReportAnalyzer` | `reports/web_extractor.py` | 新浪公告数据分析 |
| `MDnAExtractor` | `reports/mdna_extractor.py` | MD&A章节提取 |
| `ReportCache` | `reports/cache.py` | 报告提取结果缓存 |

---

## 4. 配置体系

**文件**：`xueqiu_finance/config/pdf_extraction.yaml` + `config/pdf_config.py`

配置项覆盖：
- 关键词列表（header_detection, sub_table_boundary, financial_statement 等）
- 正则模式（percentage_point）
- 数值阈值（header_similarity, duplicate_header_similarity, max_empty_cells_fill 等）
- 年报/招股书章节定义
- 表格分类规则
- 引擎配置（pdfplumber + mineru）

**设计**：`PDFExtractionConfig` 类加载 YAML 配置，`_DEFAULTS` 字典提供原始硬编码值的回退，`_deep_merge` 支持部分覆盖。

---

## 5. 已验证效果

| 公司 | 行业 | TOC定位 | 表格提取 | MinerU |
|------|------|---------|----------|--------|
| 海螺水泥 | 水泥 | ✅ 12/12 | ✅ 4列完整 | ✅ 219表格 |
| 贵州茅台 | 白酒 | ✅ | ✅ | ✅ |
| 宁德时代 | 电池 | ✅ | ⚠️ 续表不完整 | ✅ |
| 比亚迪 | 汽车 | ✅ | ⚠️ 5列问题 | ✅ |
| 招商银行 | 银行 | ✅ | ⚠️ 格式特殊 | ✅ |
| 中芯国际 | 半导体 | ✅ | ⚠️ 页面定位 | ✅ |

**结论**：TOC 定位可靠；pdfplumber 对海螺水泥/贵州茅台效果好，其他公司有特定问题；MinerU 对所有公司均准确但较慢。

---

## 6. 使用建议

| 场景 | 推荐工具 | 原因 |
|------|----------|------|
| 纯文本章节（MD&A、风险因素） | pdfplumber `extract_text()` | 快，秒级 |
| 简单排版表格 | pdfplumber `extract_tables_by_words()` | 快，够用 |
| 复杂排版表格 | MinerU | 准确率高 |
| 不确定排版复杂度 | 先 pdfplumber，质量不佳再 MinerU | 最佳性价比 |
