import { $, gsap, reducedMotion, countUp } from "./dom.js";

let world, ready;

export async function enterHome() {
  document.body.classList.add("on-home");
  ready ??= setup();
  await ready;
  world?.start();
  window.ScrollTrigger?.refresh();
  intro();
}

export function leaveHome() {
  document.body.classList.remove("on-home");
  world?.stop();
}

async function setup() {
  try {
    const { World, webglWorks } = await import("./scene/world.js");
    if (!webglWorks()) throw new Error("WebGL 2 is not available");
    world = new World($("world"), { reducedMotion });
  } catch (error) {
    console.warn("3D scene off:", error.message);
    document.body.classList.add("no-webgl");
  }
  $("hero-try").addEventListener("click", async (e) => {
    e.preventDefault();
    location.hash = "check";
    const { useSample } = await import("./check.js");
    setTimeout(useSample, 500);
  });
  if (!gsap || !window.ScrollTrigger) return;
  gsap.registerPlugin(window.ScrollTrigger);
  for (const chapter of document.querySelectorAll("#home [data-chapter]")) {
    window.ScrollTrigger.create({
      trigger: chapter, start: "top 55%", end: "bottom 45%",
      onToggle: (self) => { if (self.isActive && !$("home").hidden) world?.apply(chapter.dataset.chapter); },
    });
    const panel = chapter.querySelector(".panel");
    if (panel && !reducedMotion) {
      gsap.from(panel, {
        scrollTrigger: { trigger: chapter, start: "top 70%", toggleActions: "play none none reverse" },
        y: 70, autoAlpha: 0, rotate: chapter.matches(":nth-of-type(odd)") ? 2.5 : -2.5, duration: .9, ease: "back.out(1.4)",
      });
    }
  }
  window.ScrollTrigger.create({ trigger: ".finale", start: "top 60%", onEnter: () => world?.apply("finale"), onLeaveBack: () => world?.apply("after") });
}

let introPlayed = false;
function intro() {
  if (introPlayed) return;
  introPlayed = true;
  for (const n of document.querySelectorAll(".facts [data-count]")) {
    countUp(n, Number(n.dataset.count), { decimals: n.dataset.count.includes(".") ? 1 : 0, prefix: n.dataset.prefix || "", suffix: n.dataset.suffix || "" });
  }
  if (!gsap || reducedMotion) return;
  gsap.timeline({ defaults: { ease: "power4.out" } })
    .from(".hero .eyebrow", { y: 20, autoAlpha: 0, duration: .6 })
    .from(".hero .mega", { y: 60, autoAlpha: 0, duration: 1, skewY: 3 }, "-=.3")
    .from(".hero .lede", { y: 30, autoAlpha: 0, duration: .8 }, "-=.6")
    .from(".hero .cta-row > *", { y: 24, autoAlpha: 0, stagger: .08, duration: .6 }, "-=.5")
    .from(".facts li", { scale: .4, autoAlpha: 0, rotate: (i) => (i % 2 ? 14 : -14), stagger: .12, duration: .8, ease: "back.out(2)" }, "-=.5")
    .from(".scroll-hint", { autoAlpha: 0, duration: .6 }, "-=.2");
}
