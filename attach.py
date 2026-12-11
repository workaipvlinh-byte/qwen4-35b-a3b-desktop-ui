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
        raise ValueError(L("PDF này là ảnh scan, không có lớp chữ. Chụp màn hình từng trang rồi thả ảnh vào thì AI đọc được.",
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


# Zip limits: a small zip can unpack to something huge ("zip bomb"), so every size is checked before reading.
ZIP_MAX_FILES = 300
ZIP_MAX_FILE = 50 * 2**20      # one file inside, unpacked
ZIP_MAX_TOTAL = 300 * 2**20    # everything read, unpacked
ZIP_MAX_RATIO = 200            # unpacked / packed for one file
IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp", "bmp", "heic"}


def _ext(name):
    base = name.rsplit("/", 1)[-1]
    return base.rsplit(".", 1)[-1].lower() if "." in base else ""


def _read_one(name, raw):
    """Text of one file and a short note (page count); ValueError with a readable message if it can't be read."""
    ext = _ext(name)
    if ext == "pdf":
        text, pages = _pdf(raw)
        return text, L(f"{pages} trang", f"{pages} pages")
    if ext == "docx":
        return _docx(raw), ""
    if ext in ("xlsx", "xlsm"):
        return _xlsx(raw), ""
    if ext in ("doc", "xls", "ppt", "pptx"):
        raise ValueError(L(f"Chưa đọc được file .{ext}. Mở bằng Word/Excel rồi lưu lại thành .docx, .xlsx hoặc PDF nhé.",
                           f"Can't read .{ext} files yet. Open it in Word/Excel and save it as .docx, .xlsx or PDF."))
    if ext in ("rar", "7z"):
        raise ValueError(L(f"Chưa đọc được file .{ext}. Giải nén ra hoặc nén lại thành .zip rồi thả vào nhé.",
                           f"Can't read .{ext} files yet. Unpack it, or re-pack it as .zip, and drop that in."))
    text = _decode_text(raw)
    if ext not in TEXT_EXT and ext and text.count("�") > len(text) // 50:
        raise ValueError(L(f"File .{ext} không phải dạng chữ, AI chưa đọc được.",
                           f"This .{ext} file isn't text, so it can't be read yet."))
    return text, ""


def _zip_name(zi):
    # Zips made by Windows without the UTF-8 flag store names in the PC's code page; Python reads them as cp437.
    if zi.flag_bits & 0x800:
        return zi.filename
    for enc in ("utf-8", "cp1258"):
        try:
            return zi.filename.encode("cp437").decode(enc)
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return zi.filename


def _zip(raw):
    import zipfile
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise ValueError(L("File zip bị hỏng hoặc không phải zip.", "The zip file is damaged or isn't a zip."))
    members = [zi for zi in z.infolist() if not zi.is_dir()
               and not zi.filename.startswith("__MACOSX/") and not zi.filename.rsplit("/", 1)[-1].startswith(".")]
    if not members:
        raise ValueError(L("File zip trống.", "The zip file is empty."))
    if len(members) > ZIP_MAX_FILES:
        raise ValueError(L(f"Zip có {len(members)} file, nhiều quá (tối đa {ZIP_MAX_FILES}). Giải nén ra rồi thả những file cần đọc thôi.",
                           f"The zip has {len(members)} files, too many (max {ZIP_MAX_FILES}). Unpack it and drop in only the files you need."))
    parts, read, skipped, total = [], 0, [], 0
    for zi in members:
        name = _zip_name(zi)
        if zi.flag_bits & 0x1:
            raise ValueError(L("Zip có đặt mật khẩu, AI không mở được. Giải nén ra rồi thả file vào nhé.",
                               "The zip is password-protected. Unpack it and drop the files in."))
        if _ext(name) in IMAGE_EXT:
            skipped.append(f"{name} ({L('ảnh: thả riêng vào khung chat', 'image: drop it in on its own')})"); continue
        if _ext(name) == "zip":
            skipped.append(f"{name} ({L('zip lồng trong zip', 'zip inside the zip')})"); continue
        if zi.file_size > ZIP_MAX_FILE or (zi.compress_size and zi.file_size / zi.compress_size > ZIP_MAX_RATIO and zi.file_size > 2**20):
            skipped.append(f"{name} ({L('quá lớn', 'too large')})"); continue
        if total + zi.file_size > ZIP_MAX_TOTAL:
            skipped.append(f"{name} ({L('vượt giới hạn dung lượng', 'over the size limit')})"); continue
        total += zi.file_size
        with z.open(zi) as f:
            data = f.read(ZIP_MAX_FILE + 1)   # never trust the header's size alone
        if len(data) > ZIP_MAX_FILE:
            skipped.append(f"{name} ({L('quá lớn', 'too large')})"); continue
        try:
            text, _ = _read_one(name, data)
        except ValueError as e:
            skipped.append(f"{name} ({e})"); continue
        except Exception:
            skipped.append(f"{name} ({L('không đọc được', 'unreadable')})"); continue
        text = text.strip()
        if not text:
            continue
        parts.append(f"=== {name} ===\n{text}")
        read += 1
        if sum(len(p) for p in parts) > MAX_CHARS:
            break
    if skipped:
        parts.append(L("=== Bỏ qua ===\n", "=== Skipped ===\n") + "\n".join(skipped))
    if not read:
        raise ValueError(L("Trong zip không có file nào AI đọc được.", "Nothing in the zip could be read.") +
                         (" " + "; ".join(skipped[:5]) if skipped else ""))
    return "\n\n".join(parts), L(f"zip: đọc {read}/{len(members)} file", f"zip: read {read} of {len(members)} files")


def extract(name: str, b64: str) -> dict:
    raw = base64.b64decode(b64)
    try:
        text, info = _zip(raw) if _ext(name) == "zip" else _read_one(name, raw)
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
