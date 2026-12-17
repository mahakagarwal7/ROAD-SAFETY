// "Where to send vans" in 3D: each 5 km of road is a tower. Taller and redder = more extra risk per hour.
import * as THREE from "../../vendor/three.min.js";
import { box, clay, milestone, sticker, vehicles } from "./toys.js";

const STEP = 8;      // scene units per 5 km segment
const MAX_H = 9;

export class RiskRoad {
  constructor(canvas, tip) {
    this.canvas = canvas;
    this.tip = tip;
    this.gsap = window.gsap;
    this.still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color("#fbfaf6");
    this.camera = new THREE.PerspectiveCamera(32, 2, .5, 400);
    this.scene.add(new THREE.HemisphereLight("#ffffff", "#e3dccb", 1.4));
    const sun = new THREE.DirectionalLight("#fff3df", 2.2);
    sun.position.set(20, 40, 25); sun.castShadow = true;
    sun.shadow.mapSize.set(1024, 1024);
    Object.assign(sun.shadow.camera, { left: -60, right: 60, top: 40, bottom: -40 });
    this.scene.add(sun);
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), clay("#f2eee3"));
    ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true;
    this.scene.add(ground);
    this.world = new THREE.Group();
    this.scene.add(this.world);
    this.turn = { y: -.2, target: -.2 };
    this.ray = new THREE.Raycaster();
    this.mouse = new THREE.Vector2(9, 9);
    this.towers = [];
    this.running = false;
    this.clock = new THREE.Clock();

    let drag = null;
    canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: this.turn.target }; canvas.setPointerCapture(e.pointerId); });
    canvas.addEventListener("pointerup", () => { drag = null; });
    canvas.addEventListener("pointermove", (e) => {
      const r = canvas.getBoundingClientRect();
      this.mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      this.at = [e.clientX - r.left, e.clientY - r.top];
      if (drag) this.turn.target = Math.max(-1.1, Math.min(1.1, drag.y + (e.clientX - drag.x) / 260));
    });
    canvas.addEventListener("pointerleave", () => { this.mouse.set(9, 9); this.tip.hidden = true; });
    new ResizeObserver(() => this.resize()).observe(canvas);
    new IntersectionObserver(([entry]) => (entry.isIntersecting ? this.start() : this.stop())).observe(canvas);
  }

  show(segments, max, shadeRgb) {
    this.world.clear();
    this.towers = [];
    const rows = [...segments].sort((a, b) => (a.road + a.simulated).localeCompare(b.road + b.simulated) || a.km_from - b.km_from);
    const n = rows.length;
    const length = n * STEP;
    const road = box(length + 6, .2, 6, "#d9dbe0", .1);
    road.position.set(0, .1, 0);
    this.world.add(road);
    for (let i = 0; i < n; i++) {
      const dash = box(2.6, .04, .2, "#ffffff", .02);
      dash.position.set(-length / 2 + STEP / 2 + i * STEP, .22, 0);
      this.world.add(dash);
    }
    let worst = null;
    rows.forEach((r, i) => {
      const x = -length / 2 + STEP / 2 + i * STEP;
      const k = r.risk_per_hour != null && max ? r.risk_per_hour / max : 0;
      const h = r.enough_data ? .5 + k * MAX_H : .35;
      const [cr, cg, cb] = shadeRgb(r.enough_data ? r.risk_per_hour : null, max);
      const tower = box(STEP - 1.6, 1, 3.6, `rgb(${cr},${cg},${cb})`, .3);
      tower.scale.y = h; tower.position.set(x, h / 2, -5.2);
      tower.userData.row = r;
      if (r.simulated) tower.material = clay(`rgb(${cr},${cg},${cb})`, { transparent: true, opacity: .82 });
      this.world.add(tower);
      const label = sticker(r.enough_data ? `${Math.round(r.p85_kmh)} km/h` : "?", { w: 220, h: 84, font: 38, bg: k > .62 ? "#e5372b" : "#ffffff", fg: k > .62 ? "#ffffff" : "#16181d" });
      label.scale.set(3.4, 1.3, 1); label.position.set(x, h + 1.4, -5.2);
      this.world.add(label);
      const stone = milestone(String(r.km_from));
      stone.position.set(x - STEP / 2 + .6, 0, 3.6);
      this.world.add(stone);
      this.towers.push({ mesh: tower, label, h });
      if (r.enough_data && (!worst || r.risk_per_hour > worst.r.risk_per_hour)) worst = { r, x, h };
    });
    if (worst) {
      const van = vehicles.van();
      van.position.set(worst.x, 0, 1.5);
      this.world.add(van);
      this.van = van;
    }
    this.span = length;
    this.resize();
    if (this.gsap && !this.still) {
      this.towers.forEach((t, i) => {
        const s = { v: .001 };
        this.gsap.to(s, { v: 1, duration: 1, delay: .1 + i * .06, ease: "elastic.out(1, .6)", onUpdate: () => {
          t.mesh.scale.y = t.h * s.v; t.mesh.position.y = t.h * s.v / 2; t.label.position.y = t.h * s.v + 1.4;
        } });
      });
    }
    this.start();
  }

  resize() {
    const w = this.canvas.clientWidth, h = this.canvas.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    // Fit the whole road in view: wide screens see it from closer than narrow ones.
    const reach = Math.max(30, (this.span || 40) * .82) / Math.min(1.5, Math.max(.62, this.camera.aspect / 1.9));
    this.camera.position.set(0, reach * .5, reach);
    this.camera.lookAt(0, 2, -2);
    this.camera.updateProjectionMatrix();
  }

  start() {
    if (this.running) return;
    this.running = true;
    const loop = () => {
      if (!this.running) return;
      requestAnimationFrame(loop);
      this.frame();
    };
    loop();
  }

  stop() { this.running = false; }

  frame() {
    const t = this.clock.getElapsedTime();
    this.turn.y += (this.turn.target - this.turn.y) * .08;
    this.world.rotation.y = this.turn.y + (this.still ? 0 : Math.sin(t * .25) * .04);
    if (this.van) for (const [i, l] of this.van.userData.lights.entries()) l.material.emissiveIntensity = (Math.sin(t * 10 + i * Math.PI) + 1) * .9;
    this.ray.setFromCamera(this.mouse, this.camera);
    const hit = this.ray.intersectObjects(this.towers.map((x) => x.mesh))[0];
    if (hit && this.at) {
      const r = hit.object.userData.row;
      this.tip.hidden = false;
      this.tip.style.left = `${this.at[0]}px`;
      this.tip.style.top = `${this.at[1]}px`;
      this.tip.textContent = r.enough_data
        ? `${r.road}, km ${r.km_from}–${r.km_to}. Worst: ${r.day} ${String(r.hour_from).padStart(2, "0")}:00. About ${Math.round(r.over_per_hour)} over the limit per hour.${r.simulated ? " Simulated." : ""}`
        : `${r.road}, km ${r.km_from}–${r.km_to}. Not enough data yet.`;
    } else if (this.tip) this.tip.hidden = true;
    this.renderer.render(this.scene, this.camera);
  }
}
