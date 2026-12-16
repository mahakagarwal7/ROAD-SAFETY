export const $ = (id) => document.getElementById(id);
export const round = Math.round;
export const KIND = { over_speed: "Over-speeding", wrong_way: "Wrong way", near_miss: "Near miss" };
export const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
export const gsap = window.gsap;

// Build elements with text nodes, so names typed by people never become HTML.
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "style") node.style.cssText = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c != null && c !== false));
  return node;
}

export async function api(path, options = {}) {
  if (options.json) {
    options = { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(options.json) };
  }
  let response;
  try {
    response = await fetch("/api" + path, options);
  } catch {
    throw new Error("The RoadSentry server is not answering. Check that it is still running.");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const d = body.detail;
    throw new Error(Array.isArray(d) ? d.map((x) => `${x.loc.at(-1)}: ${x.msg}`).join(". ") : d || `Request failed (${response.status}).`);
  }
  return body;
}

export const when = (iso) => new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
export const pct = (x) => `${round(x * 100)}%`;
export const hour = (h) => `${String(h % 24).padStart(2, "0")}:00`;

export function table(heads, rows) {
  const num = heads.map((h) => h.startsWith("#"));
  return el("div", { class: "table" }, el("table", {},
    el("thead", {}, el("tr", {}, heads.map((h, i) => el("th", { scope: "col", class: num[i] ? "num" : null }, h.replace("#", ""))))),
    el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c, i) => el("td", { class: num[i] ? "num" : null }, c)))))));
}

/** Fade and lift new content in, one after another. */
export function reveal(root) {
  const items = [...root.querySelectorAll(":scope > *, .flags > li, .orders > li, .vans > li, .jobs > li")];
  if (!gsap || reducedMotion || !items.length) return;
  gsap.fromTo(items, { autoAlpha: 0, y: 16 }, { autoAlpha: 1, y: 0, duration: .55, ease: "power3.out", stagger: .045, clearProps: "transform,opacity,visibility" });
}

/** Count a number up from zero. Text stays correct when motion is off. */
export function countUp(node, value, { decimals = 0, prefix = "", suffix = "" } = {}) {
  const show = (v) => { node.textContent = `${prefix}${v.toFixed(decimals)}${suffix}`; };
  if (!gsap || reducedMotion) return show(value);
  const state = { v: 0 };
  gsap.to(state, { v: value, duration: 1.2, ease: "power2.out", onUpdate: () => show(state.v) });
}
