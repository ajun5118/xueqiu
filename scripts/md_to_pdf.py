"""Markdown → PDF 转换工具

将 Markdown 格式的分析报告转换为排好版的 PDF 文件。
支持中文（宋体/黑体）、表格、多级标题、页眉页脚。

用法:
    python scripts/md_to_pdf.py <md_path> [--output <pdf_path>]

示例:
    python scripts/md_to_pdf.py data/reports/600585/report.md
    python scripts/md_to_pdf.py data/reports/000408/report.md --output 报告.pdf
"""
import argparse
import os
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, HRFlowable,
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# ── 字体注册 ─────────────────────────────────────────────────────────
def _register_fonts():
    """注册中文字体，按平台自动选择路径"""
    if sys.platform == "win32":
        font_dir = "C:/Windows/Fonts"
        fonts = [
            ("SimSun", "simsun.ttc"),
            ("SimHei", "simhei.ttf"),
        ]
    elif sys.platform == "darwin":
        font_dir = "/System/Library/Fonts"
        fonts = [  # macOS 内置中文通常不够全，尝试几个常用路径
            ("STSong", "STSong.ttf"),
            ("STHeiti", "STHeiti Light.ttc"),
        ]
    else:
        font_dir = "/usr/share/fonts/truetype"
        fonts = [
            ("NotoSerifCJKsc", "NotoSerifCJKsc-Regular.otf"),
            ("NotoSansCJKsc", "NotoSansCJKsc-Regular.otf"),
        ]

    registered = []
    for name, file in fonts:
        path = os.path.join(font_dir, file)
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont(name, path))
                registered.append(name)
            except Exception as e:
                print(f"⚠️ 字体 {file} 注册失败: {e}", file=sys.stderr)

    if not registered:
        print("❌ 未找到任何中文字体。请安装 SimSun/SimHei(Windows) 或 Noto CJK(Linux)。",
              file=sys.stderr)
        sys.exit(1)

    return registered[0], registered[-1] if len(registered) > 1 else registered[0]

FONT_NAME, FONT_BOLD = _register_fonts()

# ── 颜色 ────────────────────────────────────────────────────────────
C_PRIMARY = HexColor("#1a56db")
C_SECONDARY = HexColor("#374151")
C_TABLE_HDR = HexColor("#1e3a5f")
C_TABLE_ALT = HexColor("#f1f5f9")
C_BORDER = HexColor("#e2e8f0")
C_GRAY = HexColor("#6b7280")

# ── 段落样式 ────────────────────────────────────────────────────────
s_title = ParagraphStyle(
    "Title", fontName=FONT_BOLD, fontSize=22, leading=30,
    textColor=C_PRIMARY, alignment=TA_CENTER, spaceAfter=4 * mm,
)
s_cover_sub = ParagraphStyle(
    "CoverSub", fontName=FONT_BOLD, fontSize=14, leading=20,
    textColor=C_SECONDARY, alignment=TA_CENTER, spaceAfter=6 * mm,
)
s_cover_date = ParagraphStyle(
    "CoverDate", fontName=FONT_NAME, fontSize=10, leading=14,
    textColor=C_GRAY, alignment=TA_CENTER,
)
s_h1 = ParagraphStyle(
    "H1", fontName=FONT_BOLD, fontSize=16, leading=22,
    textColor=C_PRIMARY, spaceBefore=8 * mm, spaceAfter=4 * mm,
)
s_h2 = ParagraphStyle(
    "H2", fontName=FONT_BOLD, fontSize=13, leading=18,
    textColor=C_SECONDARY, spaceBefore=5 * mm, spaceAfter=3 * mm,
)
s_h3 = ParagraphStyle(
    "H3", fontName=FONT_BOLD, fontSize=11, leading=16,
    textColor=HexColor("#4b5563"), spaceBefore=3 * mm, spaceAfter=2 * mm,
)
s_body = ParagraphStyle(
    "Body", fontName=FONT_NAME, fontSize=9.5, leading=16,
    textColor=black, alignment=TA_JUSTIFY, spaceAfter=2 * mm,
)
s_list = ParagraphStyle(
    "List", fontName=FONT_NAME, fontSize=9.5, leading=16,
    textColor=black, leftIndent=12, spaceAfter=1.5 * mm,
)
s_src = ParagraphStyle(
    "Src", fontName=FONT_NAME, fontSize=8, leading=12,
    textColor=C_GRAY, spaceAfter=4 * mm, leftIndent=6,
)
s_disc = ParagraphStyle(
    "Disc", fontName=FONT_NAME, fontSize=8, leading=12,
    textColor=HexColor("#9ca3af"), alignment=TA_CENTER, spaceBefore=6 * mm,
)
s_th = ParagraphStyle(
    "TH", fontName=FONT_BOLD, fontSize=8.5, leading=12,
    textColor=white, alignment=TA_CENTER,
)
s_td = ParagraphStyle(
    "TD", fontName=FONT_NAME, fontSize=8.5, leading=12,
    textColor=black, alignment=TA_CENTER,
)
s_td_l = ParagraphStyle(
    "TDL", fontName=FONT_NAME, fontSize=8.5, leading=12,
    textColor=black, alignment=TA_LEFT,
)


# ── 工具函数 ────────────────────────────────────────────────────────

def fmt_text(text: str) -> str:
    """转义 HTML + 解析行内 Markdown 标记"""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    return text


def parse_table(lines: list[str]):
    """解析 Markdown 表格为 (headers, rows)"""
    headers = [c.strip() for c in lines[0].split("|")[1:-1]]
    rows = []
    for line in lines[2:]:
        if line.strip():
            rows.append([c.strip() for c in line.split("|")[1:-1]])
    return headers, rows


def build_table(headers: list[str], rows: list[list[str]]):
    """构建 ReportLab Table 对象"""
    pw = A4[0] - 30 * mm
    nc = len(headers)
    if nc <= 4:
        cw = [pw / nc] * nc
    else:
        fw = pw * 0.22
        cw = [fw] + [(pw - fw) / (nc - 1)] * (nc - 1)

    data = [[Paragraph(fmt_text(h), s_th) for h in headers]]
    for row in rows:
        data.append(
            [Paragraph(fmt_text(row[0]), s_td_l)]
            + [Paragraph(fmt_text(c), s_td) for c in row[1:]]
        )

    t = Table(data, colWidths=cw, repeatRows=1)
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), C_TABLE_HDR),
        ("TEXTCOLOR", (0, 0), (-1, 0), white),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("FONTNAME", (0, 1), (-1, -1), FONT_NAME),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
        ("TOPPADDING", (0, 1), (-1, -1), 5),
        ("GRID", (0, 0), (-1, -1), 0.5, C_BORDER),
        ("LINEBELOW", (0, 0), (-1, 0), 1.5, C_PRIMARY),
        ("ALIGN", (1, 1), (-1, -1), "CENTER"),
        ("ALIGN", (0, 1), (0, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            cmds.append(("BACKGROUND", (0, i), (-1, i), C_TABLE_ALT))
    t.setStyle(TableStyle(cmds))
    return t


# ── Markdown 渲染 ───────────────────────────────────────────────────

def render(md: str):
    """将 Markdown 文本渲染为 ReportLab 元素列表"""
    elems = []
    lines = md.split("\n")
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue

        # 分隔线
        if s == "---":
            elems.append(Spacer(1, 3 * mm))
            elems.append(
                HRFlowable(width="100%", thickness=0.5, color=C_BORDER, spaceAfter=3 * mm)
            )
            i += 1
            continue

        # 引用（来源行）
        if s.startswith("> "):
            elems.append(Paragraph(fmt_text(s[2:]), s_src))
            i += 1
            continue

        # 标题
        if s.startswith("#### "):
            elems.append(Paragraph(fmt_text(s[5:]), s_h3))
            i += 1
            continue
        if s.startswith("### "):
            elems.append(Paragraph(fmt_text(s[4:]), s_h2))
            i += 1
            continue
        if s.startswith("## "):
            elems.append(Spacer(1, 4 * mm))
            elems.append(
                HRFlowable(width="100%", thickness=2, color=C_PRIMARY, spaceAfter=2 * mm)
            )
            elems.append(Paragraph(fmt_text(s[3:]), s_h1))
            i += 1
            continue
        if s.startswith("# "):
            elems.append(Paragraph(fmt_text(s[2:]), s_title))
            i += 1
            continue

        # Markdown 表格
        if "|" in s and i + 1 < len(lines) and re.match(r"^\|[\s\-|]+\|$", lines[i + 1].strip()):
            tbl_lines = []
            while i < len(lines) and "|" in lines[i].strip():
                tbl_lines.append(lines[i])
                i += 1
            h, r = parse_table(tbl_lines)
            elems.append(Spacer(1, 2 * mm))
            elems.append(build_table(h, r))
            elems.append(Spacer(1, 2 * mm))
            continue

        # 有序列表
        m = re.match(r"^\d+\.\s", s)
        if m:
            elems.append(Paragraph(fmt_text(re.sub(r"^\d+\.\s+", "", s)), s_list))
            i += 1
            continue

        # 无序列表
        if s.startswith("- ") or s.startswith("* "):
            elems.append(Paragraph("• " + fmt_text(s[2:]), s_list))
            i += 1
            continue

        # 斜体来源行（整行 *...* 且不是 **...**）
        if s.startswith("*") and s.endswith("*") and not s.startswith("**"):
            elems.append(Paragraph(fmt_text(s.strip("*").strip()), s_src))
            i += 1
            continue

        # 普通段落
        elems.append(Paragraph(fmt_text(s), s_body))
        i += 1

    return elems


# ── 页眉页脚 ───────────────────────────────────────────────────────

def page_footer(canvas, doc):
    """PDF 每页的页眉页脚"""
    canvas.saveState()
    pn = canvas.getPageNumber()
    canvas.setFont(FONT_NAME, 8)
    canvas.setFillColor(HexColor("#9ca3af"))
    canvas.drawCentredString(A4[0] / 2, 12 * mm, f"第 {pn} 页")
    canvas.setStrokeColor(C_PRIMARY)
    canvas.setLineWidth(1.5)
    canvas.line(15 * mm, A4[1] - 12 * mm, A4[0] - 15 * mm, A4[1] - 12 * mm)
    canvas.restoreState()


# ── 主流程 ──────────────────────────────────────────────────────────

def extract_title_from_md(md: str) -> str:
    """从 Markdown 第一行 # 标题中提取报告名称"""
    for line in md.split("\n"):
        if line.startswith("# "):
            return line[2:].strip()
    return "分析报告"


def convert(md_path: str, pdf_path: str = None):
    """将 Markdown 文件转换为 PDF

    Args:
        md_path: 输入 .md 文件路径
        pdf_path: 输出 .pdf 文件路径（默认同目录同文件名）
    """
    if pdf_path is None:
        pdf_path = os.path.splitext(md_path)[0] + ".pdf"

    os.makedirs(os.path.dirname(pdf_path) or ".", exist_ok=True)

    with open(md_path, "r", encoding="utf-8") as f:
        md = f.read()

    report_title = extract_title_from_md(md)

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=report_title,
        author="xueqiu_finance",
    )

    # 封面
    cover = [
        Spacer(1, 30 * mm),
        Paragraph(report_title, s_title),
        Spacer(1, 6 * mm),
        HRFlowable(width="60%", thickness=2, color=C_PRIMARY, spaceAfter=6 * mm),
        Paragraph("数据来源：公司年报、雪球API、东方财富、新浪财经、Tavily搜索", s_cover_date),
        Paragraph("风险提示：本报告基于公开财务数据生成，仅供参考，不构成投资建议。", s_cover_date),
        Spacer(1, 10 * mm),
        PageBreak(),
    ]

    body = render(md)

    # 尾页声明
    footer = [
        Spacer(1, 6 * mm),
        HRFlowable(width="100%", thickness=0.5, color=C_BORDER, spaceAfter=3 * mm),
        Paragraph(
            "风险提示：本报告基于公开财务数据生成，仅供参考，不构成投资建议。", s_disc
        ),
    ]

    all_elems = cover + body + footer
    doc.build(all_elems, onFirstPage=page_footer, onLaterPages=page_footer)
    print(f"✅ PDF saved: {pdf_path}")
    return pdf_path


def main():
    parser = argparse.ArgumentParser(description="Markdown → PDF 转换工具")
    parser.add_argument("md_path", help="输入 Markdown 文件路径")
    parser.add_argument("--output", "-o", help="输出 PDF 路径（默认同目录同文件名）")
    args = parser.parse_args()

    if not os.path.exists(args.md_path):
        print(f"❌ 文件不存在: {args.md_path}")
        sys.exit(1)

    convert(args.md_path, args.output)


if __name__ == "__main__":
    main()
