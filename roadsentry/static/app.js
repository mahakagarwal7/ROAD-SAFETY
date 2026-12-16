// RoadSentry AI front end. Plain modules, nothing to build.
import { $, el, gsap, reducedMotion } from "./js/dom.js";
import { initCheck } from "./js/check.js";
import { showResults, stopPolling } from "./js/results.js";
import { showDistrict, stopDistrict } from "./js/district.js";
import { enterHome, leaveHome } from "./js/home.js";

const PAGES = ["home", "check", "results", "district"];
let current = null;

initCheck();

/** A kerb-stripe wipe across the screen between pages. */
function wipe(swap) {
  if (!gsap || reducedMotion) return swap();
  return new Promise((done) => {
    gsap.timeline({ onComplete: done })
      .set("#wipe", { transformOrigin: "left center" })
      .to("#wipe", { scaleX: 1, duration: .32, ease: "power3.in" })
      .add(() => swap())
      .set("#wipe", { transformOrigin: "right center" })
      .to("#wipe", { scaleX: 0, duration: .38, ease: "power3.out" });
  });
}

async function route() {
  const [page, id] = (location.hash.slice(1) || "home").split("/");
  const known = PAGES.includes(page) ? page : "home";
  const changed = known !== current;
  const swap = () => {
    for (const s of document.querySelectorAll("main > section")) s.hidden = s.id !== known;
    for (const a of document.querySelectorAll(".dock nav a")) {
      if (a.getAttribute("href") === `#${known}`) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    }
    if (changed) scrollTo(0, 0);
  };
  stopPolling();
  if (known !== "home") leaveHome();
  if (known !== "district") stopDistrict();
  if (changed && current) await wipe(swap); else swap();
  current = known;
  try {
    if (known === "home") await enterHome();
    if (known === "results") await showResults(id);
    if (known === "district") await showDistrict();
  } catch (error) {
    const box = known === "results" ? $("job") : $("district-body");
    box.hidden = false;
    box.replaceChildren(el("p", { class: "error card" }, error.message));
  }
}

addEventListener("hashchange", route);
route();
