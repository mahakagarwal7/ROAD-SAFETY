// Clay toys for the highway: rounded boxes, soft matte colours, no textures to load.
import * as THREE from "../../vendor/three.min.js";
import { RoundedBoxGeometry } from "../../vendor/three.min.js";

const mats = new Map();
export function clay(color, extra = {}) {
  const key = `${color}|${JSON.stringify(extra)}`;
  if (!mats.has(key)) mats.set(key, new THREE.MeshStandardMaterial({ color, roughness: .82, metalness: 0, ...extra }));
  return mats.get(key);
}

export function box(w, h, d, color, r = 0.18) {
  const mesh = new THREE.Mesh(new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2, h / 2, d / 2)), clay(color));
  mesh.castShadow = mesh.receiveShadow = true;
  return mesh;
}

const wheelGeo = new THREE.CylinderGeometry(.42, .42, .32, 18);
wheelGeo.rotateX(Math.PI / 2);
function wheel(x, z, r = 1) {
  const w = new THREE.Mesh(wheelGeo, clay("#2b2d33"));
  w.scale.setScalar(r);
  w.position.set(x, .42 * r, z);
  w.castShadow = true;
  return w;
}
const at = (mesh, x, y, z) => { mesh.position.set(x, y, z); return mesh; };

/** Vehicles face +x. Each returns a Group whose origin sits on the road. */
export const vehicles = {
  car(color = "#ff6b5a") {
    const g = new THREE.Group();
    g.add(at(box(4, 1, 1.9, color, .35), 0, .95, 0));
    g.add(at(box(2.2, .85, 1.7, "#dff1ff", .3), -.25, 1.8, 0));
    for (const [x, z] of [[1.3, .85], [1.3, -.85], [-1.3, .85], [-1.3, -.85]]) g.add(wheel(x, z));
    return g;
  },
  auto() { // an Indian auto-rickshaw: green body, yellow canopy, three wheels
    const g = new THREE.Group();
    g.add(at(box(2.7, 1.05, 1.45, "#2fbf71", .35), 0, .95, 0));
    g.add(at(box(2.5, .22, 1.6, "#ffc93c", .1), -.1, 2.35, 0));
    for (const x of [-1.05, .85]) g.add(at(box(.12, 1.1, .12, "#2b2d33", .05), x, 1.85, .62), at(box(.12, 1.1, .12, "#2b2d33", .05), x, 1.85, -.62));
    g.add(wheel(1.15, 0, .82), wheel(-.95, .62, .82), wheel(-.95, -.62, .82));
    return g;
  },
  truck(color = "#ff8a3d") {
    const g = new THREE.Group();
    g.add(at(box(1.9, 2, 2.3, "#5b7cfa", .35), 2.6, 1.55, 0));
    g.add(at(box(4.8, 2.5, 2.4, color, .25), -.8, 1.85, 0));
    g.add(at(box(4.82, .3, 2.42, "#ffc93c", .08), -.8, 2.6, 0));
    for (const [x, z] of [[2.6, 1], [2.6, -1], [-.2, 1], [-.2, -1], [-1.9, 1], [-1.9, -1]]) g.add(wheel(x, z, 1.05));
    return g;
  },
  bike(color = "#b9a7ff") {
    const g = new THREE.Group();
    g.add(at(box(1.8, .55, .45, color, .2), 0, .9, 0));
    g.add(at(box(.6, .95, .5, "#16181d", .22), -.15, 1.75, 0));
    const head = new THREE.Mesh(new THREE.SphereGeometry(.34, 18, 14), clay("#ffc93c"));
    head.position.set(-.05, 2.45, 0); head.castShadow = true; g.add(head);
    g.add(wheel(.75, 0, .9), wheel(-.75, 0, .9));
    return g;
  },
  bus() {
    const g = new THREE.Group();
    g.add(at(box(9, 2.7, 2.5, "#5bb7ff", .4), 0, 1.75, 0));
    g.add(at(box(8.2, .7, 2.54, "#e8f6ff", .2), -.2, 2.3, 0));
    for (const [x, z] of [[3.2, 1.05], [3.2, -1.05], [-3, 1.05], [-3, -1.05]]) g.add(wheel(x, z, 1.1));
    return g;
  },
  van() { // police interceptor with a light bar
    const g = new THREE.Group();
    g.add(at(box(4.4, 1.6, 2, "#ffffff", .4), 0, 1.25, 0));
    g.add(at(box(4.42, .35, 2.02, "#2a5bd7", .08), 0, 1.05, 0));
    const red = box(.5, .25, .7, "#e5372b", .08), blue = box(.5, .25, .7, "#2a5bd7", .08);
    red.material = clay("#e5372b", { emissive: "#e5372b", emissiveIntensity: .8 });
    blue.material = clay("#2a5bd7", { emissive: "#2a5bd7", emissiveIntensity: .8 });
    g.add(at(red, .2, 2.2, -.4), at(blue, .2, 2.2, .4));
    g.userData.lights = [red, blue];
    for (const [x, z] of [[1.4, .9], [1.4, -.9], [-1.4, .9], [-1.4, -.9]]) g.add(wheel(x, z));
    return g;
  },
};

export function tree(scale = 1, color = "#8fd6a5") {
  const g = new THREE.Group();
  const trunk = new THREE.Mesh(new THREE.CylinderGeometry(.22, .3, 1.6, 8), clay("#c9a27a"));
  trunk.position.y = .8; trunk.castShadow = true;
  const top = new THREE.Mesh(new THREE.IcosahedronGeometry(1.35, 1), clay(color, { flatShading: true }));
  top.position.y = 2.6; top.castShadow = true;
  g.add(trunk, top);
  g.scale.setScalar(scale);
  return g;
}

/** An Indian kilometre stone: white post with a yellow dome. */
export function milestone(label) {
  const g = new THREE.Group();
  g.add(at(box(.9, 1.1, .35, "#ffffff", .08), 0, .55, 0));
  const dome = new THREE.Mesh(new THREE.CylinderGeometry(.45, .45, .35, 20, 1, false, 0, Math.PI), clay("#ffc93c"));
  dome.rotation.set(Math.PI / 2, Math.PI / 2, 0); dome.position.y = 1.1; dome.castShadow = true;
  g.add(dome);
  if (label) { const s = sticker(label, { bg: "#ffffff", fg: "#16181d", w: 160, h: 64, font: 34 }); s.scale.set(.8, .32, 1); s.position.set(0, .6, .2); g.add(s); }
  return g;
}

export function cameraPole() {
  const g = new THREE.Group();
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(.13, .16, 6.4, 12), clay("#9aa0a8"));
  pole.position.y = 3.2; pole.castShadow = true;
  g.add(pole, at(box(1.3, .14, .14, "#9aa0a8", .05), .5, 6.2, 0));
  const head = new THREE.Group();
  head.add(box(1.2, .55, .6, "#ffffff", .18));
  const lens = new THREE.Mesh(new THREE.CylinderGeometry(.2, .2, .2, 18), clay("#16181d"));
  lens.rotation.z = Math.PI / 2; lens.position.x = .66; head.add(lens);
  const rec = new THREE.Mesh(new THREE.SphereGeometry(.07, 10, 8), clay("#e5372b", { emissive: "#e5372b", emissiveIntensity: 1 }));
  rec.position.set(.3, .2, .31); head.add(rec);
  head.position.set(1.1, 5.85, 0);
  g.add(head);
  g.userData.head = head;
  g.userData.rec = rec;
  return g;
}

/** A sticker label drawn on a canvas, shown as a sprite that always faces the camera. */
export function sticker(text, { bg = "#ffffff", fg = "#16181d", w = 256, h = 96, font = 44, border = "#16181d" } = {}) {
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, transparent: true, depthWrite: false }));
  sprite.renderOrder = 10;
  sprite.userData.draw = (t, b = bg, f = fg) => {
    const c = canvas.getContext("2d");
    c.clearRect(0, 0, w, h);
    const r = h / 2 - 6;
    c.fillStyle = "#16181d";
    c.beginPath(); c.roundRect(9, 9, w - 12, h - 12, r); c.fill(); // hard shadow
    c.fillStyle = b; c.strokeStyle = border; c.lineWidth = 4;
    c.beginPath(); c.roundRect(3, 3, w - 12, h - 12, r); c.fill(); c.stroke();
    c.fillStyle = f; c.font = `800 ${font}px Overpass, system-ui, sans-serif`;
    c.textAlign = "center"; c.textBaseline = "middle";
    c.fillText(t, (w - 6) / 2, (h - 6) / 2 + 3);
    texture.needsUpdate = true;
  };
  sprite.userData.draw(text);
  return sprite;
}
