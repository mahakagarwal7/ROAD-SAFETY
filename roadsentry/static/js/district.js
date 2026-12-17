import { $, api, el, round, when, pct, hour, table, reveal, gsap, reducedMotion } from "./dom.js";

let map, markers, riskRoad;
const slotName = (r) => `${r.day} ${hour(r.hour_from)} to ${hour(r.hour_to)}`;

// Risk runs from kerb yellow to ring red; labels always repeat the number.
const MIX = [[255, 226, 138], [242, 120, 40], [200, 26, 38]];
export function shadeRgb(value, max) {
  if (value == null) return [183, 178, 164];
  const k = max ? Math.min(1, value / max) : 0;
  const at = k * 2, i = Math.min(1, Math.floor(at)), f = at - i;
  return MIX[i].map((c, n) => round(c + (MIX[i + 1][n] - c) * f));
}
function shade(value, max) {
  const rgb = shadeRgb(value, max), k = max && value != null ? value / max : 0;
  return `background:rgb(${rgb});color:${k > .62 ? "#fff" : "#16181d"}`;
}

function orders(title, list) {
  return el("div", { class: "block" }, el("h2", {}, title), list.length
    ? el("ol", { class: "orders" }, list.map((r) => el("li", {},
        el("div", {}, el("strong", {}, `${r.road}, km ${r.km_from} to ${r.km_to}`), slotName(r)),
        el("div", {}, el("strong", {}, `About ${round(r.over_per_hour)} over the limit per hour`),
          `${round(r.share_over * 100)}% of ${r.vehicles} vehicles seen. 85th percentile ${round(r.p85_kmh)} km/h, limit ${round(r.limit_kmh)}.`))))
    : el("p", { class: "lead" }, "No slot has both enough vehicles and clear over-speeding yet."));
}

/* ---------- Did the van work? ---------- */
const VERDICT = {
  clear_drop: "Speeding dropped here, more than on the rest of the road.",
  clear_rise: "Speeding rose here.",
  no_clear_change: "No clear change yet. It could be chance, or the whole road changed.",
  too_early: "Too early to tell. Each side needs at least 30 vehicles, filmed at the same hours of the day.",
};

function hoursText(hours) {
  if (!hours.length) return "";
  if (hours.length >= 8) return " Compared at every filmed hour of the day.";
  return ` Compared at ${hours.map((h) => hour(h)).join(", ")} only.`;
}

function actionCard(a, refresh) {
  const r = a.result, here = r.here;
  const bar = (name, s, cls) => el("div", { class: cls },
    el("b", {}, s.share_over == null ? "–" : pct(s.share_over)),
    el("i", { "data-h": s.share_over == null ? 0 : Math.max(.04, s.share_over) }), name);
  return el("li", { class: `van ${r.verdict}` },
    el("div", {}, el("strong", {}, `${a.road}, km ${a.km_from} to ${a.km_to}`),
      el("span", { class: "small" }, `Van from ${when(a.started_at)}${a.note ? `. ${a.note}` : ""}`)),
    el("div", { class: "bars", role: "img", "aria-label": `Over the limit: ${here.before.share_over == null ? "no data" : pct(here.before.share_over)} before, ${here.after.share_over == null ? "no data" : pct(here.after.share_over)} after` },
      bar("before", here.before, "before"), bar("after", here.after, "after")),
    el("div", {}, el("p", { class: "verdict" }, VERDICT[r.verdict]),
      el("p", { class: "small" },
        here.before.vehicles ? `${here.before.vehicles} vehicles before, ${here.after.vehicles} after. 85th percentile ${round(here.before.p85_kmh ?? 0)} → ${round(here.after.p85_kmh ?? 0)} km/h.` : "",
        r.elsewhere_change != null ? (round(r.elsewhere_change * 100) === 0 ? " Rest of the road: no change." : ` Rest of the road: ${r.elsewhere_change > 0 ? "+" : ""}${round(r.elsewhere_change * 100)} points.`) : "",
        hoursText(r.hours))),
    a.simulated ? el("span", { class: "tag wait" }, "Simulated") : el("button", { class: "quiet btn-sm", type: "button", onclick: async () => { await api(`/actions/${a.id}`, { method: "DELETE" }); refresh(); } }, "Remove"));
}

function vanForm(roads, refresh) {
  const message = el("p", { class: "error", role: "alert" });
  const form = el("form", { class: "van-form card" },
    el("label", {}, "Road", el("select", { name: "road", required: true }, roads.map((r) => el("option", {}, r)))),
    el("label", {}, "Kilometre", el("input", { name: "km", type: "number", min: 0, step: 0.1, required: true })),
    el("label", {}, "Van started", el("input", { name: "started_at", type: "datetime-local", required: true })),
    el("label", {}, "Note", el("input", { name: "note", maxlength: 200, placeholder: "Optional" })),
    el("button", { class: "btn-sun" }, "Log the van"), message);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(form);
    try {
      await api("/actions", { json: { road: f.get("road"), km: Number(f.get("km")), started_at: f.get("started_at"), note: f.get("note") } });
      refresh();
    } catch (error) { message.textContent = error.message; }
  });
  return form;
}

async function impactBlock(slots, refresh) {
  const actions = await api("/actions");
  const roads = [...new Set(slots.filter((r) => !r.simulated).map((r) => r.road))];
  return el("div", { class: "block" }, el("h2", {}, "Did the van work?"),
    el("p", { class: "small", style: "max-width:75ch" }, "Log when a van started on a stretch and keep filming there. This compares the share of vehicles over the limit before and after, at the same hours of the day, against the rest of the road."),
    actions.length ? el("ol", { class: "vans" }, actions.map((a) => actionCard(a, refresh))) : null,
    roads.length ? vanForm(roads, refresh) : el("p", { class: "small", style: "margin-top:8px" }, "Measure a road first, then log a van on it."));
}

function growBars(root) {
  const bars = root.querySelectorAll(".bars i");
  const set = (b) => { b.style.height = `${Math.min(1, Number(b.dataset.h) * 2) * 78}px`; };
  if (!gsap || reducedMotion) return bars.forEach(set);
  requestAnimationFrame(() => requestAnimationFrame(() => bars.forEach(set)));
}

export async function showDistrict() {
  const d = await api("/district");
  const body = $("district-body"), more = $("district-more");
  const refresh = () => showDistrict();
  const demo = (method) => async (e) => { e.target.disabled = true; await api("/demo/district", { method }); refresh(); };
  $("district-table").replaceChildren();
  more.replaceChildren();

  const head = el("header", { class: "page-head head" },
    el("div", { style: "display:block" }, el("p", { class: "eyebrow" }, "Step 3 of 3"), el("h1", {}, "Where to send speed vans")),
    d.slots.length ? el("button", { class: "quiet", onclick: () => print() }, "Print weekly page") : null);

  if (!d.slots.length) {
    $("map").hidden = true;
    $("riskroad-box").hidden = true;
    riskRoad?.stop();
    body.replaceChildren(head,
      el("div", { class: "card", style: "max-width:720px" },
        el("p", { class: "lead", style: "margin-top:0" }, `Measure videos from several places and times. A road segment is ranked once it has ${d.minimum_vehicles} vehicles in a two-hour slot.`),
        el("div", { class: "cta-row", style: "margin-top:18px" }, el("button", { class: "btn-sun", onclick: demo("POST") }, "Show a simulated district")),
        el("p", { class: "small", style: "margin-top:12px" }, "Invented numbers, clearly marked, so you can see how this page works.")));
    reveal(body);
    return;
  }

  const best = {};
  for (const r of d.slots) {
    const key = `${r.road}|${r.km_from}|${r.simulated}`;
    if (!best[key] || (r.risk_per_hour ?? -1) > (best[key].risk_per_hour ?? -1)) best[key] = r;
  }
  const segments = Object.values(best);
  // The best slot may come from a place without coordinates. Borrow them from the same segment.
  for (const s of segments) {
    const spot = s.lat != null ? s : d.slots.find((r) => r.lat != null && r.road === s.road && r.km_from === s.km_from && r.simulated === s.simulated);
    s.spot = spot ? [spot.lat, spot.lon] : null;
  }
  const located = segments.filter((s) => s.spot);
  $("map").hidden = !located.length;
  const max = Math.max(...segments.map((r) => r.risk_per_hour ?? 0));
  const roads = [...new Set(segments.map((r) => r.road))];

  body.replaceChildren(head,
    d.has_simulated ? el("div", { class: "sim", role: "note" },
      el("span", {}, d.slots.some((r) => !r.simulated) ? "The demo corridor is simulated. Its numbers are invented. Your measured roads are listed separately. Simulated places have a dashed outline on the map." : "Simulated data. These numbers are invented to show how the page works."),
      el("button", { class: "btn-sm", onclick: demo("DELETE") }, "Remove simulated data"))
      : el("p", { style: "margin-top:16px" }, el("button", { class: "quiet btn-sm", onclick: demo("POST") }, "Add a simulated district")));

  // The 3D road: loaded only when needed, and skipped without WebGL.
  $("riskroad-box").hidden = document.body.classList.contains("no-webgl");
  if (!$("riskroad-box").hidden) {
    try {
      const { RiskRoad } = await import("./scene/riskroad.js");
      riskRoad ??= new RiskRoad($("riskroad"), $("riskroad-tip"));
      riskRoad.show(segments, max, shadeRgb);
    } catch (error) {
      console.warn("3D road unavailable", error);
      $("riskroad-box").hidden = true;
    }
  }

  more.replaceChildren(...[
    roads.map((road) => el("div", { class: "road" }, el("h2", {}, road),
      el("p", { class: "small" }, "85th-percentile speed in the worst two-hour slot of each 5 km. Darker means more extra crash risk per hour."),
      el("div", { class: "strip" }, segments.filter((r) => r.road === road).map((r) => el("div", { class: "seg" },
        el("div", { class: "stone" }, String(r.km_from)),
        el("div", { class: "tar", style: shade(r.risk_per_hour, max) }, r.enough_data ? `${round(r.p85_kmh)}` : "?"),
        el("small", {}, r.enough_data ? `limit ${round(r.limit_kmh)}` : `Not enough data: ${r.vehicles} of ${d.minimum_vehicles} vehicles`)))))),
    orders("This week's deployments", d.deployments),
    d.has_simulated ? orders("Example deployments (simulated)", d.simulated_deployments) : null,
    await impactBlock(d.slots, refresh),
  ].flat().filter(Boolean));
  growBars(more);
  reveal(more);

  if (!$("map").hidden && window.L) {
    if (!map) {
      map = L.map("map", { scrollWheelZoom: false });
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, attribution: "© OpenStreetMap contributors" }).addTo(map);
      markers = L.featureGroup().addTo(map);
    }
    markers.clearLayers();
    for (const r of located) {
      const colour = `rgb(${shadeRgb(r.risk_per_hour, max)})`;
      L.circleMarker(r.spot, { radius: r.enough_data ? 9 + 11 * (r.risk_per_hour / (max || 1)) : 7, color: "#16181d", weight: 2, dashArray: r.simulated ? "4 4" : null, fillColor: colour, fillOpacity: .95 })
        .bindPopup(el("div", {}, el("strong", {}, `${r.road}, km ${r.km_from} to ${r.km_to}`), el("br"),
          r.enough_data ? `Worst slot: ${slotName(r)}. About ${round(r.over_per_hour)} over the limit per hour.` : "Not enough data"))
        .addTo(markers);
    }
    map.invalidateSize();
    map.fitBounds(markers.getBounds(), { padding: [40, 40], maxZoom: 13 });
  }

  $("district-table").replaceChildren(...[false, true].map((simulated) => {
    const ranked = d.slots.filter((r) => r.enough_data && r.simulated === simulated).sort((x, y) => y.risk_per_hour - x.risk_per_hour).slice(0, 20);
    if (!ranked.length) return "";
    return el("div", { class: "block" }, el("h2", {}, `Top ${ranked.length} slots by extra crash risk${simulated ? " (simulated)" : ""}`),
      table(["Road", "Segment", "Slot", "#Vehicles", "#85th pct", "#Limit", "#Over per hour", "#Risk per hour"], ranked.map((r) => [
        r.road, `km ${r.km_from} to ${r.km_to}`, slotName(r), r.vehicles, round(r.p85_kmh), round(r.limit_kmh), round(r.over_per_hour), r.risk_per_hour.toFixed(1)])),
      el("p", { class: "small", style: "margin-top:10px;max-width:75ch" }, "Rates are the average for one camera place in the segment. Risk adds up (speed ÷ limit)⁴ − 1 for each vehicle over the limit, following Nilsson's power model for fatal crashes. It ranks places. It does not predict a number of deaths."));
  }));
}

export const stopDistrict = () => riskRoad?.stop();
