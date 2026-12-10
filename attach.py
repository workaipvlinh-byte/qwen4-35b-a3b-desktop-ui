"""Turn files the user drops into the chat box into text for the model.

Images don't go through here: the UI sends images (base64) straight to the model, which has vision (mmproj).
"""
import base64
import io

from i18n import L

MAX_CHARS = 200_000  # khoảng 65k token, chừa chỗ cho phần còn lại của context

TEXT_EXT = {"txt", "md", "csv", "tsv", "json", "xml", "html", "htm", "css", "js", "ts", "py", "java", "c", "cpp",
            "cs", "go", "rs", "php", "rb", "sh", "ps1", "bat", "yml", "yaml", "toml", "ini", "log", "sql", "srt", "vtt"}


def _decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1258", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _pdf(raw):
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(raw))
    parts = []
    for i, page in enumerate(r.pages, 1):
        t = (page.extract_text() or "").strip()
        if t:
            parts.append(L(f"--- Trang {i} ---\n{t}", f"--- Page {i} ---\n{t}"))
    if not parts:
        raise ValueError(L("PDF này là ảnh scan, không có lớp chữ. Chụp màn hình từng trang rồi thả ảnh vào thì Tiểu Tuyết đọc được.",
                           "This PDF is a scanned image with no text layer. Take a screenshot of each page and drop the images in instead."))
    return "\n\n".join(parts), len(r.pages)


def _docx(raw):
    import docx
    d = docx.Document(io.BytesIO(raw))
    out = [p.text for p in d.paragraphs if p.text.strip()]
    for ti, table in enumerate(d.tables, 1):
        out.append(L(f"--- Bảng {ti} ---", f"--- Table {ti} ---"))
        for row in table.rows:
            out.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(out)


def _xlsx(raw):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        out.append(f"--- Sheet: {ws.title} ---")
        n = 0
        for row in ws.iter_rows(values_only=True):
            if not any(v is not None and str(v).strip() for v in row):
                continue
            out.append(" | ".join("" if v is None else str(v) for v in row))
            n += 1
            if n >= 3000:
                out.append(L("… (sheet còn nữa, chỉ lấy 3000 dòng đầu)", "… (sheet continues, only the first 3000 rows were taken)"))
                break
    return "\n".join(out)


def extract(name: str, b64: str) -> dict:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    raw = base64.b64decode(b64)
    info = ""
    try:
        if ext == "pdf":
            text, pages = _pdf(raw)
            info = L(f"{pages} trang", f"{pages} pages")
        elif ext == "docx":
            text = _docx(raw)
        elif ext in ("xlsx", "xlsm"):
            text = _xlsx(raw)
        elif ext in ("doc", "xls", "ppt", "pptx"):
            return {"ok": False, "error": L(f"Chưa đọc được file .{ext}. Mở bằng Word/Excel rồi lưu lại thành .docx, .xlsx hoặc PDF nhé.",
                                                f"Can't read .{ext} files yet. Open it in Word/Excel and save it as .docx, .xlsx or PDF.")}
        elif ext in TEXT_EXT or not ext:
            text = _decode_text(raw)
        else:
            text = _decode_text(raw)
            if text.count("�") > len(text) // 50:
                return {"ok": False, "error": L(f"File .{ext} không phải dạng chữ, Tiểu Tuyết chưa đọc được.",
                                                    f"This .{ext} file isn't text, so it can't be read yet.")}
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": L(f"Không đọc được file: {e}", f"Couldn't read the file: {e}")}
    text = text.strip()
    if not text:
        return {"ok": False, "error": L("File trống, không có chữ nào.", "The file is empty, there's no text in it.")}
    cut = len(text) > MAX_CHARS
    if cut:
        text = text[:MAX_CHARS]
    words = len(text.split())
    return {"ok": True, "text": text, "cut": cut, "words": words,
            "info": ", ".join(x for x in (info, L(f"{words:,} chữ".replace(",", "."), f"{words:,} words"),
                                            L("đã cắt bớt", "truncated") if cut else "") if x)}
