# 分册 06：配置体系

> 对应目录：`xueqiu_finance/config/` + `xueqiu_finance/analysis/`
> 最后更新：2026-06-23

---

## 1. 配置文件清单

| 文件 | 类型 | 用途 | 加载器 |
|------|------|------|--------|
| `config/settings.py` | Python | 全局设置、数据目录 | 直接导入 |
| `config/mappings.py` | Python | 字段映射（中文→英文） | 直接导入 |
| `config/pdf_config.py` | Python | PDF 提取配置加载器 | `PDFExtractionConfig` |
| `config/pdf_extraction.yaml` | YAML | PDF 提取参数 | `PDFExtractionConfig` |
| `config/test_companies.yaml` | YAML | 测试公司配置 | 测试脚本 |
| `analysis/indicators_config.py` | Python | 指标配置加载器 | `IndicatorConfig` |
| `analysis/mdna_config.py` | Python | MD&A 配置加载器 | `MDnAConfig` |
| `analysis/general.yaml` | YAML | 一般行业指标 | `IndicatorConfig` |
| `analysis/bank.yaml` | YAML | 银行业指标 | `IndicatorConfig` |
| `analysis/insurance.yaml` | YAML | 保险业指标 | `IndicatorConfig` |
| `analysis/securities.yaml` | YAML | 证券业指标 | `IndicatorConfig` |
| `analysis/mdna_cement.yaml` | YAML | 水泥行业 MD&A 配置 | `MDnAConfig` |

**兼容垫片**：`indicators/` 目录重导出 `analysis/` 中的配置，仅用于向后兼容。

---

## 2. PDF 提取配置

### 2.1 配置文件

**YAML**：`config/pdf_extraction.yaml`
**加载器**：`config/pdf_config.py` → `PDFExtractionConfig` 类

### 2.2 配置项

| 配置节 | 内容 | 说明 |
|--------|------|------|
| `keywords.header_detection` | 表头检测关键词 | 识别表头行 |
| `keywords.sub_table_boundary` | 子表格边界关键词 | 拆分子表格 |
| `keywords.financial_statement` | 财务报表关键词 | 定位报表页面 |
| `keywords.table_footer` | 表格页脚关键词 | 过滤页脚行 |
| `keywords.table_complete` | 表格结束标记 | 判断表格边界 |
| `keywords.new_table_start` | 新表格开始标记 | 识别新表格 |
| `patterns.percentage_point` | 百分点正则 | 解析"增加X个百分点" |
| `thresholds` | 数值阈值 | header_similarity, max_empty_cells_fill 等 |
| `chapters.annual_report` | 年报章节定义 | 9个章节 |
| `chapters.prospectus` | 招股书章节定义 | 6个章节 |
| `classification_rules` | 表格分类规则 | financial/business/other |
| `engines` | 引擎配置 | pdfplumber + mineru |

### 2.3 加载机制

```python
class PDFExtractionConfig:
    """PDF提取配置加载器"""

    _DEFAULTS: Dict = {...}       # 内嵌默认值（原始硬编码值）
    _instance: ClassVar = None    # 单例

    @classmethod
    def get_instance(cls) -> 'PDFExtractionConfig': ...

    # 便捷访问器
    def get_header_keywords(self) -> List[str]: ...
    def get_sub_table_keywords(self) -> List[str]: ...
    def get_financial_keywords(self) -> List[str]: ...
    def get_table_footer_keywords(self) -> List[str]: ...
    def get_threshold(self, name: str, default=None) -> Any: ...
    def get_chapters(self, doc_type: str) -> Dict: ...
    def get_table_classification_rules(self) -> List[Dict]: ...
    def get_engine_config(self, engine: str) -> Dict: ...
    def get_word_coord_config(self) -> Dict: ...
```

**合并策略**：`_deep_merge(user_yaml, _DEFAULTS)` — YAML 中的值覆盖默认值，未指定的使用默认值。

---

## 3. 指标配置

### 3.1 配置文件

YAML 文件：`analysis/general.yaml`, `analysis/bank.yaml`, `analysis/insurance.yaml`, `analysis/securities.yaml`

### 3.2 配置结构

```yaml
metadata:
  org_type: 1          # 公司组织类型编号
  name: "一般行业"

categories:
  profitability:
    name: "盈利能力"
    indicators:
      - field: gross_selling_rate
        name: "毛利率"
        unit: "%"
        thresholds: [30, 20, 10]
        labels: ["优秀", "良好", "一般", "较差"]
```

### 3.3 加载器

```python
class IndicatorConfig:
    """指标配置加载器"""
    @classmethod
    def get_config(cls, org_type: int = 1) -> Dict: ...
    @classmethod
    def get_indicators(cls, org_type: int = 1, category: str = None) -> List[Dict]: ...
```

### 3.4 指标计算

```python
class IndicatorCalculator:
    """指标计算器"""
    def calculate(self, data: Dict, indicators: List[str] = None) -> Dict: ...
```

---

## 4. MD&A 配置

### 4.1 配置文件

YAML 文件：`analysis/mdna_cement.yaml`（水泥行业）

### 4.2 加载器

```python
class MDnAConfig:
    """MD&A配置加载器"""
    @classmethod
    def get_config(cls, industry: str = 'default') -> Dict: ...
```

### 4.3 配置内容

MD&A 配置定义各行业年报 MD&A 章节的子标题映射，用于 `MDnAExtractor` 识别和提取特定行业的数据（如水泥行业的销量、单价、产能等）。

---

## 5. 字段映射

**文件**：`config/mappings.py`

中文字段名 → 英文字段名的映射，用于数据标准化。

---

## 6. 全局设置

**文件**：`config/settings.py`

```python
def get_data_dir() -> str:
    """获取数据存储根目录，默认 'data'"""
```

---

## 7. 配置扩展

新增行业指标配置：
1. 在 `analysis/` 目录创建 `<industry>.yaml`
2. 遵循现有 YAML 格式（metadata + categories + indicators）
3. 更新 `IndicatorConfig` 的行业映射（如需要）

新增 MD&A 配置：
1. 在 `analysis/` 目录创建 `mdna_<industry>.yaml`
2. 定义行业特有章节和子标题
3. `MDnAConfig.get_config(industry)` 自动加载
