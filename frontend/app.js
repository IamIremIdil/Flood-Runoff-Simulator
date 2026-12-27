import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const container = document.getElementById("canvasContainer");
const siteSelect = document.getElementById("siteSelect");
const siteMeta = document.getElementById("siteMeta");
const modeSelect = document.getElementById("modeSelect");
const rainSlider = document.getElementById("rainSlider");
const durSlider = document.getElementById("durSlider");
const exagSlider = document.getElementById("exagSlider");
const toolSelect = document.getElementById("toolSelect");
const modRadius = document.getElementById("modRadius");
const modMag = document.getElementById("modMag");
const modList = document.getElementById("modList");
const clearModsBtn = document.getElementById("clearModsBtn");
const runBtn = document.getElementById("runBtn");
const statusText = document.getElementById("statusText");
const metricsContent = document.getElementById("metricsContent");
const playPauseBtn = document.getElementById("playPauseBtn");
const timeSlider = document.getElementById("timeSlider");
const timeLabel = document.getElementById("timeLabel");

// Three.js Scene Setup
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x9fc4e8); // daylight sky
scene.fog = new THREE.Fog(0x9fc4e8, 250, 650);

const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 2000);
camera.position.set(110, 95, 110);

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(window.devicePixelRatio);
container.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;

// Sky light plus a low sun that casts shadows
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
scene.add(new THREE.HemisphereLight(0xdcecff, 0x5a4a35, 1.1));
const dirLight = new THREE.DirectionalLight(0xfff1d6, 1.8);
dirLight.position.set(90, 100, 40);
dirLight.castShadow = true;
dirLight.shadow.mapSize.set(2048, 2048);
Object.assign(dirLight.shadow.camera, { left: -190, right: 190, top: 190, bottom: -190, far: 500 });
dirLight.shadow.normalBias = 0.6;
scene.add(dirLight);

const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();

// Application State
let currentTerrain = null;
let terrainMesh = null;
let waterMesh = null;
let buildingMesh = null;
let seeThrough = false; // press B to fade buildings

function applyBuildingFade() {
  if (!buildingMesh) return;
  for (const mesh of [buildingMesh, ...buildingMesh.children]) {
    mesh.material.transparent = seeThrough;
    mesh.material.opacity = seeThrough ? 0.18 : 1;
    mesh.material.depthWrite = !seeThrough;
    mesh.material.needsUpdate = true;
    mesh.castShadow = !seeThrough;
  }
}
let markerGroup = new THREE.Group();
scene.add(markerGroup);

let modifications = [];
let simFrames = [];
let simTimestamps = [];
let simMode = "level2";
let currentFrameIdx = 0;
let isPlaying = false;
let lastAnimMs = 0;

let WORLD_SIZE = 120; // 3D footprint, set from the real size of the area

function resize() {
  const w = container.clientWidth;
  const h = container.clientHeight;
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h);
}
window.addEventListener("resize", resize);
resize();

function depthToColor(val, mode) {
  if (mode === "level1") {
    const c = new THREE.Color();
    c.setHSL(0.56 - 0.56 * Math.min(val, 1.0), 0.9, 0.5);
    return c;
  }
  if (val < 0.05) return new THREE.Color(0x38bdf8);
  if (val < 0.30) return new THREE.Color(0x38bdf8).lerp(new THREE.Color(0x2563eb), (val - 0.05) / 0.25);
  if (val < 0.80) return new THREE.Color(0x2563eb).lerp(new THREE.Color(0xef4444), (val - 0.30) / 0.50);
  return new THREE.Color(0xef4444);
}

function buildTerrainMeshes(terrain) {
  if (terrainMesh) {
    scene.remove(terrainMesh);
    terrainMesh.geometry.dispose();
  }
  if (waterMesh) {
    scene.remove(waterMesh);
    waterMesh.geometry.dispose();
  }

  const { rows, cols, dem, dem_min, dem_max, buildings } = terrain;
  const longestKm = Math.max(cols * terrain.dx, rows * terrain.dy) / 1000;
  WORLD_SIZE = THREE.MathUtils.clamp(60 * longestKm, 50, 260);
  const exag = parseFloat(exagSlider.value);
  const elevSpan = Math.max(dem_max - dem_min, 1.0);
  const scaleY = (WORLD_SIZE / Math.max(rows * terrain.dx, cols * terrain.dy)) * exag;

  // Terrain Plane
  const tGeo = new THREE.PlaneGeometry(WORLD_SIZE, WORLD_SIZE * (rows / cols), cols - 1, rows - 1);
  tGeo.rotateX(-Math.PI / 2);

  const pos = tGeo.attributes.position;
  const colors = new Float32Array(rows * cols * 3);

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const idx = r * cols + c;
      const zRel = (dem[r][c] - dem_min) * scaleY;
      pos.setY(idx, zRel);

      const t = (dem[r][c] - dem_min) / elevSpan;
      const colObj = buildings[r][c]
        ? new THREE.Color(0x94a3b8)
        : new THREE.Color(0x2d4a3e).lerp(new THREE.Color(0x8d7b68), t);
      colors[idx * 3] = colObj.r;
      colors[idx * 3 + 1] = colObj.g;
      colors[idx * 3 + 2] = colObj.b;
    }
  }
  tGeo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  tGeo.computeVertexNormals();

  // Grass on flat ground, soil and rock as it gets steeper, with slight variation
  const normals = tGeo.attributes.normal;
  const grass = new THREE.Color(0x4f7a32);
  const dry = new THREE.Color(0x9a8f55);
  const rock = new THREE.Color(0x7d7266);
  const ground = new THREE.Color();
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const i = r * cols + c;
      const height = (dem[r][c] - dem_min) / elevSpan;
      const steep = THREE.MathUtils.smoothstep(1 - normals.getY(i), 0.08, 0.35);
      const noise = Math.abs(Math.sin(r * 12.9898 + c * 78.233) * 43758.5453) % 1;
      ground.copy(grass).lerp(dry, height).lerp(rock, steep).multiplyScalar(0.9 + noise * 0.2);
      if (buildings[r][c]) ground.set(0x8a8a86); // paved
      tGeo.attributes.color.setXYZ(i, ground.r, ground.g, ground.b);
    }
  }

  terrainMesh = new THREE.Mesh(
    tGeo,
    new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.9, metalness: 0.05 })
  );
  terrainMesh.receiveShadow = true;
  scene.add(terrainMesh);

  // Water Surface Plane (starts hidden under terrain)
  const wGeo = new THREE.PlaneGeometry(WORLD_SIZE, WORLD_SIZE * (rows / cols), cols - 1, rows - 1);
  wGeo.rotateX(-Math.PI / 2);
  const wColors = new Float32Array(rows * cols * 3);
  wGeo.setAttribute("color", new THREE.BufferAttribute(wColors, 3));

  waterMesh = new THREE.Mesh(
    wGeo,
    new THREE.MeshStandardMaterial({
      vertexColors: true,
      transparent: true,
      opacity: 0.78,
      roughness: 0.08,
      metalness: 0.25,
      side: THREE.DoubleSide,
    })
  );
  waterMesh.visible = false;
  waterMesh.receiveShadow = true;
  scene.add(waterMesh);

  // One 3D block per building cell
  if (buildingMesh) {
    scene.remove(buildingMesh);
    buildingMesh.geometry.dispose();
  }
  const cells = [];
  buildings.forEach((line, r) => line.forEach((b, c) => b && cells.push([r, c])));
  const widthZ = WORLD_SIZE * (rows / cols);
  const height = Math.max(terrain.building_height_m * scaleY, 0.8);
  buildingMesh = new THREE.InstancedMesh(
    new THREE.BoxGeometry((WORLD_SIZE / cols) * 0.8, height, (widthZ / rows) * 0.8),
    new THREE.MeshStandardMaterial({ color: 0xe8ddc7, roughness: 0.8 }),
    cells.length
  );
  const place = new THREE.Matrix4();
  cells.forEach(([r, c], i) => {
    place.setPosition(
      (c / (cols - 1) - 0.5) * WORLD_SIZE,
      (dem[r][c] - dem_min) * scaleY + height / 2,
      (r / (rows - 1) - 0.5) * widthZ
    );
    buildingMesh.setMatrixAt(i, place);
  });
  // Pitched roofs, attached to the walls so they are removed together
  const roofHeight = height * 0.45;
  const roofGeo = new THREE.ConeGeometry(Math.SQRT1_2, 1, 4);
  roofGeo.rotateY(Math.PI / 4);
  roofGeo.scale((WORLD_SIZE / cols) * 0.9, roofHeight, (widthZ / rows) * 0.9);
  const roofs = new THREE.InstancedMesh(
    roofGeo,
    new THREE.MeshStandardMaterial({ color: 0xa5482f, roughness: 0.7, flatShading: true }),
    cells.length
  );
  const lift = new THREE.Matrix4().makeTranslation(0, (height + roofHeight) / 2, 0);
  cells.forEach((_, i) => {
    buildingMesh.getMatrixAt(i, place);
    roofs.setMatrixAt(i, place.premultiply(lift));
  });
  buildingMesh.castShadow = buildingMesh.receiveShadow = true;
  roofs.castShadow = true;
  buildingMesh.add(roofs);
  scene.add(buildingMesh);
  applyBuildingFade();
  rebuildMarkers();
}

function renderWaterFrame(frameIdx) {
  if (!currentTerrain || !waterMesh || !simFrames.length) return;

  const frame = simFrames[frameIdx];
  const { rows, cols, dem, dem_min } = currentTerrain;
  const exag = parseFloat(exagSlider.value);
  const scaleY = (WORLD_SIZE / Math.max(rows * currentTerrain.dx, cols * currentTerrain.dy)) * exag;

  const pos = waterMesh.geometry.attributes.position;
  const colAttr = waterMesh.geometry.attributes.color;

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const idx = r * cols + c;
      const val = frame[r][c];
      const baseY = (dem[r][c] - dem_min) * scaleY;

      if (simMode === "level1") {
        // Lift high-accumulation cells slightly above terrain
        pos.setY(idx, val >= 0.5 ? baseY + 0.35 : baseY - 0.8);
      } else {
        // Exaggerate water depth slightly for visual clarity while hiding dry cells below terrain
        pos.setY(idx, val >= 0.02 ? baseY + Math.max(val * scaleY * 4.0, 0.2) : baseY - 0.8);
      }

      const color = depthToColor(val, simMode);
      colAttr.setXYZ(idx, color.r, color.g, color.b);
    }
  }

  pos.needsUpdate = true;
  colAttr.needsUpdate = true;
  waterMesh.geometry.computeVertexNormals();
  waterMesh.visible = true;

  timeSlider.value = frameIdx;
  const mins = (simTimestamps[frameIdx] || 0) / 60.0;
  timeLabel.textContent = simMode === "level1" ? "Static L1" : `t = ${mins.toFixed(1)} min`;
}

function rebuildMarkers() {
  while (markerGroup.children.length) markerGroup.remove(markerGroup.children[0]);
  if (!currentTerrain) return;

  const { rows, cols, dem, dem_min } = currentTerrain;
  const exag = parseFloat(exagSlider.value);
  const scaleY = (WORLD_SIZE / Math.max(rows * currentTerrain.dx, cols * currentTerrain.dy)) * exag;
  const widthZ = WORLD_SIZE * (rows / cols);

  for (const mod of modifications) {
    const x = (mod.col / (cols - 1) - 0.5) * WORLD_SIZE;
    const z = (mod.row / (rows - 1) - 0.5) * widthZ;
    const y = (dem[mod.row][mod.col] - dem_min) * scaleY + 1.8;

    const color =
      mod.kind === "add_inlet" ? 0x22c55e : mod.kind === "block_channel" ? 0xef4444 : 0xf59e0b;
    const pin = new THREE.Mesh(
      new THREE.SphereGeometry(1.3, 14, 14),
      new THREE.MeshStandardMaterial({ color })
    );
    pin.position.set(x, y, z);
    markerGroup.add(pin);
  }
}

function renderModList() {
  modList.innerHTML = "";
  modifications.forEach((m, i) => {
    const li = document.createElement("li");
    li.textContent = `${m.kind} @ (${m.row}, ${m.col}) r=${m.radius_cells}, mag=${m.magnitude}`;
    modList.appendChild(li);
  });
  rebuildMarkers();
}

function renderMetrics(data) {
  if (data.mode === "level1") {
    metricsContent.innerHTML = `
      <div class="metric-row"><span>Flagged Area</span><strong>${data.metrics.flagged_area_m2} m²</strong></div>
      <div class="metric-row"><span>Max Runoff Volume</span><strong>${data.metrics.max_volume_m3} m³</strong></div>
      ${data.comparison ? `<div class="metric-row"><span>Δ Flagged Area vs Base</span><strong>${data.comparison.flagged_area_m2} m²</strong></div>
      <div class="metric-row"><span>Δ Max Volume vs Base</span><strong>${data.comparison.max_volume_m3} m³</strong></div>
      <div class="metric-row"><span>Inlet Drained</span><strong>${data.metrics.inlet_drained_vol_m3} m³</strong></div>` : ""}
    `;
    return;
  }

  const m = data.metrics;
  const cmp = data.comparison;
  let cmpHtml = "";
  if (cmp) {
    const depthCls = cmp.max_depth_delta_m <= 0 ? "delta-good" : "delta-bad";
    const areaCls = cmp.flooded_area_delta_m2 <= 0 ? "delta-good" : "delta-bad";
    cmpHtml = `
      <div class="metric-row"><span>Δ Max Depth vs Base</span><strong class="${depthCls}">${cmp.max_depth_delta_m >= 0 ? "+" : ""}${cmp.max_depth_delta_m} m (${cmp.max_depth_delta_pct}%)</strong></div>
      <div class="metric-row"><span>Δ Flooded Area vs Base</span><strong class="${areaCls}">${cmp.flooded_area_delta_m2 >= 0 ? "+" : ""}${cmp.flooded_area_delta_m2} m² (${cmp.flooded_area_delta_pct}%)</strong></div>
    `;
  }

  metricsContent.innerHTML = `
    <div class="metric-row"><span>Max Flood Depth</span><strong>${m.max_depth_m} m</strong></div>
    <div class="metric-row"><span>Flooded Area</span><strong>${m.flooded_area_ha} ha (${m.flooded_area_m2} m²)</strong></div>
    <div class="metric-row"><span>Inlet Drained Vol</span><strong>${m.inlet_drained_vol_m3} m³</strong></div>
    <div class="metric-row"><span>Mass Error (target &lt;10%)</span><strong>${m.mass_conservation_error_pct}%</strong></div>
    ${cmpHtml}
  `;
}

// Click on 3D Terrain to Place What-If Modifications
renderer.domElement.addEventListener("pointerdown", (ev) => {
  const tool = toolSelect.value;
  if (tool === "none" || !terrainMesh || !currentTerrain) return;

  const rect = renderer.domElement.getBoundingClientRect();
  pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
  pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;

  raycaster.setFromCamera(pointer, camera);
  const hits = raycaster.intersectObject(terrainMesh);
  if (!hits.length) return;

  const pt = hits[0].point;
  const { rows, cols } = currentTerrain;
  const widthZ = WORLD_SIZE * (rows / cols);

  const col = Math.min(cols - 1, Math.max(0, Math.round((pt.x / WORLD_SIZE + 0.5) * (cols - 1))));
  const row = Math.min(rows - 1, Math.max(0, Math.round((pt.z / widthZ + 0.5) * (rows - 1))));

  modifications.push({
    kind: tool,
    row,
    col,
    radius_cells: parseInt(modRadius.value, 10) || 1,
    magnitude: parseFloat(modMag.value) || 2.0,
  });
  renderModList();
});

async function loadSites(selectId) {
  const res = await fetch("/api/sites");
  const sites = await res.json();
  siteSelect.innerHTML = "";
  sites.forEach((s) => {
    const opt = document.createElement("option");
    opt.value = s.site_id;
    opt.textContent = s.name;
    opt.dataset.rain = s.default_rain_mm_hr;
    opt.dataset.dur = s.default_duration_min;
    siteSelect.appendChild(opt);
  });
  if (sites.length) {
    siteSelect.value = selectId || sites[0].site_id;
    await loadSiteTerrain(siteSelect.value);
  }
}

async function loadSiteTerrain(siteId) {
  statusText.textContent = "Loading terrain & OSM data...";
  modifications = [];
  renderModList();
  isPlaying = false;
  playPauseBtn.disabled = true;

  const res = await fetch(`/api/sites/${siteId}/terrain`);
  currentTerrain = await res.json();

  const opt = siteSelect.selectedOptions[0];
  if (opt) {
    rainSlider.value = opt.dataset.rain;
    durSlider.value = opt.dataset.dur;
    document.getElementById("rainVal").textContent = rainSlider.value;
    document.getElementById("durVal").textContent = durSlider.value;
  }

  siteMeta.textContent = `${currentTerrain.cols}×${currentTerrain.rows} grid (${currentTerrain.dx}m cell) • Source: ${currentTerrain.source_mode}`;
  buildTerrainMeshes(currentTerrain);
  statusText.textContent = "Terrain ready. Click 'Run Simulation'.";
}

async function runSimulation() {
  if (!currentTerrain) return;
  runBtn.disabled = true;
  statusText.textContent = "Running hydrological solver...";
  isPlaying = false;

  try {
    const res = await fetch("/api/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        site_id: currentTerrain.site_id,
        mode: modeSelect.value,
        rain_mm_hr: parseFloat(rainSlider.value),
        duration_min: parseFloat(durSlider.value),
        modifications,
        compare_with_base: true,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Simulation failed.");

    simMode = data.mode;
    simFrames = data.frames;
    simTimestamps = data.timestamps_s;
    currentFrameIdx = 0;

    timeSlider.max = Math.max(0, simFrames.length - 1);
    timeSlider.disabled = simFrames.length <= 1;
    playPauseBtn.disabled = simFrames.length <= 1;

    renderWaterFrame(0);
    renderMetrics(data);

    if (simFrames.length > 1) {
      isPlaying = true;
      playPauseBtn.textContent = "Pause";
    }
    statusText.textContent = "Simulation complete.";
  } catch (err) {
    statusText.textContent = `Error: ${err.message}`;
  } finally {
    runBtn.disabled = false;
  }
}

// Event Listeners
siteSelect.addEventListener("change", () => loadSiteTerrain(siteSelect.value));
rainSlider.addEventListener("input", () => (document.getElementById("rainVal").textContent = rainSlider.value));
durSlider.addEventListener("input", () => (document.getElementById("durVal").textContent = durSlider.value));
exagSlider.addEventListener("input", () => {
  document.getElementById("exagVal").textContent = parseFloat(exagSlider.value).toFixed(1);
  if (currentTerrain) {
    buildTerrainMeshes(currentTerrain);
    if (simFrames.length) renderWaterFrame(currentFrameIdx);
  }
});
clearModsBtn.addEventListener("click", () => {
  modifications = [];
  renderModList();
});
runBtn.addEventListener("click", runSimulation);
playPauseBtn.addEventListener("click", () => {
  isPlaying = !isPlaying;
  playPauseBtn.textContent = isPlaying ? "Pause" : "Play";
});
timeSlider.addEventListener("input", () => {
  isPlaying = false;
  playPauseBtn.textContent = "Play";
  currentFrameIdx = parseInt(timeSlider.value, 10);
  renderWaterFrame(currentFrameIdx);
});

// Hover to rotate, +/- to zoom. Input is stored, then eased in over several frames.
let spinTheta = 0;
let spinPhi = 0;
let zoomLog = 0;
const orbit = new THREE.Spherical();
const offset = new THREE.Vector3();

renderer.domElement.addEventListener("pointermove", (ev) => {
  // No hover rotation while dragging or while a what-if tool is selected
  if (ev.pointerType !== "mouse" || ev.buttons !== 0 || toolSelect.value !== "none") return;
  // spinTheta -= ev.movementX * 0.005;
  // spinPhi -= ev.movementY * 0.003;
});

window.addEventListener("keydown", (ev) => {
  if (ev.ctrlKey || ev.metaKey || ev.target.matches('input[type="number"], input[type="text"]')) return;
  if (ev.key === "+" || ev.key === "=") zoomLog += Math.log(0.85);
  if (ev.key === "-") zoomLog -= Math.log(0.85);
  if (ev.key.toLowerCase() === "b") {
    seeThrough = !seeThrough;
    applyBuildingFade();
  }
  if (ev.key.toLowerCase() === "w" && terrainMesh) terrainMesh.material.wireframe = !terrainMesh.material.wireframe;
});

function easeCamera() {
  const k = 0.12; // smaller = smoother and slower
  offset.copy(camera.position).sub(controls.target);
  orbit.setFromVector3(offset);
  orbit.theta += spinTheta * k;
  orbit.phi = THREE.MathUtils.clamp(orbit.phi + spinPhi * k, 0.15, 1.45);
  orbit.radius = THREE.MathUtils.clamp(orbit.radius * Math.exp(zoomLog * k), 30, 500);
  camera.position.copy(controls.target).add(offset.setFromSpherical(orbit));
  spinTheta *= 1 - k;
  spinPhi *= 1 - k;
  zoomLog *= 1 - k;
}

function animate(now) {
  requestAnimationFrame(animate);
  easeCamera();
  controls.update();

  if (isPlaying && simFrames.length > 1 && now - lastAnimMs > 220) {
    currentFrameIdx = (currentFrameIdx + 1) % simFrames.length;
    renderWaterFrame(currentFrameIdx);
    lastAnimMs = now;
  }

  renderer.render(scene, camera);
}

// "New area" box: coordinates and size become a YAML file on the server
siteSelect.closest("section").insertAdjacentHTML(
  "afterend",
  `<section class="panel">
    <h2>New Area</h2>
    <label>Name <input type="text" id="newName" placeholder="Kagithane center" /></label>
    <label>Latitude, Longitude <input type="text" id="newCoords" placeholder="41.0850, 28.9720" /></label>
    <label>Width and height (km, 0.5 to 5) <input type="number" id="newSize" min="0.5" max="5" step="0.5" value="1.5" /></label>
    <button id="newBtn" class="secondary">Create Area</button>
  </section>`
);

document.getElementById("newBtn").addEventListener("click", async (ev) => {
  const [lat, lon] = document.getElementById("newCoords").value.split(",").map(parseFloat);
  const name = document.getElementById("newName").value.trim();
  const size_km = parseFloat(document.getElementById("newSize").value);
  if (!name || !Number.isFinite(lat) || !Number.isFinite(lon)) {
    statusText.textContent = "Enter a name and coordinates like 41.0850, 28.9720";
    return;
  }
  ev.target.disabled = true;
  statusText.textContent = "Downloading the new area...";
  try {
    const res = await fetch("/api/sites", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, lat, lon, size_km }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Check the values.");
    await loadSites(data.site_id);
  } catch (err) {
    statusText.textContent = `Error: ${err.message}`;
  } finally {
    ev.target.disabled = false;
  }
});

loadSites();
animate(0);
window.sim = { scene, renderer, camera, state: () => ({ t: currentTerrain, m: terrainMesh, f: simFrames[currentFrameIdx], mode: simMode }) };
