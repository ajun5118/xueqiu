"""行业数据搜索模块 — Tavily API

用于补充行业数据、研报摘要、市场信息等外部数据。
增强报告 §3 行业分析、§6 竞争优势等章节的论据深度。

## 使用方式

### 方式1：设置 TAVILY_API_KEY（推荐）
```bash
export TAVILY_API_KEY=tvly-xxxxx
```

### 方式2：交互式搜索（通过会话中的 Tavily MCP 工具）
在 skill 的 Phase 2 采集阶段，通过 Tavily MCP 搜索并传入结果。

## 数据源标注规范
报告中引用 Tavily 搜索结果时标注为:
- "据[具体来源名称]"（如"据中国水泥网"）
- 不得标注"据网络搜索"或"据公开信息"
"""
import logging
import os
from dataclasses import dataclass, field, asdict
from typing import Optional

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# 数据模型
# ------------------------------------------------------------------

@dataclass
class SearchResult:
    """单条搜索结果"""
    title: str
    url: str
    content: str  # 摘要/正文
    source: str = ''  # 来源网站名
    score: float = 0.0  # 相关性评分
    published_date: str = ''


@dataclass
class IndustrySearchData:
    """行业搜索数据集合"""
    query: str  # 原始搜索查询
    symbol: str = ''  # 关联股票代码
    industry: str = ''  # 行业名称
    results: list = field(default_factory=list)  # SearchResult 列表
    source_note: str = ''  # 数据源说明
    error: Optional[str] = None  # 错误信息

    @property
    def result_count(self) -> int:
        """结果数量"""
        return len([r for r in self.results if r.content])

    def to_dict(self) -> dict:
        """序列化为字典"""
        return {
            'query': self.query,
            'symbol': self.symbol,
            'industry': self.industry,
            'source_note': self.source_note,
            'error': self.error,
            'results': [
                {
                    'title': r.title,
                    'url': r.url,
                    'content': r.content[:500] if r.content else '',
                    'source': r.source,
                    'score': r.score,
                    'published_date': r.published_date,
                }
                for r in self.results
            ],
            'result_count': self.result_count,
        }


# ------------------------------------------------------------------
# Tavily API 搜索
# ------------------------------------------------------------------

_TAVILY_AVAILABLE = False
try:
    from tavily import TavilyClient
    _TAVILY_AVAILABLE = True
except ImportError:
    pass


def search_industry_info(
    query: str,
    symbol: str = '',
    industry: str = '',
    max_results: int = 5,
    api_key: Optional[str] = None,
) -> IndustrySearchData:
    """搜索行业信息（通过 Tavily API）

    Args:
        query: 搜索查询（建议命中有明确具体的方向）
        symbol: 关联股票代码
        industry: 行业名称（用于标注）
        max_results: 最大返回结果数
        api_key: Tavily API Key。默认从环境变量 TAVILY_API_KEY 读取

    Returns:
        IndustrySearchData 对象

    Example:
        >>> data = search_industry_info(
        ...     '海螺水泥 2025 行业供需格局',
        ...     symbol='600585', industry='水泥'
        ... )
        >>> if data.results:
        ...     for r in data.results[:3]:
        ...         print(f'[{r.source}] {r.title}')
    """
    key = api_key or os.environ.get('TAVILY_API_KEY', '')
    if not key:
        logger.warning('TAVILY_API_KEY 未设置，Tavily搜索不可用')
        result = IndustrySearchData(
            query=query, symbol=symbol, industry=industry,
            error='TAVILY_API_KEY 未设置，请设置环境变量或传入 api_key',
            source_note='Tavily搜索（API Key未配置）',
        )
        return result

    if not _TAVILY_AVAILABLE:
        logger.warning('tavily-python 包未安装')
        result = IndustrySearchData(
            query=query, symbol=symbol, industry=industry,
            error='请安装 tavily-python: pip install tavily-python',
            source_note='Tavily搜索（包未安装）',
        )
        return result

    try:
        client = TavilyClient(api_key=key)
        response = client.search(
            query=query,
            search_depth='advanced',
            max_results=max_results,
        )

        results = []
        for item in response.get('results', []):
            results.append(SearchResult(
                title=item.get('title', ''),
                url=item.get('url', ''),
                content=item.get('content', ''),
                source=_extract_source_name(item.get('url', '')),
                score=item.get('score', 0.0),
                published_date=item.get('published_date', ''),
            ))

        return IndustrySearchData(
            query=query,
            symbol=symbol,
            industry=industry,
            results=results,
            source_note=f'Tavily搜索：{query}',
        )

    except Exception as e:
        logger.error(f'Tavily搜索失败 [{query}]: {e}')
        return IndustrySearchData(
            query=query, symbol=symbol, industry=industry,
            error=str(e),
            source_note='Tavily搜索（异常）',
        )


# ------------------------------------------------------------------
# 搜索查询模板（按行业/关注点）
# ------------------------------------------------------------------

# 基准行业查询
INDUSTRY_QUERIES = {
    'cement': [
        '水泥行业 2025 供需格局 产能',
        '水泥价格 2025 走势 行业拐点',
        '水泥行业 供给侧改革 产能置换',
    ],
    'bank': [
        '银行业 2025 净息差 资产质量 趋势',
        '银行业 2025 监管政策 资本充足率',
    ],
    'insurance': [
        '保险行业 2025 保费收入 投资收益率',
        '保险行业 2025 监管政策 偿付能力',
    ],
    'securities': [
        '证券行业 2025 经纪业务 投行 自营',
        'A股 2025 市场成交 活跃度 趋势',
    ],
    'default': [
        '行业分析 2025 发展趋势 竞争格局',
        '行业政策 2025 监管方向',
    ],
}


def build_search_queries(industry: str, focus: str = '',
                         symbol_name: str = '') -> list:
    """根据行业和关注点构建搜索查询列表

    Args:
        industry: 行业标识（如 'cement', 'bank'）
        focus: 分析关注点（如 '成本优势', '行业周期'）
        symbol_name: 公司名称（如 '海螺水泥'）

    Returns:
        搜索查询列表
    """
    queries = []
    base_queries = INDUSTRY_QUERIES.get(industry, INDUSTRY_QUERIES['default'])

    # 1. 定制化查询（含公司名+关注点）
    if symbol_name and focus:
        queries.append(f'{symbol_name} {focus} 分析 2025')
    if symbol_name:
        queries.append(f'{symbol_name} 2025 年报 经营情况')

    # 2. 行业基准查询
    queries.extend(base_queries)

    # 3. focus 特定查询
    focus_queries_map = {
        '成本优势': '降本增效 成本控制',
        '行业周期': '行业周期 拐点 供需',
        '技术研发': '研发投入 技术创新 专利',
        '分红回报': '分红 股息率 股东回报',
        '品牌壁垒': '品牌力 市场份额 竞争壁垒',
        '资产质量': '资产质量 不良率 风控',
    }
    for key, query_suffix in focus_queries_map.items():
        if focus and key in focus:
            queries.append(query_suffix + ' 2025')

    return queries


# ------------------------------------------------------------------
# 辅助函数
# ------------------------------------------------------------------

def _extract_source_name(url: str) -> str:
    """从URL提取来源名称"""
    if not url:
        return ''
    from urllib.parse import urlparse
    domain = urlparse(url).hostname or ''
    domain = domain.replace('www.', '').replace('m.', '')
    # 常见来源映射
    source_map = {
        'eastmoney.com': '东方财富',
        'xueqiu.com': '雪球',
        'sina.com.cn': '新浪财经',
        'finance.sina.com.cn': '新浪财经',
        'cls.cn': '财联社',
        'wallstreetcn.com': '华尔街见闻',
        '10jqka.com.cn': '同花顺',
        'stockstar.com': '证券之星',
        'cnstock.com': '中国证券网',
        'yicai.com': '第一财经',
        'caixin.com': '财新',
        'ce.cn': '中国经济网',
        'p5w.net': '全景网',
        '21jingji.com': '21世纪经济报道',
    }
    for d, name in source_map.items():
        if d in domain:
            return name
    return domain
