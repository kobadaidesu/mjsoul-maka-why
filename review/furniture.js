import * as THREE from "three";

// Generate the textile once, keeping individual threads independent of viewport size.
export function weave(canvas) {
  const size = 512;
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext("2d");
  const texture = ctx.createImageData(size, size);
  let seed = 93;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      const i = (y * size + x) * 4;
      const shade = (seed / 4294967296) * 170 + ((x + y) % 4 === 0 ? 57 : 0);
      texture.data.set([shade, shade, shade, 255], i);
    }
  }
  ctx.putImageData(texture, 0, 0);
  canvas.parentElement.style.setProperty("--weave", "url(" + canvas.toDataURL() + ")");
  canvas.remove();
}
function contour(w, h, r) {
  const path = new THREE.Shape();
  const x = w / 2,
    y = h / 2;
  path.moveTo(-x + r, -y);
  path.lineTo(x - r, -y);
  path.quadraticCurveTo(x, -y, x, -y + r);
  path.lineTo(x, y - r);
  path.quadraticCurveTo(x, y, x - r, y);
  path.lineTo(-x + r, y);
  path.quadraticCurveTo(-x, y, -x, y - r);
  path.lineTo(-x, -y + r);
  path.quadraticCurveTo(-x, -y, -x + r, -y);
  return path;
}
export function tableEdge(environment) {
  const scene = new THREE.Scene();
  scene.environment = environment;
  scene.environmentIntensity = 0.53;
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 1, 160);
  camera.position.z = 100;
  const key = new THREE.DirectionalLight(0xffefd4, 2.6);
  key.position.set(-4, 7, 5);
  scene.add(key);
  const rails = new THREE.Group();
  scene.add(rails);
  const lacquer = new THREE.MeshStandardMaterial({
    color: 0x263036,
    roughness: 0.32,
    metalness: 0.53,
  });
  const brass = new THREE.MeshStandardMaterial({
    color: 0xd5aa65,
    roughness: 0.29,
    metalness: 0.7,
  });
  return (renderer, w, h) => {
    if (camera.right !== w / 2 || camera.top !== h / 2) {
      camera.left = -w / 2;
      camera.right = w / 2;
      camera.top = h / 2;
      camera.bottom = -h / 2;
      camera.updateProjectionMatrix();
      rails.children.forEach((mesh) => mesh.geometry.dispose());
      rails.clear();
      const size = Math.min(1.1, w / 960, h / 660);
      function ring(start, end, bevel, z, mat) {
        const shape = (inset) =>
          contour(w - inset * 2 * size, h - inset * 2 * size, (34 - inset) * size);
        const path = shape(start);
        path.holes.push(shape(end));
        const geometry = new THREE.ExtrudeGeometry(path, {
          depth: 2,
          bevelSize: bevel * size,
          bevelThickness: bevel * size,
          bevelSegments: 4,
          curveSegments: 10,
        });
        const part = new THREE.Mesh(geometry, mat);
        part.position.z = z;
        rails.add(part);
      }
      ring(1, 12, 3, 0, lacquer);
      ring(3, 4, 0.48, 4, brass);
      ring(13, 14, 0.65, 2.6, brass);
    }
    renderer.render(scene, camera);
  };
}

// The display sits on a recessed, chamfered enclosure shared by every turn.
export function consoleBase(scene) {
  const shape = new THREE.Shape();
  const s = 2.24,
    c = 0.36;
  shape.moveTo(-s + c, -s);
  for (const [x, y] of [
    [s - c, -s],
    [s, -s + c],
    [s, s - c],
    [s - c, s],
    [-s + c, s],
    [-s, s - c],
    [-s, -s + c],
    [-s + c, -s],
  ])
    shape.lineTo(x, y);
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: 0.22,
    bevelThickness: 0.075,
    bevelSize: 0.08,
    bevelSegments: 4,
  });
  const mesh = new THREE.Mesh(
    geo,
    new THREE.MeshStandardMaterial({ color: 0x263442, metalness: 0.52, roughness: 0.27 }),
  );
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.y = 0.08;
  scene.add(mesh);
}
