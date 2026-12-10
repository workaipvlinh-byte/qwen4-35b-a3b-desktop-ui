"""Export one reply (markdown) to Word or PDF.

Understands only the markdown that usually shows up in replies: # headings, bullets, numbered lists,
**bold**, `code`, ``` blocks and | tables. Good enough to send to someone, not a full typesetter.
"""
import io
import os
import re

FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


def _blocks(md):
    """Tách markdown thành các khối: (loại, dữ liệu)."""
    lines = md.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.strip().startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i]); i += 1
            yield "code", "\n".join(code)
        elif ln.strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                if not re.match(r"^\s*\|?\s*:?-{2,}", lines[i]):
                    rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            yield "table", rows
            continue
        elif m := re.match(r"^(#{1,6})\s+(.*)", ln):
            yield "h%d" % min(len(m.group(1)), 3), m.group(2)
        elif m := re.match(r"^(\s*)[-*+]\s+(.*)", ln):
            yield "li", (len(m.group(1)) // 2, m.group(2))
        elif m := re.match(r"^(\s*)(\d+)[.)]\s+(.*)", ln):
            yield "ol", (len(m.group(1)) // 2, m.group(2), m.group(3))
        elif re.match(r"^\s*(-{3,}|\*{3,})\s*$", ln):
            yield "hr", None
        elif ln.strip():
            yield "p", ln.strip()
        i += 1


def _runs(text):
    """Chia một dòng thành các đoạn (chữ, đậm?, mã?)."""
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)  # link -> chữ (link)
    out = []
    for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            out.append((part[2:-2], True, False))
        elif part.startswith("`") and part.endswith("`"):
            out.append((part[1:-1], False, True))
        else:
            out.append((part.replace("*", "").replace("_", "_"), False, False))
    return out


def to_docx(md, title=""):
    import docx
    from docx.shared import Pt, RGBColor

    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name = "Arial"
    st.font.size = Pt(11)
    if title:
        d.add_heading(title, level=1)

    def fill(par, text):
        for t, bold, code in _runs(text):
            r = par.add_run(t)
            r.bold = bold
            if code:
                r.font.name = "Consolas"
                r.font.color.rgb = RGBColor(0x9a, 0x3b, 0x12)

    for kind, data in _blocks(md):
        if kind in ("h1", "h2", "h3"):
            d.add_heading(data.replace("**", ""), level=int(kind[1]) + (1 if title else 0))
        elif kind == "li":
            fill(d.add_paragraph(style="List Bullet" if data[0] == 0 else "List Bullet 2"), data[1])
        elif kind == "ol":
            p = d.add_paragraph()
            p.paragraph_format.left_indent = Pt(18 + 18 * data[0])
            fill(p, f"{data[1]}. {data[2]}")
        elif kind == "code":
            p = d.add_paragraph()
            r = p.add_run(data)
            r.font.name = "Consolas"
            r.font.size = Pt(9.5)
        elif kind == "table":
            ncol = max(len(r) for r in data)
            t = d.add_table(rows=0, cols=ncol)
            t.style = "Table Grid"
            for ri, row in enumerate(data):
                cells = t.add_row().cells
                for ci in range(ncol):
                    txt = row[ci] if ci < len(row) else ""
                    p = cells[ci].paragraphs[0]
                    fill(p, f"**{txt}**" if ri == 0 and txt else txt)
            d.add_paragraph()
        elif kind == "hr":
            d.add_paragraph("")
        else:
            fill(d.add_paragraph(), data)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def to_pdf(md, title=""):
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    pdf = FPDF(format="A4")
    pdf.set_margins(18, 16, 18)
    pdf.set_auto_page_break(True, 16)
    pdf.add_font("Arial", "", os.path.join(FONT_DIR, "arial.ttf"))
    pdf.add_font("Arial", "B", os.path.join(FONT_DIR, "arialbd.ttf"))
    pdf.add_font("Mono", "", os.path.join(FONT_DIR, "consola.ttf"))
    pdf.add_page()
    W = pdf.w - pdf.l_margin - pdf.r_margin
    nl = dict(new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def md_line(text):
        # fpdf hiểu **đậm**; mã `x` thì bỏ dấu ` cho gọn
        t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
        return re.sub(r"`([^`]+)`", r"\1", t)

    if title:
        pdf.set_font("Arial", "B", 17)
        pdf.multi_cell(W, 9, title, **nl)
        pdf.ln(2)
    for kind, data in _blocks(md):
        if kind in ("h1", "h2", "h3"):
            pdf.ln(2)
            pdf.set_font("Arial", "B", {"h1": 15, "h2": 13.5, "h3": 12}[kind])
            pdf.multi_cell(W, 7.5, data.replace("**", ""), **nl)
            pdf.ln(1)
        elif kind in ("li", "ol"):
            lvl = data[0]
            text = data[1] if kind == "li" else data[2]
            mark = "•" if kind == "li" else f"{data[1]}."
            pdf.set_font("Arial", "", 11)
            x = pdf.l_margin + 4 + 6 * lvl
            pdf.set_x(x)
            pdf.cell(6, 6.2, mark)
            pdf.multi_cell(W - (x - pdf.l_margin) - 6, 6.2, md_line(text), markdown=True, **nl)
        elif kind == "code":
            pdf.set_font("Mono", "", 9.5)
            pdf.set_fill_color(244, 244, 244)
            pdf.multi_cell(W, 5.2, data, fill=True, **nl)
            pdf.ln(1.5)
        elif kind == "table":
            pdf.set_font("Arial", "", 10)
            ncol = max(len(r) for r in data)
            rows = [[md_line(r[i]).replace("**", "") if i < len(r) else "" for i in range(ncol)] for r in data]
            with pdf.table(col_widths=[1] * ncol, line_height=6) as t:
                for ri, r in enumerate(rows):
                    row = t.row()
                    for c in r:
                        row.cell(c)
            pdf.ln(2)
        elif kind == "hr":
            pdf.ln(3)
        else:
            pdf.set_font("Arial", "", 11)
            pdf.multi_cell(W, 6.2, md_line(data), markdown=True, **nl)
            pdf.ln(1.2)
    return bytes(pdf.output())
