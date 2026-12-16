const $ = (id) => document.getElementById(id);
const KIND = { over_speed: "Over-speeding", wrong_way: "Wrong way", near_miss: "Near miss" };

// Build elements with text nodes, so names typed by people never become HTML.
function el(tag, props = {}, ...children) {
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

async function api(path, options = {}) {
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

const when = (iso) => new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
const round = Math.round;

/* ---------- Check a video ---------- */
const svgNS = "http://www.w3.org/2000/svg";
let video = null, sites = [], points = [], checkTimer, checkNumber = 0;

function busy(text) {
  $("upload-status").className = "status";
  $("upload-status").textContent = text;
}
function failed(error) {
  $("upload-status").className = "status error";
  $("upload-status").textContent = error.message;
}

async function upload(file) {
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  $("setup").hidden = true; // so nobody measures the previous video by mistake
  busy(`Uploading ${file.name}`);
  try {
    await openVideo(await api("/videos", { method: "POST", body: form }));
  } catch (error) { failed(error); $("setup").hidden = !video; }
  $("file").value = "";
}

async function loadSites(selected) {
  const v = video;
  sites = (await api("/sites")).filter((s) => s.frame_width === v.width && s.frame_height === v.height);
  $("site").replaceChildren(
    el("option", { value: "" }, "New place"),
    ...sites.map((s) => el("option", { value: s.id }, `${s.name} (${s.road}, km ${s.km})`)),
  );
  $("site").value = selected ?? "";
}

async function openVideo(v, siteId) {
  video = v;
  await loadSites(siteId);
  $("frame").src = `/api/videos/${v.id}/frame.jpg`;
  $("overlay").setAttribute("viewBox", `0 0 ${v.width} ${v.height}`);
  // A filled-in guess would end up on the evidence sheet, so the person must enter the time.
  // The sample clip has no known time; it gets a fixed one.
  $("recorded").value = siteId ? "2026-12-01T10:00" : "";
  busy(`${v.filename}: ${v.duration_s ? `${v.duration_s.toFixed(0)} seconds` : "length not stored in the file"}, ${v.width}x${v.height}`);
  $("setup").hidden = false;
  pickSite();
}

function pickSite() {
  const site = sites.find((s) => s.id === Number($("site").value));
  const { width: w, height: h } = video;
  points = site ? site.points.map((p) => [...p]) : [[w * .25, h * .9], [w * .75, h * .9], [w * .6, h * .55], [w * .4, h * .55]];
  $("new-place").hidden = $("new-place").disabled = Boolean(site);
  // The points start again, so sizes measured for other points must not stay.
  if (!site) {
    for (const input of $("new-place").querySelectorAll("input")) input.value = "";
    $("setup").elements.direction.value = "both";
  }
  $("overlay").classList.toggle("locked", Boolean(site));
  $("mark-help").hidden = Boolean(site);
  $("site-note").textContent = site
    ? `Saved calibration: ${site.width_m} m by ${site.length_m} m, limit ${site.limit_kmh} km/h${site.heavy_limit_kmh ? `, bus and truck ${site.heavy_limit_kmh} km/h` : ""}. If the camera has moved, choose New place.`
    : "";
  draw();
  checkSoon(0);
}

function draw() {
  const svg = $("overlay"), r = video.width / 62;
  const shape = document.createElementNS(svgNS, "polygon");
  shape.setAttribute("points", points.map((p) => p.join()).join(" "));
  const names = ["near left", "near right", "far right", "far left"];
  const handles = points.map(([x, y], i) => {
    const g = document.createElementNS(svgNS, "g");
    g.setAttribute("class", "handle");
    g.setAttribute("tabindex", 0);
    g.setAttribute("role", "button");
    g.setAttribute("aria-label", `Point ${i + 1}, ${names[i]}. Use arrow keys to move it.`);
    g.setAttribute("transform", `translate(${x} ${y})`);
    const c = document.createElementNS(svgNS, "circle");
    c.setAttribute("r", r); c.setAttribute("stroke-width", r / 3.5); c.setAttribute("fill-opacity", .75);
    const t = document.createElementNS(svgNS, "text");
    t.setAttribute("font-size", r * 1.1); t.textContent = i + 1;
    g.append(c, t);
    const move = (nx, ny) => {
      points[i] = [round(nx * 10) / 10, round(ny * 10) / 10];
      g.setAttribute("transform", `translate(${points[i]})`);
      shape.setAttribute("points", points.map((p) => p.join()).join(" "));
      checkSoon();
    };
    g.addEventListener("pointerdown", (e) => { e.preventDefault(); g.focus(); g.setPointerCapture(e.pointerId); });
    g.addEventListener("pointermove", (e) => {
      if (!g.hasPointerCapture(e.pointerId)) return;
      const box = svg.getBoundingClientRect(), k = video.width / box.width;
      move((e.clientX - box.left) * k, (e.clientY - box.top) * k);
    });
    g.addEventListener("keydown", (e) => {
      const step = (e.shiftKey ? 10 : 1) * video.width / 1280;
      const d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
      if (d) { e.preventDefault(); move(points[i][0] + d[0], points[i][1] + d[1]); }
    });
    return g;
  });
  svg.replaceChildren(shape, ...handles);
}

function size() {
  const site = sites.find((s) => s.id === Number($("site").value));
  const form = $("setup").elements;
  return site ? site : { width_m: Number(form.width_m.value), length_m: Number(form.length_m.value) };
}

function checkSoon(delay = 250) {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(async () => {
    const number = ++checkNumber, { width_m, length_m } = size();
    if (!width_m || !length_m) {
      $("top").hidden = true;
      $("cal-error").textContent = "";
      $("cal-note").textContent = "Enter the measured width and length below to see this view.";
      return;
    }
    try {
      const got = await api(`/videos/${video.id}/calibration`, { json: { points, width_m, length_m } });
      if (number !== checkNumber) return;
      $("top").src = got.image;
      $("top").hidden = false;
      $("cal-error").textContent = "";
      $("cal-note").textContent = `At the far edge, one pixel covers ${got.far_metres_per_pixel} m of road.` +
        (got.far_metres_per_pixel > 0.5 ? " That is coarse. Bring the far points closer for better accuracy." : "") +
        ` Vehicles up to ${got.fastest_kmh} km/h can be timed in this length.`;
    } catch (error) {
      if (number !== checkNumber) return;
      $("top").hidden = true;
      $("cal-note").textContent = "";
      $("cal-error").textContent = error.message;
    }
  }, delay);
}

async function measure(event) {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  $("form-error").textContent = "";
  try {
    let siteId = Number($("site").value);
    if (!siteId) {
      const f = new FormData($("setup")), site = { video_id: video.id, points };
      for (const [k, v] of f) {
        if (["name", "road", "direction"].includes(k)) site[k] = v.trim();
        else site[k] = v === "" ? null : Number(v);
      }
      siteId = (await api("/sites", { json: site })).id;
      // Select the saved place, so a second try does not save it twice.
      await loadSites(siteId);
      pickSite();
    }
    const job = await api("/jobs", { json: { video_id: video.id, site_id: siteId, recorded_at: $("recorded").value } });
    location.hash = `results/${job.id}`;
  } catch (error) {
    $("form-error").textContent = error.message;
  } finally { button.disabled = false; }
}

$("file").addEventListener("change", (e) => upload(e.target.files[0]));
for (const name of ["dragenter", "dragover"]) $("drop").addEventListener(name, (e) => { e.preventDefault(); $("drop").classList.add("over"); });
for (const name of ["dragleave", "drop"]) $("drop").addEventListener(name, () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", (e) => { e.preventDefault(); upload(e.dataTransfer.files[0]); });
$("site").addEventListener("change", pickSite);
for (const name of ["width_m", "length_m"]) $("setup").elements[name].addEventListener("input", () => checkSoon());
$("setup").addEventListener("submit", measure);
$("sample").addEventListener("click", async (e) => {
  e.target.disabled = true;
  busy("Getting the sample clip");
  try {
    const got = await api("/demo/sample", { method: "POST" });
    await openVideo(got.video, got.site_ids[1]);
  } catch (error) { failed(error); }
  e.target.disabled = false;
});

/* ---------- Results ---------- */
let poll;

async function showResults(id) {
  clearTimeout(poll);
  $("job-list").hidden = Boolean(id);
  $("job").hidden = !id;
  if (id) return showJob(id);
  const jobs = await api("/jobs");
  $("job-list").replaceChildren(
    el("h1", {}, "Results"),
    jobs.length
      ? el("ul", { class: "jobs" }, jobs.map((j) => el("li", {}, el("a", { href: `#results/${j.id}` },
          el("strong", {}, j.name), el("span", {}, when(j.recorded_at)),
          el("span", {}, j.status === "done" ? `${j.violations} flagged, ${j.vehicles} measured` : j.status === "failed" ? "Failed" : `Measuring, ${round(j.progress * 100)}%`)))))
      : el("p", { class: "lead" }, "No videos measured yet. ", el("a", { href: "#check" }, "Check a video"), " to start."),
  );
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
  const ask = el("button", { class: "quiet", type: "button", onclick: () => { ask.hidden = true; sure.hidden = false; } }, "Delete this result");
  const sure = el("div", { class: "actions", hidden: true },
    el("span", {}, "Delete the speeds, clips and evidence sheet? This cannot be undone."),
    el("button", { type: "button", onclick: async () => {
      try { await api(`/jobs/${id}`, { method: "DELETE" }); location.hash = "results"; } catch (error) { message.textContent = error.message; }
    } }, "Delete"),
    el("button", { class: "quiet", type: "button", onclick: () => { ask.hidden = false; sure.hidden = true; } }, "Keep"));
  return el("div", { class: "block" }, ask, sure, message);
}

async function showJob(id) {
  const job = await api(`/jobs/${id}`);
  if (location.hash !== `#results/${id}`) return;
  const site = job.site, file = (name) => `/api/jobs/${id}/files/${name}`;
  const title = el("div", {},
    el("div", { class: "limit", role: "img", "aria-label": `Speed limit ${site.limit_kmh}` }, String(round(site.limit_kmh))),
    el("div", {}, el("h1", {}, site.name),
      el("p", {}, `${site.road}, km ${site.km}. ${when(job.recorded_at)}.${site.heavy_limit_kmh ? ` Bus and truck limit ${round(site.heavy_limit_kmh)} km/h.` : ""}`)));

  if (job.status !== "done") {
    const bar = job.status === "failed"
      ? el("p", { class: "error block" }, `The video could not be measured. ${job.error}`)
      : el("div", { class: "block" }, el("p", {}, job.status === "queued" ? "Waiting for the video before this one." : `Finding and timing vehicles, ${round(job.progress * 100)}%`),
          el("progress", { max: 1, value: job.progress, "aria-label": "Progress" }));
    $("job").replaceChildren(el("div", { class: "head" }, title), bar);
    if (job.status === "failed") $("job").append(deleteControl(id));
    else poll = setTimeout(() => watch(id), 1000);
    return;
  }

  const player = el("video", { src: file("annotated.mp4"), controls: true, muted: true, playsinline: true });
  const caption = el("p", { class: "small" }, "Full video. Choose a flagged vehicle to see its clip.");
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

  $("job").replaceChildren(
    el("div", { class: "head" }, title, el("div", { class: "actions" },
      el("a", { class: "button", href: file("evidence.pdf") }, "Download evidence sheet"),
      el("a", { class: "button quiet", href: file("evidence.csv") }, "Download CSV"))),
    el("div", { class: "watch" }, el("div", {}, player, caption),
      el("div", {}, el("h2", {}, job.violations.length ? `${job.violations.length} for an officer to review` : "Nothing flagged"),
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
}

function table(heads, rows) {
  const num = heads.map((h) => h.startsWith("#"));
  return el("div", { class: "table" }, el("table", {},
    el("thead", {}, el("tr", {}, heads.map((h, i) => el("th", { scope: "col", class: num[i] ? "num" : null }, h.replace("#", ""))))),
    el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c, i) => el("td", { class: num[i] ? "num" : null }, c)))))));
}

/* ---------- Pages ---------- */
async function route() {
  const [page, id] = (location.hash.slice(1) || "check").split("/");
  const known = page === "results" ? page : "check";
  for (const s of document.querySelectorAll("main > section")) s.hidden = s.id !== known;
  for (const a of document.querySelectorAll("nav a")) {
    if (a.getAttribute("href") === `#${known}`) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  clearTimeout(poll);
  try {
    if (known === "results") await showResults(id);
  } catch (error) {
    $("job").hidden = false;
    $("job").replaceChildren(el("p", { class: "error" }, error.message));
  }
}
addEventListener("hashchange", route);
route();
