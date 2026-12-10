/* ---------------- Gửi & stream, có vòng gọi công cụ file ---------------- */
const TOOL_ICON = {
  list_dir: '<path d="M3 6h7l2 2h9v11H3z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
  read_file: '<path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
  search_files: '<circle cx="11" cy="11" r="6" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="m16 16 4 4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
  create_folder: '<path d="M3 6h7l2 2h9v11H3zM12 11v5M9.5 13.5h5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
  write_file: '<path d="M6 3h8l4 4v14H6zM14 3v4h4M12 11v6M9 14h6" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
  edit_file: '<path d="M4 20h4L19 9l-4-4L4 16zM13 7l4 4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
  use_skill: '<path d="M13 3 5 14h6l-1 7 8-11h-6z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
  save_skill: '<path d="M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
};
const MAX_STEPS = 12;

async function streamOnce(messages, tools, onDelta) {
  const body = { messages, stream: true };
  if (tools && tools.length) body.tools = tools;
  if (S.effort === "off") Object.assign(body, { chat_template_kwargs: { enable_thinking: false, reasoning_effort: "off" }, temperature: 0.7, top_p: 0.8, top_k: 20, presence_penalty: 1.5 });
  else Object.assign(body, { chat_template_kwargs: { reasoning_effort: S.effort } });
  const res = await fetch(S.cfg.base + "/v1/chat/completions", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: S.abort.signal,
  });
  if (!res.ok) throw new Error(`${L("Lỗi", "Error")} ${res.status}: ${(await res.text()).slice(0, 200)}`);
  const out = { content: "", reasoning: "", calls: [], timings: null };
  const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1);
      if (!line.startsWith("data:")) continue;
      const data = line.slice(5).trim();
      if (data === "[DONE]") continue;
      let j; try { j = JSON.parse(data); } catch { continue; }
      if (j.timings) out.timings = j.timings;
      const d = j.choices && j.choices[0] && j.choices[0].delta;
      if (!d) continue;
      const r = d.reasoning_content || d.reasoning;
      if (r) out.reasoning += r;
      if (d.content) out.content += d.content;
      if (d.tool_calls) for (const tc of d.tool_calls) {
        const i = tc.index ?? 0;
        const c = out.calls[i] || (out.calls[i] = { id: "", type: "function", function: { name: "", arguments: "" } });
        if (tc.id) c.id = tc.id;
        if (tc.function && tc.function.name) c.function.name += tc.function.name;
        if (tc.function && tc.function.arguments) c.function.arguments += tc.function.arguments;
      }
      if (r || d.content || d.tool_calls) onDelta(out);
    }
  }
  out.calls = out.calls.filter(Boolean);
  out.calls.forEach((c, i) => { if (!c.id) c.id = "call_" + Date.now() + "_" + i; });
  return out;
}

function addToolChip(el, name, target) {
  const box = el.querySelector(".tools");
  const t = document.createElement("details");
  t.className = "tool run";
  t.innerHTML = `<summary><svg viewBox="0 0 24 24">${TOOL_ICON[name] || TOOL_ICON.read_file}</svg><b></b><code></code><span class="st">${L("đang chạy…", "running…")}</span></summary><pre class="res"></pre>`;
  t.querySelector("b").textContent = ({ list_dir: L("Xem thư mục", "List folder"), read_file: L("Đọc file", "Read file"), search_files: L("Tìm", "Search"), create_folder: L("Tạo thư mục", "Create folder"), write_file: L("Ghi file", "Write file"), edit_file: L("Sửa file", "Edit file"), use_skill: L("Dùng skill", "Use skill"), save_skill: L("Lưu skill", "Save skill") })[name] || name;
  t.querySelector("code").textContent = target;
  box.appendChild(t); return t;
}
function finishToolChip(t, r, status) {
  t.classList.remove("run"); t.classList.add(r.ok ? "ok" : "bad");
  t.querySelector(".st").textContent = status || (r.ok ? L("xong", "done") : L("không được", "failed"));
  t.querySelector(".res").textContent = (r.result || "").slice(0, 1500);
}

function askApproval(name, p) {
  return new Promise((resolve) => {
    const m = $("approve");
    const isSkill = name === "save_skill";
    $("apTitle").textContent = isSkill ? (p.exists ? L("Tiểu Tuyết muốn sửa skill", "Tiểu Tuyết wants to edit a skill") : L("Tiểu Tuyết muốn lưu skill mới", "Tiểu Tuyết wants to save a new skill")) : name === "edit_file" ? L("Tiểu Tuyết muốn sửa file", "Tiểu Tuyết wants to edit a file") : p.exists ? L("Tiểu Tuyết muốn ghi đè file", "Tiểu Tuyết wants to overwrite a file") : L("Tiểu Tuyết muốn tạo file chạy được, xem kỹ trước khi đồng ý", "Tiểu Tuyết wants to create a runnable file. Check it before you allow it");
    $("apPath").textContent = p.path;
    $("apOld").textContent = (p.old || "").slice(0, 4000) || L("(trống)", "(empty)");
    $("apNew").textContent = (p.new || "").slice(0, 4000) || L("(trống)", "(empty)");
    $("apOldLbl").textContent = name === "edit_file" ? L("Đoạn cũ", "Old text") : isSkill ? L("Skill hiện tại", "Current skill") : L("Nội dung hiện tại", "Current content");
    $("apNewLbl").textContent = name === "edit_file" ? L("Thay bằng", "Replace with") : isSkill ? L("Skill sẽ lưu", "Skill to save") : L("Nội dung mới", "New content");
    m.hidden = false; $("apYes").focus();
    const done = (v) => { m.hidden = true; $("apYes").onclick = $("apNo").onclick = null; S.abort && S.abort.signal.removeEventListener("abort", onAbort); resolve(v); };
    const onAbort = () => done(false);
    S.abort && S.abort.signal.addEventListener("abort", onAbort);
    $("apYes").onclick = () => done(true);
    $("apNo").onclick = () => done(false);
  });
}

async function send() {
  const ta = $("input");
  const text = ta.value.trim();
  if ((!text && !S.att.length) || S.streaming) return;
  if (S.att.some((x) => x.pending)) { toast(L("Đợi đọc xong file đính kèm đã nhé", "Wait until the attachments finish loading")); return; }
  if (!S.ready) { toast(L("Model chưa chạy, bấm <b>Bật model</b> ở trên trước nhé", "The model isn't running. Click <b>Start model</b> at the top first")); return; }
  ta.value = ""; autosize();
  showView("chat"); showEmpty(false);
  if (!S.conv) { S.conv = await api.new_conversation(S.project || null); store("conv", String(S.conv)); await refreshConvs(); }
  const convId = S.conv;
  const att = takeAttachments(text || (S.att.length ? L("Xem giúp mình file đính kèm.", "Please take a look at the attached file.") : ""));
  const userText = att.full;
  renderUserBubble(addUser("").querySelector(".bubble"), userText, att.images); scrollDown(true);
  const ctx = await api.build_context(convId, userText);
  if (att.images.length) {  // ảnh chỉ gửi trong lượt này, không lưu vào lịch sử
    const last = ctx.messages[ctx.messages.length - 1];
    last.content = [{ type: "text", text: last.content }, ...att.images.map((im) => ({ type: "image_url", image_url: { url: im.dataUrl } }))];
  }
  setCtx(ctx.est_tokens, ctx.summarized, false);
  const tools = await api.tool_specs();
  const el = addAI(); fillAI(el, "", "", true); scrollDown(true);

  S.streaming = true; S.abort = new AbortController();
  $("sendBtn").hidden = true; $("stopBtn").hidden = false;
  const messages = ctx.messages.slice();
  let shown = "", reasoningAll = "", err = null, pN = 0, gN = 0, lastT = null, nTok = 0, t0 = 0;
  let raf = 0;

  try {
    for (let step = 0; step < MAX_STEPS; step++) {
      const prefix = shown, rPrefix = reasoningAll;
      t0 = 0; nTok = 0;  // tốc độ đo riêng từng lượt, không tính lúc chạy công cụ
      const out = await streamOnce(messages, tools, (o) => {
        if (!t0) t0 = performance.now();
        nTok++;
        const sec = (performance.now() - t0) / 1000;
        if (sec > 0.3) $("liveSpeed").textContent = `${(nTok / sec).toFixed(1)} tok/s · ${nTok} token`;
        if (!raf) raf = requestAnimationFrame(() => { raf = 0; fillAI(el, prefix + o.content, rPrefix + o.reasoning, true); scrollDown(); });
      });
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
      if (out.timings) { pN += out.timings.prompt_n || 0; gN += out.timings.predicted_n || 0; lastT = out.timings; }
      shown = prefix + (out.content ? out.content + (out.calls.length ? "\n\n" : "") : "");
      reasoningAll = rPrefix + (out.reasoning ? out.reasoning + "\n" : "");
      fillAI(el, shown, reasoningAll, !!out.calls.length);
      if (!out.calls.length) break;

      messages.push({ role: "assistant", content: out.content || "", reasoning_content: out.reasoning || undefined, tool_calls: out.calls });
      for (const c of out.calls) {
        let args = {}; try { args = JSON.parse(c.function.arguments || "{}"); } catch {}
        const target = c.function.name === "search_files" ? `"${args.text || args.name_glob || ""}" ${L("trong", "in")} ${args.path || "."}` : (args.path || args.name || ".");
        const chip = addToolChip(el, c.function.name, target);
        scrollDown();
        let r = await api.run_tool(c.function.name, c.function.arguments || "{}", false, S.conv);
        let status;
        if (r.need_approval) {
          chip.querySelector(".st").textContent = L("chờ bạn đồng ý…", "waiting for your approval…");
          const yes = await askApproval(c.function.name, r.preview);
          if (yes) r = await api.run_tool(c.function.name, c.function.arguments || "{}", true, S.conv);
          else { r = { ok: false, result: L("Người dùng KHÔNG đồng ý thay đổi này. Đừng thử lại trừ khi họ yêu cầu.", "The user did NOT approve this change. Do not try again unless they ask.") }; status = L("bị từ chối", "denied"); }
        }
        finishToolChip(chip, r, status);
        messages.push({ role: "tool", tool_call_id: c.id, content: r.result || "" });
        if (S.abort.signal.aborted) throw Object.assign(new Error("stop"), { name: "AbortError" });
      }
    }
  } catch (e) {
    if (e.name !== "AbortError") err = e.message || String(e);
  }
  if (raf) cancelAnimationFrame(raf);
  S.streaming = false; S.abort = null;
  $("sendBtn").hidden = false; $("stopBtn").hidden = true; $("liveSpeed").textContent = "";
  fillAI(el, shown || (err ? "" : L("_(đã dừng)_", "_(stopped)_")), reasoningAll, false);

  const tokS = lastT ? lastT.predicted_per_second : null;
  const pills = [];
  if (tokS) pills.push(`${tokS.toFixed(1)} tok/s`);
  if (gN) pills.push(`${gN} token`);
  if (lastT && lastT.prompt_n > 20) pills.push(L(`đọc ${Math.round(lastT.prompt_per_second)} tok/s`, `read ${Math.round(lastT.prompt_per_second)} tok/s`));
  if (ctx.memories_used && ctx.memories_used.length) {
    const tip = escH(ctx.memories_used.map((m) => "• " + m.text).join("\n"));
    pills.push(`<span class="pill mem" title="${tip}">${L(`dùng ${ctx.memories_used.length} ký ức`, `used ${ctx.memories_used.length} memor${ctx.memories_used.length === 1 ? "y" : "ies"}`)}</span>`);
  }
  addMeta(el, pills);
  if (err) addMeta(el, [err], "err");
  scrollDown();
  pollServer();

  if (lastT) setCtx((lastT.prompt_n || 0) + (lastT.cache_n || 0) + (lastT.predicted_n || 0), ctx.summarized, true);
  await api.save_reply(convId, userText, shown.trim(), reasoningAll || null, tokS || null, pN, gN || nTok);
  refreshUsage(true);
}
