function collect(root, list) {
  const all = root.querySelectorAll ? root.querySelectorAll("*") : [];
  for (const el of all) {
    if (el.shadowRoot) collect(el.shadowRoot, list);
    list.push(el);
  }
  return list;
}

function label(el) {
  return (el.innerText || el.value || el.getAttribute("aria-label") || el.getAttribute("title") || "")
    .replace(/\s+/g, " ").trim().slice(0, 80);
}

function visible(el) {
  const box = el.getBoundingClientRect();
  return box.width > 8 && box.height > 8 && box.bottom > 0 && box.right > 0 && box.top < innerHeight;
}

function useful(el) {
  const role = (el.getAttribute("role") || el.tagName || "").toLowerCase();
  return /^(a|button|input|textarea|select|summary)$/.test(el.tagName.toLowerCase())
    || role === "button" || role === "link" || el.isContentEditable;
}

function find(text) {
  const needle = (text || "").trim().toLowerCase();
  if (!needle) return null;
  const matches = collect(document, []).filter((el) => useful(el) && visible(el) && label(el).toLowerCase().includes(needle));
  matches.sort((a, b) => label(a).length - label(b).length);
  return matches[0] || null;
}

function snapshot() {
  const items = [];
  const seen = new Set();
  for (const el of collect(document, [])) {
    if (!useful(el) || !visible(el)) continue;
    const text = label(el);
    if (!text || seen.has(text)) continue;
    seen.add(text);
    items.push({text, role: (el.getAttribute("role") || el.tagName).toLowerCase()});
    if (items.length >= 40) break;
  }
  return {ok: true, url: location.href, title: document.title, items};
}

function clickText(text) {
  const el = find(text);
  if (!el) return {ok: false, error: "control not found"};
  el.click();
  return {ok: true, clicked: label(el)};
}

function typeText(payload) {
  const field = payload.field ? find(payload.field) : collect(document, []).find((el) => visible(el) && (el.matches("input,textarea") || el.isContentEditable));
  if (!field) return {ok: false, error: "field not found"};
  field.focus();
  const text = payload.text || "";
  if (field.isContentEditable) {
    field.textContent = text;
    field.dispatchEvent(new InputEvent("input", {bubbles: true, data: text}));
  } else if ("value" in field) {
    const proto = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
    setter.call(field, text);
    field.dispatchEvent(new Event("input", {bubbles: true}));
    field.dispatchEvent(new Event("change", {bubbles: true}));
  }
  if (payload.press_enter) {
    field.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true}));
    field.dispatchEvent(new KeyboardEvent("keyup", {key: "Enter", bubbles: true}));
  }
  return {ok: true, typed: payload.text || ""};
}

function scrollPage(payload) {
  const amount = Math.max(1, Math.min(Number(payload.amount) || 3, 12)) * 180;
  window.scrollBy(0, payload.direction === "up" ? -amount : amount);
  return {ok: true};
}

chrome.runtime.onMessage.addListener((message, _sender, send) => {
  const action = message.action;
  const payload = message.payload || {};
  if (action === "snapshot") send(snapshot());
  else if (action === "click") send(clickText(payload.text));
  else if (action === "type") send(typeText(payload));
  else if (action === "scroll") send(scrollPage(payload));
  else send({ok: false, error: "unknown"});
});
