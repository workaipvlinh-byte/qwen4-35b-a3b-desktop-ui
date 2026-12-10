// Two-language helper for the UI. Vietnamese lives in the static HTML / first argument of L();
// English comes from data-en* attributes / second argument. LANG is set from get_config() in init().
let LANG = (function () { try { return localStorage.getItem("lang") === "vi" ? "vi" : "en"; } catch (e) { return "en"; } })();

function L(vi, en) { return LANG === "vi" ? vi : en; }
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

function applyI18n(root = document) {
  if (LANG !== "en") return;
  root.querySelectorAll("[data-en-html]").forEach((el) => { el.innerHTML = el.getAttribute("data-en-html"); });
  root.querySelectorAll("[data-en]").forEach((el) => swapText(el, el.getAttribute("data-en")));
  root.querySelectorAll("[data-en-ph]").forEach((el) => { el.placeholder = el.getAttribute("data-en-ph"); });
  root.querySelectorAll("[data-en-title]").forEach((el) => { el.title = el.getAttribute("data-en-title"); });
  root.querySelectorAll("[data-en-aria]").forEach((el) => { el.setAttribute("aria-label", el.getAttribute("data-en-aria")); });
}
