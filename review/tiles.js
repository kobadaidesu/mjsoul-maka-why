import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

const models = new Map();
const icons = new Map();
const width = 0.94;
const units = width / 0.021;
const halfDepth = 0.00825 * units;
const halfLength = 0.014 * units;

// Filter the studio lights once and share the reflection map across both views.
export function studio(renderer) {
  const room = new RoomEnvironment();
  const generator = new THREE.PMREMGenerator(renderer);
  const environment = generator.fromScene(room, 0.035).texture;
  room.dispose();
  generator.dispose();
  return environment;
}
export function lightTable(scene, environment, upright = false) {
  scene.environment = environment;
  scene.environmentIntensity = 0.255;
  const lights = new THREE.Object3D();
  lights.add(new THREE.HemisphereLight(0xf0f5ff, 0x597198, 0.48));
  const key = new THREE.DirectionalLight(0xfff9f0, 1.58);
  key.position.set(-5, 9, -2);
  const rim = new THREE.DirectionalLight(0xbddaff, 0.66);
  rim.position.set(6, 3, 1);
  lights.add(key, rim);
  if (upright) lights.rotation.x = Math.PI / 2;
  scene.add(lights);
}

// Darken the lower edge and sidewalls where neighbouring pieces block bounced light.
function resinShading() {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 320;
  const ctx = canvas.getContext("2d");
  const falloff = ctx.createLinearGradient(0, 0, 0, 320);
  for (const [t, c] of [
    [0, "#e0e4ec"],
    [0.05, "#fff"],
    [0.38, "#fdfdfe"],
    [0.94, "#edeeef"],
    [1, "#d0d4dc"],
  ])
    falloff.addColorStop(t, c);
  ctx.fillStyle = falloff;
  ctx.fillRect(0, 0, 256, 320);
  const edge = ctx.createLinearGradient(0, 0, 256, 0);
  for (const [t, opacity] of [
    [0, 0.24],
    [0.035, 0.03],
    [0.2, 0],
    [0.8, 0],
    [0.965, 0.04],
    [1, 0.29],
  ])
    edge.addColorStop(t, "rgba(29,43,68," + opacity + ")");
  ctx.fillStyle = edge;
  ctx.fillRect(0, 0, 256, 320);
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.channel = 1;
  return map;
}

export async function loadTiles(renderer, environment) {
  const source = document.getElementById("tile-models");
  const bytes = atob(source.textContent.trim());
  source.remove();
  const data = new Uint8Array(bytes.length);
  for (let i = 0; i < bytes.length; i++) data[i] = bytes.charCodeAt(i);
  const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("gzip"));
  const buffer = await new Response(stream).arrayBuffer();
  const gltf = await new GLTFLoader().parseAsync(buffer, "");
  const shading = resinShading();
  let crimson;
  gltf.scene.traverse((part) => {
    if (!part.isMesh) return;
    const mat = part.material;
    mat.side = THREE.FrontSide;
    if (mat.name === "ivory_resin" || mat.name === "honey_back") {
      const geometry = part.geometry;
      const pos = geometry.attributes.position;
      const uv = new THREE.BufferAttribute(new Float32Array(pos.count * 2), 2);
      for (let i = 0; i < pos.count; i++)
        uv.setXY(i, pos.getX(i) / 0.021 + 0.5, pos.getY(i) / 0.028);
      geometry.setAttribute("uv1", uv);
      mat.map = shading;
      mat.clearcoat = 0.45;
      mat.clearcoatRoughness = 0.19;
    }
    if (!crimson && mat.name === "vermilion_enamel") {
      crimson = mat.clone();
      crimson.color.setHex(0xd62419);
    }
  });
  for (const model of gltf.scene.children) {
    const [suit, digit] = model.name;
    const code = digit + suit;
    model.scale.setScalar(units);
    model.position.y = -halfLength;
    const centered = new THREE.Group();
    centered.add(model.clone());
    models.set(code, centered);
    if (digit === "5" && suit !== "z") {
      const red = centered.clone();
      red.traverse((part) => {
        if (part.isMesh && part.material.name.endsWith("_enamel")) part.material = crimson;
      });
      models.set("0" + suit, red);
    }
  }
  if (models.size !== 37) throw new Error("Incomplete tile set");
  makeIcons(renderer, environment);
}

// Render the same models at a shallow angle once for the indicators and sidebar.
function makeIcons(renderer, environment) {
  const atlas = new THREE.Scene();
  lightTable(atlas, environment, true);
  const columns = 7,
    rows = 6;
  const w = 192,
    h = 282,
    unitHeight = h / w;
  const view = new THREE.OrthographicCamera(0, columns, 0, -rows * unitHeight, 0.1, 20);
  view.position.z = 8;
  const entries = [...models, ["back", models.get("5z")]];
  entries.forEach(([code, model], i) => {
    const tile = model.clone();
    tile.rotation.x = 0.14;
    if (code === "back") tile.rotation.y = Math.PI;
    tile.position.set((i % columns) + 0.5, -(Math.floor(i / columns) + 0.5) * unitHeight, 0);
    atlas.add(tile);
  });
  const density = renderer.getPixelRatio();
  renderer.setPixelRatio(1);
  renderer.setSize(w * columns, h * rows, false);
  renderer.render(atlas, view);
  const cell = document.createElement("canvas");
  cell.width = w;
  cell.height = h;
  const ctx = cell.getContext("2d");
  const snapshot = document.createElement("canvas");
  snapshot.width = w * columns;
  snapshot.height = h * rows;
  snapshot.getContext("2d").drawImage(renderer.domElement, 0, 0);
  entries.forEach(([code], i) => {
    ctx.clearRect(0, 0, w, h);
    ctx.drawImage(snapshot, (i % columns) * w, Math.floor(i / columns) * h, w, h, 0, 0, w, h);
    icons.set(code, cell.toDataURL("image/webp", 0.98));
  });
  renderer.setPixelRatio(density);
}

export function icon(code) {
  return icons.get(code);
}

export function rackTile(code) {
  const tile = models.get(code).clone();
  tile.rotation.x = 0.235;
  return tile;
}

export function positionTile(tile, x, y, pixels) {
  const scale = pixels / width;
  tile.scale.setScalar(scale);
  tile.position.set(x, y, -halfDepth * scale);
}

// A shared penumbra grounds the pieces without a shadow pass over every engraving.
const shadowGeo = new THREE.PlaneGeometry(1.61, 1.92);
shadowGeo.rotateX(-Math.PI / 2);
function contactShadow() {
  const canvas = document.createElement("canvas");
  canvas.width = 161;
  canvas.height = 192;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#081120";
  for (const [blur, opacity, x, y] of [
    [11, 0.52, 5, 6],
    [3, 0.76, 1, 2],
  ]) {
    ctx.filter = "blur(" + blur + "px)";
    ctx.globalAlpha = opacity;
    ctx.beginPath();
    ctx.roundRect(33 + x, 33 + y, 95, 126, 8);
    ctx.fill();
  }
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  return new THREE.MeshBasicMaterial({ map, transparent: true, depthWrite: false });
}
let shadowMat;
export function addTile(parent, code, x, z, scale = 1) {
  const group = new THREE.Group();
  group.position.set(x, 0, z);
  group.scale.setScalar(scale);
  const shadow = new THREE.Mesh(shadowGeo, (shadowMat ??= contactShadow()));
  shadow.position.y = 0.002;
  if (parent.parent) shadow.rotation.y = -parent.rotation.y - parent.parent.rotation.y;
  const tile = models.get(code).clone();
  tile.rotation.x = -Math.PI / 2;
  tile.position.y = halfDepth;
  group.add(shadow, tile);
  parent.add(group);
  return group;
}

// Project the top face, excluding the tile's thickness and contact shadow.
export function tileFaceBounds(group, camera) {
  const bounds = new THREE.Box3();
  for (const x of [-width / 2, width / 2]) {
    for (const z of [-halfLength, halfLength]) {
      const corner = new THREE.Vector3(x, 2 * halfDepth, z);
      bounds.expandByPoint(corner.applyMatrix4(group.matrixWorld).project(camera));
    }
  }
  const { min, max } = bounds;
  return {
    left: (1 + min.x) * 50 + "%",
    top: (1 - max.y) * 50 + "%",
    width: (max.x - min.x) * 50 + "%",
    height: (max.y - min.y) * 50 + "%",
  };
}
