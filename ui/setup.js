// First-run setup: 5 steps drawn into #setup. Every string goes through L(), so picking a language
// in step 1 redraws the whole setup in that language at once.
const SU = { step: 0, info: null, poll: null, rerun: false, user: "", workdir: "" };
const SU_STEPS = () => [L("Ngôn ngữ", "Language"), L("Máy của bạn", "Your computer"), L("Tải về", "Download"),
  L("Chỉnh & đo tốc độ", "Tune & test"), L("Về bạn", "About you")];
const gb = (n) => (n == null ? "?" : n < 1 ? Math.round(n * 1024).toLocaleString(LOC()) + " MB" : (+n).toLocaleString(LOC(), { maximumFractionDigits: 1 }) + " GB");

async function openSetup(rerun = false) {
  SU.rerun = rerun; SU.step = 0;
  $("setup").hidden = false;
  document.body.classList.add("in-setup");
  suDraw();
  const st = await api.setup_status();
  if (st.running) { SU.step = 2; suDraw(); }
}

function suDraw() {
  const steps = SU_STEPS();
  $("setup").innerHTML = `
  <div class="su-win">
    <aside class="su-side">
      <div class="su-brand"><img src="${escH((S.cfg && S.cfg.avatar) || "qwen4-35b-a3b-desktop-ui-avatar.svg")}" alt=""><div><b>${escH(S.cfg.app_name || "Your Local AI")}</b><small>Qwen4-35B-A3B</small></div></div>
      ${steps.map((t, k) => `<div class="su-step ${k === SU.step ? "on" : k < SU.step ? "done" : ""}"><i>${k < SU.step ? "✓" : k + 1}</i>${t}</div>`).join("")}
      <div class="su-foot">${L("Chỉ chạy một lần. Sau này đổi lại được trong Cài đặt.", "Runs once. You can change everything later in Settings.")}</div>
    </aside>
    <main class="su-main">
      <section class="su-pane" id="suPane"></section>
      <div class="su-nav">
        <button class="btn-ghost big" id="suBack" ${SU.step === 0 ? "disabled" : ""}>${L("Quay lại", "Back")}</button>
        <span class="muted small">${L(`Bước ${SU.step + 1}/${steps.length}`, `Step ${SU.step + 1} of ${steps.length}`)}</span>
        <button class="btn-primary" id="suNext">${L("Tiếp tục", "Continue")}</button>
      </div>
    </main>
  </div>`;
  $("suBack").onclick = () => { if (SU.step > 0) { SU.step--; suDraw(); } };
  [suLang, suComputer, suDownload, suTune, suAbout][SU.step]($("suPane"), $("suNext"));
}
function suGo() { SU.step++; suDraw(); }

/* 1. Language */
function suLang(p, next) {
  p.innerHTML = `<h1>${L("Chào bạn", "Welcome")}</h1>
    <p class="su-sub">${L("App này chạy Qwen4-35B-A3B ngay trên máy bạn. Mọi thứ bạn gõ đều nằm lại trên máy. Cài đặt mất vài phút, cộng thời gian tải model.", "This app runs Qwen4-35B-A3B on your own computer. Nothing you type leaves this PC. Setup takes a few minutes plus the download.")}</p>
    <div class="su-grid2">
      <button class="su-card su-opt ${LANG === "en" ? "sel" : ""}" data-l="en"><b>English</b><small>Interface and replies in English</small></button>
      <button class="su-card su-opt ${LANG === "vi" ? "sel" : ""}" data-l="vi"><b>Tiếng Việt</b><small>Giao diện và trả lời bằng tiếng Việt</small></button>
    </div>`;
  p.querySelectorAll(".su-opt").forEach((b) => (b.onclick = async () => {
    await api.set_lang(b.dataset.l); setLang(b.dataset.l); SU.info = null; suDraw();
  }));
  next.onclick = suGo;
}

/* 2. Your computer */
async function suComputer(p, next) {
  next.disabled = true;
  if (!SU.info) {
    p.innerHTML = `<h1>${L("Máy của bạn", "Your computer")}</h1><p class="su-sub">${L("Đang kiểm tra card đồ hoạ, RAM và ổ đĩa…", "Checking the graphics card, RAM and disk…")}</p><div class="su-spin"></div>`;
    try { SU.info = await api.setup_info(); } catch (e) { p.innerHTML += `<p class="bad">${escH(String(e))}</p>`; return; }
    if (SU.step !== 1) return;
  }
  const i = SU.info, hw = i.hw, m = i.model;
  const ok = (c) => (c ? `<span class="ok">✓</span>` : `<span class="bad">✕</span>`);
  let verdict, cls = "good", block = false;
  if (!hw.gpu) { verdict = L("Không thấy card NVIDIA. App cần card NVIDIA để chạy model này.", "No NVIDIA graphics card found. This app needs one to run the model."); cls = "badv"; block = true; }
  else if (!hw.cuda) { verdict = L(`Driver NVIDIA ${hw.driver} quá cũ. Cập nhật driver (từ 551 trở lên) rồi mở lại app.`, `NVIDIA driver ${hw.driver} is too old. Update it (551 or newer) and reopen the app.`); cls = "badv"; block = true; }
  else if (i.net_error) { verdict = escH(i.net_error) + "<br>" + L("Kiểm tra mạng rồi bấm Kiểm tra lại.", "Check your connection and click Check again."); cls = "warnv"; block = true; }
  else if (!m.fits) { verdict = L(`Model cần khoảng ${gb(m.need_gib)} bộ nhớ card + RAM, máy bạn có ${gb(m.total_gib)}. Vẫn chạy được nhưng sẽ chậm vì phải đọc từ ổ đĩa.`, `The model needs about ${gb(m.need_gib)} of graphics memory + RAM; yours has ${gb(m.total_gib)}. It will still run, but slowly, because part of it is read from disk.`); cls = "warnv"; }
  else verdict = L(`Máy bạn chạy được Qwen4-35B-A3B. Model cần khoảng ${gb(m.need_gib)} bộ nhớ card + RAM, máy bạn có ${gb(m.total_gib)}. Nên tắt bớt app nặng (trình duyệt nhiều tab, phần mềm đồ hoạ) khi chat để chạy nhanh nhất.`, `Your PC can run Qwen4-35B-A3B. The model needs about ${gb(m.need_gib)} of graphics memory + RAM; yours has ${gb(m.total_gib)}. Close heavy apps (big browser sessions, graphics tools) while chatting for the best speed.`);
  p.innerHTML = `<h1>${L("Máy của bạn", "Your computer")}</h1>
    <p class="su-sub">${L("Kiểm tra tự động. Không cần làm gì trừ khi có mục màu đỏ.", "Checked automatically. Nothing to do unless something is red.")}</p>
    <div class="su-grid2">
      <div class="su-card su-spec"><small>${L("Card đồ hoạ", "Graphics card")}</small><b>${hw.gpu ? escH(hw.gpu) + " · " + gb(hw.vram_gib) : L("Không có NVIDIA", "No NVIDIA card")}</b> ${ok(hw.gpu)}</div>
      <div class="su-card su-spec"><small>RAM</small><b>${gb(hw.ram_gib)}</b> ${ok(hw.ram_gib >= 16)}</div>
      <div class="su-card su-spec"><small>${L("Driver NVIDIA", "NVIDIA driver")}</small><b>${escH(hw.driver || "—")}</b> ${ok(hw.cuda)}${hw.cuda ? ` <span class="muted small">CUDA ${hw.cuda}</span>` : ""}</div>
      <div class="su-card su-spec"><small>${L("Ổ trống", "Free space on")} ${escH(hw.disk)}</small><b>${gb(hw.disk_free_gib)}</b> ${ok(i.disk_ok)}</div>
    </div>
    <div class="su-card su-verdict ${cls}">${verdict}</div>
    ${block ? `<button class="btn-ghost big" id="suRecheck">${L("Kiểm tra lại", "Check again")}</button>` : ""}`;
  if ($("suRecheck")) $("suRecheck").onclick = () => { SU.info = null; suDraw(); };
  next.disabled = block;
  next.onclick = suGo;
}

/* 3. Download */
async function suDownload(p, next) {
  const i = SU.info || (SU.info = await api.setup_info());
  if (SU.step !== 2) return;
  const st0 = await api.setup_status();
  if (!i.needs_setup && !st0.running && !st0.tasks.length) {  // rerun on a PC that already has everything
    p.innerHTML = `<h1>${L("Đã có đủ file", "Everything is in place")}</h1>
      <p class="su-sub">${L("Máy này đã có llama.cpp và model, không cần tải gì thêm.", "This PC already has llama.cpp and the model. Nothing to download.")}</p>
      <div class="su-card su-path"><small>llama.cpp</small><code>${escH(i.paths.llama_dir)}</code><small>${L("Model", "Model")}</small><code>${escH(i.paths.model)}</code></div>`;
    next.onclick = suGo; return;
  }
  const own = i.state || {};
  const drawPlan = () => {
    p.innerHTML = `<h1>${L("Tải về", "Download")}</h1>
      <p class="su-sub">${L("Model Qwen4-35B-A3B bản UD-Q4_K_M từ Hugging Face (unsloth/Qwen4-35B-A3B-GGUF) và llama.cpp từ GitHub (ggml-org/llama.cpp). Mất mạng thì tải tiếp từ chỗ dở.", "Qwen4-35B-A3B, version UD-Q4_K_M, from Hugging Face (unsloth/Qwen4-35B-A3B-GGUF), and llama.cpp from GitHub (ggml-org/llama.cpp). If the connection drops, it picks up where it stopped.")}</p>
      <div class="su-card su-list">
        <div><span>${own.own_llama ? L("llama.cpp của bạn", "Your llama.cpp") + ` <code>${escH(own.own_llama)}</code>` : `llama.cpp ${escH((i.llama && i.llama.tag) || "")} · CUDA ${escH(i.hw.cuda || "")}`}</span><span class="su-size">${own.own_llama ? "✓" : gb(i.llama && i.llama.gib)}</span></div>
        <div><span>${own.own_model ? L("Model của bạn", "Your model") + ` <code>${escH(own.own_model)}</code>` : L("Qwen4-35B-A3B UD-Q4_K_M, kèm phần đọc ảnh", "Qwen4-35B-A3B UD-Q4_K_M with the vision add-on")}</span><span class="su-size">${own.own_model ? "✓" : gb(i.model && i.model.gib)}</span></div>
      </div>
      <label class="su-label">${L("Lưu vào", "Save to")}</label>
      <div class="su-field"><input id="suFolder" readonly value="${escH(i.folder)}"><button class="btn-ghost big" id="suFolderBtn">${L("Đổi…", "Change…")}</button></div>
      <p class="muted small">${L("Đã có sẵn file?", "Already have the files?")} <a class="su-link" id="suOwnModel">${L("Dùng file .gguf trên máy", "Use a .gguf file on this PC")}</a> · <a class="su-link" id="suOwnLlama">${L("Dùng llama.cpp của tôi", "Use my own llama.cpp")}</a>${own.own_model || own.own_llama ? ` · <a class="su-link" id="suOwnClear">${L("Bỏ chọn, tải hết", "Undo, download everything")}</a>` : ""}</p>
      <p class="bad" id="suErr"></p>`;
    $("suFolderBtn").onclick = async () => { const r = await api.setup_pick_folder("models"); if (r.path) { i.folder = r.path; SU.info = null; SU.info = await api.setup_info(); suDraw(); } };
    $("suOwnModel").onclick = async () => { const r = await api.setup_pick_gguf(); if (r.error) $("suErr").textContent = r.error; else if (r.path) { SU.info = await api.setup_info(); suDraw(); } };
    $("suOwnLlama").onclick = async () => { const r = await api.setup_pick_folder("llama"); if (r.error) $("suErr").textContent = r.error; else if (r.path) { SU.info = await api.setup_info(); suDraw(); } };
    if ($("suOwnClear")) $("suOwnClear").onclick = async () => { await api.setup_clear_own(); SU.info = await api.setup_info(); suDraw(); };
    next.textContent = L("Bắt đầu tải", "Start download");
    next.onclick = start;
  };
  const start = async () => {
    next.disabled = true;
    const r = await api.setup_download();
    if (r.error) { next.disabled = false; drawPlan(); $("suErr").textContent = r.error; return; }
    watch();
  };
  const watch = () => {
    clearInterval(SU.poll);
    const tick = async () => {
      if (SU.step !== 2) { clearInterval(SU.poll); return; }
      const s = await api.setup_status();
      drawProgress(s);
      if (s.finished) { clearInterval(SU.poll); next.disabled = false; next.textContent = L("Tiếp tục", "Continue"); next.onclick = suGo; }
      else if (!s.running) clearInterval(SU.poll);
    };
    tick(); SU.poll = setInterval(tick, 800);
  };
  const stTxt = { waiting: L("Đang chờ", "Waiting"), downloading: "", checking: L("Đang kiểm tra phần đã tải…", "Checking what's already here…"), retrying: L("Mất mạng, đang thử lại…", "Connection lost, retrying…"), extracting: L("Đang giải nén…", "Unpacking…"), paused: L("Tạm dừng", "Paused"), error: L("Lỗi", "Error"), done: L("Xong", "Done") };
  const drawProgress = (s) => {
    p.innerHTML = `<h1>${s.finished ? L("Tải xong", "Download complete") : L("Đang tải", "Downloading")}</h1>
      <p class="su-sub">${s.finished ? L("Đã tải và kiểm tra xong mọi file.", "Every file is downloaded and checked.") : L("Có thể tắt app giữa chừng, lần sau mở lên sẽ tải tiếp.", "You can close the app; the download continues next time you open it.")}</p>
      ${s.tasks.map((t) => {
        const pct = t.size ? Math.floor((t.done / t.size) * 100) : 0;
        const left = t.speed > 0 ? Math.ceil((t.size - t.done) / t.speed / 60) : null;
        return `<div class="su-dl"><div class="su-dl-top"><span>${escH(t.label)}</span><span class="${t.status === "done" ? "ok" : t.status === "error" ? "bad" : "muted"}">${t.status === "downloading" ? pct + "%" : stTxt[t.status] || ""}</span></div>
          <div class="su-bar"><i style="width:${pct}%"></i></div>
          <div class="su-meta"><span>${gb(t.done / 2 ** 30)} / ${gb(t.size / 2 ** 30)}</span><span>${t.status === "downloading" && t.speed ? `${(t.speed / 2 ** 20).toFixed(0)} MB/s · ${L(`còn ~${left} phút`, `~${left} min left`)}` : ""}</span></div></div>`;
      }).join("")}
      ${s.error ? `<p class="bad">${escH(s.error)}</p>` : ""}
      ${!s.finished ? `<button class="btn-ghost big" id="suPause">${s.running ? L("Tạm dừng", "Pause") : L("Thử lại / Tải tiếp", "Try again / Resume")}</button>` : ""}`;
    if ($("suPause")) $("suPause").onclick = async () => { if (s.running) await api.setup_pause(); else { await start(); } };
    next.disabled = !s.finished;
    next.textContent = s.finished ? L("Tiếp tục", "Continue") : L("Tiếp tục khi xong", "Continue when done");
  };
  if (st0.running || st0.tasks.length) watch();
  else if (own.downloading) start();  // download was interrupted last time: carry on
  else drawPlan();
}

/* 4. Tune & test */
async function suTune(p, next) {
  next.disabled = true;
  let t = (await api.setup_status()).tune;
  if (!t || (!t.running && t.phase !== "done")) t = await api.setup_tune();
  const draw = (t) => {
    const s = t.settings || {};
    const phase = { loading: L("Đang nạp model (lần đầu có thể mất vài phút)…", "Loading the model (the first time can take a few minutes)…"), searching: L("Đang thử vài mức bộ nhớ đệm để tìm mức nhanh nhất…", "Trying a few cache sizes to find the fastest…"), measuring: L("Đang đo tốc độ…", "Measuring speed…"), done: L("Xong. Model đã chạy.", "Done. The model is running."), error: "" }[t.phase] || "";
    p.innerHTML = `<h1>${L("Chỉnh cho máy bạn", "Tuning for your PC")}</h1>
      <p class="su-sub">${L("App chọn thông số theo phần cứng, thử vài mức bộ nhớ đệm rồi giữ mức nhanh nhất. Mất vài phút.", "The app picks settings from your hardware, tries a few expert cache sizes and keeps the fastest. This takes a few minutes.")}</p>
      <div class="su-card su-row"><div><b>${L("Độ dài ngữ cảnh", "Context window")}</b><br><small>${L("Một cuộc chat chứa được bao nhiêu chữ. Card càng nhiều bộ nhớ, chat càng dài.", "How much text one chat can hold. The more graphics memory, the longer the chat.")}</small></div><span class="su-size">${s.ctx ? (s.ctx >= 1048576 ? "1M" : Math.round(s.ctx / 1024) + "k") + " tokens" : "…"}</span></div>
      <div class="su-card su-row"><div><b>${L("Bộ nhớ đệm expert trên card", "Expert cache on the graphics card")}</b><br><small>${s.n_cpu_moe ? L("Phần còn lại của model nằm ở RAM", "The rest of the model stays in RAM") : L("Cả model nằm trên card", "The whole model is on the card")}</small></div><span class="su-size">${s.n_cpu_moe ? (s.moe_cache_mib || 0).toLocaleString(LOC()) + " MB" : "—"}</span></div>
      <div class="su-card su-row"><div><b>${L("Luồng CPU", "CPU threads")}</b></div><span class="su-size">${s.threads || "…"}</span></div>
      ${(t.search || []).length ? `<div class="su-card su-search"><small>${L("Dò bộ nhớ đệm expert", "Expert cache search")}</small>${t.search.map((x) => `<div class="${x.cache === t.best ? "best" : ""}"><span>${x.cache.toLocaleString(LOC())} MB</span><span>${x.speed == null ? L("không bật được", "didn't start") : x.speed + L(" token/giây", " tokens/s")}${x.cache === t.best ? " · " + L("nhanh nhất", "fastest") : ""}</span></div>`).join("")}</div>` : ""}
      ${t.tries.filter((x) => !x.ok).length ? `<p class="warn small">${L(`Lần thử trước không bật được, đã tự hạ thông số (${t.tries.filter((x) => !x.ok).length} lần).`, `Earlier tries didn't start, so the settings were lowered (${t.tries.filter((x) => !x.ok).length}×).`)}</p>` : ""}
      ${t.result ? `<div class="su-grid2 su-gauges"><div class="su-card"><b>${t.result.gen}</b><small>${L("token/giây khi viết", "tokens/s writing")}</small></div><div class="su-card"><b>${t.result.prompt}</b><small>${L("token/giây khi đọc", "tokens/s reading")}</small></div></div>`
        : t.phase === "error" ? `<p class="bad">${escH(t.error || "")}</p><button class="btn-ghost big" id="suRetry">${L("Thử lại", "Try again")}</button>` : `<div class="su-phase"><div class="su-spin"></div>${phase}</div>`}
      <p class="muted small">${L("Không bật được thì app tự hạ thông số và thử lại.", "If the model fails to start, the app lowers the settings and tries again by itself.")}</p>`;
    if ($("suRetry")) $("suRetry").onclick = async () => { draw(await api.setup_tune()); loop(); };
    next.disabled = t.phase !== "done";
    next.onclick = suGo;
  };
  const loop = () => {
    clearInterval(SU.poll);
    SU.poll = setInterval(async () => {
      if (SU.step !== 3) { clearInterval(SU.poll); return; }
      const tt = (await api.setup_status()).tune; if (!tt) return;
      draw(tt); if (!tt.running) clearInterval(SU.poll);
    }, 1200);
  };
  draw(t); if (t.running) loop();
}

/* 5. About you */
function suAbout(p, next) {
  const i = SU.info || {};
  SU.user = SU.user || i.user || ""; SU.workdir = SU.workdir || i.workdir || "";
  p.innerHTML = `<h1>${L("Sắp xong", "Almost done")}</h1>
    <p class="su-sub">${L("Không bắt buộc. Tên dùng để chào bạn, thư mục làm việc là nơi AI đọc và ghi file.", "Optional. Your name is used in the greeting; the working folder is where the AI reads and writes files.")}</p>
    <label class="su-label">${L("Tên bạn", "Your name")}</label>
    <div class="su-field"><input id="suUser" maxlength="40" placeholder="${L("ví dụ: Lan", "e.g. Alex")}" value="${escH(SU.user)}"></div>
    <label class="su-label">${L("Thư mục làm việc: thư mục duy nhất AI được đọc và ghi", "Working folder: the only folder the AI may read and write")}</label>
    <div class="su-field"><input id="suWd" readonly value="${escH(SU.workdir)}"><button class="btn-ghost big" id="suWdBtn">${L("Đổi…", "Change…")}</button></div>
    <div class="su-card su-verdict good" style="margin-top:18px">${L("Xong rồi. Muốn chạy lại phần cài đặt thì vào Cài đặt.", "Ready. You can run this setup again from Settings.")}</div>
    <p class="bad" id="suErr"></p>`;
  $("suUser").oninput = (e) => (SU.user = e.target.value);
  $("suWdBtn").onclick = async () => { const r = await api.setup_pick_folder("workdir"); if (r.path) { SU.workdir = r.path; $("suWd").value = r.path; } };
  next.textContent = L("Bắt đầu chat", "Start chatting");
  next.onclick = async () => {
    const r = await api.setup_finish(SU.user, SU.workdir);
    if (r.error) { $("suErr").textContent = r.error; return; }
    location.reload();
  };
}
