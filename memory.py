"""Storage: conversations and long-term memories in SQLite.

- conversations / messages: chat history that can be reopened.
- memories: things worth remembering about the user and their work, extracted automatically after
  each chat turn or added by hand. Retrieved with FTS5 (keyword match, accent-insensitive) on every new question.
Drawer/state keys stored in the DB (ho-so, du-an, viec-hen, that, cho, sap-quen) stay Vietnamese in every UI language.
"""
import re
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL DEFAULT 'Cuộc trò chuyện mới',
  created REAL NOT NULL,
  updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conv_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  reasoning TEXT,
  tok_s REAL,
  created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conv_id, id);
CREATE TABLE IF NOT EXISTS memories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  text TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'tu-dong',
  conv_id INTEGER,
  created REAL NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
  text, content='memories', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS mem_ai AFTER INSERT ON memories BEGIN
  INSERT INTO memories_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS mem_ad AFTER DELETE ON memories BEGIN
  INSERT INTO memories_fts(memories_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TRIGGER IF NOT EXISTS mem_au AFTER UPDATE ON memories BEGIN
  INSERT INTO memories_fts(memories_fts, rowid, text) VALUES ('delete', old.id, old.text);
  INSERT INTO memories_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TABLE IF NOT EXISTS usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created REAL NOT NULL,
  kind TEXT NOT NULL,
  prompt_n INTEGER NOT NULL DEFAULT 0,
  gen_n INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS benchmarks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created REAL NOT NULL,
  gen_tok_s REAL,
  prompt_tok_s REAL,
  vram_mb INTEGER,
  ram_gb REAL,
  note TEXT
);
"""

# Từ quá phổ biến, bỏ khi tìm ký ức để khỏi khớp linh tinh.
STOP = set("""
la cua va co khong the nay kia thi ma de cho voi nhung cac mot hai ba toi ban minh em anh chi
duoc da dang se roi nhe a oi u ha gi nao sao bao nhieu lam o tai trong ngoai len xuong ra vao
the nao vay day do kia cai con nguoi viec khi neu vi nen hay hoac cung rat qua lai moi
i you the a an is are to of and or in on for it this that what how
""".split())


def _strip(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", s.lower()).replace("đ", "d")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


class Memory:
    def __init__(self, path: str):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)
        self.db.commit()
        self._migrate()
        self._migrate_conv()
        self._migrate_proj()

    # ---------- hội thoại ----------
    def list_conversations(self, project_id=None):
        q = "SELECT id, title, updated, project_id FROM conversations"
        args = ()
        if project_id:
            q += " WHERE project_id=?"; args = (project_id,)
        with self.lock:
            rows = self.db.execute(q + " ORDER BY updated DESC LIMIT 200", args).fetchall()
        return [dict(r) for r in rows]

    def new_conversation(self, project_id=None, title=None):
        now = time.time()
        with self.lock:
            if title:
                cur = self.db.execute(
                    "INSERT INTO conversations(title, created, updated, project_id) VALUES (?, ?, ?, ?)",
                    (title, now, now, project_id or None))
            else:
                cur = self.db.execute(
                    "INSERT INTO conversations(created, updated, project_id) VALUES (?, ?, ?)", (now, now, project_id or None)
                )
            self.db.commit()
            return cur.lastrowid

    def rename_conversation(self, conv_id, title):
        with self.lock:
            self.db.execute("UPDATE conversations SET title=? WHERE id=?", (title[:80], conv_id))
            self.db.commit()

    def delete_conversation(self, conv_id):
        with self.lock:
            self.db.execute("DELETE FROM conversations WHERE id=?", (conv_id,))
            self.db.commit()

    def get_messages(self, conv_id, limit=None):
        q = "SELECT id, role, content, reasoning, tok_s, created FROM messages WHERE conv_id=? ORDER BY id"
        with self.lock:
            rows = [dict(r) for r in self.db.execute(q, (conv_id,)).fetchall()]
        return rows[-limit:] if limit else rows

    def add_message(self, conv_id, role, content, reasoning=None, tok_s=None):
        now = time.time()
        with self.lock:
            self.db.execute(
                "INSERT INTO messages(conv_id, role, content, reasoning, tok_s, created) VALUES (?,?,?,?,?,?)",
                (conv_id, role, content, reasoning, tok_s, now),
            )
            self.db.execute("UPDATE conversations SET updated=? WHERE id=?", (now, conv_id))
            self.db.commit()

    # ---------- dự án ----------
    def _migrate_proj(self):
        self.db.execute("""CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, instructions TEXT NOT NULL DEFAULT '',
            folder TEXT NOT NULL DEFAULT '', created REAL NOT NULL)""")
        have = {r[1] for r in self.db.execute("PRAGMA table_info(conversations)")}
        if "project_id" not in have:
            self.db.execute("ALTER TABLE conversations ADD COLUMN project_id INTEGER")
        self.db.commit()

    def list_projects(self):
        with self.lock:
            rows = self.db.execute(
                "SELECT p.id, p.name, p.instructions, p.folder, "
                "(SELECT COUNT(*) FROM conversations c WHERE c.project_id=p.id) AS n FROM projects p ORDER BY p.name"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_project(self, pid):
        if not pid:
            return None
        with self.lock:
            r = self.db.execute("SELECT id, name, instructions, folder FROM projects WHERE id=?", (pid,)).fetchone()
        return dict(r) if r else None

    def save_project(self, pid, name, instructions, folder):
        with self.lock:
            if pid:
                self.db.execute("UPDATE projects SET name=?, instructions=?, folder=? WHERE id=?",
                                (name[:80], instructions[:4000], folder[:300], pid))
            else:
                pid = self.db.execute("INSERT INTO projects(name, instructions, folder, created) VALUES (?,?,?,?)",
                                      (name[:80], instructions[:4000], folder[:300], time.time())).lastrowid
            self.db.commit()
        return pid

    def delete_project(self, pid):
        """Chỉ xoá dự án; các cuộc trò chuyện trong đó vẫn giữ, chuyển về 'không thuộc dự án'."""
        with self.lock:
            self.db.execute("UPDATE conversations SET project_id=NULL WHERE project_id=?", (pid,))
            self.db.execute("DELETE FROM projects WHERE id=?", (pid,))
            self.db.commit()

    def set_conv_project(self, conv_id, pid):
        with self.lock:
            self.db.execute("UPDATE conversations SET project_id=? WHERE id=?", (pid or None, conv_id))
            self.db.commit()

    def conv_project(self, conv_id):
        with self.lock:
            r = self.db.execute("SELECT project_id FROM conversations WHERE id=?", (conv_id,)).fetchone()
        return r["project_id"] if r else None

    def search_messages(self, q, limit=40):
        """Tìm trong tiêu đề và nội dung chat (không phân biệt dấu), mỗi cuộc trả một đoạn trích."""
        words = [w for w in _strip(q).split() if w]
        if not words:
            return []
        with self.lock:
            convs = {r["id"]: dict(r) for r in self.db.execute(
                "SELECT id, title, updated, project_id FROM conversations").fetchall()}
            rows = self.db.execute("SELECT conv_id, role, content FROM messages ORDER BY id DESC").fetchall()
        out, seen = [], set()
        for c in convs.values():
            if all(w in _strip(c["title"]) for w in words):
                out.append({**c, "snippet": "", "hit": "title"}); seen.add(c["id"])
        for r in rows:
            if r["conv_id"] in seen or r["conv_id"] not in convs:
                continue
            low = _strip(r["content"])
            if all(w in low for w in words):
                i = low.find(words[0])
                txt = r["content"]
                snip = ("…" if i > 40 else "") + txt[max(0, i - 40): i + 120].replace("\n", " ") + "…"
                out.append({**convs[r["conv_id"]], "snippet": snip, "hit": r["role"]}); seen.add(r["conv_id"])
            if len(out) >= limit:
                break
        out.sort(key=lambda x: (x["hit"] != "title", -x["updated"]))
        return out

    # ---------- tóm tắt phiên dài (auto compact) ----------
    def _migrate_conv(self):
        have = {r[1] for r in self.db.execute("PRAGMA table_info(conversations)")}
        if "summary" not in have:
            self.db.execute("ALTER TABLE conversations ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
        if "summary_upto" not in have:
            self.db.execute("ALTER TABLE conversations ADD COLUMN summary_upto INTEGER NOT NULL DEFAULT 0")
        self.db.commit()

    def get_summary(self, conv_id):
        with self.lock:
            r = self.db.execute("SELECT summary, summary_upto FROM conversations WHERE id=?", (conv_id,)).fetchone()
        return (r["summary"], r["summary_upto"]) if r else ("", 0)

    def set_summary(self, conv_id, summary, upto):
        with self.lock:
            self.db.execute("UPDATE conversations SET summary=?, summary_upto=? WHERE id=?", (summary, upto, conv_id))
            self.db.commit()

    def unsummarized(self, conv_id):
        _, upto = self.get_summary(conv_id)
        with self.lock:
            rows = self.db.execute("SELECT id, role, content FROM messages WHERE conv_id=? AND id>? ORDER BY id",
                                   (conv_id, upto)).fetchall()
        return [dict(r) for r in rows]

    def conversation_title(self, conv_id):
        with self.lock:
            r = self.db.execute("SELECT title FROM conversations WHERE id=?", (conv_id,)).fetchone()
        return r["title"] if r else None

    # ---------- ký ức dài hạn ----------
    # Quy tắc nhớ (chốt 9/12/2026):
    # - Hai cửa vào: người dùng dặn thẳng -> nhớ ngay (trang_thai 'that'); model tự rút ra -> 'cho'
    #   (đang cân nhắc), chỉ thành 'that' khi chuyện đó lặp lại ở một cuộc trò chuyện KHÁC.
    #   'cho' quá 14 ngày không ai nhắc lại thì tự bỏ.
    # - Ba ngăn: 'ho-so' (mãi mãi), 'du-an' (90 ngày không dùng -> 'sap-quen' chờ duyệt),
    #   'viec-hen' (có hạn, quá hạn -> 'sap-quen').
    # - Mâu thuẫn thì sửa ký ức cũ (ghi chú ngày sửa), không thêm mới.
    # - Ký ức được đưa vào để trả lời thì cộng điểm dùng; không bao giờ tự xoá ngăn hồ sơ.
    CHO_NGAY = 14
    DU_AN_NGAY = 90
    COLS = "id, text, source, conv_id, created, ngan, trang_thai, updated, last_used, uses, han, convs, ghi_chu"

    def _migrate(self):
        have = {r[1] for r in self.db.execute("PRAGMA table_info(memories)")}
        for col, sql in (("ngan", "TEXT NOT NULL DEFAULT 'ho-so'"), ("trang_thai", "TEXT NOT NULL DEFAULT 'that'"),
                         ("updated", "REAL"), ("last_used", "REAL"), ("uses", "INTEGER NOT NULL DEFAULT 0"),
                         ("han", "TEXT"), ("convs", "TEXT NOT NULL DEFAULT ''"), ("ghi_chu", "TEXT NOT NULL DEFAULT ''")):
            if col not in have:
                self.db.execute(f"ALTER TABLE memories ADD COLUMN {col} {sql}")
        self.db.commit()

    def list_memories(self):
        with self.lock:
            rows = self.db.execute(f"SELECT {self.COLS} FROM memories ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    def get_memory(self, mem_id):
        with self.lock:
            r = self.db.execute(f"SELECT {self.COLS} FROM memories WHERE id=?", (mem_id,)).fetchone()
        return dict(r) if r else None

    def add_memory(self, text, source="tay", conv_id=None, ngan="ho-so", trang_thai="that", han=None):
        text = (text or "").strip()
        if not text or self._is_duplicate(text):
            return None
        if ngan not in ("ho-so", "du-an", "viec-hen"):
            ngan = "ho-so"
        now = time.time()
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO memories(text, source, conv_id, created, ngan, trang_thai, updated, han, convs) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (text[:500], source, conv_id, now, ngan, trang_thai, now, han or None,
                 str(conv_id) if conv_id else ""),
            )
            self.db.commit()
            return cur.lastrowid

    def update_memory(self, mem_id, text, note=None):
        now = time.time()
        with self.lock:
            if note:
                self.db.execute("UPDATE memories SET text=?, updated=?, ghi_chu=TRIM(ghi_chu || ' ' || ?) WHERE id=?",
                                (text.strip()[:500], now, note, mem_id))
            else:
                self.db.execute("UPDATE memories SET text=?, updated=? WHERE id=?", (text.strip()[:500], now, mem_id))
            self.db.commit()

    def set_memory(self, mem_id, **kw):
        allowed = {k: v for k, v in kw.items() if k in ("ngan", "trang_thai", "han")}
        if not allowed:
            return
        allowed["updated"] = time.time()
        sets = ", ".join(f"{k}=?" for k in allowed)
        with self.lock:
            self.db.execute(f"UPDATE memories SET {sets} WHERE id=?", (*allowed.values(), mem_id))
            self.db.commit()

    def seen_in(self, mem_id, conv_id):
        """Ghi nhận ký ức này lại được nhắc ở cuộc trò chuyện conv_id. Trả về số cuộc khác nhau đã nhắc."""
        m = self.get_memory(mem_id)
        if not m:
            return 0
        convs = {c for c in (m["convs"] or "").split(",") if c}
        if m["conv_id"]:
            convs.add(str(m["conv_id"]))
        if conv_id:
            convs.add(str(conv_id))
        with self.lock:
            self.db.execute("UPDATE memories SET convs=? WHERE id=?", (",".join(sorted(convs)), mem_id))
            self.db.commit()
        return len(convs)

    def delete_memory(self, mem_id):
        with self.lock:
            self.db.execute("DELETE FROM memories WHERE id=?", (mem_id,))
            self.db.commit()

    def mark_used(self, ids):
        if not ids:
            return
        now = time.time()
        with self.lock:
            self.db.executemany("UPDATE memories SET uses=uses+1, last_used=? WHERE id=?", [(now, i) for i in ids])
            self.db.commit()

    def maintain(self):
        """Dọn theo quy tắc: bỏ ký ức chờ quá hạn, đẩy dự án lâu không dùng và việc hẹn quá hạn sang 'sắp quên'."""
        now = time.time()
        today = time.strftime("%Y-%m-%d")
        with self.lock:
            bo = self.db.execute("DELETE FROM memories WHERE trang_thai='cho' AND created < ?",
                                 (now - self.CHO_NGAY * 86400,)).rowcount
            mo = self.db.execute(
                "UPDATE memories SET trang_thai='sap-quen' WHERE trang_thai='that' AND ngan='du-an' "
                "AND MAX(COALESCE(last_used,0), COALESCE(updated,0), created) < ?",
                (now - self.DU_AN_NGAY * 86400,)).rowcount
            qh = self.db.execute(
                "UPDATE memories SET trang_thai='sap-quen' WHERE trang_thai='that' AND ngan='viec-hen' "
                "AND han IS NOT NULL AND han < ?", (today,)).rowcount
            self.db.commit()
        return {"bo_cho": bo, "du_an_mo": mo, "viec_qua_han": qh}

    def due_tasks(self, days=7):
        lim = time.strftime("%Y-%m-%d", time.localtime(time.time() + days * 86400))
        with self.lock:
            rows = self.db.execute(
                f"SELECT {self.COLS} FROM memories WHERE trang_thai='that' AND ngan='viec-hen' "
                "AND han IS NOT NULL AND han <= ? ORDER BY han", (lim,)).fetchall()
        return [dict(r) for r in rows]

    def _is_duplicate(self, text):
        a = set(_strip(text).split())
        if not a:
            return True
        for m in self.list_memories()[:400]:
            b = set(_strip(m["text"]).split())
            if b and len(a & b) / len(a | b) > 0.8:
                return True
        return False

    def search_memories(self, query, k=8, states=("that",)):
        """Ký ức liên quan tới câu hỏi (FTS5 bm25), ưu tiên hồ sơ hay dùng để lấp chỗ trống."""
        st = ",".join("?" * len(states))
        words = [w for w in re.findall(r"\w+", _strip(query)) if len(w) > 1 and w not in STOP]
        found = []
        if words:
            match = " OR ".join(f'"{w}"' for w in dict.fromkeys(words))
            with self.lock:
                rows = self.db.execute(
                    f"SELECT m.id, m.text, m.ngan, m.trang_thai, m.han FROM memories_fts f "
                    f"JOIN memories m ON m.id=f.rowid WHERE memories_fts MATCH ? AND m.trang_thai IN ({st}) "
                    "ORDER BY bm25(memories_fts) LIMIT ?",
                    (match, *states, k),
                ).fetchall()
            found = [dict(r) for r in rows]
        if len(found) < k:
            seen = {r["id"] for r in found}
            with self.lock:
                more = self.db.execute(
                    f"SELECT id, text, ngan, trang_thai, han FROM memories WHERE trang_thai IN ({st}) "
                    "ORDER BY (ngan='ho-so') DESC, uses DESC, id DESC LIMIT ?", (*states, k * 2),
                ).fetchall()
            for r in more:
                if len(found) >= k:
                    break
                if r["id"] not in seen:
                    found.append(dict(r))
        return found

    # ---------- token đã burn ----------
    def add_usage(self, kind, prompt_n, gen_n):
        with self.lock:
            self.db.execute(
                "INSERT INTO usage(created, kind, prompt_n, gen_n) VALUES (?,?,?,?)",
                (time.time(), kind, int(prompt_n or 0), int(gen_n or 0)),
            )
            self.db.commit()

    def usage_summary(self):
        t = time.localtime()
        midnight = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))
        with self.lock:
            tot = self.db.execute(
                "SELECT COALESCE(SUM(prompt_n),0) p, COALESCE(SUM(gen_n),0) g FROM usage").fetchone()
            day = self.db.execute(
                "SELECT COALESCE(SUM(prompt_n),0) p, COALESCE(SUM(gen_n),0) g FROM usage WHERE created>=?",
                (midnight,)).fetchone()
            kinds = self.db.execute(
                "SELECT kind, SUM(prompt_n)+SUM(gen_n) n FROM usage GROUP BY kind").fetchall()
        return {
            "total": tot["p"] + tot["g"], "prompt": tot["p"], "gen": tot["g"],
            "today": day["p"] + day["g"],
            "by_kind": {r["kind"]: r["n"] for r in kinds},
        }

    # ---------- đo tốc độ ----------
    def add_benchmark(self, gen, prompt, vram, ram, note=""):
        with self.lock:
            self.db.execute(
                "INSERT INTO benchmarks(created, gen_tok_s, prompt_tok_s, vram_mb, ram_gb, note) VALUES (?,?,?,?,?,?)",
                (time.time(), gen, prompt, vram, ram, note),
            )
            self.db.commit()

    def list_benchmarks(self):
        with self.lock:
            rows = self.db.execute("SELECT * FROM benchmarks ORDER BY id DESC LIMIT 30").fetchall()
        return [dict(r) for r in rows]
