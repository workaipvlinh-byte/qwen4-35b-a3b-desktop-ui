/* ---------------- Đính kèm file + thanh đo context ---------------- */
S.att = [];
const IMG_MAX = 1600; // thu nhỏ ảnh to cho model đỡ tốn token

function fmtSize(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }
function readAs(file, how) {
  return new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => bad(r.error); r[how](file); });
}
async function shrinkImage(dataUrl) {
  const img = new Image(); img.src = dataUrl; await img.decode();
  const k = Math.min(1, IMG_MAX / Math.max(img.width, img.height));
  if (k === 1 && dataUrl.length < 2_500_000) return dataUrl;
  const c = document.createElement("canvas"); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL("image/jpeg", 0.88);
}

async function addFiles(files) {
  for (const f of files) {
    if (S.att.length >= 10) { toast(L("Tối đa 10 file mỗi lần gửi", "At most 10 files per message")); break; }
    if (f.size > 60 * 1048576) { toast(L(`<b>${escH(f.name)}</b> nặng quá (trên 60 MB)`, `<b>${escH(f.name)}</b> is too large (over 60 MB)`)); continue; }
    const it = { name: f.name || L("anh-dan.png", "pasted-image.png"), size: f.size, pending: true, kind: f.type.startsWith("image/") ? "img" : "text" };
    S.att.push(it); renderAtt();
    try {
      if (it.kind === "img") {
        it.dataUrl = await shrinkImage(await readAs(f, "readAsDataURL"));
        it.info = L("ảnh", "image");
      } else {
        const b64 = (await readAs(f, "readAsDataURL")).split(",")[1] || "";
        const r = await api.extract_file(it.name, b64);
        if (!r.ok) { it.error = r.error; toast(`<b>${escH(it.name)}</b>: ${escH(r.error)}`, 7000); }
        else { it.text = r.text; it.info = r.info; }
      }
    } catch (e) { it.error = L("Không đọc được file", "Could not read the file"); }
    it.pending = false;
    if (it.error) S.att.splice(S.att.indexOf(it), 1);
    renderAtt();
  }
}

function renderAtt() {
  const box = $("attList"); box.innerHTML = "";
  box.hidden = !S.att.length;
  S.att.forEach((it, i) => {
    const d = document.createElement("div"); d.className = "att" + (it.pending ? " pending" : "");
    d.innerHTML = it.kind === "img" && it.dataUrl ? `<img alt="">` : `<span class="att-ic">${(it.name.split(".").pop() || "file").slice(0, 4)}</span>`;
    if (it.kind === "img" && it.dataUrl) d.querySelector("img").src = it.dataUrl;
    d.insertAdjacentHTML("beforeend", `<span class="att-tx"><b></b><small></small></span><button type="button" class="att-x" aria-label="${L("Bỏ", "Remove")}">×</button>`);
    d.querySelector("b").textContent = it.name;
    d.querySelector("small").textContent = it.pending ? L("đang đọc…", "reading…") : `${it.info || ""} · ${fmtSize(it.size)}`;
    d.querySelector(".att-x").onclick = () => { S.att.splice(i, 1); renderAtt(); };
    box.appendChild(d);
  });
}

/* Ghép file vào tin nhắn. Trả về chữ lưu lại (có nội dung file) và danh sách ảnh gửi kèm lượt này. */
function takeAttachments(text) {
  const ready = S.att.filter((x) => !x.pending);
  let full = text;
  const images = [];
  for (const it of ready) {
    if (it.kind === "img") { images.push(it); full += `\n\n[${L("Ảnh", "Image")}: ${it.name}]`; }
    else full += `\n\n<tep ten="${it.name.replace(/"/g, "'")}">\n${it.text}\n</tep>`;
  }
  S.att = []; renderAtt();
  return { full: full.trim(), images };
}

/* Hiện tin người dùng: file thành thẻ gọn, ảnh thành hình nhỏ */
function renderUserBubble(bubble, content, images) {
  const files = [];
  let txt = content.replace(/\n*<tep ten="([^"]*)"[^>]*>[\s\S]*?<\/tep>/g, (_, n) => { files.push(n); return ""; });
  const imgs = [];
  txt = txt.replace(/\n*\[(?:Ảnh|Image): ([^\]]*)\]/g, (_, n) => { imgs.push(n); return ""; }).trim();
  bubble.textContent = txt;
  if (!files.length && !imgs.length) return;
  const row = document.createElement("div"); row.className = "att-row";
  for (const n of files) { const s = document.createElement("span"); s.className = "att-chip"; s.textContent = "📄 " + n; row.appendChild(s); }
  imgs.forEach((n, i) => {
    const src = images && images[i] && images[i].dataUrl;
    if (src) { const im = document.createElement("img"); im.src = src; im.alt = n; im.title = n; row.appendChild(im); }
    else { const s = document.createElement("span"); s.className = "att-chip"; s.textContent = "🖼 " + n; row.appendChild(s); }
  });
  bubble.appendChild(row);
}

/* ---- kéo thả, dán, nút ghim ---- */
(function () {
  let depth = 0;
  const veil = $("dropVeil");
  const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
  window.addEventListener("dragenter", (e) => { if (!hasFiles(e)) return; e.preventDefault(); depth++; veil.hidden = false; });
  window.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener("dragleave", (e) => { if (!hasFiles(e)) return; depth = Math.max(0, depth - 1); if (!depth) veil.hidden = true; });
  window.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault(); depth = 0; veil.hidden = true;
    showView("chat"); addFiles([...e.dataTransfer.files]); $("input").focus();
  });
  $("input").addEventListener("paste", (e) => {
    const fs = [...(e.clipboardData && e.clipboardData.files || [])];
    if (fs.length) { e.preventDefault(); addFiles(fs); }
  });
  $("attBtn").onclick = () => $("attFile").click();
  $("attFile").onchange = (e) => { addFiles([...e.target.files]); e.target.value = ""; };
  $("ctxCompact").onclick = async () => {
    if (!S.conv || S.streaming) return;
    const b = $("ctxCompact"); b.disabled = true; b.textContent = L("đang tóm tắt…", "summarizing…");
    try { const ok = await api.compact_now(S.conv); if (!ok) toast(L("Cuộc trò chuyện còn ngắn, chưa cần tóm tắt", "This chat is still short, no need to summarize yet")); }
    finally { b.disabled = false; b.textContent = L("Tóm tắt", "Summarize"); refreshCtx(); }
  };
})();

/* ---- thanh đo context ---- */
function setCtx(tokens, summarized, exact) {
  const max = (S.cfg && S.cfg.ctx) || 131072;
  const m = $("ctxMeter");
  if (!S.conv || !tokens) { m.hidden = true; return; }
  m.hidden = false;
  const pct = Math.min(100, (tokens / max) * 100);
  $("ctxFill").style.width = pct.toFixed(1) + "%";
  m.classList.toggle("warn", pct >= 60); m.classList.toggle("full", pct >= 85);
  const k = (n) => (n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + "k" : String(n));
  $("ctxText").textContent = `${exact ? "" : "~"}${k(tokens)} / ${k(max)}${summarized ? L(" · đã tóm tắt phần đầu", " · earlier part summarized") : ""}`;
}
async function refreshCtx() {
  if (!S.conv) { setCtx(0); return; }
  const r = await api.context_info(S.conv);
  setCtx(r.est_tokens, r.summarized, false);
}
window.onCompacted = (convId, n) => {
  if (convId === S.conv) { toast(L(`Đã nén ${n} tin cũ thành bản tóm tắt, Tiểu Tuyết vẫn nhớ ý chính`, `Compressed ${n} older messages into a summary; Tiểu Tuyết still remembers the key points`)); refreshCtx(); }
};
