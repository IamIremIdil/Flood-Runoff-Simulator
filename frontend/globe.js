// Globe location picker, fullscreen and simulation hover. Uses window.sim from app.js.
import * as THREE from "three";
const RAW = "https://cdn.jsdelivr.net/gh/";
const WORLD = RAW + "nvkelso/natural-earth-vector@v5.1.2/geojson/ne_50m_admin_0_countries.geojson";
const TR = RAW + "cihadturhan/tr-geojson@master/geo/tr-cities-utf8.json";
const el = (tag, css, parent = document.body, text = "") => {
  const e = document.createElement(tag); e.style.cssText = css; e.textContent = text; parent.appendChild(e); return e;
};
const BTN = "padding:8px 12px;border-radius:6px;border:1px solid #30363d;background:#161b22;color:#e6edf3;cursor:pointer";
const bar = el("div", "position:fixed;top:60px;right:16px;display:flex;gap:6px;z-index:5");
const button = (text, fn, parent = bar) => { const b = el("button", BTN, parent, text); b.onclick = fn; return b; };

// ---------- globe ----------
const box = el("div", "position:fixed;inset:0;background:#0d1117;z-index:20;display:none;overflow:hidden");
const renderer = new THREE.WebGLRenderer({ antialias: true });
box.appendChild(renderer.domElement);
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(45, 1, 0.01, 10), globe = new THREE.Group();
scene.add(globe);
const sphere = new THREE.Mesh(new THREE.SphereGeometry(1, 96, 64), new THREE.MeshBasicMaterial({ color: 0x131c33 }));
globe.add(sphere);
let dist = 3, goal = 3, provinces = [], picked = null, loaded = false, spin = [0, 0], drag = null;
let tx = 0, ty = 0, vx = 0, vy = 0; // target angles and speed
const vec = (lon, lat, r = 1.002) => {
  const a = THREE.MathUtils.degToRad(lat), o = THREE.MathUtils.degToRad(lon);
  return new THREE.Vector3(r * Math.cos(a) * Math.sin(o), r * Math.sin(a), r * Math.cos(a) * Math.cos(o));
};
const polys = (f) => (f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates);
function lines(features, color, opacity, r) {
  const pts = [];
  for (const f of features) for (const p of polys(f)) for (const ring of p)
    for (let i = 1; i < ring.length; i++) pts.push(vec(...ring[i - 1], r), vec(...ring[i], r));
  const m = new THREE.LineBasicMaterial({ color, transparent: true, opacity });
  globe.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pts), m));
  return m;
}
let cityMat = null;
const inRing = (x, y, ring) => ring.reduce((inside, [xi, yi], i) => {
  const [xj, yj] = ring[(i + ring.length - 1) % ring.length];
  return (yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi ? !inside : inside;
}, false);
const provinceAt = (lon, lat) => provinces.find((f) => polys(f).some((p) => inRing(lon, lat, p[0])));

const panel = el("div", "position:absolute;left:0;top:0;bottom:0;width:250px;padding:16px;display:grid;align-content:start;gap:8px;background:#161b22e6;border-right:1px solid #30363d;color:#e6edf3;font:14px system-ui;transition:transform .35s ease,visibility .35s", box);
let shut = false;
const arrow = button("‹", () => {
  shut = !shut;
  panel.style.transform = shut ? "translateX(-100%)" : "";
  panel.style.visibility = shut ? "hidden" : "";
  arrow.style.left = shut ? "0" : "283px";
  arrow.textContent = shut ? "›" : "‹";
  arrow.setAttribute("aria-label", shut ? "Open panel" : "Close panel");
}, box);
arrow.style.cssText += ";position:absolute;left:283px;top:16px;border-radius:0 6px 6px 0;font-size:18px;transition:left .35s ease";
arrow.setAttribute("aria-label", "Close panel");
const info = el("div", "", panel, "Move the pointer to the edges or drag to turn. Click a place in Türkiye.");
const nameIn = el("input", BTN, panel); nameIn.placeholder = "Area name";
const size = el("select", BTN, panel);
[1, 2, 3, 5].forEach((k) => (el("option", "", size, `${k} × ${k} km`).value = k));
size.value = 2;
const use = button("Use this area", create, panel);
use.disabled = true;
const zoom = (f) => (goal = Math.min(3.5, Math.max(1.04, 1 + (goal - 1) * f)));
const zbar = el("div", "position:absolute;right:16px;bottom:16px;display:flex;gap:6px", box);
button("+", () => zoom(0.6), zbar); button("−", () => zoom(1.6), zbar);
button("Close", () => (box.style.display = "none"), zbar);
const frame = el("div", "position:absolute;display:none;pointer-events:none", box);
for (const [v, h] of [["top", "left"], ["top", "right"], ["bottom", "left"], ["bottom", "right"]])
  el("i", `position:absolute;${v}:0;${h}:0;width:12px;height:12px;border-${v}:3px solid #ffcc4d;border-${h}:3px solid #ffcc4d`, frame);

async function create() {
  use.disabled = true; info.textContent = "Downloading terrain…";
  const res = await fetch("/api/sites", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: nameIn.value, ...picked, size_km: +size.value }) });
  const data = await res.json().catch(() => ({}));
  if (res.ok) { sessionStorage.site = data.site_id; return location.reload(); }
  info.textContent = typeof data.detail === "string" ? data.detail : "Could not create the area. Enter a name.";
  use.disabled = false;
}
const cv = renderer.domElement;
cv.onpointerdown = (e) => {
  drag = { moved: 0 }; vx = vy = 0; tx = globe.rotation.x; ty = globe.rotation.y;
  cv.setPointerCapture(e.pointerId);
};
cv.onpointermove = (e) => {
  const k = (dist - 1) * 0.0022;
  if (drag) {
    drag.moved += Math.abs(e.movementX) + Math.abs(e.movementY);
    vy = e.movementX * k; vx = e.movementY * k;
    ty += vy; tx += vx; spin = [0, 0];
  } else { // dead zone in the middle so you can aim; edges turn the globe
    const push = (v) => Math.sign(v) * Math.max(0, Math.abs(v) - 0.6);
    spin = [push((e.clientX / innerWidth) * 2 - 1), push((e.clientY / innerHeight) * 2 - 1)];
  }
};
cv.onpointerleave = () => (spin = [0, 0]);
cv.onpointerup = (e) => {
  const click = drag && drag.moved < 5; drag = null;
  if (!click) return;
  const ray = new THREE.Raycaster();
  ray.setFromCamera(new THREE.Vector2((e.clientX / innerWidth) * 2 - 1, 1 - (e.clientY / innerHeight) * 2), camera);
  const hit = ray.intersectObject(sphere)[0];
  if (!hit) return;
  const p = globe.worldToLocal(hit.point).normalize();
  const lat = THREE.MathUtils.radToDeg(Math.asin(p.y)), lon = THREE.MathUtils.radToDeg(Math.atan2(p.x, p.z));
  const prov = provinceAt(lon, lat);
  if (!prov) { info.textContent = "Only places in Türkiye are supported."; return; }
  picked = { lat: +lat.toFixed(5), lon: +lon.toFixed(5) };
  info.textContent = `${prov.properties.name}: ${picked.lat}, ${picked.lon}`;
  nameIn.value = prov.properties.name; use.disabled = false;
};
cv.onwheel = (e) => zoom(e.deltaY > 0 ? 1.15 : 0.87);
function tick() {
  if (box.style.display === "none") return;
  requestAnimationFrame(tick);
  dist += (goal - dist) * 0.12; camera.position.z = dist;
  if (!drag) { // ease into edge turning, and glide to a stop after a drag
    vy += (-spin[0] * (dist - 1) * 0.03 - vy) * 0.06;
    vx += (-spin[1] * (dist - 1) * 0.03 - vx) * 0.06;
    ty += vy; tx += vx;
  }
  tx = Math.max(-1.4, Math.min(1.4, tx));
  globe.rotation.x += (tx - globe.rotation.x) * 0.18;
  globe.rotation.y += (ty - globe.rotation.y) * 0.18;
  if (cityMat) cityMat.opacity += (0.8 * THREE.MathUtils.clamp((2.2 - dist) / 0.7, 0, 1) - cityMat.opacity) * 0.06;
  renderer.render(scene, camera);
  frame.style.display = "none";
  if (!picked) return;
  const at = (dLat) => globe.localToWorld(vec(picked.lon, picked.lat + dLat));
  const c = at(0);
  if (c.z < 1 / dist) return; // far side
  const half = +size.value / 222.64;
  const a = c.clone().project(camera), b = at(half).project(camera);
  const px = Math.max(34, Math.hypot(a.x - b.x, a.y - b.y) * innerHeight);
  Object.assign(frame.style, { display: "block", width: px + "px", height: px + "px",
    left: ((a.x + 1) / 2) * innerWidth - px / 2 + "px", top: ((1 - a.y) / 2) * innerHeight - px / 2 + "px" });
}
const fit = () => { renderer.setSize(innerWidth, innerHeight); camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); };
addEventListener("resize", fit);
async function open() {
  box.style.display = "block"; fit(); tick();
  if (loaded) return;
  loaded = true;
  tx = THREE.MathUtils.degToRad(39); ty = THREE.MathUtils.degToRad(-35);
  globe.rotation.set(tx, ty, 0);
  try {
    const [w, t] = await Promise.all([WORLD, TR].map((u) => fetch(u).then((r) => r.json())));
    lines(w.features, 0xc7d2fe, 0.85, 1.002);
    provinces = t.features; cityMat = lines(provinces, 0x818cf8, 0, 1.003);
  } catch { loaded = false; info.textContent = "Map borders did not load. Check your connection and reopen."; }
}
button("Choose location", open);

// ---------- account, fullscreen ----------
const full = () => document.fullscreenElement ? document.exitFullscreen() : document.getElementById("layout").requestFullscreen();
button("Full screen (F)", full);
button("Sign out", async () => { await fetch("/api/auth/logout", { method: "POST" }); location.href = "/login"; });
document.addEventListener("fullscreenchange", () => setTimeout(() => dispatchEvent(new Event("resize")), 100));
addEventListener("keydown", (e) => {
  if (/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
  if (box.style.display !== "none") {
    if (e.key === "+" || e.key === "=") zoom(0.6);
    if (e.key === "-") zoom(1.6);
    if (e.key === "Escape") box.style.display = "none";
    e.stopImmediatePropagation(); // keep sim shortcuts off while the globe is open
  } else if (e.key.toLowerCase() === "f") full();
}, true);

// ---------- simulation hover ----------
const tip = el("div", "position:fixed;display:none;pointer-events:none;z-index:6;padding:6px 9px;border-radius:6px;background:#161b22ee;color:#e6edf3;font:12px system-ui;white-space:pre");
const sim = window.sim;
if (sim) {
  const ring = new THREE.Mesh(new THREE.TorusGeometry(1, 0.08, 8, 40), new THREE.MeshBasicMaterial({ color: 0xffffff, depthTest: false }));
  ring.rotation.x = Math.PI / 2; ring.visible = false; sim.scene.add(ring);
  const ray = new THREE.Raycaster(), dom = sim.renderer.domElement;
  const hide = () => { tip.style.display = "none"; ring.visible = false; };
  dom.addEventListener("pointerleave", hide);
  dom.addEventListener("pointermove", (e) => {
    const { t, m, f, mode } = sim.state();
    if (!m || e.buttons) return hide();
    const r = dom.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), sim.camera);
    const hit = ray.intersectObject(m)[0];
    if (!hit) return hide();
    m.geometry.computeBoundingBox();
    const b = m.geometry.boundingBox, p = m.worldToLocal(hit.point.clone());
    const col = Math.round(((p.x - b.min.x) / (b.max.x - b.min.x)) * (t.cols - 1));
    const row = Math.round(((p.z - b.min.z) / (b.max.z - b.min.z)) * (t.rows - 1));
    const v = f?.[row]?.[col];
    tip.textContent = `Elevation ${t.dem[row][col]} m` + (v === undefined ? "" :
      mode === "level1" ? `\nFlow index ${v.toFixed(2)}` : `\nWater ${v.toFixed(2)} m`) + (t.buildings[row][col] ? "\nBuilding" : "");
    Object.assign(tip.style, { display: "block", left: e.clientX + 14 + "px", top: e.clientY + 14 + "px" });
    const rad = +document.getElementById("modRadius").value || 1;
    ring.scale.setScalar(rad * ((b.max.x - b.min.x) / (t.cols - 1)));
    ring.position.copy(hit.point); ring.visible = true;
  });
  document.getElementById("layout").append(bar, box, tip); // stay visible in full screen
}
if (sessionStorage.site) {
  const s = document.getElementById("siteSelect");
  const wait = setInterval(() => {
    if (![...s.options].some((o) => o.value === sessionStorage.site)) return;
    s.value = sessionStorage.site; delete sessionStorage.site; clearInterval(wait);
    s.dispatchEvent(new Event("change"));
  }, 300);
}

// ---------- rename ----------
button("Rename area", async () => {
  const s = document.getElementById("siteSelect"), opt = s.selectedOptions[0];
  const name = opt && prompt("New name for this area", opt.textContent)?.trim();
  if (!name) return;
  const res = await fetch(`/api/sites/${s.value}`, { method: "PATCH",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) });
  if (res.ok) opt.textContent = name;
  else alert("Could not rename. Use 1 to 60 characters.");
});

// ---------- sliding sidebar ----------
{
  const side = document.getElementById("sidebar"), view = document.getElementById("viewportWrap");
  side.style.cssText += ";flex-shrink:0;transition:margin-left .35s ease,visibility .35s";
  view.style.minWidth = "0"; // let the 3D view shrink again when the tray reopens
  let closed = false;
  const tab = button("‹", () => {
    closed = !closed;
    side.style.marginLeft = closed ? `-${side.offsetWidth}px` : "0";
    side.style.visibility = closed ? "hidden" : "";
    tab.textContent = closed ? "›" : "‹";
    tab.setAttribute("aria-label", closed ? "Open sidebar" : "Close sidebar");
  }, view);
  tab.style.cssText += ";position:absolute;left:0;top:14px;z-index:4;border-radius:0 6px 6px 0;font-size:18px";
  tab.setAttribute("aria-label", "Close sidebar");
  new ResizeObserver(() => {
    dispatchEvent(new Event("resize")); // app.js resizes the canvas, which clears it
    sim?.renderer.render(sim.scene, sim.camera); // redraw before the browser paints
  }).observe(view);
}
