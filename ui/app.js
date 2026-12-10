// Giao diện Tiểu Tuyết. Python (pywebview) lo bộ nhớ, bật/tắt model, đo máy;
// phần chat stream gọi thẳng llama-server cho nhanh.
const $ = (id) => document.getElementById(id);
const FLAKE = '<svg viewBox="0 0 24 24"><g stroke="currentColor" stroke-width="1.8" stroke-linecap="round" fill="none"><path d="M12 2v20M3.3 7l17.4 10M3.3 17l17.4-10"/></g></svg>';

const S = {
  cfg: null,
  conv: null,
  streaming: false,
  abort: null,
  effort: "low",
  ready: false,
  memories: [],
};

let api;
function store(k, v) { try { v === undefined ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) {} }
function load(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }

window.addEventListener("pywebviewready", init);

async function init() {
  api = window.pywebview.api;
  S.cfg = await api.get_config();
  setLang(S.cfg.lang || "en");
  AI_NAME = S.cfg.ten || AI_NAME;
  applyI18n();
  applyName();
  const appName = S.cfg.app_name || S.cfg.ten || "Your Local AI";
  document.title = S.cfg.window_title || appName;
  document.querySelector(".brand-name").textContent = appName;
  $("brandSub").textContent = S.cfg.tagline || L("AI LOCAL", "Local AI");
  $("mascot").src = S.cfg.avatar || "qwen4-35b-a3b-desktop-ui-avatar.svg";
  document.body.style.setProperty("--host", JSON.stringify(appName.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "your-local-ai"));
  if (window.__REMOTE__) { S.cfg.base = location.origin; document.body.classList.add("remote"); }
  else if (S.cfg.needs_setup) { openSetup(); return; }  // first run: no model or llama.cpp yet
  S.effort = load("effort") || S.cfg.effort;
  setMode(load("mode") || "chat");
  document.body.style.setProperty("--who", JSON.stringify((S.cfg.user || "you").toLowerCase()));
  document.body.style.setProperty("--wd", JSON.stringify(S.cfg.workdir ? "~/" + S.cfg.workdir.split(/[\\/]/).pop() : "~"));
  if (S.cfg.workdir) {
    const w = $("workdir"); w.hidden = false;
    w.querySelector("span").textContent = S.cfg.workdir.split(/[\\/]/).pop();
    w.title = L("Tiểu Tuyết được đọc, tạo và sửa (có hỏi) file trong:\n", "Tiểu Tuyết can read, create and edit (after asking) files in:\n") + S.cfg.workdir + L("\nKhông xoá được, không ra ngoài được.", "\nIt cannot delete files or go outside this folder.");
  }
  setEffort(S.effort);
  bindUI();
  await refreshProjects();
  await refreshConvs();
  const last = +load("conv");
  const convs = await api.list_conversations();
  if (last && convs.some((c) => c.id === last)) openConv(last); else showEmpty(true);
  await refreshMemories();
  await refreshSkills();
  refreshUsage();
  // Mở app là tự bật model nếu nó chưa chạy.
  const st0 = await api.server_status();
  if (!st0.running) await api.server_start();
  pollServer(); setInterval(pollServer, 2500);
  refreshBench();
}

/* ---------------- UI chung ---------------- */
function bindUI() {
  $("btnNew").onclick = () => { S.conv = null; store("conv"); setCtx(0); $("msgs").innerHTML = ""; showEmpty(true); showView("chat"); markActive(); $("input").focus(); };
  document.querySelectorAll(".nav-item").forEach((b) => (b.onclick = () => showView(b.dataset.view)));
  $("navBtn").onclick = () => document.body.classList.toggle("nav-open");
  $("sideBackdrop").onclick = () => document.body.classList.remove("nav-open");
  $("effortSeg").querySelectorAll("button").forEach((b) => (b.onclick = () => setEffort(b.dataset.e)));
  $("composer").onsubmit = (e) => { e.preventDefault(); send(); };
  const ta = $("input");
  ta.addEventListener("input", autosize);
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
  $("stopBtn").onclick = () => S.abort && S.abort.abort();
  $("srvBtn").onclick = toggleServer;
  $("memAdd").onsubmit = async (e) => { e.preventDefault(); const v = $("memInput").value.trim(); if (!v) return; const id = await api.add_memory(v, S.memTab, S.memTab === "viec-hen" ? $("memDue").value || null : null); if (!id) toast(L("Ký ức này đã có rồi", "That memory already exists")); $("memInput").value = ""; refreshMemories(); };
  $("memTabs").querySelectorAll("button").forEach((b) => (b.onclick = () => setMemTab(b.dataset.t)));
  $("memFilter").oninput = renderMemories;
  $("benchBtn").onclick = runBench;
  $("skillNew").onclick = () => editSkill(null);
  $("skCancel").onclick = () => { $("skillForm").hidden = true; };
  $("skillForm").onsubmit = saveSkillForm;
  $("modeBtn").onclick = () => setMode(document.body.classList.contains("term") ? "chat" : "term");
  showView("chat");
}

function showView(v) {
  $("viewChat").hidden = v !== "chat";
  $("viewMemory").hidden = v !== "memory";
  $("viewBench").hidden = v !== "bench";
  $("viewSkills").hidden = v !== "skills";
  $("viewSettings").hidden = v !== "settings";
  if (v === "settings") refreshSettings();
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  document.body.classList.remove("nav-open");  // phone: picking a page closes the menu
  if (v === "memory") refreshMemories();
  if (v === "bench") refreshBench();
  if (v === "skills") refreshSkills();
}

function setEffort(e) {
  S.effort = e; store("effort", e);
  $("effortSeg").querySelectorAll("button").forEach((b) => { b.classList.toggle("on", b.dataset.e === e); b.setAttribute("aria-checked", b.dataset.e === e); });
}

function setMode(m) {
  document.body.classList.toggle("term", m === "term"); store("mode", m);
  const b = $("modeBtn"); if (b) b.textContent = m === "term" ? ">_ terminal" : "◐ chat";
  $("input").placeholder = m === "term" ? L("giao việc cho Tiểu Tuyết…  (Enter chạy, Shift+Enter xuống dòng)", "give Tiểu Tuyết a task…  (Enter to run, Shift+Enter for a new line)") : L("Nhắn cho Tiểu Tuyết…  (Enter để gửi, Shift+Enter xuống dòng)", "Message Tiểu Tuyết…  (Enter to send, Shift+Enter for a new line)");
  if (matchMedia("(max-width: 760px)").matches) $("input").placeholder = $("input").placeholder.split("  (")[0];  // phone: keys hint doesn't apply
}
function renderBoot() {
  const c = S.cfg || {}, sk = S.skills ? S.skills.filter((x) => x.enabled).length : 0;
  const row = (k, v) => `<span class="m">${k.padEnd(8)}</span>${v}
`;
  $("boot").innerHTML =
    `<span class="k">${escH(AI_NAME)}</span> · ${escH(c.tagline || L("AI LOCAL chạy trên máy bạn", "Local AI running on your computer"))}

` +
    row("model", `Qwen4-35B-A3B Q4_K_M · context ${Math.round((c.ctx || 0) / 1024)}k`) +
    row(L("thư mục", "folder"), c.workdir ? `${escH(c.workdir)} <span class="m">${L("(đọc · tạo · sửa có hỏi · không xoá)", "(read · create · edit after asking · no delete)")}</span>` : L("chưa cấp", "not granted")) +
    row(L("skill", "skills"), L(`${sk} đang bật`, `${sk} enabled`)) +
    row(L("ký ức", "memory"), L(`${S.memories.length} điều đã nhớ`, `${S.memories.length} things remembered`)) +
    `
<span class="y">${escH(greeting())}.</span> ${L("Gõ việc cần làm bên dưới.", "Type what you need below.")}`;
}
function autosize() {
  const s = $("scroll"), atEnd = s.scrollHeight - s.scrollTop - s.clientHeight < 140;
  const t = $("input"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 220) + "px";
  if (atEnd) s.scrollTop = s.scrollHeight;
}
let greetTimer = 0;
function showEmpty(on) {
  $("empty").hidden = !on;
  if (!on) return;
  renderBoot();
  // Trợ lý (con cú) "gõ" lời chào theo giờ trong ngày.
  const el = $("greet"), text = greeting();
  clearInterval(greetTimer); el.textContent = ""; el.classList.add("typing");
  let i = 0;
  greetTimer = setInterval(() => {
    el.textContent = text.slice(0, ++i);
    if (i >= text.length) { clearInterval(greetTimer); setTimeout(() => el.classList.remove("typing"), 1200); }
  }, 55);
}
function greeting() {
  const n = (S.cfg && S.cfg.user) || "", h = new Date().getHours();
  const part = h >= 5 && h < 12 ? L("Chào buổi sáng", "Good morning") : h >= 12 && h < 18 ? L("Chào buổi chiều", "Good afternoon") : L("Chào buổi tối", "Good evening");
  return n ? `${part}, ${n}` : part;
}
function scrollDown(force) { const s = $("scroll"); if (force || s.scrollHeight - s.scrollTop - s.clientHeight < 140) s.scrollTop = s.scrollHeight; }
function toast(html, ms = 4500) { const t = document.createElement("div"); t.className = "toast"; t.innerHTML = html; $("toasts").appendChild(t); setTimeout(() => t.remove(), ms); return t; }
const escH = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

/* ---------------- Model (llama-server) ---------------- */
async function pollServer() {
  const st = await api.server_status();
  if (st.recovered) toast(L("Model vừa bị văng (thường do card hết bộ nhớ), Tiểu Tuyết đang tự bật lại. Đợi chút rồi hỏi lại nhé.", "The model just crashed (usually the GPU ran out of memory). Tiểu Tuyết is restarting it; wait a moment and ask again."), 8000);
  const dot = $("srvDot"), txt = $("srvText"), btn = $("srvBtn");
  S.ready = st.ready;
  dot.className = "dot " + (st.ready ? "ok" : st.loading ? "load" : "off");
  txt.textContent = st.ready ? L("Qwen4 · AI LOCAL đang chạy", "Qwen4 · local AI running") : st.loading ? L("Đang nạp model…", "Loading model…") : L("Model đang tắt", "Model is off");
  btn.hidden = st.loading;
  btn.textContent = st.running ? L("Tắt model", "Stop model") : L("Bật model", "Start model");
  $("sendBtn").disabled = !st.ready || S.streaming;
}
async function toggleServer() {
  const st = await api.server_status();
  $("srvBtn").hidden = true;
  if (st.running) { await api.server_stop(); toast(L("Đã tắt model, trả RAM/VRAM cho máy", "Model stopped, RAM/VRAM freed")); }
  else { await api.server_start(); toast(L("Đang nạp model, chờ chút…", "Loading the model, one moment…")); }
  pollServer();
}


/* ---------------- Hội thoại ---------------- */
async function refreshConvs() {
  if (S.searchQ) return renderSearch();
  const list = await api.list_conversations(S.project || null);
  const proj = S.projects.find((p) => p.id === S.project);
  $("histLabel").textContent = proj ? L(`Trong dự án ${proj.name}`, `In project ${proj.name}`) : L("Lịch sử", "History");
  const nav = $("convList"); nav.innerHTML = "";
  if (!list.length && proj) nav.innerHTML = `<div class="search-empty">${L("Chưa có cuộc chat nào trong dự án này", "No chats in this project yet")}</div>`;
  for (const c of list) {
    const b = document.createElement("div");
    b.className = "conv"; b.dataset.id = c.id; b.tabIndex = 0; b.role = "button";
    b.innerHTML = `<span class="t">${escH(c.title)}</span><button class="x" title="${L("Xoá", "Delete")}" aria-label="${L("Xoá", "Delete")}">×</button>`;
    b.onclick = (e) => { if (!e.target.classList.contains("x")) openConv(c.id); };
    b.onkeydown = (e) => { if (e.key === "Enter") openConv(c.id); };
    b.querySelector(".x").onclick = async () => { if (!confirm(L(`Xoá cuộc trò chuyện "${c.title}"?`, `Delete the chat "${c.title}"?`))) return; await api.delete_conversation(c.id); if (S.conv === c.id) $("btnNew").click(); refreshConvs(); };
    nav.appendChild(b);
  }
  markActive();
}
window.onConversationsChanged = refreshConvs;
function markActive() { document.querySelectorAll(".conv").forEach((el) => el.classList.toggle("active", +el.dataset.id === S.conv)); }

async function openConv(id) {
  if (S.streaming) return;
  S.conv = id; store("conv", String(id)); markActive(); showView("chat");
  const msgs = await api.get_messages(id);
  $("msgs").innerHTML = "";
  showEmpty(!msgs.length);
  for (const m of msgs) {
    if (m.role === "user") renderUserBubble(addUser("").querySelector(".bubble"), m.content);
    else { const el = addAI(); fillAI(el, m.content, m.reasoning, false); if (m.tok_s) addMeta(el, [`${m.tok_s.toFixed(1)} tok/s`]); }
  }
  scrollDown(true);
  refreshCtx();
}

function addUser(text) {
  const d = document.createElement("div");
  d.className = "msg user"; d.innerHTML = `<div class="bubble"></div>`;
  d.querySelector(".bubble").textContent = text;
  $("msgs").appendChild(d); return d;
}
function addAI() {
  const d = document.createElement("div");
  d.className = "msg ai";
  d.innerHTML = `<div class="av"><img src="${escH((S.cfg && S.cfg.avatar) || "qwen4-35b-a3b-desktop-ui-avatar.svg")}" alt=""></div><div class="body"><details class="think" hidden><summary>${L("Suy nghĩ", "Thinking")}</summary><div class="tx"></div></details><div class="tools"></div><div class="md"></div><div class="acts" hidden><button class="copy" type="button" data-c>Copy</button><button class="copy" type="button" data-x="docx" title="${L("Lưu câu trả lời ra file Word", "Save this answer as a Word file")}">Word</button><button class="copy" type="button" data-x="pdf" title="${L("Lưu câu trả lời ra file PDF", "Save this answer as a PDF file")}">PDF</button></div></div>`;
  d.querySelector("[data-c]").onclick = (e) => copyText(d._raw || "", e.currentTarget);
  wireActs(d);
  $("msgs").appendChild(d); return d;
}
function fillAI(el, content, reasoning, live) {
  const th = el.querySelector(".think");
  if (reasoning) {
    th.hidden = false; th.querySelector(".tx").textContent = reasoning;
    th.classList.toggle("live", live && !content);
    th.querySelector("summary").textContent = live && !content ? L("Đang suy nghĩ…", "Thinking…") : L(`Suy nghĩ (${reasoning.length} ký tự)`, `Thinking (${reasoning.length} chars)`);
  }
  const md = el.querySelector(".md");
  md.innerHTML = renderMD(content || "");
  md.classList.toggle("caret", live);
  el._raw = content || "";
  el.querySelector(".acts").hidden = live || !content;
  if (!live) md.querySelectorAll("pre").forEach((pre) => {
    const b = document.createElement("button"); b.type = "button"; b.className = "copy code"; b.textContent = "Copy";
    const code = pre.querySelector("code");
    const src = code ? code.innerText : pre.innerText;  // lấy trước khi gắn nút để không dính chữ "Copy"
    b.onclick = () => copyText(src, b); pre.appendChild(b);
  });
}
async function copyText(t, btn) {
  try { await navigator.clipboard.writeText(t); }
  catch { const ta = document.createElement("textarea"); ta.value = t; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove(); }
  if (btn) { const o = btn.textContent; btn.textContent = L("Đã copy ✓", "Copied ✓"); btn.classList.add("done"); setTimeout(() => { btn.textContent = o; btn.classList.remove("done"); }, 1400); }
}
function addMeta(el, pills, cls = "") {
  const m = document.createElement("div"); m.className = "meta";
  m.innerHTML = pills.map((p) => typeof p === "string" && !p.startsWith("<span") ? `<span class="pill ${cls}">${escH(p)}</span>` : p).join("");
  el.querySelector(".body").appendChild(m);
}

// send() nằm trong send.js

/* ---------------- Token đã burn ---------------- */
const fmtTok = (n) => n >= 1e6 ? (n / 1e6).toFixed(2) + "M" : n >= 1e4 ? (n / 1e3).toFixed(1) + "k" : n.toLocaleString(LOC());
const KIND = () => ({ chat: "Chat", "ky-uc": L("Rút ký ức", "Memory extraction"), "dat-ten": L("Đặt tên", "Titling"), "do-toc-do": L("Đo tốc độ", "Speed test") });
async function refreshUsage(bump) {
  const u = await api.usage_summary();
  $("burnTotal").textContent = fmtTok(u.total);
  $("burnToday").textContent = fmtTok(u.today);
  const kind = KIND(), lc = LOC();
  $("burn").title = L(`Tổng ${u.total.toLocaleString(lc)} token\n· đọc: ${u.prompt.toLocaleString(lc)}\n· viết: ${u.gen.toLocaleString(lc)}\n\n`, `Total ${u.total.toLocaleString(lc)} tokens\n· read: ${u.prompt.toLocaleString(lc)}\n· written: ${u.gen.toLocaleString(lc)}\n\n`) +
    Object.entries(u.by_kind).map(([k, n]) => `${kind[k] || k}: ${n.toLocaleString(lc)}`).join("\n");
  if (bump) { const b = $("burn"); b.classList.remove("bump"); void b.offsetWidth; b.classList.add("bump"); }
}
window.onUsageChanged = () => refreshUsage(true);

/* ---------------- Ký ức ---------------- */
const NGAN = () => ({ "ho-so": L("Hồ sơ", "Profile"), "du-an": L("Dự án", "Projects"), "viec-hen": L("Việc hẹn", "To-dos") });
S.memTab = "ho-so";
window.onMemoriesAdded = (events) => {
  for (const ev of events) {
    const head = ev.kieu === "sua" ? L("Đã sửa ký ức", "Memory updated") : ev.kieu === "cho" ? L("Đang cân nhắc", "Considering") : L("Đã nhớ", "Remembered");
    const t = toast(`<b>${head}:</b> ${escH(ev.text)} <button class="t-undo" type="button">${L("Bỏ", "Undo")}</button>`, 9000);
    const btn = t.querySelector(".t-undo");
    if (ev.kieu === "sua") btn.remove();
    else btn.onclick = async () => { await api.delete_memory(ev.id); t.remove(); refreshMemories(); };
  }
  refreshMemories();
};
async function refreshMemories() {
  S.memories = await api.list_memories();
  $("memCount").textContent = S.memories.filter((m) => m.trang_thai === "that").length;
  if (!$("empty").hidden) renderBoot();
  renderMemories();
}
function memTabOf(m) { return m.trang_thai === "that" ? m.ngan : m.trang_thai; }
function setMemTab(t) {
  S.memTab = t;
  $("memTabs").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.t === t));
  $("memDue").hidden = t !== "viec-hen";
  $("memAdd").hidden = t === "cho" || t === "sap-quen";
  renderMemories();
}
const fmtD = (ts) => ts ? new Date(ts * 1000).toLocaleDateString(LOC(), { day: "2-digit", month: "2-digit" }) : "";
function renderMemories() {
  const counts = {};
  for (const m of S.memories) counts[memTabOf(m)] = (counts[memTabOf(m)] || 0) + 1;
  $("memTabs").querySelectorAll("button").forEach((b) => (b.querySelector("span").textContent = counts[b.dataset.t] || ""));
  const q = $("memFilter").value.trim().toLowerCase();
  const list = $("memList"); list.innerHTML = "";
  const items = S.memories.filter((m) => memTabOf(m) === S.memTab && (!q || m.text.toLowerCase().includes(q)));
  if (!items.length) {
    const empty = { "cho": L("Không có gì đang cân nhắc.", "Nothing under consideration."), "sap-quen": L("Không có ký ức nào sắp quên.", "No memories are fading."), "viec-hen": L("Chưa có việc hẹn nào.", "No to-dos yet.") }[S.memTab] || L("Chưa có ký ức nào.", "No memories yet.");
    list.innerHTML = `<li class="mem-empty">${q ? L("Không có ký ức nào khớp.", "No matching memories.") : empty}</li>`; return;
  }
  for (const m of items) {
    const li = document.createElement("li"); li.className = "mem";
    const info = [m.source === "tay" ? L("tự thêm", "added by you") : L("tự nhớ", "picked up"), L("từ ", "since ") + fmtD(m.created)];
    if (m.han) info.push(L("hạn ", "due ") + (LANG === "vi" ? m.han.split("-").reverse().slice(0, 2).join("/") : m.han.split("-").slice(1).join("/")));
    if (m.uses) info.push(L(`dùng ${m.uses} lần`, `used ${m.uses}×`));
    if (m.ghi_chu) info.push(m.ghi_chu);
    if (m.trang_thai !== "that") info.push(NGAN()[m.ngan]);
    li.innerHTML = `<div class="mem-main"><span class="txt" contenteditable="true" spellcheck="false"></span><div class="mem-info"></div></div><div class="mem-act"></div>`;
    const tx = li.querySelector(".txt"); tx.textContent = m.text;
    li.querySelector(".mem-info").textContent = info.join(" · ");
    tx.onblur = async () => { const v = tx.textContent.trim(); if (v && v !== m.text) { await api.update_memory(m.id, v); m.text = v; toast(L("Đã sửa ký ức", "Memory updated")); } };
    tx.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); tx.blur(); } };
    const act = li.querySelector(".mem-act");
    const btn = (label, cls, fn) => { const b = document.createElement("button"); b.type = "button"; b.className = "btn-ghost " + cls; b.textContent = label; b.onclick = fn; act.appendChild(b); };
    if (m.trang_thai === "cho") btn(L("Nhớ luôn", "Remember"), "ok", async () => { await api.set_memory(m.id, { trang_thai: "that" }); refreshMemories(); });
    if (m.trang_thai === "sap-quen") btn(L("Giữ", "Keep"), "ok", async () => { await api.set_memory(m.id, { trang_thai: "that", han: null }); refreshMemories(); });
    if (m.trang_thai === "that") {
      const sel = document.createElement("select"); sel.className = "mem-ngan"; sel.title = L("Chuyển ngăn", "Move to section");
      sel.innerHTML = Object.entries(NGAN()).map(([k, v]) => `<option value="${k}"${k === m.ngan ? " selected" : ""}>${v}</option>`).join("");
      sel.onchange = async () => { await api.set_memory(m.id, { ngan: sel.value }); refreshMemories(); };
      act.appendChild(sel);
    }
    btn(m.trang_thai === "cho" ? L("Bỏ", "Dismiss") : L("Xoá", "Delete"), "del", async () => { await api.delete_memory(m.id); refreshMemories(); });
    list.appendChild(li);
  }
}

/* ---------------- Skills ---------------- */
let editingSlug = null;
async function refreshSkills() {
  S.skills = await api.list_skills();
  $("skillCount").textContent = S.skills.filter((x) => x.enabled).length;
  if (!$("empty").hidden) renderBoot();
  const box = $("skillList"); box.innerHTML = "";
  if (!S.skills.length) { box.innerHTML = `<div class="mem-empty">${L("Chưa có skill nào.", "No skills yet.")}</div>`; return; }
  for (const k of S.skills) {
    const d = document.createElement("div");
    d.className = "sk" + (k.enabled ? "" : " off");
    d.innerHTML = `<div class="sk-head"><code></code><span class="sk-used"></span>
      <label class="sw" title="${L("Bật / tắt", "On / off")}"><input type="checkbox"><i></i></label>
      <button class="btn-ghost" data-a="edit">${L("Sửa", "Edit")}</button><button class="btn-ghost" data-a="del">${L("Xoá", "Delete")}</button></div>
      <div class="sk-desc"></div><details><summary>${L("Xem các bước", "Show steps")}</summary><pre></pre></details>`;
    d.querySelector("code").textContent = k.slug;
    d.querySelector(".sk-used").textContent = k.used ? L(`đã dùng ${k.used} lần`, `used ${k.used}×`) : L("chưa dùng", "not used yet");
    d.querySelector(".sk-desc").textContent = k.description;
    d.querySelector("pre").textContent = k.steps;
    const cb = d.querySelector("input"); cb.checked = k.enabled;
    cb.onchange = async () => { await api.toggle_skill(k.slug, cb.checked); refreshSkills(); };
    d.querySelector('[data-a="edit"]').onclick = () => editSkill(k);
    d.querySelector('[data-a="del"]').onclick = async () => { if (!confirm(L(`Xoá skill "${k.slug}"?`, `Delete skill "${k.slug}"?`))) return; await api.delete_skill(k.slug); toast(L("Đã xoá skill", "Skill deleted")); refreshSkills(); };
    box.appendChild(d);
  }
}
window.onSkillsChanged = () => { refreshSkills(); toast(`<b>${L("Đã lưu skill mới", "New skill saved")}</b>`); };
function editSkill(k) {
  editingSlug = k ? k.slug : null;
  $("skName").value = k ? k.slug : ""; $("skDesc").value = k ? k.description : ""; $("skSteps").value = k ? k.steps : "";
  $("skillForm").hidden = false; $("skName").focus();
}
async function saveSkillForm(e) {
  e.preventDefault();
  const r = await api.save_skill($("skName").value, $("skDesc").value, $("skSteps").value, editingSlug);
  if (!r.ok) { toast(escH(r.result)); return; }
  $("skillForm").hidden = true; toast(L(`Đã lưu skill <b>${escH(r.slug)}</b>`, `Skill <b>${escH(r.slug)}</b> saved`)); refreshSkills();
}

/* ---------------- Đo tốc độ ---------------- */
const ARC = 251.3;
function setGauge(id, val, max) { $(id).style.strokeDashoffset = ARC * (1 - Math.min(1, val / max)); }
async function runBench() {
  if (!S.ready) { toast(L("Bật model trước rồi mới đo được", "Start the model first, then run the test")); return; }
  if (S.streaming) { toast(L("Đang trả lời, đo sau nhé", "Busy answering, test again later")); return; }
  const btn = $("benchBtn"); btn.disabled = true; btn.textContent = L("Đang đo…", "Testing…");
  $("bState").textContent = L("Đang đo (~30 giây)", "Testing (~30 seconds)");
  setGauge("gGen", 0, 1); setGauge("gPrompt", 0, 1); $("gGenVal").textContent = "…"; $("gPromptVal").textContent = "…";
  const r = await api.benchmark();
  btn.disabled = false; btn.textContent = L("Đo lại", "Test again");
  if (r.error) { $("bState").textContent = L("Lỗi", "Error"); toast(escH(r.error)); return; }
  countUp("gGenVal", r.gen); countUp("gPromptVal", r.prompt);
  setGauge("gGen", r.gen, 100); setGauge("gPrompt", r.prompt, 1000);
  $("bVram").textContent = r.stats.vram_used != null ? `${r.stats.vram_used}/${Math.round(r.stats.vram_total)} GB` : "–";
  $("bGpu").textContent = r.stats.gpu_name || "–";
  $("bModel").textContent = r.stats.model || "–";
  $("bRam").textContent = r.stats.server_ram != null ? `${r.stats.server_ram} GB` : "–";
  $("bState").textContent = L(`Xong · đọc ${r.prompt_tokens} token`, `Done · read ${r.prompt_tokens} tokens`);
  refreshBench();
}
function countUp(id, to) {
  const el = $(id), t0 = performance.now(), dur = 1100;
  const step = (t) => { const k = Math.min(1, (t - t0) / dur); el.textContent = (to * (1 - Math.pow(1 - k, 3))).toFixed(1); if (k < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}
async function refreshBench() {
  const rows = await api.list_benchmarks();
  $("benchHist").innerHTML = rows.length ? rows.map((r) => `<tr><td>${new Date(r.created * 1000).toLocaleString(LOC())}</td><td>${r.gen_tok_s} tok/s</td><td>${r.prompt_tok_s} tok/s</td><td>${(r.vram_mb / 1024).toFixed(1)} GB</td><td>${r.ram_gb ?? "–"} GB</td></tr>`).join("")
    : `<tr><td colspan="5" style="color:var(--muted)">${L("Chưa đo lần nào.", "No tests yet.")}</td></tr>`;
  if ($("bGpu").textContent === "–") {
    api.stats().then((st) => {
      if ($("bGpu").textContent !== "–") return;
      $("bGpu").textContent = st.gpu_name || "–";
      $("bModel").textContent = st.model || "–";
      $("bVram").textContent = st.vram_used != null ? `${st.vram_used}/${Math.round(st.vram_total)} GB` : "–";
      $("bRam").textContent = st.server_ram != null ? `${st.server_ram} GB` : "–";
    });
  }
  if (rows.length && $("gGenVal").textContent === "–") {
    const r = rows[0];
    $("gGenVal").textContent = r.gen_tok_s; $("gPromptVal").textContent = r.prompt_tok_s;
    setGauge("gGen", r.gen_tok_s, 100); setGauge("gPrompt", r.prompt_tok_s, 1000);
  }
}
