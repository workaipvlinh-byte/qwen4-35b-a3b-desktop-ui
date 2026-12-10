"""First-run setup: check the PC, pick a model version, download llama.cpp + the model, tune the config.

Everything here runs in background threads; the UI polls Setup.status().
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

import psutil

from i18n import L

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
UA = {"User-Agent": "qwen4-desktop-ui-setup"}
HF_REPO = "unsloth/Qwen4-35B-A3B-GGUF"
HF_API = f"https://huggingface.co/api/models/{HF_REPO}/tree/main"
HF_FILE = f"https://huggingface.co/{HF_REPO}/resolve/main/"
GH_RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15"
MMPROJ = "mmproj-F16.gguf"
GIB = 2 ** 30
# Assumption, not measured on many PCs: room the model needs on top of its file size
# (context cache, Windows, the app). 6 GiB worked on a 12 GB card + 32 GB RAM.
HEADROOM_GIB = 6
# Expert-cache search: step between tries and the most tries (each one restarts the model).
CACHE_STEP = 1000
MAX_SEARCH = 5

# The one model this app is built and tuned for, same files as on the author's PC.
QUANT = "UD-Q4_K_M"


def _get_json(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _gib(n):
    return round(n / GIB, 1)


# ---------------------------------------------------------------- hardware
def detect(folder):
    hw = {"gpu": None, "vram_mib": 0, "driver": None, "cuda": None, "ram_gib": _gib(psutil.virtual_memory().total),
          "cores": psutil.cpu_count(False) or 4, "logical": psutil.cpu_count() or 4}
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=8,
                             creationflags=NO_WINDOW).stdout.strip().splitlines()
        if out:
            name, mem, drv = [x.strip() for x in out[0].split(",")[:3]]
            hw.update(gpu=name.replace("NVIDIA GeForce ", ""), vram_mib=int(float(mem)), driver=drv)
    except Exception:
        pass
    if hw["driver"]:
        major = float(hw["driver"].split(".")[0] + "." + (hw["driver"].split(".") + ["0"])[1])
        # CUDA 13 builds need driver 580+, CUDA 12.4 builds need 551.61+ (NVIDIA's minimums for Windows).
        hw["cuda"] = "13.5" if major >= 580 else "12.4" if major >= 551.61 else None
    # Hybrid Intel CPUs: only performance cores have hyper-threading, so logical - physical = P-cores.
    # That count ran fastest on the test PC (6 of 14 cores). Plain CPUs fall back to physical cores.
    ht = hw["logical"] - hw["cores"]
    hw["threads"] = max(4, min(16, ht if 0 < ht < hw["cores"] else hw["cores"]))
    hw["vram_gib"] = _gib(hw["vram_mib"] * 2 ** 20)
    hw["disk_free_gib"] = free_gib(folder)
    hw["disk"] = os.path.splitdrive(os.path.abspath(folder))[0] or folder
    return hw


def free_gib(folder):
    p = os.path.abspath(folder)
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    try:
        return _gib(shutil.disk_usage(p).free)
    except Exception:
        return 0


def default_folder(app_root, need_gib=40):
    """The app's own folder if its drive has room, else the fixed drive with the most free space."""
    if free_gib(app_root) >= need_gib:
        return app_root
    best, best_free = app_root, -1
    for part in psutil.disk_partitions(all=False):
        if "fixed" not in part.opts and part.fstype == "":
            continue
        f = free_gib(part.mountpoint)
        if f > best_free:
            best, best_free = os.path.join(part.mountpoint, "Your Local AI"), f
    return best


# Graphics memory, measured on an RTX 4070 12 GB with Qwen4-35B-A3B UD-Q4_K_M and no expert cache:
# 32k context used 4,389 MiB, 128k 6,798 MiB, 256k 10,224 MiB. So the context costs about 26 MiB per
# 1k tokens, and the rest of the model on the card (plus Windows) about 3,600 MiB.
KV_MIB_PER_1K = 26
BASE_MIB = 3600
MARGIN_MIB = 1100      # room for compute buffers; 4,000 MiB cache at 128k ran, 6,000 did not
MIN_CACHE_MIB = 4000   # keep at least this much expert cache before growing the context (3,000 was ~17% slower)
CTX_STEPS = [65536, 131072, 262144, 524288, 1048576]   # the model was trained for 1,048,576 tokens


def kv_mib(ctx):
    return ctx // 1024 * KV_MIB_PER_1K


def pick_ctx(budget_mib):
    """Longest context whose cache fits in budget_mib (at least 64k)."""
    fits = [c for c in CTX_STEPS if kv_mib(c) <= budget_mib]
    return fits[-1] if fits else CTX_STEPS[0]


def tune(hw, model_gib):
    """Starting settings for llama-server: the bigger the card, the longer the context."""
    vram = hw["vram_mib"]
    if hw["vram_gib"] >= model_gib + HEADROOM_GIB:  # whole model fits on the card
        ctx = pick_ctx(vram - int(model_gib * 1024) - MARGIN_MIB - 1000)
        return {"ctx": ctx, "moe_cache_mib": 0, "n_cpu_moe": 0, "threads": hw["threads"]}
    ctx = pick_ctx(vram - BASE_MIB - MARGIN_MIB - MIN_CACHE_MIB)
    cache = max(0, (vram - BASE_MIB - kv_mib(ctx) - MARGIN_MIB) // 500 * 500)
    return {"ctx": ctx, "moe_cache_mib": cache, "n_cpu_moe": 99, "threads": hw["threads"]}


def lower(t):
    """Next, smaller try after the model failed to start (usually out of graphics memory)."""
    t = dict(t)
    if t["moe_cache_mib"] > 0:
        t["moe_cache_mib"] = max(0, t["moe_cache_mib"] - 1500)
    elif t["n_cpu_moe"] == 0:
        t["n_cpu_moe"] = 99
    elif t["ctx"] > 32768:
        t["ctx"] //= 2
    else:
        return None
    return t


# ---------------------------------------------------------------- catalog
def model_files(hw):
    """Qwen4-35B-A3B UD-Q4_K_M + the vision add-on, with real sizes and checksums from Hugging Face,
    and whether it fits this PC."""
    root = _get_json(HF_API)
    files = sorted((f for f in _get_json(f"{HF_API}/{QUANT}") if f["path"].endswith(".gguf")), key=lambda f: f["path"])
    mm = next(f for f in root if f["path"] == MMPROJ)
    files.append(mm)
    pick = lambda f: {"path": f["path"], "size": f["size"], "sha256": (f.get("lfs") or {}).get("oid")}
    size = sum(f["size"] for f in files)
    total = hw["vram_gib"] + hw["ram_gib"]
    need = round(_gib(size) + HEADROOM_GIB, 1)
    return {"quant": QUANT, "gib": _gib(size), "need_gib": need, "total_gib": round(total, 1),
            "fits": need <= total, "files": [pick(f) for f in files]}


def llama_release(cuda):
    """Newest llama.cpp release that has the Windows CUDA build and its runtime for this driver."""
    for rel in _get_json(GH_RELEASES):
        a = {x["name"]: x for x in rel.get("assets", [])}
        main = next((x for n, x in a.items() if re.fullmatch(rf"llama-b\d+-bin-win-cuda-{re.escape(cuda)}-x64\.zip", n)), None)
        rt = a.get(f"cudart-llama-bin-win-cuda-{cuda}-x64.zip")
        if main and rt:
            pick = lambda x: {"name": x["name"], "url": x["browser_download_url"], "size": x["size"],
                              "sha256": (x.get("digest") or "").removeprefix("sha256:") or None}
            return {"tag": rel["tag_name"], "files": [pick(main), pick(rt)]}
    raise RuntimeError(L("Không tìm thấy bản llama.cpp cho Windows CUDA", "No Windows CUDA build of llama.cpp found"))


# ---------------------------------------------------------------- downloads
class Downloader:
    def __init__(self, state_path):
        self.state_path = state_path
        self.tasks = []
        self.error = None
        self.running = False
        self._stop = False

    def start(self, tasks):
        if self.running:
            return
        self.tasks = [dict(t, done=0, status="waiting", speed=0) for t in tasks]
        self.error = None
        self._stop = False
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop = True

    def status(self):
        return {"running": self.running, "error": self.error,
                "tasks": [{k: t[k] for k in ("label", "size", "done", "status", "speed")} for t in self.tasks],
                "finished": bool(self.tasks) and all(t["status"] == "done" for t in self.tasks)}

    def _run(self):
        try:
            for t in self.tasks:
                if self._stop:
                    return
                self._one(t)
        except Exception as e:
            self.error = str(e)
            for t in self.tasks:
                if t["status"] not in ("done",):
                    t["status"] = "waiting" if t["status"] == "waiting" else "error"
        finally:
            self.running = False

    def _one(self, t):
        dest = t["dest"]
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if t.get("extract_to") and os.path.exists(os.path.join(t["extract_to"], t["marker"])) and t.get("skip_if_marker"):
            t["done"], t["status"] = t["size"], "done"
            return
        if os.path.exists(dest) and os.path.getsize(dest) == t["size"] and not t.get("extract_to"):
            t["done"], t["status"] = t["size"], "done"  # downloaded and checked in an earlier run
            return
        part = dest + ".part"
        h = hashlib.sha256() if t.get("sha256") else None
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if have > t["size"]:
            os.remove(part)
            have = 0
        if have and h:
            t["status"] = "checking"
            with open(part, "rb") as f:
                for chunk in iter(lambda: f.read(8 << 20), b""):
                    h.update(chunk)
                    t["done"] = f.tell()
        t["done"] = have
        tries = 0
        while have < t["size"]:
            if self._stop:
                t["status"] = "paused"
                return
            t["status"] = "downloading"
            try:
                req = urllib.request.Request(t["url"], headers={**UA, **({"Range": f"bytes={have}-"} if have else {})})
                with urllib.request.urlopen(req, timeout=60) as r:
                    if have and r.status != 206:  # server ignored the range: start over
                        have, h = 0, (hashlib.sha256() if t.get("sha256") else None)
                    with open(part, "ab" if have else "wb") as f:
                        last_t, last_n = time.time(), have
                        while True:
                            if self._stop:
                                t["status"] = "paused"
                                return
                            chunk = r.read(1 << 20)
                            if not chunk:
                                break
                            f.write(chunk)
                            if h:
                                h.update(chunk)
                            have += len(chunk)
                            t["done"] = have
                            now = time.time()
                            if now - last_t >= 1:
                                sp = (have - last_n) / (now - last_t)
                                t["speed"] = sp if not t["speed"] else t["speed"] * 0.7 + sp * 0.3
                                last_t, last_n = now, have
                tries = 0
            except Exception as e:
                tries += 1
                if tries > 30:
                    raise RuntimeError(L(f"Tải {t['label']} lỗi: {e}", f"Download of {t['label']} failed: {e}"))
                t["status"] = "retrying"
                time.sleep(min(30, 2 * tries))
        t["speed"] = 0
        if h and h.hexdigest() != t["sha256"]:
            os.remove(part)
            raise RuntimeError(L(f"File {t['label']} bị lỗi khi tải (sai mã kiểm tra). Bấm Thử lại để tải lại.",
                                 f"{t['label']} arrived damaged (checksum mismatch). Click Try again to download it again."))
        os.replace(part, dest)
        if t.get("extract_to"):
            t["status"] = "extracting"
            with zipfile.ZipFile(dest) as z:
                root = os.path.realpath(t["extract_to"])
                for m in z.infolist():
                    target = os.path.realpath(os.path.join(root, m.filename))
                    if not target.startswith(root + os.sep) and target != root:
                        raise RuntimeError("bad zip entry: " + m.filename)
                z.extractall(root)
            os.remove(dest)
        t["status"] = "done"
