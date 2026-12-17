import { $, api, el, round, gsap, reducedMotion } from "./dom.js";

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
  if (gsap && !reducedMotion) {
    gsap.fromTo("#setup > *", { autoAlpha: 0, y: 24 }, { autoAlpha: 1, y: 0, stagger: .08, duration: .6, ease: "power3.out", clearProps: "all" });
  }
  $("setup").scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" });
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
    ? `Saved calibration: ${site.width_m} m by ${site.length_m} m, limit ${site.limit_kmh} km/h${site.heavy_limit_kmh ? `, bus, truck and tractor ${site.heavy_limit_kmh} km/h` : ""}. If the camera has moved, choose New place.`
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
    c.setAttribute("r", r); c.setAttribute("stroke-width", r / 3.5); c.setAttribute("fill-opacity", .9);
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

export async function useSample() {
  const button = $("sample");
  button.disabled = true;
  busy("Getting the sample clip");
  try {
    const got = await api("/demo/sample", { method: "POST" });
    await openVideo(got.video, got.site_ids[1]);
  } catch (error) { failed(error); }
  button.disabled = false;
}

export function initCheck() {
  $("file").addEventListener("change", (e) => upload(e.target.files[0]));
  for (const name of ["dragenter", "dragover"]) $("drop").addEventListener(name, (e) => { e.preventDefault(); $("drop").classList.add("over"); });
  for (const name of ["dragleave", "drop"]) $("drop").addEventListener(name, () => $("drop").classList.remove("over"));
  $("drop").addEventListener("drop", (e) => { e.preventDefault(); upload(e.dataTransfer.files[0]); });
  $("site").addEventListener("change", pickSite);
  for (const name of ["width_m", "length_m"]) $("setup").elements[name].addEventListener("input", () => checkSoon());
  $("setup").addEventListener("submit", measure);
  $("sample").addEventListener("click", useSample);
}
