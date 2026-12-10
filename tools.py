"""File tools for the assistant, locked to ONE root folder.

Allowed freely: read, list, search, create folders, create new files.
Editing / overwriting an existing file needs the user to click approve. There is no delete tool.
"""
import fnmatch
import os
import re

from i18n import L

SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "env", "__pycache__", ".cache", "dist",
             "build", ".next", ".wrangler", "site-packages", ".mypy_cache", ".pytest_cache"}
SECRET_PATTERNS = [".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "id_rsa*", "*secret*",
                   "*credential*", "*.sqlite", "*.db"]
TEXT_EXT = {".md", ".txt", ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".jsonc", ".html", ".htm",
            ".css", ".scss", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".csv", ".xml", ".svg",
            ".bat", ".ps1", ".sh", ".sql", ".srt", ".vtt", ".log", ".gitignore", ""}
MAX_READ = 60_000      # ký tự mỗi lần đọc
MAX_WRITE = 400_000

def tool_specs():
    """File tool definitions for the model, in the current UI language."""
    return [
        {"type": "function", "function": {
            "name": "list_dir",
            "description": L("Liệt kê file và thư mục con trong một thư mục (đường dẫn tương đối so với thư mục gốc; '.' là thư mục gốc).",
                             "List the files and subfolders in a folder (path relative to the root folder; '.' is the root)."),
            "parameters": {"type": "object", "properties": {
                "path": {"type": "string", "description": L("Thư mục cần xem, ví dụ '.' hoặc 'bai'", "Folder to list, e.g. '.' or 'docs'")}},
                "required": ["path"]}}},
        {"type": "function", "function": {
            "name": "read_file",
            "description": L("Đọc nội dung một file văn bản. Chỉ cần phần đầu (tiêu đề, front matter) thì đặt max_lines cho nhanh. File dài thì đọc từng đoạn bằng start_line.",
                             "Read a text file. If you only need the top (title, front matter), set max_lines to keep it fast. Read long files in chunks with start_line."),
            "parameters": {"type": "object", "properties": {
                "path": {"type": "string"},
                "start_line": {"type": "integer", "description": L("Dòng bắt đầu, mặc định 1", "Line to start from, default 1")},
                "max_lines": {"type": "integer", "description": L("Số dòng tối đa cần đọc, bỏ trống là đọc hết", "Maximum number of lines to read; leave empty to read everything")}},
                "required": ["path"]}}},
        {"type": "function", "function": {
            "name": "search_files",
            "description": L("Tìm file theo tên (name_glob, ví dụ '*.md') và/hoặc theo chữ bên trong file (text). Trả về đường dẫn và dòng khớp.",
                             "Find files by name (name_glob, e.g. '*.md') and/or by text inside the file (text). Returns paths and matching lines."),
            "parameters": {"type": "object", "properties": {
                "text": {"type": "string", "description": L("Chữ cần tìm trong nội dung (không phân biệt hoa thường)", "Text to look for inside files (case-insensitive)")},
                "name_glob": {"type": "string", "description": L("Mẫu tên file, ví dụ '*.md'", "File name pattern, e.g. '*.md'")},
                "path": {"type": "string", "description": L("Thư mục để tìm, mặc định '.'", "Folder to search in, default '.'")}}}}},
        {"type": "function", "function": {
            "name": "create_folder",
            "description": L("Tạo thư mục mới (tạo luôn các thư mục cha nếu thiếu).",
                             "Create a new folder (parent folders are created too if missing)."),
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
        {"type": "function", "function": {
            "name": "write_file",
            "description": L("Tạo file mới với nội dung cho trước. Nếu file đã tồn tại thì đây là ghi đè, người dùng phải đồng ý.",
                             "Create a new file with the given content. If the file already exists this overwrites it, and the user must approve."),
            "parameters": {"type": "object", "properties": {
                "path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"]}}},
        {"type": "function", "function": {
            "name": "edit_file",
            "description": L("Sửa file đã có bằng cách thay một đoạn chữ (old_text phải khớp đúng và chỉ xuất hiện 1 lần) bằng new_text. Người dùng phải đồng ý.",
                             "Edit an existing file by replacing a piece of text (old_text must match exactly and appear only once) with new_text. The user must approve."),
            "parameters": {"type": "object", "properties": {
                "path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}},
                "required": ["path", "old_text", "new_text"]}}},
    ]


def labels():
    """Short action names shown in the UI for each tool call."""
    return {"list_dir": L("Xem thư mục", "List folder"), "read_file": L("Đọc file", "Read file"),
            "search_files": L("Tìm", "Search"), "create_folder": L("Tạo thư mục", "Create folder"),
            "write_file": L("Ghi file", "Write file"), "edit_file": L("Sửa file", "Edit file")}


# Plain text/data files the model may create without asking. Any other type needs approval.
SAFE_EXT = {".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".log", ".srt", ".vtt", ".css"}


class ToolError(Exception):
    pass


class FileTools:
    def __init__(self, root):
        self.root = os.path.realpath(os.path.abspath(root))

    # ---------- chặn đường dẫn ----------
    def _inside(self, p):
        try:
            return os.path.commonpath([self.root, p]).lower() == self.root.lower()
        except ValueError:          # khác ổ đĩa
            return False

    def resolve(self, rel):
        rel = (rel or ".").strip().strip('"').strip("'")
        if ":" in (rel[2:] if re.match(r"^[a-zA-Z]:", rel) else rel):  # NTFS alternate data streams
            raise ToolError(L(f"Bị chặn: đường dẫn không hợp lệ '{rel}'.", f"Blocked: invalid path '{rel}'."))
        if os.path.isabs(rel) or re.match(r"^[a-zA-Z]:", rel):
            full = os.path.abspath(rel)
        else:
            full = os.path.abspath(os.path.join(self.root, rel))
        real = os.path.realpath(full)   # đi theo junction/symlink rồi kiểm tra lại
        if not self._inside(full) or not self._inside(real):
            raise ToolError(L(f"Bị chặn: '{rel}' nằm ngoài thư mục được phép ({self.root}).",
                              f"Blocked: '{rel}' is outside the allowed folder ({self.root})."))
        return real

    def rel(self, full):
        r = os.path.relpath(full, self.root)
        return "." if r == "." else r.replace("\\", "/")

    def _is_risky(self, full):
        """Only plain text/data files may be created without asking. Everything else (scripts, programs,
        unknown types, files in dot-folders) needs the user's approval, even when the file is new."""
        parts = self.rel(full).split("/")
        name = os.path.basename(full).rstrip(". ")  # Windows drops trailing dots/spaces on disk
        return (os.path.splitext(name)[1].lower() not in SAFE_EXT
                or any(p.startswith(".") and p not in (".", "..") for p in parts))

    def _is_secret(self, path):
        name = os.path.basename(path).lower()
        return any(fnmatch.fnmatch(name, pat) for pat in SECRET_PATTERNS)

    # ---------- công cụ ----------
    def list_dir(self, path="."):
        d = self.resolve(path)
        if not os.path.isdir(d):
            raise ToolError(L(f"Không phải thư mục: {path}", f"Not a folder: {path}"))
        dirs, files = [], []
        for e in sorted(os.scandir(d), key=lambda e: e.name.lower()):
            if e.is_dir():
                dirs.append(e.name + "/" + (L("  (bỏ qua: thư viện/cache)", "  (skipped: libraries/cache)") if e.name in SKIP_DIRS else ""))
            else:
                try:
                    kb = e.stat().st_size / 1024
                except OSError:
                    kb = 0
                files.append(f"{e.name}  ({kb:.0f} KB)")
        out = [L(f"Thư mục: {self.rel(d)}", f"Folder: {self.rel(d)}")] + dirs[:200] + files[:300]
        if len(dirs) > 200 or len(files) > 300:
            out.append(L(f"... còn nữa ({len(dirs)} thư mục, {len(files)} file)",
                         f"... more ({len(dirs)} folders, {len(files)} files)"))
        return "\n".join(out)

    def read_file(self, path, start_line=1, max_lines=None):
        f = self.resolve(path)
        if not os.path.isfile(f):
            raise ToolError(L(f"Không thấy file: {path}", f"File not found: {path}"))
        if self._is_secret(f):
            raise ToolError(L("File này có thể chứa mật khẩu/khoá bí mật nên bị chặn đọc.",
                              "This file may contain passwords or secret keys, so reading it is blocked."))
        if os.path.splitext(f)[1].lower() not in TEXT_EXT:
            raise ToolError(L("Đây không phải file văn bản (ảnh, video, nhị phân...), không đọc được.",
                              "This is not a text file (image, video, binary...), so it can't be read."))
        with open(f, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
        start = max(1, int(start_line or 1))
        out, size = [], 0
        end = len(lines) if not max_lines else min(len(lines), start - 1 + max(1, int(max_lines)))
        for i in range(start - 1, end):
            s = f"{i + 1}\t{lines[i]}"
            if size + len(s) > MAX_READ:
                out.append(L(f"... (còn tiếp, gọi lại read_file với start_line={i + 1})",
                             f"... (continues, call read_file again with start_line={i + 1})"))
                break
            out.append(s)
            size += len(s) + 1
        else:
            if end < len(lines):
                out.append(L(f"... (mới đọc tới dòng {end}, còn {len(lines) - end} dòng)",
                             f"... (read up to line {end}, {len(lines) - end} lines left)"))
        return L(f"File: {self.rel(f)} ({len(lines)} dòng)\n", f"File: {self.rel(f)} ({len(lines)} lines)\n") + "\n".join(out)

    def search_files(self, text=None, name_glob=None, path="."):
        base = self.resolve(path)
        if not text and not name_glob:
            raise ToolError(L("Cần text hoặc name_glob.", "Need text or name_glob."))
        needle = (text or "").lower()
        hits, scanned = [], 0
        for dp, dns, fns in os.walk(base):
            dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith(".")]
            for fn in fns:
                if name_glob and not fnmatch.fnmatch(fn.lower(), name_glob.lower()):
                    continue
                full = os.path.join(dp, fn)
                if not needle:
                    hits.append(self.rel(full))
                elif os.path.splitext(fn)[1].lower() in TEXT_EXT and not self._is_secret(full):
                    scanned += 1
                    try:
                        if os.path.getsize(full) > 2_000_000:
                            continue
                        with open(full, encoding="utf-8", errors="ignore") as fh:
                            for n, line in enumerate(fh, 1):
                                if needle in line.lower():
                                    hits.append(f"{self.rel(full)}:{n}: {line.strip()[:160]}")
                                    if len(hits) >= 80:
                                        break
                    except OSError:
                        pass
                if len(hits) >= 80:
                    break
            if len(hits) >= 80 or scanned > 8000:
                break
        if not hits:
            return L("Không tìm thấy gì.", "Nothing found.")
        return "\n".join(hits) + (L("\n... (đã cắt ở 80 kết quả)", "\n... (cut off at 80 results)") if len(hits) >= 80 else "")

    def create_folder(self, path):
        d = self.resolve(path)
        if os.path.exists(d):
            return L(f"Đã có sẵn: {self.rel(d)}", f"Already exists: {self.rel(d)}")
        os.makedirs(d)
        return L(f"Đã tạo thư mục: {self.rel(d)}", f"Created folder: {self.rel(d)}")

    # Ghi/sửa: tách bước "xem trước" để giao diện hỏi người dùng.
    def plan_write(self, path, content):
        f = self.resolve(path)
        if self._is_secret(f):
            raise ToolError(L("Không được ghi vào file bí mật.", "Writing to a secret file is not allowed."))
        if len(content) > MAX_WRITE:
            raise ToolError(L("Nội dung quá dài.", "Content is too long."))
        if os.path.isdir(f):
            raise ToolError(L("Đường dẫn này là thư mục.", "This path is a folder."))
        exists = os.path.exists(f)
        old = None
        if exists:
            with open(f, encoding="utf-8", errors="replace") as fh:
                old = fh.read()
        return {"path": self.rel(f), "exists": exists, "old": old, "new": content,
                "need_approval": exists or self._is_risky(f)}

    def do_write(self, path, content):
        f = self.resolve(path)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        existed = os.path.exists(f)
        with open(f, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
        return L(f"{'Đã ghi đè' if existed else 'Đã tạo'} file: {self.rel(f)} ({len(content)} ký tự)",
                 f"{'Overwrote' if existed else 'Created'} file: {self.rel(f)} ({len(content)} characters)")

    def plan_edit(self, path, old_text, new_text):
        f = self.resolve(path)
        if not os.path.isfile(f):
            raise ToolError(L(f"Không thấy file: {path}", f"File not found: {path}"))
        if self._is_secret(f):
            raise ToolError(L("Không được sửa file bí mật.", "Editing a secret file is not allowed."))
        with open(f, encoding="utf-8", errors="replace") as fh:
            src = fh.read()
        n = src.count(old_text) if old_text else 0
        if n == 0:
            raise ToolError(L("Không thấy old_text trong file. Hãy read_file lại và chép đúng từng ký tự.",
                              "old_text not found in the file. Call read_file again and copy it character for character."))
        if n > 1:
            raise ToolError(L(f"old_text xuất hiện {n} lần, cần lấy đoạn dài hơn cho duy nhất.",
                              f"old_text appears {n} times; use a longer piece so it is unique."))
        return {"path": self.rel(f), "exists": True, "old": old_text, "new": new_text, "need_approval": True}

    def do_edit(self, path, old_text, new_text):
        f = self.resolve(path)
        with open(f, encoding="utf-8", errors="replace") as fh:
            src = fh.read()
        if src.count(old_text) != 1:
            raise ToolError(L("File đã thay đổi, không sửa được nữa.", "The file has changed, so the edit can no longer be applied."))
        with open(f, "w", encoding="utf-8", newline="") as fh:
            fh.write(src.replace(old_text, new_text, 1))
        return L(f"Đã sửa file: {self.rel(f)}", f"Edited file: {self.rel(f)}")

    # ---------- điều phối ----------
    def run(self, name, args, approved=False):
        """Trả về {"ok": bool, "result": str} hoặc {"need_approval": True, "preview": {...}}."""
        try:
            args = args or {}
            if name == "list_dir":
                return {"ok": True, "result": self.list_dir(args.get("path", "."))}
            if name == "read_file":
                return {"ok": True, "result": self.read_file(args.get("path"), args.get("start_line", 1), args.get("max_lines"))}
            if name == "search_files":
                return {"ok": True, "result": self.search_files(args.get("text"), args.get("name_glob"),
                                                                args.get("path", "."))}
            if name == "create_folder":
                return {"ok": True, "result": self.create_folder(args.get("path"))}
            if name == "write_file":
                plan = self.plan_write(args.get("path"), args.get("content", ""))
                if plan["need_approval"] and not approved:
                    return {"need_approval": True, "preview": plan}
                return {"ok": True, "result": self.do_write(args.get("path"), args.get("content", ""))}
            if name == "edit_file":
                plan = self.plan_edit(args.get("path"), args.get("old_text", ""), args.get("new_text", ""))
                if not approved:
                    return {"need_approval": True, "preview": plan}
                return {"ok": True, "result": self.do_edit(args.get("path"), args.get("old_text", ""),
                                                           args.get("new_text", ""))}
            return {"ok": False, "result": L(f"Không có công cụ '{name}'.", f"No tool named '{name}'.")}
        except ToolError as e:
            return {"ok": False, "result": str(e)}
        except Exception as e:
            return {"ok": False, "result": L(f"Lỗi: {e}", f"Error: {e}")}
