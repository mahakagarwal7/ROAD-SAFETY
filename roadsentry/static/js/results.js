import { $, api, el, round, when, KIND, table, reveal, countUp } from "./dom.js";

let poll;
export const stopPolling = () => clearTimeout(poll);

function status(j) {
  if (j.status === "done") return el("span", { class: j.violations ? "tag warn" : "tag" }, `${j.violations} flagged\u2002•\u2002${j.vehicles} measured`);
  if (j.status === "failed") return el("span", { class: "tag warn" }, "Failed");
  return el("span", { class: "tag wait" }, `Measuring ${round(j.progress * 100)}%`);
}

export async function showResults(id) {
  clearTimeout(poll);
  $("job-list").hidden = Boolean(id);
  $("job").hidden = !id;
  if (id) return showJob(id);
  const jobs = await api("/jobs");
  $("job-list").replaceChildren(
    el("header", { class: "page-head" }, el("p", { class: "eyebrow" }, "Step 2 of 3"), el("h1", {}, "Results"),
      el("p", { class: "lede" }, "Every video you measured. Open one to review its flagged vehicles.")),
    jobs.length
      ? el("ul", { class: "jobs" }, jobs.map((j) => el("li", {}, el("a", { href: `#results/${j.id}` },
          el("strong", {}, j.name), el("span", { class: "muted" }, `${j.road}, km ${j.km}`), el("span", { class: "muted" }, when(j.recorded_at)), status(j)))))
      : el("div", { class: "card" }, el("p", { class: "lede", style: "margin:0" }, "No videos measured yet. ", el("a", { href: "#check" }, "Check a video"), " to start.")),
  );
  reveal($("job-list"));
}

// Keep asking after a failed request: the job may well be running still.
async function watch(id) {
  try {
    await showJob(id);
  } catch (error) {
    if (location.hash !== `#results/${id}`) return;
    $("job").querySelector(".retry")?.remove();
    $("job").append(el("p", { class: "error retry", role: "alert" }, `${error.message} Trying again.`));
    poll = setTimeout(() => watch(id), 3000);
  }
}

function deleteControl(id) {
  const message = el("p", { class: "error", role: "alert" });
  const ask = el("button", { class: "quiet btn-sm", type: "button", onclick: () => { ask.hidden = true; sure.hidden = false; } }, "Delete this result");
  const sure = el("div", { class: "actions", hidden: true },
    el("span", {}, "Delete the speeds, clips and evidence sheet? This cannot be undone."),
    el("button", { class: "btn-danger btn-sm", type: "button", onclick: async () => {
      try { await api(`/jobs/${id}`, { method: "DELETE" }); location.hash = "results"; } catch (error) { message.textContent = error.message; }
    } }, "Delete"),
    el("button", { class: "quiet btn-sm", type: "button", onclick: () => { ask.hidden = false; sure.hidden = true; } }, "Keep"));
  return el("div", { class: "block" }, ask, sure, message);
}

function title(site, job) {
  return el("div", {},
    el("div", { class: "limit", role: "img", "aria-label": `Speed limit ${site.limit_kmh}` }, String(round(site.limit_kmh))),
    el("div", {}, el("h1", {}, site.name),
      el("p", {}, [`${site.road}, km ${site.km}`, when(job.recorded_at), site.heavy_limit_kmh ? `Bus, truck and tractor limit ${round(site.heavy_limit_kmh)} km/h` : null].filter(Boolean).join("\u2002•\u2002"))));
}

function progressView(job) {
  const value = job.progress || 0;
  const existing = $("job").querySelector(`.measuring[data-id="${job.id}"]`);
  const words = job.status === "queued" ? "Waiting for the video before this one." : "Finding and timing vehicles";
  if (existing) {
    existing.querySelector(".car").style.left = `${value * 100}%`;
    existing.querySelector(".done").style.width = `${value * 100}%`;
    existing.querySelector(".pct").textContent = `${round(value * 100)}%`;
    existing.querySelector(".words").textContent = words;
    existing.querySelector("progress").value = value;
    return null;
  }
  return el("div", { class: "card measuring", "data-id": job.id },
    el("div", { class: "head" }, el("div", {}, el("p", { class: "words" }, words)), el("span", { class: "pct" }, `${round(value * 100)}%`)),
    el("div", { class: "lane", "aria-hidden": "true" }, el("span", { class: "done", style: `width:${value * 100}%` }), el("span", { class: "car", style: `left:${value * 100}%` })),
    el("progress", { max: 1, value, "aria-label": "Progress", style: "position:absolute;width:1px;height:1px;opacity:0" }));
}

async function showJob(id) {
  const job = await api(`/jobs/${id}`);
  if (location.hash !== `#results/${id}`) return;
  const site = job.site, file = (name) => `/api/jobs/${id}/files/${name}`;

  if (job.status !== "done") {
    if (job.status === "failed") {
      $("job").replaceChildren(el("div", { class: "head page-head" }, title(site, job)),
        el("p", { class: "error card" }, `The video could not be measured. ${job.error}`), deleteControl(id));
    } else {
      const view = progressView(job);
      if (view) $("job").replaceChildren(el("div", { class: "head page-head" }, title(site, job)), view);
      poll = setTimeout(() => watch(id), 1000);
    }
    return;
  }

  const player = el("video", { src: file("annotated.mp4"), controls: true, muted: true, playsinline: true });
  const caption = el("p", { class: "small", style: "margin-top:8px" }, "Full video. Choose a flagged vehicle to see its clip.");
  const flags = job.violations.map((v) => el("li", {}, el("button", {
    type: "button", "aria-pressed": "false",
    onclick: (e) => {
      for (const b of document.querySelectorAll(".flags button")) b.setAttribute("aria-pressed", String(b === e.currentTarget));
      player.src = file(`violation_${v.number}.mp4`);
      player.loop = true;
      player.play().catch(() => {});
      caption.textContent = `Clip ${v.number}: ${v.label} ${v.track_id}. ${v.detail}.`;
    },
  }, el("img", { src: file(`violation_${v.number}.jpg`), alt: "", loading: "lazy" }),
    el("span", {}, el("strong", {}, `${round(v.speed_kmh)} km/h`), ` ± ${round(v.margin_kmh)}`, el("br"), `${KIND[v.kind]}, ${v.label} ${v.track_id}`, el("br"), v.detail))));

  const stats = el("ul", { class: "chips", style: "margin-top:18px" },
    el("li", {}, el("b", { "data-n": job.passages.length }, String(job.passages.length)), " measured"),
    el("li", { style: "background:var(--blush)" }, el("b", { "data-n": job.violations.length }, String(job.violations.length)), " for review"),
    job.median_kmh ? el("li", { style: "background:var(--mint)" }, "median ", el("b", { "data-n": round(job.median_kmh) }, String(round(job.median_kmh))), " km/h") : null,
    job.unmeasured ? el("li", { style: "background:var(--butter)" }, `${job.unmeasured} seen too briefly to time`) : null);

  $("job").replaceChildren(
    el("div", { class: "head page-head" }, title(site, job), el("div", { class: "actions" },
      el("a", { class: "btn btn-sun", href: file("evidence.pdf") }, "Download evidence sheet"),
      el("a", { class: "btn btn-ghost", href: file("evidence.csv") }, "CSV"))),
    stats,
    el("div", { class: "watch" }, el("div", {}, player, caption),
      el("div", { class: "card" }, el("h2", {}, job.violations.length ? `${job.violations.length} for an officer to review` : "Nothing flagged"),
        el("p", { class: "small" }, job.violations.length
          ? "Over-speeding is flagged only when the lowest likely speed is above the limit."
          : `${job.passages.length} vehicles measured, none clearly above the limit.`),
        el("ul", { class: "flags" }, flags))),
    el("div", { class: "block" }, el("h2", {}, `All ${job.passages.length} measured vehicles`),
      job.unmeasured ? el("p", { class: "small" }, `${job.unmeasured} more moving vehicles were seen too briefly to time. Some may be repeat sightings.`) : null,
      job.passages.length ? table(["Vehicle", "Time", "#Speed", "#Error", "#Limit"], job.passages.map((p) => [
        `${p.label} ${p.track_id}`, `${p.at.slice(11)} (${p.video_s.toFixed(1)} s)`, el("span", { class: p.over ? "over" : null }, `${round(p.speed_kmh)} km/h`), `± ${round(p.margin_kmh)}`, `${round(p.limit_kmh)}`])) : null),
    deleteControl(id),
  );
  for (const b of stats.querySelectorAll("[data-n]")) countUp(b, Number(b.dataset.n));
  reveal($("job"));
}
