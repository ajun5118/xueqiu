"""报告提取结果缓存管理

将 ExtractedReport 结果缓存到 StorageManager.processed 层，
避免重复提取相同 symbol+year 的报告数据。

注意：本模块为非线程安全设计，适用于单进程 CLI 场景。
"""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from xueqiu_finance.models.report import ExtractedReport
from xueqiu_finance.storage.manager import StorageManager

logger = logging.getLogger(__name__)


class ReportCache:
    """报告提取结果缓存管理器

    将 ExtractedReport 结果存储在 StorageManager.processed 层。
    缓存键格式: {stock_id}_{year}_{report_type}
    缓存格式: JSON

    Attributes:
        storage: StorageManager 实例
        max_age_days: 缓存最大保留天数，默认 30 天
    """

    def __init__(self, storage: StorageManager,
                 max_age_days: int = 30) -> None:
        """初始化

        Args:
            storage: StorageManager 实例
            max_age_days: 缓存最大保留天数
        """
        self.storage = storage
        self.max_age_days = max_age_days

    @staticmethod
    def _normalize_symbol(symbol: str) -> str:
        """标准化股票代码，去掉市场前缀

        Args:
            symbol: 股票代码，如 'sh600585' 或 '600585'

        Returns:
            纯数字代码，如 '600585'
        """
        if symbol.upper().startswith(('SH', 'SZ')):
            return symbol[2:]
        return symbol

    def _cache_key(self, symbol: str, year: int,
                   report_type: str = "annual") -> str:
        """生成缓存键

        Args:
            symbol: 股票代码
            year: 报告年份
            report_type: 报告类型

        Returns:
            缓存键字符串
        """
        stock_id = self._normalize_symbol(symbol)
        return f"{stock_id}_{year}_{report_type}"

    def _cache_dir(self, symbol: str) -> Path:
        """获取缓存目录路径

        Args:
            symbol: 股票代码

        Returns:
            缓存目录路径
        """
        stock_id = self._normalize_symbol(symbol)
        return self.storage.get_company_path(stock_id, layer='processed') / 'reports'

    def get(self, symbol: str, year: int,
            report_type: str = "annual",
            check_freshness: bool = True) -> Optional[ExtractedReport]:
        """获取缓存的提取报告

        Args:
            symbol: 股票代码
            year: 报告年份
            report_type: 报告类型
            check_freshness: 是否检查缓存新鲜度，False 则返回缓存即使已过期

        Returns:
            缓存的 ExtractedReport，未缓存返回 None；
            如果 check_freshness=True 且缓存已过期，返回 None 并自动删除过期文件
        """
        cache_dir = self._cache_dir(symbol)
        cache_file = cache_dir / f"{self._cache_key(symbol, year, report_type)}.json"

        if not cache_file.exists():
            return None

        try:
            data = json.loads(cache_file.read_text(encoding='utf-8'))

            # 检查是否过期
            if check_freshness:
                cached_at = data.get('_metadata', {}).get('cached_at', '')
                if cached_at and not self._is_within_max_age(cached_at):
                    logger.debug(f"缓存已过期: {cache_file}")
                    # 自动清理过期文件
                    try:
                        cache_file.unlink()
                    except OSError:
                        pass
                    return None

            # 反序列化 ExtractedReport
            report_data = {k: v for k, v in data.items() if k != '_metadata'}
            return ExtractedReport.from_dict(report_data)

        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.warning(f"缓存文件损坏: {cache_file}: {e}")
            return None

    def put(self, report: ExtractedReport) -> None:
        """缓存提取的报告结果

        Args:
            report: ExtractedReport 实例
        """
        cache_dir = self._cache_dir(report.symbol)
        cache_dir.mkdir(parents=True, exist_ok=True)

        cache_key = self._cache_key(report.symbol, report.year, report.report_type)
        cache_file = cache_dir / f"{cache_key}.json"

        # 序列化，附加元数据
        data = report.to_dict()
        data['_metadata'] = {
            'cached_at': datetime.now().isoformat(),
            'cache_key': cache_key,
        }

        try:
            cache_file.write_text(
                json.dumps(data, ensure_ascii=False, indent=2, default=str),
                encoding='utf-8'
            )
            logger.debug(f"已缓存: {cache_file}")
        except (OSError, TypeError) as e:
            logger.warning(f"缓存写入失败: {cache_file}: {e}")

    def is_fresh(self, symbol: str, year: int,
                 report_type: str = "annual",
                 max_age_days: Optional[int] = None) -> bool:
        """检查缓存是否足够新

        Args:
            symbol: 股票代码
            year: 报告年份
            report_type: 报告类型
            max_age_days: 最大天数，None 则使用实例默认值

        Returns:
            True 如果缓存存在且未过期
        """
        cache_dir = self._cache_dir(symbol)
        cache_file = cache_dir / f"{self._cache_key(symbol, year, report_type)}.json"

        if not cache_file.exists():
            return False

        try:
            data = json.loads(cache_file.read_text(encoding='utf-8'))
            cached_at = data.get('_metadata', {}).get('cached_at', '')
            if not cached_at:
                return False  # 无时间戳视为过期

            max_days = max_age_days if max_age_days is not None else self.max_age_days
            return self._is_within_max_age(cached_at, max_days)

        except (json.JSONDecodeError, KeyError):
            return False

    def invalidate(self, symbol: str, year: Optional[int] = None,
                   report_type: Optional[str] = None) -> int:
        """使缓存失效

        Args:
            symbol: 股票代码
            year: 报告年份，None 则清除该 symbol 所有缓存
            report_type: 报告类型，None 则清除该年份所有类型

        Returns:
            清除的缓存文件数量
        """
        cache_dir = self._cache_dir(symbol)
        if not cache_dir.exists():
            return 0

        removed = 0

        for cache_file in cache_dir.glob('*.json'):
            filename = cache_file.stem

            if year is not None:
                # 只清除指定年份
                if f"_{year}_" not in filename:
                    continue
            if report_type is not None and not filename.endswith(f"_{report_type}"):
                continue

            try:
                cache_file.unlink()
                removed += 1
            except OSError:
                pass

        return removed

    def _is_within_max_age(self, cached_at: str,
                           max_age_days: Optional[int] = None) -> bool:
        """检查缓存时间是否在最大保留期内

        Args:
            cached_at: ISO 格式的缓存时间
            max_age_days: 最大天数

        Returns:
            True 如果在保留期内
        """
        max_days = max_age_days if max_age_days is not None else self.max_age_days
        try:
            cached_time = datetime.fromisoformat(cached_at)
            now = datetime.now()
            age_days = (now - cached_time).days
            return age_days <= max_days
        except (ValueError, TypeError):
            return False
