// The home page world: a white clay Indian highway that tells the RoadSentry story.
import * as THREE from "../../vendor/three.min.js";
import { box, clay, vehicles, tree, milestone, cameraPole, sticker } from "./toys.js";

const PAPER = "#f7f5ef";
const LIMIT = 80;
const LOOP = 90;                  // the road runs from -LOOP to +LOOP metres
const LANES = [{ z: 1.85, dir: 1 }, { z: -1.85, dir: -1 }];
const BOX = { x1: -2, x2: 10, z1: -3.7, z2: 3.7 };   // the measured rectangle
const TIME = 0.34;                // slow the world down so speeds are readable
const TOWERS = [-60, -40, -20, 0, 20, 40, 60];
const TOWER_H = [2.2, 3.6, 6.4, 10.5, 5.2, 3, 1.6];

const CHAPTERS = {
  hero:     { pos: [16, 14, 34],  look: [-9, 0, -2],  box: true,  cone: true,  labels: true,  towers: false },
  film:     { pos: [-19, 7.5, 11], look: [-6, 3.5, -5], box: true, cone: true, labels: false, towers: false },
  mark:     { pos: [4, 25, 13],   look: [4, 0, 0],   box: true,  cone: false, labels: false, towers: false, drawBox: true },
  speed:    { pos: [13, 3.7, 13.5], look: [3.5, 1.5, 0], box: true, cone: false, labels: true, towers: false },
  evidence: { pos: [-5, 9, 23],   look: [3, 1, -1],  box: true,  cone: true,  labels: true,  towers: false },
  vans:     { pos: [0, 50, 44],   look: [0, 0, -7],  box: false, cone: false, labels: false, towers: true },
  after:    { pos: [9, 30, 36],   look: [0, 2, -7],  box: false, cone: false, labels: false, towers: true, van: true },
  finale:   { pos: [16, 14, 34],  look: [-9, 0, -2],  box: true,  cone: true,  labels: true,  towers: false },
};

export function webglWorks() {
  try {
    const c = document.createElement("canvas");
    return Boolean(window.WebGL2RenderingContext && c.getContext("webgl2"));
  } catch { return false; }
}

export class World {
  constructor(canvas, { reducedMotion = false } = {}) {
    this.canvas = canvas;
    this.still = reducedMotion;
    this.gsap = window.gsap;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(PAPER);
    this.scene.fog = new THREE.Fog(PAPER, 70, 170);
    this.camera = new THREE.PerspectiveCamera(34, 1, .5, 400);
    this.view = { pos: new THREE.Vector3(...CHAPTERS.hero.pos), look: new THREE.Vector3(...CHAPTERS.hero.look) };
    this.pointer = new THREE.Vector2();
    this.flags = { ...CHAPTERS.hero };
    this.clock = new THREE.Clock();
    this.running = false;

    this.light();
    this.ground();
    this.road();
    this.village();
    this.measureBox();
    this.cameraRig();
    this.traffic();
    this.riskTowers();
    this.policeVan();

    this.resize();
    addEventListener("resize", () => this.resize());
    addEventListener("pointermove", (e) => this.pointer.set(e.clientX / innerWidth - .5, e.clientY / innerHeight - .5));
    document.addEventListener("visibilitychange", () => { if (!document.hidden && this.running) this.clock.getDelta(); });
    this.apply("hero", true);
  }

  light() {
    this.scene.add(new THREE.HemisphereLight("#ffffff", "#e3dccb", 1.35));
    const sun = new THREE.DirectionalLight("#fff3df", 2.4);
    sun.position.set(30, 45, 22);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, { left: -70, right: 70, top: 50, bottom: -50, near: 1, far: 140 });
    sun.shadow.bias = -0.0004;
    sun.shadow.radius = 4;
    this.scene.add(sun);
  }

  ground() {
    const g = new THREE.Mesh(new THREE.PlaneGeometry(700, 700), clay("#f2eee3"));
    g.rotation.x = -Math.PI / 2;
    g.receiveShadow = true;
    this.scene.add(g);
    // Dirt shoulders, as on most Indian rural highways.
    for (const z of [5.6, -5.6]) {
      const s = new THREE.Mesh(new THREE.PlaneGeometry(LOOP * 2, 2.6), clay("#eadfc8"));
      s.rotation.x = -Math.PI / 2; s.position.set(0, .01, z); s.receiveShadow = true;
      this.scene.add(s);
    }
  }

  road() {
    const asphalt = new THREE.Mesh(new THREE.BoxGeometry(LOOP * 2, .12, 8.2), clay("#d9dbe0"));
    asphalt.position.y = .06; asphalt.receiveShadow = true;
    this.scene.add(asphalt);
    const dashes = Math.floor(LOOP * 2 / 6);
    const dash = new THREE.InstancedMesh(new THREE.BoxGeometry(3, .02, .22), clay("#ffffff"), dashes);
    for (let i = 0; i < dashes; i++) dash.setMatrixAt(i, new THREE.Matrix4().makeTranslation(-LOOP + 3 + i * 6, .13, 0));
    this.scene.add(dash);
    // Black and yellow kerb blocks along both edges.
    const n = LOOP * 2;
    const yellow = new THREE.InstancedMesh(new THREE.BoxGeometry(.98, .3, .4), clay("#ffc93c"), n);
    const black = new THREE.InstancedMesh(new THREE.BoxGeometry(.98, .3, .4), clay("#2b2d33"), n);
    let y = 0, b = 0;
    for (let i = 0; i < n; i++) {
      for (const z of [4.3, -4.3]) {
        const m = new THREE.Matrix4().makeTranslation(-LOOP + i + .5, .15, z);
        if (i % 2) { if (b < n) black.setMatrixAt(b++, m); } else if (y < n) yellow.setMatrixAt(y++, m);
      }
    }
    yellow.count = y; black.count = b;
    yellow.receiveShadow = black.receiveShadow = true;
    this.scene.add(yellow, black);
    for (const [x, km] of [[-50, "25"], [-20, "30"], [16, "35"], [52, "40"]]) {
      const m = milestone(km); m.position.set(x, 0, 6.2); m.rotation.y = -.25; this.scene.add(m);
    }
  }

  village() {
    const rand = mulberry(7);
    const greens = ["#8fd6a5", "#a5e3b4", "#7cc995", "#b8e8c4"];
    for (let i = 0; i < 70; i++) {
      const x = -LOOP + rand() * LOOP * 2;
      const side = rand() < .5 ? -1 : 1;
      const z = side > 0 ? 9 + rand() * 40 : -15 - rand() * 40;
      if (side < 0 && z > -16 && Math.abs(x) < 70) continue;
      if (side > 0 && z < 30 && x > -28 && x < 30) continue; // keep the camera's close-ups clear
      const t = tree(.7 + rand() * .7, greens[i % greens.length]);
      t.position.set(x, 0, z); t.rotation.y = rand() * 6;
      this.scene.add(t);
    }
    const colors = ["#ffd6e0", "#d8f5e6", "#fff3cc", "#e4f2ff", "#ffe1dc"];
    for (let i = 0; i < 12; i++) {
      const g = new THREE.Group();
      const w = 4 + rand() * 3, d = 3.5 + rand() * 2, h = 2.6 + rand() * 1.6;
      const body = box(w, h, d, colors[i % colors.length], .25); body.position.y = h / 2;
      const roof = box(w + .5, .45, d + .5, "#e9785a", .15); roof.position.y = h + .2;
      const door = box(.9, 1.6, .1, "#5b7cfa", .05); door.position.set(0, .8, d / 2 + .02);
      g.add(body, roof, door);
      const x = -95 + i * 17 + rand() * 6, far = i % 2 ? 1 : -1;
      if (far > 0 && x > -30 && x < 32) continue; // keep the camera's close-ups clear
      g.position.set(x, 0, far > 0 ? 13 + rand() * 6 : -24 - rand() * 8);
      g.rotation.y = far > 0 ? Math.PI : 0;
      this.scene.add(g);
    }
  }

  measureBox() {
    const g = new THREE.Group();
    const { x1, x2, z1, z2 } = BOX, w = x2 - x1, d = z2 - z1;
    const fill = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshBasicMaterial({ color: "#ffc93c", transparent: true, opacity: .22, depthWrite: false }));
    fill.rotation.x = -Math.PI / 2; fill.position.set(x1 + w / 2, .14, 0);
    g.add(fill);
    const edgeMat = clay("#ffc93c", { emissive: "#ffb000", emissiveIntensity: .25 });
    const edges = [
      [w, .3, x1 + w / 2, z1, "x"], [d, .3, x2, 0, "z"], [w, .3, x1 + w / 2, z2, "x"], [d, .3, x1, 0, "z"],
    ].map(([len, t, x, z, axis]) => {
      const m = new THREE.Mesh(axis === "x" ? new THREE.BoxGeometry(len, .08, t) : new THREE.BoxGeometry(t, .08, len), edgeMat);
      m.position.set(x, .17, z);
      g.add(m);
      return m;
    });
    const pins = [[x1, z2], [x2, z2], [x2, z1], [x1, z1]].map(([x, z], i) => {
      const p = new THREE.Group();
      const stem = new THREE.Mesh(new THREE.CylinderGeometry(.06, .06, 1.2, 8), clay("#16181d"));
      stem.position.y = .6;
      const head = new THREE.Mesh(new THREE.SphereGeometry(.38, 18, 14), clay(i % 2 ? "#ffffff" : "#e5372b"));
      head.position.y = 1.3; head.castShadow = true;
      const n = sticker(String(i + 1), { w: 96, h: 96, font: 48, bg: "#ffffff" });
      n.scale.set(.9, .9, 1); n.position.y = 2.3;
      p.add(stem, head, n);
      p.position.set(x, .12, z);
      g.add(p);
      return p;
    });
    this.box = { group: g, fill, edges, pins };
    this.scene.add(g);
  }

  cameraRig() {
    const pole = cameraPole();
    pole.position.set(-9, 0, -7.6);
    this.scene.add(pole);
    pole.updateMatrixWorld(true);
    const lens = new THREE.Vector3(); pole.userData.head.localToWorld(lens.set(.75, 0, 0));
    const { x1, x2, z1, z2 } = BOX;
    const corners = [[x1, z1], [x2, z1], [x2, z2], [x1, z2]].map(([x, z]) => new THREE.Vector3(x, .15, z));
    const pts = [lens, ...corners];
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    geo.setIndex([0, 1, 2, 0, 2, 3, 0, 3, 4, 0, 4, 1]);
    geo.computeVertexNormals();
    const cone = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: "#ffc93c", transparent: true, opacity: .14, side: THREE.DoubleSide, depthWrite: false }));
    const lines = new THREE.LineSegments(
      new THREE.BufferGeometry().setFromPoints(corners.flatMap((c) => [lens, c])),
      new THREE.LineBasicMaterial({ color: "#f2a900", transparent: true, opacity: .7 }));
    this.cone = new THREE.Group();
    this.cone.add(cone, lines);
    this.scene.add(this.cone);
    this.rec = pole.userData.rec;
  }

  traffic() {
    const kinds = [
      ["car", "#ff6b5a"], ["auto"], ["truck", "#ff8a3d"], ["bike", "#b9a7ff"], ["car", "#4fd1a5"],
      ["bus"], ["auto"], ["car", "#5b7cfa"], ["bike", "#ffc93c"], ["truck", "#4fd1a5"], ["car", "#ffd6e0"], ["auto"],
    ];
    const rand = mulberry(11);
    this.cars = kinds.map(([kind, color], i) => {
      const lane = LANES[i % 2];
      const mesh = vehicles[kind](color);
      mesh.rotation.y = lane.dir > 0 ? 0 : Math.PI;
      const tag = sticker("00 km/h", { w: 240, h: 92, font: 42 });
      tag.scale.set(3.4, 1.3, 1);
      tag.position.y = kind === "bus" || kind === "truck" ? 4.6 : 3.6;
      tag.visible = false;
      mesh.add(tag);
      const ring = new THREE.Mesh(new THREE.RingGeometry(2.4, 2.75, 40), new THREE.MeshBasicMaterial({ color: "#e5372b", transparent: true, opacity: 0, depthWrite: false }));
      ring.rotation.x = -Math.PI / 2; ring.position.y = .16;
      mesh.add(ring);
      this.scene.add(mesh);
      const car = { kind, mesh, tag, ring, lane, x: -LOOP + ((i >> 1) / (kinds.length / 2)) * LOOP * 2 + rand() * 8, kmh: 0, want: 0, shown: -1, pop: 0, inside: false };
      this.respeed(car, rand);
      mesh.position.set(car.x, 0, lane.z);
      return car;
    });
    this.rand = rand;
  }

  respeed(car, rand = this.rand) {
    const [lo, hi] = { auto: [32, 52], truck: [48, 78], bus: [50, 76], bike: [45, 98], car: [55, 112] }[car.kind];
    car.want = Math.round(lo + rand() * (hi - lo));
    car.kmh = car.want;
  }

  riskTowers() {
    this.towers = TOWERS.map((x, i) => {
      const g = new THREE.Group();
      const max = Math.max(...TOWER_H);
      const col = towerColor(TOWER_H[i] / max);
      const t = box(7, 1, 3.4, col, .3);
      t.position.y = .5;
      g.add(t);
      const tag = sticker(`km ${15 + i * 5}`, { w: 200, h: 80, font: 38 });
      tag.scale.set(3.6, 1.44, 1); tag.position.y = TOWER_H[i] + 1.6;
      g.add(tag);
      g.position.set(x, 0, -11);
      g.scale.y = .001;
      g.visible = false;
      this.scene.add(g);
      return { group: g, mesh: t, tag, height: TOWER_H[i] };
    });
    for (const t of this.towers) { t.mesh.scale.y = t.height; t.mesh.position.y = t.height / 2; }
    this.drop = sticker("−19 pts", { w: 220, h: 88, font: 42, bg: "#0e8a5f", fg: "#ffffff" });
    this.drop.scale.set(3.6, 1.44, 1);
    this.drop.position.set(0, 14, -11);
    this.drop.visible = false;
    this.scene.add(this.drop);
  }

  policeVan() {
    this.van = vehicles.van();
    this.van.position.set(-LOOP, 0, 1.85);
    this.van.visible = false;
    this.scene.add(this.van);
  }

  resize() {
    const w = innerWidth, h = innerHeight;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    // Narrow screens see the same story from a little further back.
    this.camera.fov = w < 700 ? 48 : 34;
    this.camera.updateProjectionMatrix();
  }

  /** Move to a chapter of the story. */
  apply(name, instant = false) {
    const c = CHAPTERS[name] || CHAPTERS.hero;
    const prev = this.flags;
    this.flags = { ...c };
    const g = this.gsap, still = instant || this.still || !g;
    const to = (target, vars) => (still ? Object.assign(target, vars) : g.to(target, { ...vars, duration: 1.6, ease: "power3.inOut", overwrite: true }));
    const [px, py, pz] = c.pos, [lx, ly, lz] = c.look;
    to(this.view.pos, { x: px, y: py, z: pz });
    to(this.view.look, { x: lx, y: ly, z: lz });

    this.box.group.visible = c.box;
    this.cone.visible = c.cone;
    if (c.drawBox && !still) this.drawBox();

    for (const [i, t] of this.towers.entries()) {
      if (c.towers) {
        t.group.visible = true;
        if (!prev.towers || instant) {
          if (still) t.group.scale.y = 1;
          else g.fromTo(t.group.scale, { y: .001 }, { y: 1, duration: 1.1, delay: .35 + i * .09, ease: "elastic.out(1, .55)", overwrite: true });
        }
      } else if (prev.towers || instant) {
        if (still) { t.group.scale.y = .001; t.group.visible = false; }
        else g.to(t.group.scale, { y: .001, duration: .4, ease: "power2.in", onComplete: () => { t.group.visible = false; }, overwrite: true });
      }
    }
    this.sendVan(Boolean(c.van), still);
  }

  drawBox() {
    const g = this.gsap;
    g.fromTo(this.box.fill.material, { opacity: 0 }, { opacity: .22, duration: .8, delay: .9 });
    this.box.edges.forEach((e, i) => {
      const axis = i % 2 ? "z" : "x";
      g.fromTo(e.scale, { [axis]: .001 }, { [axis]: 1, duration: .45, delay: .5 + i * .3, ease: "power2.out" });
    });
    this.box.pins.forEach((p, i) => g.fromTo(p.position, { y: 9 }, { y: .12, duration: .8, delay: .3 + i * .3, ease: "bounce.out" }));
  }

  sendVan(on, still) {
    const worst = this.towers[3];
    const g = this.gsap;
    if (!on) {
      this.van.visible = false;
      this.drop.visible = false;
      if (worst.mesh.scale.y !== worst.height) {
        worst.mesh.scale.y = worst.height; worst.mesh.position.y = worst.height / 2;
        worst.mesh.material = clay(towerColor(1));
        worst.tag.position.y = worst.height + 1.6;
      }
      return;
    }
    const after = 4.4;
    const settle = () => {
      worst.mesh.material = clay(towerColor(after / Math.max(...TOWER_H)));
      this.drop.visible = true;
      if (!still) g.fromTo(this.drop.scale, { x: .01, y: .01 }, { x: 3.6, y: 1.44, duration: .7, ease: "back.out(2)" });
    };
    this.van.visible = true;
    if (still) {
      this.van.position.set(-2, 0, 5.4);
      Object.assign(worst.mesh.scale, { y: after }); worst.mesh.position.y = after / 2; worst.tag.position.y = after + 1.6;
      this.drop.position.y = after + 3.6;
      return settle();
    }
    g.fromTo(this.van.position, { x: -LOOP, z: 1.85 }, { x: -2, duration: 2.6, ease: "power2.out", overwrite: true });
    g.to(this.van.position, { z: 5.4, duration: .6, delay: 2.2, ease: "power2.inOut" });
    const s = { h: worst.height };
    g.to(s, {
      h: after, duration: 1.4, delay: 2.6, ease: "power3.inOut", overwrite: true,
      onUpdate: () => { worst.mesh.scale.y = s.h; worst.mesh.position.y = s.h / 2; worst.tag.position.y = s.h + 1.6; this.drop.position.y = s.h + 3.6; },
      onComplete: settle,
    });
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.clock.getDelta();
    const loop = () => {
      if (!this.running) return;
      requestAnimationFrame(loop);
      if (!document.hidden) this.frame(Math.min(this.clock.getDelta(), .05));
    };
    loop();
  }

  stop() { this.running = false; }

  frame(dt) {
    const t = this.clock.elapsedTime;
    if (!this.still) this.drive(dt);
    this.label(dt);
    if (this.rec) this.rec.visible = Math.sin(t * 6) > -.2;
    if (this.van.visible) for (const [i, l] of this.van.userData.lights.entries()) l.material.emissiveIntensity = (Math.sin(t * 10 + i * Math.PI) + 1) * .9;
    // A little parallax under the pointer.
    const p = this.pointer;
    this.camera.position.set(this.view.pos.x + p.x * 2.2, this.view.pos.y - p.y * 1.2, this.view.pos.z);
    this.camera.lookAt(this.view.look);
    this.renderer.render(this.scene, this.camera);
  }

  drive(dt) {
    for (const lane of LANES) {
      const mine = this.cars.filter((c) => c.lane === lane).sort((a, b) => (b.x - a.x) * lane.dir);
      mine.forEach((car, i) => {
        // Keep a safe gap behind the vehicle ahead in the same lane.
        const ahead = i > 0 ? mine[i - 1] : mine[mine.length - 1];
        let gap = (ahead.x - car.x) * lane.dir;
        if (gap < 0) gap += LOOP * 2;
        car.kmh = gap < 14 && ahead !== car ? Math.min(car.want, ahead.kmh) : car.want;
        car.x += lane.dir * car.kmh / 3.6 * dt * TIME;
        if (car.x > LOOP) { car.x -= LOOP * 2; this.respeed(car); }
        if (car.x < -LOOP) { car.x += LOOP * 2; this.respeed(car); }
        car.mesh.position.x = car.x;
      });
    }
  }

  label(dt) {
    for (const car of this.cars) {
      const inside = this.flags.labels && car.x > BOX.x1 - 1 && car.x < BOX.x2 + 6;
      if (inside && !car.inside) car.pop = 0;
      car.inside = inside;
      car.tag.visible = inside;
      const over = car.kmh > LIMIT;
      if (inside) {
        const kmh = Math.round(car.kmh);
        if (kmh !== car.shown) {
          car.shown = kmh;
          car.tag.userData.draw(`${kmh} km/h`, over ? "#e5372b" : "#d8f5e6", over ? "#ffffff" : "#16181d");
        }
        car.pop = Math.min(1, car.pop + dt * 3.2);
        const k = elastic(car.pop);
        car.tag.scale.set(3.4 * k, 1.3 * k, 1);
      }
      const pulse = inside && over ? (Math.sin(this.clock.elapsedTime * 7) + 1) / 2 : 0;
      car.ring.material.opacity = inside && over ? .35 + pulse * .5 : 0;
      car.ring.scale.setScalar(1 + pulse * .12);
    }
  }
}

function towerColor(k) {
  const stops = [[255, 226, 138], [242, 120, 40], [200, 26, 38]];
  const at = Math.min(1, k) * 2, i = Math.min(1, Math.floor(at)), f = at - i;
  const [r, g, b] = stops[i].map((c, n) => Math.round(c + (stops[i + 1][n] - c) * f));
  return `rgb(${r},${g},${b})`;
}
function elastic(x) {
  if (x <= 0) return 0.001;
  if (x >= 1) return 1;
  return Math.pow(2, -10 * x) * Math.sin((x * 10 - .75) * (2 * Math.PI) / 3) + 1;
}
function mulberry(seed) {
  return () => {
    seed |= 0; seed = seed + 0x6d2b79f5 | 0;
    let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}
