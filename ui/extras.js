/* ---------------- Dự án, tìm kiếm, xuất file, cài đặt ---------------- */
S.project = +load("project") || 0;
S.projects = [];
S.searchQ = "";

/* ===== Dự án ===== */
async function refreshProjects() {
  S.projects = await api.list_projects();
  if (S.project && !S.projects.some((p) => p.id === S.project)) { S.project = 0; store("project"); }
  const sel = $("projSel");
  sel.innerHTML = `<option value="0">${L("Tất cả cuộc chat", "All chats")}</option>` +
    S.projects.map((p) => `<option value="${p.id}">📁 ${escH(p.name)}${p.n ? ` (${p.n})` : ""}</option>`).join("") +
    `<option value="new">${L("+ Dự án mới…", "+ New project…")}</option>`;
  sel.value = String(S.project);
  $("projEdit").hidden = !S.project;
}
function openProjectModal(p) {
  $("pmTitle").textContent = p ? L("Sửa dự án", "Edit project") : L("Dự án mới", "New project");
  $("pmName").value = p ? p.name : ""; $("pmFolder").value = p ? p.folder : ""; $("pmInstr").value = p ? p.instructions : "";
  $("pmDelete").hidden = !p;
  $("projForm").dataset.id = p ? p.id : "";
  $("projModal").hidden = false; $("pmName").focus();
}
$("projSel").onchange = async (e) => {
  const v = e.target.value;
  if (v === "new") { e.target.value = String(S.project); openProjectModal(null); return; }
  S.project = +v; store("project", v === "0" ? undefined : v);
  $("projEdit").hidden = !S.project;
  $("btnNew").click();
  await refreshConvs();
};
$("projEdit").onclick = () => openProjectModal(S.projects.find((p) => p.id === S.project));
$("pmCancel").onclick = () => { $("projModal").hidden = true; };
$("projForm").onsubmit = async (e) => {
  e.preventDefault();
  const id = +$("projForm").dataset.id || null;
  const r = await api.save_project(id, $("pmName").value, $("pmInstr").value, $("pmFolder").value);
  if (r.error) { toast(escH(r.error), 6000); return; }
  $("projModal").hidden = true;
  if (!id) { S.project = r.id; store("project", String(r.id)); $("btnNew").click(); toast(L("Đã tạo dự án. Cuộc chat mới sẽ nằm trong dự án này.", "Project created. New chats will go into this project.")); }
  await refreshProjects(); await refreshConvs();
};
$("pmDelete").onclick = async () => {
  const id = +$("projForm").dataset.id;
  const p = S.projects.find((x) => x.id === id);
  if (!confirm(L(`Xoá dự án "${p.name}"?\nCác cuộc chat trong dự án vẫn giữ nguyên, chỉ không còn thuộc dự án nào.`, `Delete the project "${p.name}"?\nIts chats are kept; they just won't belong to any project.`))) return;
  await api.delete_project(id);
  $("projModal").hidden = true; S.project = 0; store("project");
  await refreshProjects(); await refreshConvs();
};

/* ===== Tìm kiếm ===== */
let searchTimer = 0;
$("chatSearch").oninput = (e) => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => { S.searchQ = e.target.value.trim(); refreshConvs(); }, 220);
};
async function renderSearch() {
  const res = await api.search_chats(S.searchQ);
  const nav = $("convList"); nav.innerHTML = "";
  $("histLabel").textContent = L(`Kết quả (${res.length})`, `Results (${res.length})`);
  if (!res.length) { nav.innerHTML = `<div class="search-empty">${L(`Không thấy cuộc chat nào có "${escH(S.searchQ)}"`, `No chats contain "${escH(S.searchQ)}"`)}</div>`; return; }
  for (const c of res) {
    const b = document.createElement("div");
    b.className = "conv hit"; b.dataset.id = c.id; b.tabIndex = 0;
    b.innerHTML = `<span class="t"></span><small></small>`;
    b.querySelector(".t").textContent = c.title;
    b.querySelector("small").textContent = c.snippet || L("khớp tiêu đề", "title match");
    b.onclick = () => openConv(c.id);
    nav.appendChild(b);
  }
  markActive();
}

/* ===== Nút dưới câu trả lời: Word, PDF ===== */
function convTitle() {
  const el = document.querySelector(`.conv[data-id="${S.conv}"] .t`);
  return el ? el.textContent : (S.cfg && (S.cfg.app_name || S.cfg.ten)) || "chat";
}
function downloadB64(name, b64) {
  const a = document.createElement("a");
  a.href = "data:application/octet-stream;base64," + b64; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
}
async function exportReply(el, fmt, btn) {
  const o = btn.textContent; btn.textContent = L("đang xuất…", "exporting…"); btn.disabled = true;
  try {
    const r = await api.export_reply(el._raw || "", fmt, convTitle());
    if (r.error) { toast(escH(r.error), 6000); return; }
    if (window.__REMOTE__) { downloadB64(r.name, r.b64); return; }
    const s = await api.save_export(r.name, r.b64);
    if (s && s.path) toast(L(`Đã lưu <b>${escH(s.path)}</b>`, `Saved <b>${escH(s.path)}</b>`), 6000);
  } finally { btn.textContent = o; btn.disabled = false; }
}
function wireActs(el) {
  el.querySelectorAll(".acts [data-x]").forEach((b) => {
    b.onclick = () => exportReply(el, b.dataset.x, b);
  });
}

/* ===== Cài đặt ===== */
async function refreshSettings() {
  const s = S.settings = await api.get_settings();
  $("langSel").value = s.lang || (S.cfg && S.cfg.lang) || LANG;
  renderAgents();
  if (!window.__REMOTE__) {
    $("rmPort").value = s.remote.port; $("rmOn").checked = s.remote.on;
    $("rmPw").placeholder = s.remote.has_pw ? L("để trống nếu giữ mật khẩu cũ", "leave empty to keep the current one") : L("đặt mật khẩu", "set a password");
    renderRemote(s.remote);
  }
}
function renderRemote(r) {
  const box = $("rmAddrs");
  if (!r.on) { box.innerHTML = r.has_pw ? `<span class="muted">${L("Đang tắt.", "Off.")}</span>` : `<span class="muted">${L("Đặt mật khẩu rồi bật công tắc.", "Set a password, then flip the switch.")}</span>`; return; }
  box.innerHTML = L(`<b>Đang mở.</b> Trên máy kia, mở trình duyệt và vào:`, `<b>On.</b> On the other device, open a browser and go to:`) +
    r.addrs.map((a) => `<code>http://${a}:${r.port}</code>${a.startsWith("100.") ? " <span class='muted'>(Tailscale)</span>" : ` <span class='muted'>${L("(mạng nhà)", "(home network)")}</span>`}`).join("") +
    `<span class="muted small">${L("Lần đầu Windows có thể hỏi cho phép qua tường lửa, bấm Cho phép.", "The first time, Windows may ask to allow it through the firewall; click Allow.")}</span>`;
}
$("rmOn").onchange = async (e) => {
  const r = await api.set_remote(e.target.checked, +$("rmPort").value || 8765, $("rmPw").value);
  if (r.error) { toast(escH(r.error), 6000); e.target.checked = !e.target.checked; return; }
  $("rmPw").value = "";
  renderRemote(r);
  toast(r.on ? L("Đã mở truy cập từ xa", "Remote access turned on") : L("Đã tắt truy cập từ xa", "Remote access turned off"));
};
$("langSel").onchange = async (e) => {
  const r = await api.set_lang(e.target.value);
  setLang((r && r.lang) || e.target.value);
  location.reload();
};
$("btnSetup").onclick = () => openSetup(true);
$("btnBackup").onclick = async () => {
  const r = await api.backup_data();
  if (r && r.path) toast(L(`Đã sao lưu vào <b>${escH(r.path)}</b>`, `Backed up to <b>${escH(r.path)}</b>`), 7000);
};
$("btnRestore").onclick = async () => {
  if (!confirm(L("Khôi phục sẽ thay toàn bộ cuộc chat, ký ức và dự án hiện tại bằng dữ liệu trong file sao lưu.\nDữ liệu hiện tại được tự sao lưu trước vào thư mục data.\n\nTiếp tục?", "Restoring replaces all current chats, memories and projects with the data in the backup file.\nYour current data is backed up first into the data folder.\n\nContinue?"))) return;
  const r = await api.restore_data();
  if (!r || r.cancel) return;
  if (r.error) { toast(escH(r.error), 7000); return; }
  toast(L(`Đã khôi phục. Dữ liệu cũ được giữ ở data/${escH(r.kept)}`, `Restored. Your previous data is kept in data/${escH(r.kept)}`), 8000);
  S.conv = null; store("conv"); $("btnNew").click();
  await refreshProjects(); await refreshConvs(); await refreshMemories(); await refreshSkills();
};

/* ===== Dùng với Pi / OpenCode ===== */
const AGENT_MODEL = "qwen4-35b-a3b";
function agentCfg(kind) {
  const base = ((S.cfg && S.cfg.base) || "http://127.0.0.1:8080") + "/v1", ctx = (S.cfg && S.cfg.ctx) || 131072;
  const out = Math.min(32768, Math.floor(ctx / 4));
  if (kind === "pi") return JSON.stringify({ providers: { "llama-cpp": {
    baseUrl: base, api: "openai-completions", apiKey: "local",
    models: [{ id: AGENT_MODEL, name: "Qwen4-35B-A3B (local)", contextWindow: ctx, maxTokens: out,
      input: ["text", "image"], reasoning: true,
      // the chat template accepts low, high and xhigh only
      thinkingLevelMap: { minimal: null, low: "low", medium: null, high: "high", xhigh: "xhigh" } }] } } }, null, 2);
  return JSON.stringify({ $schema: "https://opencode.ai/config.json", provider: { "llama.cpp": {
    npm: "@ai-sdk/openai-compatible", name: "llama.cpp (local)", options: { baseURL: base },
    models: { [AGENT_MODEL]: { name: "Qwen4-35B-A3B (local)", limit: { context: ctx, output: out } } } } } }, null, 2);
}
function renderAgents() {
  const base = ((S.cfg && S.cfg.base) || "http://127.0.0.1:8080") + "/v1", ctx = (S.cfg && S.cfg.ctx) || 131072;
  $("agentInfo").innerHTML = `<code>${escH(base)}</code> · <code>${AGENT_MODEL}</code> · context <code>${Math.round(ctx / 1024)}k</code>`;
  $("agentFiles").innerHTML = L(
    `Pi: dán vào <code>%USERPROFILE%\\.pi\\agent\\models.json</code>, rồi gõ <code>/model</code> trong Pi để chọn. OpenCode: dán vào <code>opencode.json</code> ở thư mục dự án (hoặc <code>%USERPROFILE%\\.config\\opencode\\opencode.json</code>), rồi chọn model bằng <code>/models</code>. File đã có sẵn nội dung thì chỉ ghép phần provider vào.`,
    `Pi: paste into <code>%USERPROFILE%\\.pi\\agent\\models.json</code>, then type <code>/model</code> in Pi to pick it. OpenCode: paste into <code>opencode.json</code> in your project folder (or <code>%USERPROFILE%\\.config\\opencode\\opencode.json</code>), then pick the model with <code>/models</code>. If the file already has settings, merge in just the provider part.`);
}
$("btnCopyPi").onclick = (e) => copyText(agentCfg("pi"), e.currentTarget);
$("btnCopyOc").onclick = (e) => copyText(agentCfg("opencode"), e.currentTarget);
