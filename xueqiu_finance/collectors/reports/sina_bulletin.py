"""新浪财经公告获取模块"""
import requests
from bs4 import BeautifulSoup
import re
from pathlib import Path
from typing import List, Dict, Optional


class SinaBulletinFetcher:
    """新浪财经公告获取器"""

    BASE_URL = 'https://money.finance.sina.com.cn'
    DETAIL_URL = 'https://vip.stock.finance.sina.com.cn'

    def __init__(self):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        self.session = requests.Session()

    def get_announcement_list(self, stock_id: str, page_type: str = 'ndbg') -> List[Dict]:
        """获取公告列表

        Args:
            stock_id: 股票代码（6位数字）
            page_type: 公告类型
                - ndbg: 年度报告
                - zqbg: 中期报告
                - all: 全部公告

        Returns:
            [{'year': '2024', 'title': '标题', 'ann_id': '公告ID', 'pdf_url': 'PDF链接'}]
        """
        url = f'{self.BASE_URL}/corp/go.php/vCB_Bulletin/stockid/{stock_id}/page_type/{page_type}.phtml'
        resp = self.session.get(url, headers=self.headers)
        resp.encoding = 'gb2312'

        soup = BeautifulSoup(resp.text, 'html.parser')
        links = soup.find_all('a', href=re.compile(r'vCB_AllBulletinDetail'))

        announcements = []
        for link in links:
            href = link.get('href', '')
            text = link.get_text(strip=True)

            # 提取年份
            year_match = re.search(r'(\d{4})', text)
            year = int(year_match.group(1)) if year_match else None

            # 提取公告ID（匹配 &id=xxx，避免匹配 stockid=）
            id_match = re.search(r'[&?]id=(\d+)', href)
            ann_id = id_match.group(1) if id_match else None

            if ann_id:
                announcements.append({
                    'year': year,
                    'title': text,
                    'ann_id': ann_id,
                    'stock_id': stock_id
                })

        return announcements

    def get_pdf_url(self, ann_id: str) -> Optional[str]:
        """获取PDF下载链接

        Args:
            ann_id: 公告ID

        Returns:
            PDF URL 或 None
        """
        url = f'{self.DETAIL_URL}/corp/view/vCB_AllBulletinDetail.php?id={ann_id}'
        resp = self.session.get(url, headers=self.headers)

        soup = BeautifulSoup(resp.content, 'html.parser', from_encoding='gb2312')

        # 查找PDF链接
        pdf_pattern = re.compile(r'http://file\.finance\.sina\.com\.cn.*\.PDF', re.I)
        for tag in soup.find_all(['a', 'iframe', 'embed']):
            for attr in ['href', 'src']:
                val = tag.get(attr, '')
                match = pdf_pattern.search(val)
                if match:
                    return match.group(0)

        return None

    def download_pdf(self, pdf_url: str, save_path: str) -> bool:
        """下载PDF文件

        Args:
            pdf_url: PDF链接
            save_path: 保存路径

        Returns:
            是否成功
        """
        try:
            resp = self.session.get(pdf_url, headers=self.headers, timeout=60)
            if resp.status_code == 200:
                Path(save_path).write_bytes(resp.content)
                return True
        except Exception as e:
            print(f'下载失败: {e}')
        return False

    def fetch_reports(self, stock_id: str, years: List[int] = None,
                      save_dir: str = None) -> Dict[int, str]:
        """获取指定年份的年报PDF

        Args:
            stock_id: 股票代码
            years: 年份列表，默认获取最近5年
            save_dir: 保存目录，不保存则只返回URL

        Returns:
            {年份: PDF路径/URL}
        """
        announcements = self.get_announcement_list(stock_id)

        # 筛选年份
        if years:
            announcements = [a for a in announcements if a['year'] in years]

        results = {}
        for ann in announcements:
            pdf_url = self.get_pdf_url(ann['ann_id'])
            if pdf_url:
                if save_dir:
                    # 下载PDF
                    filename = f'{stock_id}_{ann["year"]}_年报.pdf'
                    save_path = Path(save_dir) / filename
                    if self.download_pdf(pdf_url, str(save_path)):
                        results[ann['year']] = str(save_path)
                else:
                    results[ann['year']] = pdf_url

        return results


# 使用示例
if __name__ == '__main__':
    fetcher = SinaBulletinFetcher()

    # 获取海螺水泥年报列表
    print('海螺水泥年报列表:')
    announcements = fetcher.get_announcement_list('600585')
    for a in announcements[:5]:
        print(f'  {a["year"]}: {a["title"]}')

    # 获取2024年报PDF链接
    print('\n获取PDF链接:')
    pdf_url = fetcher.get_pdf_url('10804743')
    print(f'  2024年报PDF: {pdf_url}')