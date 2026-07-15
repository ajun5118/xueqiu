"""公司财务分析报告生成器

整合多数据源，生成全面且简约的公司财务分析报告。
支持输出格式：Markdown、PDF、DOCX。

注意：本模块是"库路径"的报告生成器，适用于非交互式程序化调用。
主要的用户交互入口是 /company-report Skill（.claude/skills/company-report/），
Skill 编排完整的采集→分析→格式化流程。

使用示例:
    from xueqiu_finance.report import CompanyReport

    # 生成海螺水泥的Markdown报告
    report = CompanyReport('sh600585')
    path = report.generate()

    # 生成PDF格式报告
    report = CompanyReport('600585', format='pdf')
    path = report.generate()

    # 自定义指标和行业
    report = CompanyReport('sh603833', years=3, industry='custom')
    path = report.generate(output_dir='data/reports')
"""
import os
import re
from pathlib import Path
from typing import List, Optional

from xueqiu_finance.reports.data_collector import CompanyDataAggregator, CompanyReportData
from xueqiu_finance.reports.formatter import ReportFormatter


class CompanyReport:
    """公司财务分析报告生成器"""

    SUPPORTED_FORMATS = ('md', 'pdf', 'docx')

    def __init__(self, symbol: str, years: int = 5,
                 format: str = 'md', industry: str = None,
                 custom_indicators: List[str] = None):
        """初始化

        Args:
            symbol: 股票代码，如 'sh600585'、'600585'
            years: 分析年数，默认5年
            format: 输出格式（md/pdf/docx），默认md
            industry: 行业标识（如 'cement'），None则自动识别
            custom_indicators: 自定义指标列表，None则使用默认指标
        """
        self.symbol = symbol.strip()
        self.years = years
        self.format = format.lower()
        self.industry = industry
        self.custom_indicators = custom_indicators

        if self.format not in self.SUPPORTED_FORMATS:
            raise ValueError(f'不支持的格式: {format}，支持: {self.SUPPORTED_FORMATS}')

        self._data: Optional[CompanyReportData] = None

    def generate(self, output_dir: str = None) -> str:
        """生成完整报告

        Args:
            output_dir: 输出目录，默认为 data/reports/{symbol}/

        Returns:
            报告文件路径
        """
        # 1. 采集数据
        print(f'[1/3] 采集 {self.symbol} 的财务数据...')
        collector = CompanyDataAggregator(
            symbol=self.symbol,
            years=self.years,
            industry=self.industry,
            custom_indicators=self.custom_indicators,
        )
        self._data = collector.collect_all()

        if self._data.errors:
            print(f'  数据采集警告：')
            for err in self._data.errors:
                print(f'  - {err}')

        # 2. 格式化报告
        print(f'[2/3] 格式化报告...')
        formatter = ReportFormatter(self._data)
        md_content = formatter.format_markdown()

        # 3. 输出文件
        print(f'[3/3] 输出 {self.format.upper()} 报告...')
        output_path = self._save_report(md_content, output_dir)

        print(f'报告已生成: {output_path}')
        return output_path

    def _save_report(self, md_content: str, output_dir: str = None) -> str:
        """保存报告文件

        Args:
            md_content: Markdown内容
            output_dir: 输出目录

        Returns:
            报告文件路径
        """
        # 确定输出目录
        stock_id = re.sub(r'[^0-9]', '', self.symbol)
        if output_dir is None:
            output_dir = f'data/reports/{stock_id}'
        os.makedirs(output_dir, exist_ok=True)

        # 先保存Markdown文件（始终保存md版本）
        md_path = os.path.join(output_dir, f'{stock_id}_report.md')
        Path(md_path).write_text(md_content, encoding='utf-8')

        if self.format == 'md':
            return md_path

        # PDF/DOCX格式转换
        if self.format == 'pdf':
            return self._convert_to_pdf(md_path, md_content, output_dir, stock_id)
        elif self.format == 'docx':
            return self._convert_to_docx(md_path, md_content, output_dir, stock_id)

        return md_path

    def _convert_to_pdf(self, md_path: str, md_content: str,
                        output_dir: str, stock_id: str) -> str:
        """转换为PDF格式

        尝试使用weasyprint或pdfkit进行转换。
        如果均不可用，则保留md文件并提示用户。
        """
        pdf_path = os.path.join(output_dir, f'{stock_id}_report.pdf')

        # 方法1: 使用weasyprint
        try:
            from weasyprint import HTML
            # md → html → pdf
            html_content = self._md_to_html(md_content)
            HTML(string=html_content).write_pdf(pdf_path)
            return pdf_path
        except ImportError:
            pass

        # 方法2: 使用markdown + pdfkit
        try:
            import markdown
            import pdfkit
            html_content = markdown.markdown(md_content, extensions=['tables', 'fenced_code'])
            full_html = self._wrap_html(html_content)
            pdfkit.from_string(full_html, pdf_path)
            return pdf_path
        except ImportError:
            pass

        # 无法转换，保留md
        print(f'  提示：未安装PDF转换库(weasyprint/pdfkit)，报告以Markdown格式保存: {md_path}')
        print(f'  可使用 pip install weasyprint 或 pip install pdfkit 安装')
        return md_path

    def _convert_to_docx(self, md_path: str, md_content: str,
                         output_dir: str, stock_id: str) -> str:
        """转换为DOCX格式

        使用python-docx进行转换。
        如果不可用，则保留md文件并提示用户。
        """
        docx_path = os.path.join(output_dir, f'{stock_id}_report.docx')

        try:
            from docx import Document
            from docx.shared import Inches, Pt
            from docx.enum.text import WD_ALIGN_PARAGRAPH

            doc = Document()

            # 解析Markdown并生成DOCX
            lines = md_content.split('\n')
            i = 0
            while i < len(lines):
                line = lines[i]

                if line.startswith('# ') and not line.startswith('## '):
                    # 一级标题
                    p = doc.add_heading(line[2:], level=0)
                elif line.startswith('## '):
                    doc.add_heading(line[3:], level=1)
                elif line.startswith('### '):
                    doc.add_heading(line[4:], level=2)
                elif line.startswith('> '):
                    p = doc.add_paragraph(line[2:])
                    p.style = 'Intense Quote'
                elif line.startswith('| ') and '|' in line[1:]:
                    # 表格
                    table_lines = []
                    while i < len(lines) and lines[i].startswith('|'):
                        if not lines[i].startswith('|--') and not lines[i].startswith('| ---'):
                            table_lines.append(lines[i])
                        i += 1
                    i -= 1
                    self._add_table_to_docx(doc, table_lines)
                elif line.startswith('- '):
                    doc.add_paragraph(line[2:], style='List Bullet')
                elif line.startswith('**') and line.endswith('**'):
                    p = doc.add_paragraph()
                    run = p.add_run(line[2:-2])
                    run.bold = True
                elif line.strip():
                    # 处理加粗标记
                    p = doc.add_paragraph()
                    self._add_formatted_text(p, line)

                i += 1

            doc.save(docx_path)
            return docx_path

        except ImportError:
            print(f'  提示：未安装python-docx，报告以Markdown格式保存: {md_path}')
            print(f'  可使用 pip install python-docx 安装')
            return md_path

    @staticmethod
    def _add_table_to_docx(doc, table_lines: list):
        """将Markdown表格添加到DOCX"""
        if not table_lines:
            return

        rows_data = []
        for line in table_lines:
            cells = [c.strip() for c in line.split('|')[1:-1]]
            rows_data.append(cells)

        if not rows_data:
            return

        # 创建表格
        n_cols = len(rows_data[0])
        table = doc.add_table(rows=len(rows_data), cols=n_cols, style='Light Grid Accent 1')

        for i, row_data in enumerate(rows_data):
            for j, cell_text in enumerate(row_data):
                if j < n_cols:
                    cell = table.cell(i, j)
                    cell.text = cell_text
                    # 表头加粗
                    if i == 0:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True

    @staticmethod
    def _add_formatted_text(paragraph, text: str):
        """添加带格式的文本到段落（处理加粗等）"""
        import re as _re
        parts = _re.split(r'(\*\*.*?\*\*)', text)
        for part in parts:
            if part.startswith('**') and part.endswith('**'):
                run = paragraph.add_run(part[2:-2])
                run.bold = True
            else:
                paragraph.add_run(part)

    @staticmethod
    def _md_to_html(md_content: str) -> str:
        """Markdown转HTML"""
        try:
            import markdown
            html_body = markdown.markdown(md_content, extensions=['tables', 'fenced_code'])
        except ImportError:
            # 简单的HTML转换
            html_body = md_content.replace('\n', '<br>')
            html_body = f'<pre>{html_body}</pre>'

        return CompanyReport._wrap_html(html_body)

    @staticmethod
    def _wrap_html(html_body: str) -> str:
        """包装HTML为完整页面"""
        return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <style>
        body {{ font-family: "Microsoft YaHei", "SimHei", sans-serif; margin: 40px; }}
        table {{ border-collapse: collapse; width: 100%; margin: 10px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: center; }}
        th {{ background-color: #4a90d9; color: white; }}
        tr:nth-child(even) {{ background-color: #f2f2f2; }}
        h1 {{ color: #2c3e50; border-bottom: 2px solid #4a90d9; padding-bottom: 10px; }}
        h2 {{ color: #34495e; border-bottom: 1px solid #bdc3c7; padding-bottom: 5px; }}
        h3 {{ color: #7f8c8d; }}
        blockquote {{ border-left: 4px solid #4a90d9; padding-left: 15px; color: #7f8c8d; }}
    </style>
</head>
<body>
{html_body}
</body>
</html>'''

    @property
    def data(self) -> Optional[CompanyReportData]:
        """获取已采集的数据"""
        return self._data
