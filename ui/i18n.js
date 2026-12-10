// Two-language helper for the UI. Vietnamese lives in the static HTML / first argument of L();
// English comes from data-en* attributes / second argument. LANG is set from get_config() in init().
let LANG = (function () { try { return localStorage.getItem("lang") === "vi" ? "vi" : "en"; } catch (e) { return "en"; } })();

// Assistant name: the source strings say "Tiểu Tuyết"; it is swapped for cfg.ten at runtime.
let AI_NAME = "Tiểu Tuyết";
const _nm = (s) => (typeof s === "string" && AI_NAME !== "Tiểu Tuyết" ? s.split("Tiểu Tuyết").join(AI_NAME) : s);
function L(vi, en) { return _nm(LANG === "vi" ? vi : en); }
const LOC = () => L("vi-VN", "en-US");

function setLang(lang) {
  LANG = lang === "vi" ? "vi" : "en";
  try { localStorage.setItem("lang", LANG); } catch (e) {}
  document.documentElement.lang = LANG;
}

// Replace only the first non-blank direct text node, so icons / badges / inputs inside the element survive.
function swapText(el, text) {
  if (!el.children.length) { el.textContent = text; return; }
  for (const n of el.childNodes) {
    if (n.nodeType === 3 && n.nodeValue.trim()) {
      const v = n.nodeValue, lead = v.match(/^\s*/)[0], trail = v.match(/\s*$/)[0];
      n.nodeValue = lead + text + trail;
      return;
    }
  }
}

// Swap the assistant name in static text and attributes (after the language pass).
function applyName(root = document) {
  if (AI_NAME === "Tiểu Tuyết") return;
  const w = document.createTreeWalker(root.body || root, NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) if (n.nodeValue.includes("Tiểu Tuyết")) n.nodeValue = _nm(n.nodeValue);
  root.querySelectorAll("[placeholder],[title],[aria-label]").forEach((el) => {
    for (const a of ["placeholder", "title", "aria-label"]) { const v = el.getAttribute(a); if (v && v.includes("Tiểu Tuyết")) el.setAttribute(a, _nm(v)); }
  });
}

function applyI18n(root = document) {
  if (LANG !== "en") return;
  root.querySelectorAll("[data-en-html]").forEach((el) => { el.innerHTML = el.getAttribute("data-en-html"); });
  root.querySelectorAll("[data-en]").forEach((el) => swapText(el, el.getAttribute("data-en")));
  root.querySelectorAll("[data-en-ph]").forEach((el) => { el.placeholder = el.getAttribute("data-en-ph"); });
  root.querySelectorAll("[data-en-title]").forEach((el) => { el.title = el.getAttribute("data-en-title"); });
  root.querySelectorAll("[data-en-aria]").forEach((el) => { el.setAttribute("aria-label", el.getAttribute("data-en-aria")); });
}
