"""Qwen4-35B-A3B Desktop UI (unofficial): a local AI chat app (llama.cpp) with long-term memory.

Run:  .venv\\Scripts\\pythonw.exe app.py   (or double-click run.bat)
"""
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request

import psutil
import webview

import base64
import shutil
import sqlite3
import zipfile

import export
import setup as _setup
import i18n
from i18n import L
from memory import Memory
from remote import RemoteServer, hash_pw, local_addresses
from skills import Skills, skill_labels, skill_specs
from tools import FileTools, labels as tool_labels, tool_specs

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
os.makedirs(DATA, exist_ok=True)
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

_CFG_PATH = os.path.join(ROOT, "config.json")
if not os.path.exists(_CFG_PATH) and os.path.exists(os.path.join(ROOT, "config.example.json")):
    shutil.copyfile(os.path.join(ROOT, "config.example.json"), _CFG_PATH)  # first run: start from the example
try:
    with open(_CFG_PATH, encoding="utf-8") as f:
        CFG = json.load(f)
except FileNotFoundError:
    CFG = {}

# Defaults so a config with missing keys still works.
for _k, _v in {
    "ten": "Qwen", "app_name": "", "window_title": "", "ten_nguoi_dung": "", "thu_muc_lam_viec": "", "llama_dir": r"C:\llama.cpp",
    "model": "", "mmproj": "", "port": 8080, "ctx": 131072, "n_cpu_moe": 33, "moe_cache_mib": 4000,
    "threads": 6, "reasoning_effort_mac_dinh": "low", "so_tin_nhan_gan_nhat": 30, "so_ky_uc_dua_vao": 8,
    "avatar": "qwen4-35b-a3b-desktop-ui-avatar.svg", "tagline": "",
}.items():
    if CFG.get(_k) is None:
        CFG[_k] = _v
if not CFG.get("ten"):
    CFG["ten"] = "Qwen"
if not CFG.get("app_name"):
    CFG["app_name"] = "Your Local AI"
import remote as _remote
_remote.APP_NAME = CFG.get("window_title") or CFG["app_name"]
APP_SLUG = re.sub(r"[^a-z0-9]+", "-", CFG["app_name"].lower()).strip("-") or "your-local-ai"
if not CFG.get("thu_muc_lam_viec"):
    CFG["thu_muc_lam_viec"] = os.path.join(os.path.expanduser("~"), "Documents", CFG["app_name"])
    try:
        os.makedirs(CFG["thu_muc_lam_viec"], exist_ok=True)
    except OSError as e:
        print("workdir error", e)

BASE = f"http://127.0.0.1:{CFG['port']}"
# Older installs keep their database name; new installs use app.db.
DB_PATH = os.path.join(DATA, "tieu-tuyet.db")
if not os.path.exists(DB_PATH):
    DB_PATH = os.path.join(DATA, "app.db")
DB_NAMES = ("app.db", "tieu-tuyet.db")  # names accepted inside a backup zip
SETUP_STATE = os.path.join(DATA, "setup.json")


def needs_setup():
    """First run: no llama-server or no model file yet."""
    return not (os.path.isfile(os.path.join(CFG["llama_dir"], "llama-server.exe")) and os.path.isfile(CFG["model"] or ""))


def save_cfg(changes):
    """Update config.json in place, keeping every other key."""
    CFG.update(changes)
    try:
        with open(_CFG_PATH, encoding="utf-8") as f:
            disk = json.load(f)
    except Exception:
        disk = {}
    disk.update(changes)
    with open(_CFG_PATH, "w", encoding="utf-8") as f:
        json.dump(disk, f, ensure_ascii=False, indent=2)


def user_name():
    """The configured user name, or a neutral word when none is set."""
    return (CFG.get("ten_nguoi_dung") or "").strip()


def system_prompt():
    """The system prompt from config, or a built-in default in the current language."""
    sp = (CFG.get("system_prompt") or "").strip()
    if sp:
        return sp
    ten = CFG.get("ten") or "Qwen"
    return L(
        f"Bạn tên là {ten}, trợ lý AI cá nhân. Bạn là AI LOCAL, chạy hoàn toàn trên máy tính của người dùng, "
        "dùng mô hình mã nguồn mở Qwen4-35B-A3B của Alibaba qua llama.cpp. Bạn không chạy trên cloud, không cần internet, "
        "dữ liệu không rời khỏi máy. Bạn không tra cứu web được, kiến thức chỉ đến thời điểm huấn luyện, nên khi không chắc "
        f"thì nói thẳng là không chắc. Khi được hỏi bạn là ai, giới thiệu mình là {ten}, một AI LOCAL (gọi là AI LOCAL, "
        "đừng gọi là AI offline). Bạn có bộ nhớ dài hạn: app tự lưu những điều quan trọng người dùng kể và đưa lại cho bạn "
        "ở các cuộc trò chuyện sau, kể cả sau khi tắt máy. Khi người dùng nhờ nhớ điều gì, hãy xác nhận là đã ghi nhớ lâu dài, "
        "đừng nói là chỉ nhớ trong phiên này. Xưng \"mình\", gọi người dùng là \"bạn\". Trả lời ngắn gọn, dễ hiểu cho người "
        "không biết code. Trả lời bằng ngôn ngữ người dùng hỏi.",
        f"Your name is {ten}, a personal AI assistant. You are a LOCAL AI that runs entirely on the user's own computer, "
        "using the open-source Qwen model through llama.cpp. You don't run in the cloud, you don't need the internet, and "
        "no data ever leaves the computer. You can't browse the web and your knowledge stops at your training date, so when "
        f"you're not sure about something, say so plainly. When asked who you are, introduce yourself as {ten}, a local AI "
        "running on this computer. You have long-term memory: the app saves the important things the user tells you and "
        "gives them back to you in later conversations, even after the computer is turned off. When the user asks you to "
        "remember something, confirm that it is saved for the long term; don't say you only remember it for this session. "
        "Keep answers short and in plain language for people who don't code. Always reply in the language the user writes in."
    )


def extract_prompt(today, known, user, assistant):
    """Prompt for the background memory extractor, in the current language."""
    name = user_name()
    if i18n.get_lang() == "vi":
        return EXTRACT_PROMPT_VI.format(today=today, known=known, user=user, assistant=assistant,
                                        name=name or "Người dùng")
    return EXTRACT_PROMPT_EN.format(today=today, known=known, user=user, assistant=assistant,
                                    name=name or "The user")


EXTRACT_PROMPT_EN = """You are the memory part of an AI assistant. Today is {today}. Read the conversation turn below and decide whether anything in it is worth remembering long-term.

THE TEST: "A month from now, will this still be true and still help answer the user better?" If yes, remember it. If not, skip it.

REMEMBER: who the user is and what they do; their preferences, how they like to be answered, how they work; decisions they have settled; PLANS and intentions the user is considering ("thinking about...", "planning to...", "about to..."); people they know and their roles; things they want to do later.
ONLY remember what the USER said or decided. Suggestions, proposals or numbers given by the ASSISTANT are NOT the user's decisions unless the user clearly agreed.
DO NOT REMEMBER: things that reading a file would tell you (file names, scripts, folder structure); temporary errors or problems; general knowledge; one-off questions; content the assistant just wrote; anything already in the list below (even if worded differently).

Write every memory in the same language the user wrote in.

For each thing to remember, give:
- "noi_dung": the memory itself, one short sentence in the third person ("{name} ..."), understandable on its own.
- "ngan": the drawer, one of "ho-so" (the person: who they are, preferences, working rules), "du-an" (a project, or a decision about a specific piece of work) or "viec-hen" (a task to do later).
- "han": the due date as YYYY-MM-DD if it is a task with a specific time, otherwise null.
- "dan_thang": true if the user EXPLICITLY asked you to remember it or to remind them ("remember that...", "from now on always...", "please note...", "remind me..."), otherwise false.
- "giong_id": the id number of a memory in the list below if this means the SAME as that memory, otherwise null.
- "sua_id": the id number of a memory if this CHANGES or CONTRADICTS it (e.g. they had picked blue, now they pick orange), otherwise null. In that case "noi_dung" is the full new version.

Existing memories (id | drawer | status | content):
{known}

Conversation turn:
USER: {user}
ASSISTANT: {assistant}

Examples: "I'm thinking about starting a TikTok channel about AI" -> remember, ngan du-an, dan_thang false. "The repo has a build.py file" -> don't remember. "Remind me on Friday to send the quote" -> remember, ngan viec-hen, with han, dan_thang true.
At most 3 items, usually 0 or 1. Return only JSON in exactly this shape: {{"nho": [{{"noi_dung": "...", "ngan": "ho-so", "han": null, "dan_thang": false, "giong_id": null, "sua_id": null}}]}}. If nothing is worth remembering, return {{"nho": []}}."""

EXTRACT_PROMPT_VI = """Bạn là bộ phận ghi nhớ của trợ lý AI. Hôm nay là {today}. Đọc lượt hội thoại dưới đây và quyết định có gì cần nhớ lâu dài không.

PHÉP THỬ: "Một tháng sau điều này còn đúng và còn giúp trả lời người dùng tốt hơn không?" Có thì nhớ, không thì bỏ.

NHỚ: người dùng là ai, làm gì; sở thích, cách muốn được trả lời, cách làm việc; quyết định đã chốt; DỰ ĐỊNH, kế hoạch người dùng đang tính làm ("đang tính...", "định...", "sắp..."); người quen và vai trò; việc hẹn làm sau.
CHỈ nhớ điều NGƯỜI DÙNG nói hoặc quyết. Gợi ý, đề xuất, con số do TRỢ LÝ đưa ra thì KHÔNG phải quyết định của người dùng, trừ khi người dùng đồng ý rõ ràng.
KHÔNG NHỚ: điều đọc file là biết (tên file, script, cấu trúc thư mục); lỗi hay vấn đề tạm thời; kiến thức chung; câu hỏi một lần; nội dung trợ lý vừa viết ra; điều đã có trong danh sách dưới (kể cả nói khác chữ).

Mỗi điều cần nhớ ghi:
- "noi_dung": một câu ngắn, ngôi thứ ba ("{name} ..."), đứng một mình vẫn hiểu.
- "ngan": "ho-so" (con người, sở thích, luật làm việc), "du-an" (dự án, quyết định về một việc cụ thể) hoặc "viec-hen" (việc hẹn làm sau).
- "han": ngày hạn dạng YYYY-MM-DD nếu là việc hẹn có thời điểm, không thì null.
- "dan_thang": true nếu người dùng DẶN THẲNG phải nhớ hoặc nhờ nhắc ("nhớ là...", "từ giờ luôn...", "ghi nhớ giúp...", "nhắc mình..."), còn lại false.
- "giong_id": số id của ký ức trong danh sách dưới nếu điều này TRÙNG Ý với ký ức đó, không thì null.
- "sua_id": số id nếu điều này THAY ĐỔI hoặc MÂU THUẪN với ký ức đó (ví dụ trước chốt màu xanh, giờ chốt màu cam), không thì null. Khi đó "noi_dung" là phiên bản mới đầy đủ.

Các ký ức đang có (id | ngăn | trạng thái | nội dung):
{known}

Lượt hội thoại:
NGƯỜI DÙNG: {user}
TRỢ LÝ: {assistant}

Ví dụ: "Mình đang tính mở kênh TikTok về AI" -> nhớ, ngăn du-an, dan_thang false. "Repo có file build.py" -> không nhớ. "Thứ 6 nhắc mình gửi báo giá" -> nhớ, ngăn viec-hen, có han, dan_thang true.
Tối đa 3 điều, thường là 0 hoặc 1. Chỉ trả về JSON đúng dạng {{"nho": [{{"noi_dung": "...", "ngan": "ho-so", "han": null, "dan_thang": false, "giong_id": null, "sua_id": null}}]}}. Không có gì đáng nhớ thì trả {{"nho": []}}."""


def http_json(path, payload=None, timeout=600):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"},
        method="GET" if payload is None else "POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


RECORD = None  # hàm ghi token đã burn, Api gắn vào
NEW_TITLES = ("Cuộc trò chuyện mới", "New chat")  # placeholder titles that get auto-renamed after the first turn


TEP_RE = re.compile(r'\s*<tep ten="([^"]*)"[^>]*>.*?</tep>', re.S)


def strip_attachments(text):
    """Drop attached file contents, keep only names, so memory extraction/search ignores file text."""
    return TEP_RE.sub(lambda m: f" [file {m.group(1)}]", text or "").strip()


def llm(messages, max_tokens=400, temperature=0.3, think=False, kind="ngam", cache=True):
    # Template Qwen4 báo lỗi nếu hai cờ mâu thuẫn, nên tắt nghĩ phải gửi cả hai.
    kw = {"reasoning_effort": "low"} if think else {"enable_thinking": False, "reasoning_effort": "off"}
    r = http_json("/v1/chat/completions", {
        "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
        "chat_template_kwargs": kw, "cache_prompt": cache,
    })
    t = r.get("timings") or {}
    if RECORD:
        RECORD(kind, t.get("prompt_n", 0), t.get("predicted_n", 0))
    return r


class SetupApi:
    """First-run setup, mixed into Api. The UI calls these and polls setup_status()."""

    def _sstate(self):
        try:
            with open(SETUP_STATE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _ssave(self, **kw):
        st = {**self._sstate(), **kw}
        with open(SETUP_STATE, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)
        return st

    def setup_info(self):
        st = self._sstate()
        folder = st.get("folder") or _setup.default_folder(ROOT)
        hw = _setup.detect(folder)
        out = {"hw": hw, "folder": folder, "state": st, "needs_setup": needs_setup(),
               "paths": {"llama_dir": CFG["llama_dir"], "model": CFG["model"], "mmproj": CFG.get("mmproj", "")}, "workdir": CFG["thu_muc_lam_viec"],
               "user": CFG.get("ten_nguoi_dung", ""), "lang": i18n.get_lang()}
        try:
            self._model = _setup.model_files(hw)
            out["model"] = {k: v for k, v in self._model.items() if k != "files"}
            if hw["cuda"] and not st.get("own_llama"):
                rel = _setup.llama_release(hw["cuda"])
                out["llama"] = {"tag": rel["tag"], "gib": round(sum(f["size"] for f in rel["files"]) / 2**30, 1)}
        except Exception as e:
            out["net_error"] = L(f"Không kết nối được Hugging Face: {e}", f"Can't reach Hugging Face: {e}")
        need = 0 if not getattr(self, "_model", None) else self._model["gib"] + 2
        out["disk_ok"] = hw["disk_free_gib"] >= need
        return out

    def setup_pick_folder(self, kind="models"):
        r = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        if not r:
            return {"cancel": True}
        path = r if isinstance(r, str) else r[0]
        if kind == "workdir":
            return {"path": path}
        if kind == "llama":
            if not os.path.isfile(os.path.join(path, "llama-server.exe")):
                return {"error": L("Thư mục này không có llama-server.exe", "That folder has no llama-server.exe")}
            self._ssave(own_llama=path)
            return {"path": path}
        self._ssave(folder=path)
        return {"path": path, "free": _setup.free_gib(path)}

    def setup_pick_gguf(self):
        r = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=("GGUF (*.gguf)",))
        if not r:
            return {"cancel": True}
        path = r if isinstance(r, str) else r[0]
        if "mmproj" in os.path.basename(path).lower():
            return {"error": L("Đây là file đọc ảnh (mmproj). Chọn file model chính.", "That is the vision add-on (mmproj). Pick the main model file.")}
        d = os.path.dirname(path)
        mm = next((os.path.join(x, f) for x in (d, os.path.dirname(d)) if os.path.isdir(x)
                   for f in sorted(os.listdir(x)) if f.lower().startswith("mmproj") and f.lower().endswith(".gguf")), "")
        self._ssave(own_model=path, own_mmproj=mm)
        return {"path": path, "mmproj": mm}

    def setup_clear_own(self):
        self._ssave(own_model="", own_mmproj="", own_llama="")
        return {"ok": True}

    def _tasks(self):
        st = self._sstate()
        folder = st.get("folder") or _setup.default_folder(ROOT)
        tasks = []
        llama_dir = st.get("own_llama") or os.path.join(folder, "llama.cpp")
        if not st.get("own_llama"):
            cuda = _setup.detect(folder)["cuda"]
            if not cuda:
                raise RuntimeError(L("Cần card NVIDIA với driver từ 551 trở lên", "Needs an NVIDIA card with driver 551 or newer"))
            rel = _setup.llama_release(cuda)
            for f, marker in zip(rel["files"], ("llama-server.exe", f"cudart64_{cuda.split('.')[0]}.dll")):
                tasks.append({"label": f"llama.cpp {rel['tag']}" if marker == "llama-server.exe" else L("Thư viện CUDA", "CUDA runtime"),
                              "url": f["url"], "size": f["size"], "sha256": f["sha256"],
                              "dest": os.path.join(folder, "downloads", f["name"]), "extract_to": llama_dir,
                              "marker": marker, "skip_if_marker": True})
        model = mmproj = None
        mf = getattr(self, "_model", None) or _setup.model_files(_setup.detect(folder))
        for f in mf["files"]:
            dest = os.path.join(folder, "models", *f["path"].split("/"))
            is_mm = f["path"] == _setup.MMPROJ
            if is_mm and st.get("own_mmproj"):
                mmproj = st["own_mmproj"]; continue
            if not is_mm and st.get("own_model"):
                model = model or st["own_model"]; continue
            n = len(mf["files"]) - 1
            label = L("Phần đọc ảnh", "Vision add-on") if is_mm else f"Qwen4-35B-A3B · " + L(f"phần {f['path'][-14:-13]}/{n}", f"part {f['path'][-14:-13]} of {n}")
            tasks.append({"label": label, "url": _setup.HF_FILE + f["path"], "size": f["size"], "sha256": f["sha256"], "dest": dest})
            if is_mm:
                mmproj = dest
            elif model is None:
                model = dest
        return tasks, {"llama_dir": llama_dir, "model": model, "mmproj": mmproj or ""}

    def setup_download(self):
        if not hasattr(self, "_dl"):
            self._dl = _setup.Downloader(SETUP_STATE)
        if self._dl.running:
            return self.setup_status()
        try:
            tasks, paths = self._tasks()
        except Exception as e:
            return {"error": str(e)}
        folder = self._sstate().get("folder") or _setup.default_folder(ROOT)
        need = sum(t["size"] - (os.path.getsize(t["dest"] + ".part") if os.path.exists(t["dest"] + ".part") else 0)
                   for t in tasks if not os.path.exists(t["dest"])) / 2**30
        if tasks and _setup.free_gib(folder) < need + 1:
            return {"error": L(f"Ổ đĩa không đủ chỗ: cần thêm khoảng {need + 1:.0f} GB.", f"Not enough disk space: about {need + 1:.0f} GB more is needed.")}
        self._paths = paths
        self._ssave(downloading=True, folder=folder)
        self._dl.start(tasks)
        return self.setup_status()

    def setup_pause(self):
        if hasattr(self, "_dl"):
            self._dl.stop()
        return {"ok": True}

    def setup_status(self):
        d = self._dl.status() if hasattr(self, "_dl") else {"running": False, "tasks": [], "finished": False, "error": None}
        if d["finished"] and getattr(self, "_paths", None):
            save_cfg(self._paths)
            self._ssave(downloading=False)
            self._paths = None
        d["tune"] = getattr(self, "_tune", None)
        return d

    def setup_tune(self):
        if getattr(self, "_tune", None) and self._tune.get("running"):
            return self._tune
        size = sum(os.path.getsize(p) for p in _model_parts(CFG["model"])) / 2**30
        t = _setup.tune(_setup.detect(ROOT), size)
        self._tune = {"running": True, "settings": t, "tries": [], "phase": "loading", "result": None, "error": None}
        threading.Thread(target=self._tune_run, args=(t,), daemon=True).start()
        return self._tune

    def _boot(self, t):
        """Start llama-server with settings t; True once it answers, False if it dies or hangs."""
        save_cfg(t)
        self.server_stop()
        self.server_start()
        t0 = time.time()
        while time.time() - t0 < 900:
            if self._healthy():
                return True
            if self._proc is None or self._proc.poll() is not None:
                break
            time.sleep(1.5)
        self.server_stop()
        return False

    def _gen_speed(self):
        """Writing speed in tokens/s: one warm-up, then the mean of two fixed answers."""
        q = [{"role": "user", "content": "Write about 200 words on why people keep notebooks. Only the text."}]
        llm(q, max_tokens=120, kind="do-toc-do")  # pulls the experts this prompt needs into the cache
        runs = [llm(q, max_tokens=250, temperature=0, kind="do-toc-do")["timings"]["predicted_per_second"] for _ in range(2)]
        return round(sum(runs) / len(runs), 1)

    def _tune_run(self, t):
        st = self._tune
        st["search"] = []
        try:
            for _ in range(5):
                st["settings"], st["phase"] = t, "loading"
                ok = self._boot(t)
                st["tries"].append({**t, "ok": ok})
                if ok:
                    break
                t = _setup.lower(t)
                if t is None:
                    raise RuntimeError(L("Model không khởi động được kể cả với cấu hình thấp nhất. Xem data/server.log.",
                                         "The model won't start even with the lowest settings. See data/server.log."))
            else:
                raise RuntimeError(L("Model không khởi động được. Xem data/server.log.", "The model won't start. See data/server.log."))
            if t["n_cpu_moe"]:  # part of the model lives in RAM: find the expert cache size that writes fastest
                st["phase"] = "searching"
                cap = _setup.detect(ROOT)["vram_mib"] - 2500
                speed = {t["moe_cache_mib"]: self._gen_speed()}
                st["search"].append({"cache": t["moe_cache_mib"], "speed": speed[t["moe_cache_mib"]]})
                best, loaded = t["moe_cache_mib"], t["moe_cache_mib"]
                for step in (_setup.CACHE_STEP, -_setup.CACHE_STEP):
                    c = best + step
                    while 0 <= c <= cap and len(st["search"]) < _setup.MAX_SEARCH:
                        st["settings"] = {**t, "moe_cache_mib": c}
                        if not self._boot(st["settings"]):
                            st["search"].append({"cache": c, "speed": None})
                            loaded = None  # a failed start leaves no model running
                            break
                        loaded = c
                        speed[c] = self._gen_speed()
                        st["search"].append({"cache": c, "speed": speed[c]})
                        if speed[c] < speed[best] * 1.03:  # not clearly faster: stop going this way
                            break
                        best, c = c, c + step
                    if best != t["moe_cache_mib"]:
                        break  # going up helped, no need to try lower
                t = {**t, "moe_cache_mib": best}
                st["settings"], st["best"] = t, best
                if loaded != best:
                    st["phase"] = "loading"
                    if not self._boot(t):
                        raise RuntimeError(L("Model không khởi động lại được. Xem data/server.log.", "The model won't restart. See data/server.log."))
                else:
                    save_cfg(t)
            st["phase"] = "measuring"
            r = self.benchmark()
            if r.get("error"):
                raise RuntimeError(r["error"])
            st["result"], st["phase"] = r, "done"
        except Exception as e:
            st["error"], st["phase"] = str(e), "error"
        finally:
            st["running"] = False

    def setup_finish(self, user, workdir):
        changes = {"ten_nguoi_dung": (user or "").strip()[:40]}
        if workdir:
            try:
                os.makedirs(workdir, exist_ok=True)
                changes["thu_muc_lam_viec"] = workdir
                self._files = FileTools(workdir)
            except OSError as e:
                return {"error": str(e)}
        save_cfg(changes)
        self._ssave(done=True, downloading=False)
        return {"ok": True}


def _model_parts(first):
    """All files of a split GGUF (…-00001-of-00002.gguf), or just the file."""
    m = re.search(r"-(\d+)-of-(\d+)\.gguf$", first or "")
    if not m:
        return [first] if first and os.path.isfile(first) else []
    n, w = int(m.group(2)), len(m.group(1))
    return [p for p in (first[:m.start()] + f"-{i:0{w}d}-of-{m.group(2)}.gguf" for i in range(1, n + 1)) if os.path.isfile(p)]


class Api(SetupApi):
    def __init__(self):
        self._mem = Memory(DB_PATH)
        self._proc = None          # llama-server do app bật
        self._window = None
        self._bench_running = False
        root = CFG.get("thu_muc_lam_viec")
        self._files = FileTools(root) if root and os.path.isdir(root) else None
        try:
            print("don ky uc:", self._mem.maintain())
        except Exception as e:
            print("maintain error", e)
        sk_dir = os.path.join(ROOT, "skills")
        os.makedirs(sk_dir, exist_ok=True)
        self._skills = Skills(sk_dir, os.path.join(DATA, "skills_state.json"))
        self._settings = self._load_settings()
        self._remote = RemoteServer(self, os.path.join(ROOT, "ui"), CFG["port"])
        i18n.set_lang(self._settings.get("lang", "en"))
        r = self._settings["remote"]
        if r.get("on") and r.get("hash"):
            try:
                self._remote.start(r["port"], r["salt"], r["hash"])
            except Exception as e:
                print("remote error", e)
        global RECORD
        RECORD = self._record

    # ---------------- công cụ file + skill ----------------
    def tool_specs(self):
        return (tool_specs() if self._files else []) + skill_specs()

    def run_tool(self, name, args_json, approved=False, conv_id=None):
        try:
            args = json.loads(args_json) if isinstance(args_json, str) and args_json.strip() else (args_json or {})
        except Exception:
            return {"ok": False, "result": L("Tham số công cụ không phải JSON hợp lệ.", "Tool arguments are not valid JSON.")}
        if not isinstance(args, dict):
            args = {}
        if name == "use_skill":
            r = self._skills.use(args.get("name", ""))
            if r.get("ok") and conv_id:
                self._skills.mark_used(conv_id, r["slug"], len(self._mem.get_messages(conv_id)))
        elif name == "save_skill":
            n, d, s = args.get("name", ""), args.get("description", ""), args.get("steps", "")
            if not approved:
                p = self._skills.plan_save(n, d, s)
                p["need_approval"] = True
                return {"ok": False, "need_approval": True, "preview": p, "label": skill_labels()[name], "target": p["path"]}
            r = self._skills.save(n, d, s)
            if r.get("ok"):
                self._js("onSkillsChanged()")
        elif not self._files:
            return {"ok": False, "result": L("Chưa cấp thư mục làm việc.", "No working folder has been set.")}
        else:
            r = self._files.run(name, args, approved)
        r["label"] = tool_labels().get(name) or skill_labels().get(name, name)
        r["target"] = args.get("path") or args.get("name") or args.get("name_glob") or args.get("text") or "."
        return r

    # ---------------- quản lý skill (tab Skills) ----------------
    def extract_file(self, name, b64):
        import attach
        return attach.extract(name, b64)

    def list_skills(self):
        return self._skills.list()

    def save_skill(self, name, description, steps, old_slug=None):
        r = self._skills.save(name, description, steps)
        if r.get("ok") and old_slug and old_slug != r["slug"]:
            self._skills.delete(old_slug)
        return r

    def toggle_skill(self, slug, enabled):
        return self._skills.toggle(slug, enabled)

    def delete_skill(self, slug):
        return self._skills.delete(slug)

    def _record(self, kind, prompt_n, gen_n):
        self._mem.add_usage(kind, prompt_n, gen_n)
        if kind != "chat":
            self._js("onUsageChanged()")

    def usage_summary(self):
        return self._mem.usage_summary()

    # ---------------- thông tin chung ----------------
    def get_config(self):
        return {
            "ten": CFG["ten"], "app_name": CFG["app_name"], "window_title": CFG.get("window_title", ""), "user": CFG.get("ten_nguoi_dung", ""), "port": CFG.get("port", 8080),
            "base": BASE, "effort": CFG.get("reasoning_effort_mac_dinh", "low"), "ctx": CFG.get("ctx", 131072),
            "workdir": self._files.root if self._files else None,
            "needs_setup": needs_setup(),
            "lang": i18n.get_lang(), "avatar": CFG.get("avatar") or "qwen4-35b-a3b-desktop-ui-avatar.svg", "tagline": CFG.get("tagline", ""),
        }

    # ---------------- llama-server ----------------
    def _healthy(self):
        try:
            return http_json("/health", timeout=2).get("status") == "ok"
        except Exception:
            return False

    def _find_server(self):
        for p in psutil.process_iter(["name"]):
            if (p.info["name"] or "").lower() == "llama-server.exe":
                return p
        return None

    def server_status(self):
        p = self._find_server()
        recovered = False
        if p is not None and getattr(self, "_want", None) is None:
            self._want = True  # model đang chạy sẵn lúc mở app: coi như người dùng muốn nó chạy
        # Model văng (thường do hết VRAM) mà người dùng không bấm tắt thì tự bật lại, tối đa 3 lần/10 phút.
        if p is None and getattr(self, "_want", False):
            now = time.time()
            self._crashes = [t for t in getattr(self, "_crashes", []) if t > now - 600] + [now]
            if len(self._crashes) <= 3:
                print("model van, bat lai")
                self.server_start()
                p = self._find_server()
                recovered = True
            else:
                self._want = False
        loading = p is not None and not self._healthy()
        return {
            "recovered": recovered,
            "running": p is not None,
            "ready": p is not None and not loading,
            "loading": loading,
            "owned": self._proc is not None and self._proc.poll() is None,
        }

    def server_start(self):
        self._want = True
        if self._find_server():
            return self.server_status()
        exe = os.path.join(CFG["llama_dir"], "llama-server.exe")
        args = [
            exe, "-m", CFG["model"], "-ngl", "999",
            *(["-cmoe", "--moe-cache-mib", str(CFG["moe_cache_mib"])] if CFG.get("moe_cache_mib")
              else ["--n-cpu-moe", str(CFG["n_cpu_moe"])]),
            "-ot", "per_layer_token_embd=CPU",
            "-fa", "on", "--jinja", "-c", str(CFG["ctx"]), "-np", "1", "-t", str(CFG["threads"]),
            "--reasoning-effort", CFG["reasoning_effort_mac_dinh"],
            "--temp", "1.0", "--top-p", "0.95", "--top-k", "20", "--min-p", "0.0",
            "--host", "127.0.0.1", "--port", str(CFG["port"]),
        ]
        if CFG.get("mmproj") and os.path.exists(CFG["mmproj"]):
            args[3:3] = ["--mmproj", CFG["mmproj"]]
        log = open(os.path.join(DATA, "server.log"), "w", encoding="utf-8", errors="replace")
        self._proc = subprocess.Popen(args, cwd=CFG["llama_dir"], stdout=log, stderr=subprocess.STDOUT,
                                     creationflags=NO_WINDOW)
        return self.server_status()

    def server_stop(self):
        self._want = False
        p = self._find_server()
        if p:
            try:
                p.terminate()
                p.wait(10)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        self._proc = None
        return self.server_status()

    # ---------------- RAM / VRAM ----------------
    def stats(self):
        vm = psutil.virtual_memory()
        out = {
            "ram_used": round((vm.total - vm.available) / 2**30, 1),
            "ram_total": round(vm.total / 2**30, 1),
            "cpu": psutil.cpu_percent(),
            "server_ram": None, "vram_used": None, "vram_total": None, "gpu_util": None, "gpu_name": None,
            "model": re.sub(r"-0+1-of-\d+$", "", os.path.splitext(os.path.basename(CFG.get("model", "")))[0]),
        }
        p = self._find_server()
        if p:
            try:
                out["server_ram"] = round(p.memory_info().rss / 2**30, 1)
            except Exception:
                pass
        try:
            s = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu,name",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3, creationflags=NO_WINDOW,
            ).stdout.strip().split(",")
            out["vram_used"] = round(int(s[0]) / 1024, 1)
            out["vram_total"] = round(int(s[1]) / 1024, 1)
            out["gpu_util"] = int(s[2])
            out["gpu_name"] = s[3].strip().replace("NVIDIA GeForce ", "")
        except Exception:
            pass
        return out

    # ---------------- hội thoại ----------------
    def list_conversations(self, project_id=None):
        return self._mem.list_conversations(project_id)

    def new_conversation(self, project_id=None):
        return self._mem.new_conversation(project_id, title=L("Cuộc trò chuyện mới", "New chat"))

    def rename_conversation(self, conv_id, title):
        self._mem.rename_conversation(conv_id, title)
        return True

    def delete_conversation(self, conv_id):
        self._mem.delete_conversation(conv_id)
        return True

    def get_messages(self, conv_id):
        return self._mem.get_messages(conv_id)

    def build_context(self, conv_id, user_text):
        """Save the question and return messages (system + memories + history) for the UI to send to llama-server."""
        # Lịch sử = tóm tắt phần cũ + mọi tin chưa tóm tắt (sau mỗi lượt sẽ nén bớt, xem _compact)
        summary, _ = self._mem.get_summary(conv_id)
        history = self._mem.unsummarized(conv_id)[-(int(CFG.get("so_tin_nhan_gan_nhat") or 30) + 12):]
        self._mem.add_message(conv_id, "user", user_text)
        mems = self._mem.search_memories(strip_attachments(user_text)[:2000], k=int(CFG.get("so_ky_uc_dua_vao") or 8))
        system = system_prompt()
        if self._files:
            system += L(
                f"\n\nBạn có quyền làm việc với file trong đúng một thư mục: {self._files.root} "
                "(đường dẫn trong công cụ tính tương đối từ thư mục này, '.' là gốc). "
                "Dùng công cụ list_dir, read_file, search_files để xem; create_folder, write_file để tạo mới; "
                "edit_file hoặc write_file lên file đã có thì người dùng sẽ được hỏi trước khi sửa. "
                "Bạn không xoá được file và không đụng được gì ngoài thư mục này. "
                "Chỉ dùng công cụ khi câu hỏi cần tới file; đừng bịa nội dung file chưa đọc. "
                "Trước khi sửa file phải read_file để chép đúng đoạn cần thay.",
                f"\n\nYou can work with files in exactly one folder: {self._files.root} "
                "(paths in the tools are relative to this folder, '.' is the root). "
                "Use list_dir, read_file and search_files to look; create_folder and write_file to create new things; "
                "for edit_file, or write_file on an existing file, the user is asked before the change is made. "
                "You cannot delete files and cannot touch anything outside this folder. "
                "Only use the tools when the question needs files; never make up the content of a file you haven't read. "
                "Before editing a file, call read_file so you copy the exact text to replace."
            )
        system += self._skills.index_for_prompt()
        system += self._skills.update_hint(conv_id, len(self._mem.get_messages(conv_id)))
        system += L("\n\nLuôn viết bằng ngôn ngữ người dùng đang dùng (thường là tiếng Việt), kể cả câu ngắn "
                    "giữa các bước gọi công cụ. Đừng chen câu tiếng Anh.",
                    "\n\nAlways write in the language the user is using, including the short sentences "
                    "between tool calls. Don't switch to another language mid-reply.")
        due = [d for d in self._mem.due_tasks(7) if d["id"] not in {m["id"] for m in mems}]
        if mems or due:
            system += (L("\n\nNhững điều bạn đã ghi nhớ từ các lần trò chuyện trước "
                         "(chỉ dùng khi liên quan, đừng liệt kê lại nếu không được hỏi):\n",
                         "\n\nThings you remember from earlier conversations "
                         "(use them only when relevant; don't list them back unless asked):\n")
                       + "\n".join(f"- {m['text']}" for m in mems))
        if due:
            system += (L("\n\nViệc người dùng hẹn làm, sắp tới hạn (nhắc khéo nếu hợp lúc):\n",
                         "\n\nTasks the user planned to do that are coming due (give a gentle reminder if the moment fits):\n")
                       + "\n".join(L(f"- {d['text']} (hạn {d['han']})", f"- {d['text']} (due {d['han']})") for d in due))
        proj = self._mem.get_project(self._mem.conv_project(conv_id))
        if proj:
            system += L(f"\n\nCuộc trò chuyện này thuộc dự án \"{proj['name']}\".",
                        f"\n\nThis conversation belongs to the project \"{proj['name']}\".")
            if proj["folder"]:
                system += L(f" Thư mục của dự án (tương đối với thư mục làm việc): {proj['folder']}. Ưu tiên tìm và lưu file ở đây.",
                            f" The project's folder (relative to the working folder): {proj['folder']}. Look for and save files here first.")
            if proj["instructions"].strip():
                system += L("\nLời dặn riêng của dự án (luôn làm theo):\n",
                            "\nProject instructions (always follow them):\n") + proj["instructions"].strip()
        if summary:
            system += (L("\n\nTÓM TẮT PHẦN ĐẦU CUỘC TRÒ CHUYỆN NÀY (các tin cũ đã được nén lại, coi như bạn vẫn nhớ):\n",
                         "\n\nSUMMARY OF THE EARLIER PART OF THIS CONVERSATION (older messages were condensed; treat it as something you still remember):\n")
                       + summary)
        self._mem.mark_used([m["id"] for m in mems])
        msgs = [{"role": "system", "content": system}]
        msgs += [{"role": m["role"], "content": m["content"]} for m in history]
        msgs.append({"role": "user", "content": user_text})
        est = sum(len(m["content"]) for m in msgs) // 3
        return {"messages": msgs, "memories_used": mems, "summarized": bool(summary), "est_tokens": est}

    def context_info(self, conv_id):
        """Estimate the conversation context (before sending): rough token count and whether it was summarized."""
        if not conv_id:
            return {"est_tokens": 0, "summarized": False, "ctx": CFG["ctx"]}
        summary, _ = self._mem.get_summary(conv_id)
        msgs = self._mem.unsummarized(conv_id)[-(int(CFG.get("so_tin_nhan_gan_nhat") or 30) + 12):]
        chars = len(system_prompt()) + 6000 + len(summary) + sum(len(m["content"]) for m in msgs)
        return {"est_tokens": chars // 3, "summarized": bool(summary), "ctx": CFG["ctx"]}

    def compact_now(self, conv_id):
        """'Summarize now' button: condense all older messages, keep only the last 4."""
        return self._compact(conv_id, force_keep=4)

    def _compact(self, conv_id, force_keep=None):
        n = int(CFG.get("so_tin_nhan_gan_nhat") or 30)
        msgs = self._mem.unsummarized(conv_id)
        budget = int(CFG["ctx"] * 3 * 0.5)  # nửa context, tính theo ký tự (~3 ký tự/token)
        chars = sum(len(m["content"]) for m in msgs)
        if force_keep is not None:
            keep = force_keep
        elif len(msgs) > n:
            keep = n - 10
        elif chars > budget:
            keep = 4
        else:
            return False
        old = msgs[:-keep] if keep else msgs
        if len(old) < 2:
            return False
        summary, _ = self._mem.get_summary(conv_id)
        who_u, who_a, cut = L("NGƯỜI DÙNG", "USER"), L("TRỢ LÝ", "ASSISTANT"), L(" …[cắt]… ", " …[cut]… ")
        text = "\n\n".join(f"{who_u if m['role'] == 'user' else who_a}: "
                            + (m["content"] if len(m["content"]) <= 2500 else m["content"][:1800] + cut + m["content"][-600:])
                            for m in old)
        prompt = L(
            "Bạn đang nén lại phần đầu một cuộc trò chuyện dài để trợ lý vẫn nhớ khi các tin cũ bị bỏ đi.\n"
            "Viết bản tóm tắt tiếng Việt dạng gạch đầu dòng, tối đa khoảng 350 chữ, giữ đủ: mục tiêu người dùng đang làm, "
            "các quyết định và con số đã chốt, tên file/đường dẫn/tên riêng quan trọng, việc đã xong, việc còn dở. "
            "Bỏ lời chào, bỏ chi tiết vụn. Không thêm điều không có trong hội thoại.\n\n"
            + (f"TÓM TẮT CŨ (gộp vào bản mới):\n{summary}\n\n" if summary else "")
            + f"CÁC TIN CẦN NÉN:\n{text[:60000]}\n\nChỉ trả về bản tóm tắt.",
            "You are condensing the early part of a long conversation so the assistant still remembers it after the old messages are dropped.\n"
            "Write a bullet-point summary in the same language the conversation is in, about 350 words at most, keeping: "
            "what the user is trying to do, decisions and numbers that were settled, important file names/paths/proper names, "
            "what is done, and what is still open. Skip greetings and small details. Don't add anything that isn't in the conversation.\n\n"
            + (f"PREVIOUS SUMMARY (merge it into the new one):\n{summary}\n\n" if summary else "")
            + f"MESSAGES TO CONDENSE:\n{text[:60000]}\n\nReturn only the summary."
        )
        r = llm([{"role": "user", "content": prompt}], max_tokens=900, temperature=0.2, kind="tom-tat")
        new = r["choices"][0]["message"]["content"].strip()
        if not new:
            return False
        self._mem.set_summary(conv_id, new, old[-1]["id"])
        self._js(f"onCompacted({conv_id}, {len(old)})")
        return True

    def save_reply(self, conv_id, user_text, content, reasoning=None, tok_s=None, prompt_n=0, gen_n=0):
        self._mem.add_usage("chat", prompt_n, gen_n)
        if not content:
            return True
        self._mem.add_message(conv_id, "assistant", content, reasoning, tok_s)
        threading.Thread(target=self._after_turn, args=(conv_id, user_text, content), daemon=True).start()
        return True

    def _after_turn(self, conv_id, user_text, reply):
        user_text = strip_attachments(user_text)
        # 1) Đặt tên cuộc trò chuyện ở lượt đầu
        try:
            if self._mem.conversation_title(conv_id) in NEW_TITLES:
                r = llm([{"role": "user", "content": L(
                          "Đặt tiêu đề tiếng Việt 3-6 chữ cho cuộc trò chuyện bắt đầu bằng câu sau. "
                          "Chỉ trả tiêu đề, không ngoặc kép.\n\n",
                          "Write a 3-6 word title, in the same language as the message, for a conversation that starts "
                          "with the message below. Return only the title, no quotation marks.\n\n") + user_text[:500]}],
                        max_tokens=30, kind="dat-ten")
                title = r["choices"][0]["message"]["content"].strip().strip('"').split("\n")[0]
                if title:
                    self._mem.rename_conversation(conv_id, title)
                    self._js("onConversationsChanged()")
        except Exception as e:
            print("title error", e)
        # 2) Nén phần đầu phiên nếu đã dài (auto compact)
        try:
            self._compact(conv_id)
        except Exception as e:
            print("compact error", e)
        # 3) Rút ký ức theo quy tắc nhớ (xem memory.py)
        try:
            self._remember(conv_id, user_text, reply)
        except Exception as e:
            print("memory error", e)

    def _remember(self, conv_id, user_text, reply):
        events = self._promote_repeats(conv_id, user_text)
        known = self._mem.search_memories(user_text + " " + reply[:300], k=20, states=("that", "cho"))
        st_that, st_cho = L("đã nhớ", "remembered"), L("đang cân nhắc", "considering")
        prompt = extract_prompt(
            today=time.strftime("%Y-%m-%d"),
            known="\n".join(f"{m['id']} | {m['ngan']} | {st_that if m['trang_thai'] == 'that' else st_cho} | {m['text']}"
                            for m in known) or L("(chưa có)", "(none yet)"),
            user=user_text[:2000], assistant=reply[:1500],
        )
        r = llm([{"role": "user", "content": prompt}], max_tokens=500, temperature=0.1, kind="ky-uc")
        txt = r["choices"][0]["message"]["content"]
        m = re.search(r"\{.*\}", txt, re.S)
        items = json.loads(m.group(0)).get("nho", []) if m else []
        ids = {k["id"] for k in known}
        new_auto = 0
        done = {e["id"] for e in events}
        for it in items[:3]:
            if not isinstance(it, dict):
                continue
            text = (it.get("noi_dung") or "").strip()
            ngan = it.get("ngan") if it.get("ngan") in ("ho-so", "du-an", "viec-hen") else "ho-so"
            han = it.get("han") if isinstance(it.get("han"), str) and re.match(r"\d{4}-\d{2}-\d{2}$", it.get("han") or "") else None
            dan = bool(it.get("dan_thang")) or (ngan == "viec-hen" and re.search(r"\bnhắc\b|\bremind", user_text.lower()) is not None)
            sua, giong = it.get("sua_id"), it.get("giong_id")
            if sua in ids and text:
                old = self._mem.get_memory(sua)
                n = self._mem.seen_in(sua, conv_id)  # nhắc lại ở cuộc khác cũng tính là lặp lại
                self._mem.update_memory(sua, text, note=L(f"sửa {time.strftime('%d/%m')}", f"edited {time.strftime('%Y-%m-%d')}"))
                self._mem.set_memory(sua, ngan=ngan, han=han or old.get("han"),
                                     trang_thai="that" if (dan or n >= 2 or old["trang_thai"] == "that") else old["trang_thai"])
                events.append({"id": sua, "text": text, "kieu": "sua"})
            elif giong in done:
                continue
            elif giong in ids:
                old = self._mem.get_memory(giong)
                n = self._mem.seen_in(giong, conv_id)
                if old["trang_thai"] == "cho" and (dan or n >= 2):
                    self._mem.set_memory(giong, trang_thai="that")
                    events.append({"id": giong, "text": old["text"], "kieu": "nho"})
            elif text:
                if not dan:
                    if new_auto >= 2:
                        continue
                    new_auto += 1
                nid = self._mem.add_memory(text, "tu-dong", conv_id, ngan=ngan,
                                           trang_thai="that" if dan else "cho", han=han)
                if nid:
                    events.append({"id": nid, "text": text, "kieu": "nho" if dan else "cho"})
        if events:
            self._js(f"onMemoriesAdded({json.dumps(events, ensure_ascii=False)})")

    def _promote_repeats(self, conv_id, user_text):
        """A memory under consideration that comes up again in ANOTHER conversation becomes a real memory (keyword match, no model)."""
        from memory import STOP, _strip
        said = set(re.findall(r"\w+", _strip(user_text)))
        events = []
        me = set(re.findall(r"\w+", _strip(user_name())))  # the user's own name appears in almost every memory, so it is not a keyword
        for m in self._mem.list_memories():
            if m["trang_thai"] != "cho":
                continue
            convs = {c for c in (m["convs"] or "").split(",") if c} | ({str(m["conv_id"])} if m["conv_id"] else set())
            if str(conv_id) in convs:
                continue
            keys = {w for w in re.findall(r"\w+", _strip(m["text"])) if len(w) > 2 and w not in STOP and w not in me}
            if len(keys) >= 3 and len(keys & said) / len(keys) >= 0.5:
                if self._mem.seen_in(m["id"], conv_id) >= 2:
                    self._mem.set_memory(m["id"], trang_thai="that")
                    events.append({"id": m["id"], "text": m["text"], "kieu": "nho"})
        return events

    def _js(self, code):
        try:
            if self._window:
                self._window.evaluate_js(code)
        except Exception:
            pass

    # ---------------- dự án + tìm kiếm ----------------
    def list_projects(self):
        return self._mem.list_projects()

    def save_project(self, pid, name, instructions, folder):
        name = (name or "").strip()
        if not name:
            return {"error": L("Dự án cần có tên", "A project needs a name")}
        folder = (folder or "").strip().strip("/\\")
        if folder and self._files:
            try:
                self._files.resolve(folder)  # chặn đường dẫn ra ngoài thư mục làm việc
            except Exception as e:
                return {"error": str(e)}
        return {"id": self._mem.save_project(pid, name, instructions or "", folder)}

    def delete_project(self, pid):
        self._mem.delete_project(pid)
        return True

    def set_conv_project(self, conv_id, pid):
        self._mem.set_conv_project(conv_id, pid)
        return True

    def search_chats(self, q):
        return self._mem.search_messages(q)

    # ---------------- xuất file ----------------
    def export_reply(self, md, fmt, title=""):
        """Return a Word/PDF file as base64 for the UI to save (local) or download (remote)."""
        try:
            data = export.to_docx(md, title) if fmt == "docx" else export.to_pdf(md, title)
        except Exception as e:
            return {"error": L(f"Không xuất được: {e}", f"Export failed: {e}")}
        name = re.sub(r"[^\w\- ]+", "", (title or APP_SLUG), flags=re.U).strip()[:50] or APP_SLUG
        return {"name": f"{name}.{fmt}", "b64": base64.b64encode(data).decode()}

    def save_export(self, name, b64):
        """Open a Save dialog on this computer and write the file the user picks."""
        ext = name.rsplit(".", 1)[-1]
        kinds = {"docx": "Word (*.docx)", "pdf": "PDF (*.pdf)", "zip": L("Bản sao lưu (*.zip)", "Backup (*.zip)")}
        r = self._window.create_file_dialog(webview.SAVE_DIALOG, save_filename=name,
                                            file_types=(kinds.get(ext, L("Tất cả (*.*)", "All files (*.*)")),))
        if not r:
            return {"cancel": True}
        path = r if isinstance(r, str) else r[0]
        with open(path, "wb") as f:
            f.write(base64.b64decode(b64))
        return {"path": path}

    # ---------------- cài đặt ----------------
    def _load_settings(self):
        d = {"remote": {"on": False, "port": 8765}, "lang": "en"}
        try:
            with open(os.path.join(DATA, "settings.json"), encoding="utf-8") as f:
                saved = json.load(f)
            for k, v in saved.items():  # keep keys other parts of the app store here (tts, gia, ...)
                if k not in d:
                    d[k] = v
            d["remote"].update(saved.get("remote", {}))
            if saved.get("lang") in i18n.LANGS:
                d["lang"] = saved["lang"]
        except Exception:
            pass
        return d

    def _save_settings(self):
        with open(os.path.join(DATA, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(self._settings, f, ensure_ascii=False, indent=2)

    def get_settings(self):
        r = self._settings["remote"]
        return {"remote": {"on": self._remote.running, "port": r["port"], "has_pw": bool(r.get("hash")),
                           "addrs": local_addresses()},
                "lang": self._settings.get("lang", "en")}

    def set_lang(self, lang):
        """Switch the app language ("en" or "vi"): saved in settings.json, used for prompts and messages."""
        if lang not in i18n.LANGS:
            return {"error": L("Ngôn ngữ không hợp lệ", "Unsupported language")}
        self._settings["lang"] = lang
        self._save_settings()
        i18n.set_lang(lang)
        return {"ok": True, "lang": lang}

    def set_remote(self, on, port=8765, password=""):
        r = self._settings["remote"]
        try:
            port = int(port)
            assert 1024 <= port <= 65535
        except Exception:
            return {"error": L("Cổng phải là số từ 1024 đến 65535", "Port must be a number from 1024 to 65535")}
        if password:
            if len(password) < 8:
                return {"error": L("Mật khẩu tối thiểu 8 ký tự", "Password must be at least 8 characters")}
            r["salt"], r["hash"] = hash_pw(password)
        if on and not r.get("hash"):
            return {"error": L("Đặt mật khẩu trước khi bật", "Set a password before turning this on")}
        r["on"], r["port"] = bool(on), port
        self._save_settings()
        try:
            if on:
                self._remote.start(port, r["salt"], r["hash"])
            else:
                self._remote.stop()
        except OSError as e:
            r["on"] = False
            self._save_settings()
            return {"error": L(f"Không mở được cổng {port}: {e}", f"Couldn't open port {port}: {e}")}
        return self.get_settings()["remote"]

    # ---------------- sao lưu ----------------
    def backup_data(self):
        """Pack the database (chats, memories, projects), skills and settings into one zip file."""
        tmp = os.path.join(DATA, "_backup.db")
        try:
            dst = sqlite3.connect(tmp)
            with self._mem.lock:
                self._mem.db.backup(dst)
            dst.close()
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(tmp, "app.db")
                for fn in ("settings.json", "skills_state.json"):
                    fp = os.path.join(DATA, fn)
                    if os.path.isfile(fp):
                        z.write(fp, fn)
                sk = os.path.join(ROOT, "skills")
                for fn in os.listdir(sk):
                    if fn.endswith(".md"):
                        z.write(os.path.join(sk, fn), "skills/" + fn)
                z.writestr("backup.txt", L(f"Sao lưu {CFG['app_name']} lúc {time.strftime('%Y-%m-%d %H:%M')}\n",
                                           f"{CFG['app_name']} backup made {time.strftime('%Y-%m-%d %H:%M')}\n"))
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return self.save_export(APP_SLUG + L("-saoluu-", "-backup-") + f"{time.strftime('%Y%m%d-%H%M')}.zip",
                                base64.b64encode(buf.getvalue()).decode())

    def restore_data(self):
        """Restore from a zip. The current data is first backed up to data/truoc-khoi-phuc-*.db."""
        r = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=(L("Bản sao lưu (*.zip)", "Backup (*.zip)"),))
        if not r:
            return {"cancel": True}
        path = r[0] if isinstance(r, (list, tuple)) else r
        try:
            with zipfile.ZipFile(path) as z:
                dbn = next((n for n in DB_NAMES if n in z.namelist()), None)
                if not dbn:
                    return {"error": L(f"File này không phải bản sao lưu của {CFG['app_name']}", f"This file is not a {CFG['app_name']} backup")}
                z.extract(dbn, os.path.join(DATA, "_restore"))
                test = sqlite3.connect(os.path.join(DATA, "_restore", dbn))
                test.execute("SELECT COUNT(*) FROM messages").fetchone()
                test.close()
                # tự sao lưu dữ liệu hiện tại trước khi thay
                keep = os.path.join(DATA, f"truoc-khoi-phuc-{time.strftime('%Y%m%d-%H%M%S')}.db")
                dst = sqlite3.connect(keep)
                with self._mem.lock:
                    self._mem.db.backup(dst)
                dst.close()
                src = sqlite3.connect(os.path.join(DATA, "_restore", dbn))
                with self._mem.lock:
                    src.backup(self._mem.db)
                src.close()
                for fn in ("settings.json", "skills_state.json"):
                    if fn in z.namelist() and fn != "settings.json":  # giữ cài đặt truy cập từ xa của máy này
                        z.extract(fn, DATA)
                for n in z.namelist():
                    if n.startswith("skills/") and n.endswith(".md"):
                        z.extract(n, ROOT)
        except zipfile.BadZipFile:
            return {"error": L("File zip bị hỏng", "The zip file is damaged")}
        except Exception as e:
            return {"error": L(f"Không khôi phục được: {e}", f"Restore failed: {e}")}
        finally:
            shutil.rmtree(os.path.join(DATA, "_restore"), ignore_errors=True)
        self._mem._migrate(); self._mem._migrate_conv(); self._mem._migrate_proj()
        return {"ok": True, "kept": os.path.basename(keep)}

    # ---------------- ký ức ----------------
    def list_memories(self):
        return self._mem.list_memories()

    def add_memory(self, text, ngan="ho-so", han=None):
        return self._mem.add_memory(text, "tay", ngan=ngan, han=han or None)

    def set_memory(self, mem_id, changes):
        self._mem.set_memory(mem_id, **(changes or {}))
        return True

    def update_memory(self, mem_id, text):
        self._mem.update_memory(mem_id, text)
        return True

    def delete_memory(self, mem_id):
        self._mem.delete_memory(mem_id)
        return True

    # ---------------- đo tốc độ ----------------
    def benchmark(self):
        if self._bench_running:
            return {"error": L("Đang đo rồi", "A speed test is already running")}
        if not self._healthy():
            return {"error": L("Model chưa chạy", "The model isn't running")}
        self._bench_running = True
        try:
            short_q = L("Viết một đoạn khoảng 250 chữ giải thích cho dân văn phòng vì sao nên học dùng AI. "
                        "Chỉ viết đoạn văn.",
                        "Write a paragraph of about 250 words explaining to office workers why they should learn "
                        "to use AI. Write only the paragraph.")
            # Mã ngẫu nhiên ở đầu + cache_prompt=False để model phải đọc lại từ đầu thật sự.
            nonce = os.urandom(6).hex()
            long_q = L(f"[lần đo {nonce}] Tóm tắt đoạn sau trong 2 câu. " + (
                "AI chạy local giúp bảo mật dữ liệu, không tốn phí API, nhưng cần máy đủ mạnh "
                "và phải tự cài đặt, cập nhật. " * 120),
                f"[run {nonce}] Summarize the following text in 2 sentences. " + (
                "Running AI locally keeps your data private and costs nothing in API fees, but it needs a "
                "powerful enough computer and you have to install and update it yourself. " * 120))
            llm([{"role": "user", "content": short_q}], max_tokens=120, kind="do-toc-do")  # làm nóng: kéo expert từ ổ lên RAM
            gens = []
            for _ in range(2):
                r = llm([{"role": "user", "content": short_q}], max_tokens=300, temperature=0, kind="do-toc-do")
                gens.append(r["timings"]["predicted_per_second"])
            r = llm([{"role": "user", "content": long_q}], max_tokens=40, temperature=0, kind="do-toc-do",
                    cache=False)
            prompt_s = r["timings"]["prompt_per_second"]
            st = self.stats()
            gen = sum(gens) / len(gens)
            self._mem.add_benchmark(round(gen, 1), round(prompt_s, 1),
                                   int((st["vram_used"] or 0) * 1024), st["server_ram"])
            return {"gen": round(gen, 1), "prompt": round(prompt_s, 1),
                    "prompt_tokens": r["timings"]["prompt_n"], "stats": st}
        except Exception as e:
            return {"error": str(e)}
        finally:
            self._bench_running = False

    def list_benchmarks(self):
        return self._mem.list_benchmarks()


def drop_stale_ui_cache(storage):
    """WebView2 may keep serving old copies of ui/*.js and *.css after the app is updated in place.
    When any UI file changed since the last start, clear only the HTTP and code caches
    (chats, settings and local storage are untouched)."""
    ui = os.path.join(ROOT, "ui")
    stamp = ";".join(f"{f}:{os.path.getsize(os.path.join(ui, f))}:{int(os.path.getmtime(os.path.join(ui, f)))}"
                     for f in sorted(os.listdir(ui)) if os.path.isfile(os.path.join(ui, f)))
    stamp_file = os.path.join(storage, "ui_stamp.txt")
    try:
        with open(stamp_file, encoding="utf-8") as f:
            if f.read() == stamp:
                return
    except OSError:
        pass
    for sub in ("Cache", "Code Cache"):
        shutil.rmtree(os.path.join(storage, "EBWebView", "Default", sub), ignore_errors=True)
    os.makedirs(storage, exist_ok=True)
    with open(stamp_file, "w", encoding="utf-8") as f:
        f.write(stamp)


def main():
    api = Api()
    win = webview.create_window(
        CFG.get("window_title") or CFG["app_name"], url=os.path.join(ROOT, "ui", "index.html"), js_api=api,
        width=1280, height=840, min_size=(900, 600), background_color="#0b0d12",
        text_select=True,  # cho bôi đen, copy chữ
    )
    api._window = win

    def on_closing():
        # Tắt model nếu app tự bật, trả RAM/VRAM cho máy.
        if api._proc is not None and api._proc.poll() is None:
            api.server_stop()

    win.events.closing += on_closing
    drop_stale_ui_cache(os.path.join(DATA, "webview"))
    # private_mode=False để giao diện nhớ lựa chọn (Fast/Deep, cuộc chat đang mở) giữa các lần mở app.
    webview.start(http_server=True, debug="--debug" in sys.argv, private_mode=False,
                  storage_path=os.path.join(DATA, "webview"))


if __name__ == "__main__":
    main()
