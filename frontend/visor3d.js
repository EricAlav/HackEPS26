// Visor 3D de la rueda: carga el escaneo (Scaniverse u otra app LiDAR), deja
// girarlo con el dedo y colorea las ranuras según su hondura en mm.
//
// Cómo se calcula la hondura (todo en mm, el escaneo viene a escala real):
//  1. Normal "de la carcasa" en cada punto = media de las normales en 14 mm.
//  2. Hondura del punto = cuánto sobresale lo más alto de su alrededor (14 mm)
//     siguiendo esa normal. En la superficie de la goma sale ~0; dentro de una
//     ranura, la distancia hasta el borde de los tacos.
//  3. Toda la ranura toma la hondura de su fondo (máximo en 10 mm), para que
//     cada ranura salga de un solo color del semáforo.
// Es una estimación visual: la medida oficial del nivel 3 es la de VISION.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";
import { PLYLoader } from "three/addons/loaders/PLYLoader.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";
import * as analisis from "./analisis3d.js?v=4";

const $ = (id) => document.getElementById(id);

const R_BUSQUEDA = 14; // mm: alrededor de cada punto para ver la superficie de la goma
const R_RANURA = 10; // mm: para dar a la ranura la hondura de su fondo
const MIN_RANURA = 1.3; // mm: menos que esto es superficie (ruido del escaneo)
const MAX_RANURA = 12; // mm: más que esto no es una ranura (bordes, hombro, suelo)
const VECINOS_MIN = 12; // puntos de ranura alrededor para no ser una mota suelta
const DESCENTRADO_MAX = 6; // mm: si la goma alta queda toda a un lado, es el hombro, no una ranura
const TAMANO_MAX_TROZO = 500; // mm: más grande es la rueda entera, no un trozo de banda
const MARGEN_BORDE = 6; // mm: cerca del borde del escaneo la hondura no es fiable
const LARGO_MIN_RANURA = 25; // mm: más corto no es una ranura de las que miden el desgaste

const SEMAFORO = [
  [1.6, "#c4320a", "Ilegal: cambiar ya"],
  [3, "#f08c00", "Cambiar pronto"],
  [4, "#f2c200", "Planificar el cambio"],
  [Infinity, "#18a058", "Correcto"],
];
const semaforo = (mm) => SEMAFORO.find((s) => mm < s[0]);
const COLOR_GOMA = new THREE.Color(0x8d939f);
const COLORES = SEMAFORO.map((s) => new THREE.Color(s[1]));
const mm = (x) => x.toFixed(1).replace(".", ",");

// ---------------------------------------------------------------- escena
const caja = $("escena");
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
caja.prepend(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, 1, 0.001, 100);
scene.add(camera);
const hemi = new THREE.HemisphereLight(0xffffff, 0x445066, 1.6);
scene.add(hemi);
const luz = new THREE.DirectionalLight(0xffffff, 1.6);
const objetivoLuz = new THREE.Object3D();
objetivoLuz.position.set(0, 0, -1);
camera.add(luz, objetivoLuz);
luz.target = objetivoLuz;

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.autoRotateSpeed = 1.5;

new ResizeObserver(() => {
  const { clientWidth: w, clientHeight: h } = caja;
  renderer.setSize(w, h, false);
  camera.aspect = w / Math.max(h, 1);
  camera.updateProjectionMatrix();
}).observe(caja);
renderer.setAnimationLoop(() => {
  controls.update();
  renderer.render(scene, camera);
});

// ---------------------------------------------------------------- estado
let escaneos = [];
let pivote = null; // grupo que contiene el modelo (girado para que el suelo quede abajo)
let mallas = []; // [{mesh, real, mapa (vértice → punto único), indiceOriginal}]
let datos = null; // análisis geométrico (puntos únicos en mm)
let prof = null; // resultado de la hondura
let modo = "profundidad"; // al abrir, directamente las ranuras en color
let rasante = false;
let ocultarSuelo = false;
let marcador = null;
let carga = 0; // para descartar cargas viejas
let raiz = null; // el modelo tal como viene del archivo (sus coordenadas son las del servidor)
let puntosHerr = []; // marcas de las herramientas distancia / corte
let soloVista = false; // rueda entera: se ve, pero no se mide

function estado(txt) {
  $("estado").textContent = txt || "";
}

function ponerLuz() {
  // Normal: luz desde arriba-delante. Rasante: casi de lado, para que las
  // ranuras y los roces hagan sombra, como la linterna del mecánico.
  if (rasante) {
    luz.position.set(4, 0.6, 0.4);
    luz.intensity = 2.6;
    hemi.intensity = 0.35;
  } else {
    luz.position.set(0.6, 1, 1.2);
    luz.intensity = 1.6;
    hemi.intensity = 1.6;
  }
}
ponerLuz();

// ---------------------------------------------------------------- carga
async function cargarLista(elegir) {
  const r = await fetch("/api/escaneos");
  escaneos = r.ok ? await r.json() : [];
  const sel = $("lista");
  sel.replaceChildren();
  if (!escaneos.length) {
    const o = document.createElement("option");
    o.textContent = "Todavía no hay escaneos";
    sel.append(o);
    sel.disabled = true;
    estado("Sube un escaneo 3D de la rueda (GLB u OBJ con su .mtl y su .jpg).");
    return;
  }
  sel.disabled = false;
  for (const e of escaneos) {
    const o = document.createElement("option");
    o.value = e.id;
    o.textContent = `${e.nombre} · ${new Date(e.creado).toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" })}`;
    sel.append(o);
  }
  const id = elegir || new URLSearchParams(location.search).get("id");
  sel.value = escaneos.some((e) => e.id === id) ? id : escaneos[0].id;
  await abrir(sel.value);
}

function liberar() {
  if (!pivote) return;
  scene.remove(pivote);
  pivote.traverse((o) => {
    if (o.isMesh) {
      o.geometry.dispose();
      [].concat(o.material).forEach((m) => m.dispose());
    }
  });
  pivote = null;
  mallas = [];
  datos = prof = null;
  raiz = null;
  $("resumen").hidden = true;
  quitarMarcador();
  quitarPuntosHerr();
}

async function leerModelo(esc, alProgreso) {
  const base = `/api/escaneos/${esc.id}/`;
  const ext = esc.modelo.split(".").pop().toLowerCase();
  const progreso = (e) => e.total && alProgreso(e.loaded / e.total);
  if (ext === "glb") return (await new GLTFLoader().loadAsync(esc.url, progreso)).scene;
  if (ext === "obj") {
    const texto = await (await fetch(esc.url)).text();
    const loader = new OBJLoader();
    const mtl = texto.match(/^mtllib\s+(.+?)\s*$/m);
    if (mtl && esc.archivos.includes(mtl[1])) {
      const materiales = await new MTLLoader().setPath(base).loadAsync(mtl[1]);
      materiales.preload();
      loader.setMaterials(materiales);
    }
    return loader.parse(texto);
  }
  const geom = await (ext === "ply" ? new PLYLoader() : new STLLoader()).loadAsync(esc.url, progreso);
  const conColor = !!geom.attributes.color;
  return new THREE.Mesh(geom, new THREE.MeshStandardMaterial({ vertexColors: conColor, color: conColor ? 0xffffff : 0x9aa0aa }));
}

async function abrir(id, variante = null) {
  // variante: URL de un GLB del análisis (limpio o banda reconstruida) en lugar del original.
  let esc = escaneos.find((e) => e.id === id);
  if (!esc) return;
  // variante "original": el escaneo tal cual, sin volver a pedir el análisis.
  if (!variante) analisis.abrir(esc);
  else if (variante !== "original") esc = { ...esc, modelo: "variante.glb", url: variante };
  const yo = ++carga;
  liberar();
  history.replaceState(null, "", `?id=${encodeURIComponent(id)}`);
  estado("Descargando el escaneo…");
  let modelo;
  try {
    modelo = await leerModelo(esc, (f) => yo === carga && estado(`Descargando el escaneo… ${Math.round(f * 100)} %`));
  } catch (e) {
    console.error(e);
    if (yo === carga) estado("No se ha podido abrir este escaneo. ¿Está completo (el .obj con su .mtl y su textura)?");
    return;
  }
  if (yo !== carga) return;
  estado("Preparando la vista 3D…");
  await new Promise((r) => setTimeout(r, 30));
  pivote = new THREE.Group();
  pivote.add(modelo);
  raiz = modelo;
  scene.add(pivote);
  pivote.updateMatrixWorld(true);
  modelo.traverse((o) => {
    if (!o.isMesh) return;
    const viejo = [].concat(o.material)[0];
    // Material "color real": la textura del escaneo con luz suave por las dos caras
    // (un escaneo es una superficie abierta: sin esto, por detrás se ve negro).
    const real = new THREE.MeshStandardMaterial({
      map: viejo?.map || null,
      color: viejo?.map ? 0xffffff : viejo?.color || 0x9aa0aa,
      vertexColors: !!viejo?.vertexColors,
      roughness: 0.9,
      metalness: 0,
      side: THREE.DoubleSide,
    });
    [].concat(o.material).forEach((m) => m.dispose());
    o.material = real;
    mallas.push({ mesh: o, real, mapa: null, indiceOriginal: o.geometry.index });
  });
  if (!mallas.length) {
    estado("El archivo no tiene ninguna malla 3D.");
    return;
  }
  datos = analizarGeometria();
  colocarSuelo();
  encuadrar();
  // Rueda entera: solo para verla (color real, sin ranuras ni medidas).
  soloVista = datos.tamano > TAMANO_MAX_TROZO || analisis.soloVista();
  document.body.classList.toggle("solo-vista", soloVista);
  if (soloVista) {
    modo = "real";
    $("resumen").hidden = true;
    aplicarModo();
    $("leyenda").hidden = true;
    estado("");
    return;
  }
  if (modo === "real" && !variante) modo = "profundidad";
  aplicarModo();
  estado("");
  await calcularYColorear(); // el mecánico ve las ranuras y sus mm sin tocar nada
}

// ---------------------------------------------------------------- geometría
function analizarGeometria() {
  const caja3 = new THREE.Box3().setFromObject(pivote);
  const diag = caja3.getSize(new THREE.Vector3()).length();
  const mmPorUnidad = diag > 20 ? 1 : 1000; // GLB/OBJ de Scaniverse: metros; STL suele venir en mm
  const q = 0.01; // mm: puntos más cerca que esto son el mismo
  const claves = new Map();
  const P = [];
  const v = new THREE.Vector3();
  const tri = [];
  for (const m of mallas) {
    const pos = m.mesh.geometry.attributes.position;
    m.mapa = new Uint32Array(pos.count);
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(m.mesh.matrixWorld).multiplyScalar(mmPorUnidad);
      const k = `${Math.round(v.x / q)},${Math.round(v.y / q)},${Math.round(v.z / q)}`;
      let u = claves.get(k);
      if (u === undefined) {
        u = P.length / 3;
        claves.set(k, u);
        P.push(v.x, v.y, v.z);
      }
      m.mapa[i] = u;
    }
    const idx = m.mesh.geometry.index;
    const n = idx ? idx.count : pos.count;
    for (let i = 0; i < n; i++) tri.push(m.mapa[idx ? idx.getX(i) : i]);
  }
  const U = P.length / 3;
  const Pf = new Float32Array(P);
  const N = new Float32Array(U * 3);
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  for (let t = 0; t < tri.length; t += 3) {
    a.fromArray(Pf, tri[t] * 3);
    b.fromArray(Pf, tri[t + 1] * 3).sub(a);
    c.fromArray(Pf, tri[t + 2] * 3).sub(a);
    b.cross(c); // normal con peso = área
    for (let k = 0; k < 3; k++) {
      const u = tri[t + k] * 3;
      N[u] += b.x; N[u + 1] += b.y; N[u + 2] += b.z;
    }
  }
  for (let u = 0; u < U; u++) {
    const l = Math.hypot(N[u * 3], N[u * 3 + 1], N[u * 3 + 2]) || 1;
    N[u * 3] /= l; N[u * 3 + 1] /= l; N[u * 3 + 2] /= l;
  }
  return { U, P: Pf, N, tri: Uint32Array.from(tri), mmPorUnidad, suelo: new Uint8Array(U), rejilla: null };
}

function normalesSuaves() {
  // Normales suaves (el OBJ de Scaniverse no trae): se ve la goma redonda, no a facetas.
  const m3 = new THREE.Matrix3();
  const n = new THREE.Vector3();
  for (const m of mallas) {
    m3.setFromMatrix4(m.mesh.matrixWorld).transpose(); // de mundo a local (normales)
    const cuenta = m.mapa.length;
    const arr = new Float32Array(cuenta * 3);
    for (let i = 0; i < cuenta; i++) {
      n.fromArray(datos.N, m.mapa[i] * 3).applyMatrix3(m3).normalize();
      arr[i * 3] = n.x; arr[i * 3 + 1] = n.y; arr[i * 3 + 2] = n.z;
    }
    m.mesh.geometry.setAttribute("normal", new THREE.BufferAttribute(arr, 3));
  }
}

function colocarSuelo() {
  // Las apps de escaneo (Scaniverse, GLB) dejan el eje Y hacia arriba, con la
  // gravedad. Si abajo del todo hay una franja ancha de puntos (el suelo) y el
  // objeto sube más de 10 cm, esa franja es el suelo y se puede ocultar.
  // (Un trozo de banda suelto no sube 10 cm: ahí no se oculta nada.)
  const { U, P } = datos;
  const ys = new Float32Array(U);
  for (let u = 0; u < U; u++) ys[u] = P[u * 3 + 1];
  const orden = Float32Array.from(ys).sort();
  const nivel = orden[Math.floor(U * 0.01)]; // el 1 % más bajo: ruido por debajo del suelo
  const alto = orden[U - 1] - nivel;
  let enFranja = 0;
  for (let u = 0; u < U; u++) if (ys[u] < nivel + 18) enFranja++;
  const hay = alto > 100 && enFranja > 0.05 * U;
  if (hay) for (let u = 0; u < U; u++) datos.suelo[u] = ys[u] < nivel + 18 ? 1 : 0;
  normalesSuaves();
  $("suelo").hidden = !hay;
  ocultarSuelo = hay;
  aplicarSuelo();
}

function aplicarSuelo() {
  $("suelo").classList.toggle("activo", ocultarSuelo);
  $("suelo").setAttribute("aria-pressed", ocultarSuelo);
  for (const m of mallas) {
    const g = m.mesh.geometry;
    if (!ocultarSuelo) {
      g.setIndex(m.indiceOriginal);
      continue;
    }
    const idx = m.indiceOriginal;
    const n = idx ? idx.count : g.attributes.position.count;
    const quedan = [];
    for (let i = 0; i < n; i += 3) {
      const t = [0, 1, 2].map((k) => (idx ? idx.getX(i + k) : i + k));
      if (!t.every((j) => datos.suelo[m.mapa[j]])) quedan.push(...t);
    }
    g.setIndex(quedan);
  }
}

function encuadrar() {
  const caja3 = new THREE.Box3();
  const v = new THREE.Vector3();
  const { U, P, suelo, mmPorUnidad } = datos;
  for (let u = 0; u < U; u++) if (!(ocultarSuelo && suelo[u])) caja3.expandByPoint(v.fromArray(P, u * 3));
  if (caja3.isEmpty()) return;
  const esfera = caja3.getBoundingSphere(new THREE.Sphere());
  datos.tamano = esfera.radius * 2; // mm
  const c = esfera.center.divideScalar(mmPorUnidad);
  const r = esfera.radius / mmPorUnidad;
  const dist = r / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) * 1.05;
  camera.near = r / 100;
  camera.far = r * 100;
  camera.updateProjectionMatrix();
  controls.target.copy(c);
  camera.position.copy(c).add(new THREE.Vector3(0.55, 0.45, 0.7).normalize().multiplyScalar(dist));
  controls.update();
}

// ---------------------------------------------------------------- hondura
function rejilla() {
  if (datos.rejilla) return datos.rejilla;
  const { U, P } = datos;
  const celdas = new Map();
  for (let u = 0; u < U; u++) {
    const k = `${Math.floor(P[u * 3] / R_BUSQUEDA)},${Math.floor(P[u * 3 + 1] / R_BUSQUEDA)},${Math.floor(P[u * 3 + 2] / R_BUSQUEDA)}`;
    let l = celdas.get(k);
    if (!l) celdas.set(k, (l = []));
    l.push(u);
  }
  return (datos.rejilla = celdas);
}

function vecinos(x, y, z, r, alVecino) {
  const celdas = rejilla();
  const cx = Math.floor(x / R_BUSQUEDA), cy = Math.floor(y / R_BUSQUEDA), cz = Math.floor(z / R_BUSQUEDA);
  const P = datos.P, r2 = r * r;
  for (let i = -1; i <= 1; i++)
    for (let j = -1; j <= 1; j++)
      for (let k = -1; k <= 1; k++) {
        const l = celdas.get(`${cx + i},${cy + j},${cz + k}`);
        if (!l) continue;
        for (const u of l) {
          const dx = P[u * 3] - x, dy = P[u * 3 + 1] - y, dz = P[u * 3 + 2] - z;
          if (dx * dx + dy * dy + dz * dz <= r2) alVecino(u, dx, dy, dz);
        }
      }
}

async function calcularHondura() {
  if (prof) return prof;
  const { U, P, N, suelo } = datos;
  const hondura = new Float32Array(U);
  const enRanura = new Uint8Array(U);
  const pausa = () => new Promise((r) => setTimeout(r));
  estado("Midiendo las ranuras…");
  await pausa();
  const borde = bordes();
  for (let u = 0; u < U; u++) {
    if (u % 4000 === 0) {
      estado(`Midiendo las ranuras… ${Math.round((u / U) * 80)} %`);
      await pausa();
    }
    if (suelo[u] || borde[u]) continue;
    const x = P[u * 3], y = P[u * 3 + 1], z = P[u * 3 + 2];
    let nx = 0, ny = 0, nz = 0;
    vecinos(x, y, z, R_BUSQUEDA, (j) => {
      if (suelo[j]) return;
      nx += N[j * 3]; ny += N[j * 3 + 1]; nz += N[j * 3 + 2];
    });
    const l = Math.hypot(nx, ny, nz) || 1;
    nx /= l; ny /= l; nz /= l;
    let h = 0;
    vecinos(x, y, z, R_BUSQUEDA, (j, dx, dy, dz) => {
      if (suelo[j]) return;
      const s = dx * nx + dy * ny + dz * nz;
      if (s > h) h = s;
    });
    hondura[u] = h;
    if (h < MIN_RANURA || h > MAX_RANURA) continue;
    // Una ranura tiene goma más alta a los DOS lados. En el hombro (donde la banda
    // se curva hacia el flanco) solo la hay a un lado: ahí no es una ranura.
    let ox = 0, oy = 0, oz = 0, k = 0;
    vecinos(x, y, z, R_BUSQUEDA, (j, dx, dy, dz) => {
      if (suelo[j]) return;
      const s = dx * nx + dy * ny + dz * nz;
      if (s < 0.5 * h) return;
      ox += dx - s * nx; oy += dy - s * ny; oz += dz - s * nz;
      k++;
    });
    if (k && Math.hypot(ox, oy, oz) / k < DESCENTRADO_MAX) enRanura[u] = 1;
  }
  // Cada punto de ranura toma la hondura del fondo de su ranura.
  const ranura = new Float32Array(U);
  for (let u = 0; u < U; u++) {
    if (u % 8000 === 0) {
      estado(`Midiendo las ranuras… ${80 + Math.round((u / U) * 20)} %`);
      await pausa();
    }
    if (!enRanura[u]) continue;
    let max = 0, cuenta = 0;
    vecinos(P[u * 3], P[u * 3 + 1], P[u * 3 + 2], R_RANURA, (j) => {
      if (!enRanura[j]) return;
      cuenta++;
      if (hondura[j] > max) max = hondura[j];
    });
    ranura[u] = cuenta >= VECINOS_MIN ? max : 0;
  }
  estado("");
  prof = { hondura, ranura };
  prof.ranuras = resumirRanuras();
  return prof;
}

function bordes() {
  // Puntos a menos de MARGEN_BORDE del borde del escaneo: ahí la superficie se
  // corta o se dobla y la hondura sale falsa (manchas en los bordes del trozo).
  const { U, P, tri } = datos;
  const aristas = new Map();
  for (let t = 0; t < tri.length; t += 3)
    for (let k = 0; k < 3; k++) {
      const a = tri[t + k], b = tri[t + ((k + 1) % 3)];
      if (a === b) continue;
      const clave = a < b ? a * U + b : b * U + a;
      aristas.set(clave, (aristas.get(clave) || 0) + 1);
    }
  const borde = new Uint8Array(U);
  const semillas = [];
  for (const [clave, n] of aristas) {
    if (n !== 1) continue; // arista de un solo triángulo = borde
    for (const u of [Math.floor(clave / U), clave % U])
      if (borde[u] !== 2) {
        borde[u] = 2;
        semillas.push(u);
      }
  }
  for (const u of semillas)
    vecinos(P[u * 3], P[u * 3 + 1], P[u * 3 + 2], MARGEN_BORDE, (j) => {
      if (!borde[j]) borde[j] = 1;
    });
  return borde;
}

function ejes3(m) {
  // Valores y vectores propios de una matriz 3x3 simétrica (Jacobi), de mayor a menor.
  const a = m.map((f) => f.slice());
  const v = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  for (let it = 0; it < 30; it++) {
    let p = 0, q = 1;
    if (Math.abs(a[0][2]) > Math.abs(a[p][q])) [p, q] = [0, 2];
    if (Math.abs(a[1][2]) > Math.abs(a[p][q])) [p, q] = [1, 2];
    if (Math.abs(a[p][q]) < 1e-9) break;
    const th = 0.5 * Math.atan2(2 * a[p][q], a[q][q] - a[p][p]);
    const c = Math.cos(th), s = Math.sin(th);
    for (let k = 0; k < 3; k++) {
      const akp = a[k][p], akq = a[k][q];
      a[k][p] = c * akp - s * akq;
      a[k][q] = s * akp + c * akq;
    }
    for (let k = 0; k < 3; k++) {
      const apk = a[p][k], aqk = a[q][k];
      a[p][k] = c * apk - s * aqk;
      a[q][k] = s * apk + c * aqk;
    }
    for (let k = 0; k < 3; k++) {
      const vkp = v[k][p], vkq = v[k][q];
      v[k][p] = c * vkp - s * vkq;
      v[k][q] = s * vkp + c * vkq;
    }
  }
  return [0, 1, 2]
    .map((i) => ({ valor: a[i][i], vector: new THREE.Vector3(v[0][i], v[1][i], v[2][i]) }))
    .sort((x, y) => y.valor - x.valor);
}

function resumirRanuras() {
  // Junta los puntos de ranura conectados (comparten arista) en ranuras, se queda
  // con las que van a lo largo de la rueda y las ordena de un borde al otro.
  const { U, P, N, tri, suelo } = datos;
  const { ranura } = prof;
  const padre = new Int32Array(U);
  for (let i = 0; i < U; i++) padre[i] = i;
  const raiz = (i) => {
    while (padre[i] !== i) i = padre[i] = padre[padre[i]];
    return i;
  };
  for (let t = 0; t < tri.length; t += 3)
    for (let k = 0; k < 3; k++) {
      const a = tri[t + k], b = tri[t + ((k + 1) % 3)];
      if (ranura[a] > 0 && ranura[b] > 0) {
        const ra = raiz(a), rb = raiz(b);
        if (ra !== rb) padre[ra] = rb;
      }
    }
  const grupos = new Map();
  for (let u = 0; u < U; u++)
    if (ranura[u] > 0) {
      const r = raiz(u);
      if (!grupos.has(r)) grupos.set(r, []);
      grupos.get(r).push(u);
    }
  const normal = new THREE.Vector3();
  for (let u = 0; u < U; u++) if (!suelo[u]) normal.x += N[u * 3], normal.y += N[u * 3 + 1], normal.z += N[u * 3 + 2];
  normal.normalize();

  let ranuras = [];
  for (const us of grupos.values()) {
    if (us.length < 30) continue;
    const c = new THREE.Vector3();
    for (const u of us) c.x += P[u * 3], c.y += P[u * 3 + 1], c.z += P[u * 3 + 2];
    c.divideScalar(us.length);
    const m = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
    for (const u of us) {
      const d = [P[u * 3] - c.x, P[u * 3 + 1] - c.y, P[u * 3 + 2] - c.z];
      for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) m[i][j] += d[i] * d[j];
    }
    const e = ejes3(m.map((f) => f.map((x) => x / us.length)));
    const largo = 4 * Math.sqrt(Math.max(e[0].valor, 0));
    if (largo < LARGO_MIN_RANURA) continue; // motas y cortes cortos (laminillas)
    // Dirección "de un borde al otro": en un trozo de banda, perpendicular a la
    // ranura y a la superficie; si la ranura da la vuelta a la rueda (anillo),
    // la normal de su plano (el eje de la rueda).
    const anillo = Math.sqrt(Math.max(e[1].valor, 0)) > 30;
    const travesia = anillo ? e[2].vector.clone() : e[0].vector.clone().cross(normal).normalize();
    const vals = us.map((u) => ranura[u]).sort((a, b) => a - b);
    ranuras.push({ us, c, travesia, largo, mm: vals[Math.floor(vals.length / 2)] });
  }
  if (!ranuras.length) return [];
  const ref = ranuras.reduce((a, b) => (b.largo > a.largo ? b : a)).travesia;
  ranuras = ranuras.filter((r) => Math.abs(r.travesia.dot(ref)) > 0.8); // solo las que van a lo largo
  const mayor = Math.max(...ranuras.map((r) => r.us.length));
  ranuras = ranuras.filter((r) => r.us.length >= 0.08 * mayor); // trozos sueltos (cortes, motas)
  for (const r of ranuras) r.pos = r.c.dot(ref);
  ranuras.sort((a, b) => a.pos - b.pos);
  const juntas = [];
  for (const r of ranuras) {
    const ultima = juntas[juntas.length - 1];
    if (ultima && Math.abs(r.pos - ultima.pos) < 5) {
      // la misma ranura partida en dos trozos
      if (r.us.length > ultima.us.length) Object.assign(ultima, { pos: r.pos, c: r.c });
      ultima.mm = Math.max(ultima.mm, r.mm);
      ultima.us = ultima.us.concat(r.us);
    } else juntas.push(r);
  }
  return juntas.map((r) => ({ mm: r.mm, pos: r.pos, us: r.us }));
}

function mostrarResumen() {
  const el = $("resumen");
  const lista = prof?.ranuras || [];
  if (datos.tamano > TAMANO_MAX_TROZO || lista.length > 6) {
    // Rueda entera: mezcla flancos, hueco interior y banda. El método es un trozo de banda.
    el.innerHTML = `<b>Para medir el dibujo, escanea un trozo de banda</b><small>Esto parece la rueda entera: puedes tocar una ranura para ver sus mm, pero el resumen automático solo es fiable con un trozo de banda escaneado de cerca (de un borde al otro, modo Detail).</small>`;
    el.style.borderLeftColor = "var(--azul)";
    el.hidden = false;
    return;
  }
  if (!lista.length) {
    el.innerHTML = `<b>No encuentro ranuras claras</b><small>Escanea de cerca, en modo Detail, un trozo de banda de un borde al otro.</small>`;
    el.style.borderLeftColor = "var(--gris)";
    el.hidden = false;
    return;
  }
  const peor = Math.min(...lista.map((r) => r.mm));
  const s = semaforo(peor);
  const n = lista.length;
  const zona = (i) => (n < 3 ? "" : i === 0 || i === n - 1 ? "borde" : "centro");
  const consejo = {
    "Ilegal: cambiar ya": "Cambiar el neumático ya: está por debajo del mínimo legal (1,6 mm).",
    "Cambiar pronto": "Cambiar el neumático pronto: queda poco dibujo.",
    "Planificar el cambio": "Aún es legal, pero conviene planificar el cambio.",
    Correcto: "Neumático en buen estado.",
  }[s[2]];
  const notas = [];
  if (n >= 3) {
    const bordesMm = (lista[0].mm + lista[n - 1].mm) / 2;
    const centro = lista.slice(1, -1).reduce((a, r) => a + r.mm, 0) / (n - 2);
    if (centro < bordesMm - 1) notas.push("El centro está más gastado que los bordes: posible exceso de presión.");
    if (bordesMm < centro - 1) notas.push("Los bordes están más gastados que el centro: posible falta de presión.");
    if (Math.abs(lista[0].mm - lista[n - 1].mm) > 1) notas.push("Un borde está más gastado que el otro: revisar la alineación.");
  }
  el.innerHTML = `
    <div class="v3-res-cab"><b>${mm(peor)} mm</b><span>${s[2]}</span></div>
    <p>${consejo}</p>
    <div class="v3-chips">${lista
      .map((r, i) => `<span class="v3-chip" style="border-color:${semaforo(r.mm)[1]}">Ranura ${i + 1}${zona(i) ? ` · ${zona(i)}` : ""}<b>${mm(r.mm)} mm</b></span>`)
      .join("")}</div>
    ${notas.map((t) => `<p class="v3-nota">Aviso: ${t}</p>`).join("")}
    <small>${n} ranura${n > 1 ? "s" : ""} medida${n > 1 ? "s" : ""} en el escaneo 3D, de un borde al otro (nuevo ≈ 8 mm). Orientativo: comparado con calibre en 3 ruedas del stand, el 3D da entre 0,3 y 2,5 mm de más.</small>`;
  el.style.borderLeftColor = s[1];
  el.hidden = false;
}

function colorear() {
  const c = new THREE.Color();
  for (const m of mallas) {
    const cuenta = m.mapa.length;
    const arr = new Float32Array(cuenta * 3);
    for (let i = 0; i < cuenta; i++) {
      const d = prof.ranura[m.mapa[i]];
      if (d > 0) {
        c.copy(COLORES[SEMAFORO.indexOf(semaforo(d))]);
      } else c.copy(COLOR_GOMA);
      arr[i * 3] = c.r; arr[i * 3 + 1] = c.g; arr[i * 3 + 2] = c.b;
    }
    m.mesh.geometry.setAttribute("color", new THREE.BufferAttribute(arr, 3));
    if (!m.prof) m.prof = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.85, metalness: 0, side: THREE.DoubleSide });
  }
}

async function calcularYColorear() {
  const yo = carga;
  await calcularHondura();
  if (yo !== carga) return;
  colorear();
  mostrarResumen();
  aplicarModo();
}

function aplicarModo() {
  for (const m of mallas) m.mesh.material = modo === "profundidad" && m.prof ? m.prof : m.real;
  $("leyenda").hidden = modo !== "profundidad";
  for (const [id, activo] of [["modo-real", modo === "real"], ["modo-prof", modo === "profundidad"]]) {
    $(id).classList.toggle("activo", activo);
    $(id).setAttribute("aria-pressed", activo);
  }
}

// ---------------------------------------------------------------- tocar
const raycaster = new THREE.Raycaster();
let toque = null;
renderer.domElement.addEventListener("pointerdown", (e) => (toque = { x: e.clientX, y: e.clientY, t: performance.now() }));
renderer.domElement.addEventListener("pointerup", (e) => {
  if (!toque || Math.hypot(e.clientX - toque.x, e.clientY - toque.y) > 8 || performance.now() - toque.t > 500) return;
  medirEn(e);
});

function quitarMarcador() {
  if (marcador) {
    scene.remove(marcador);
    marcador.geometry.dispose();
    marcador.material.dispose();
    marcador = null;
  }
  $("lectura").hidden = true;
}

function mostrarLectura(html, color) {
  const el = $("lectura");
  el.innerHTML = html;
  el.style.borderLeftColor = color || "var(--gris)";
  el.hidden = false;
}

async function medirEn(e) {
  if (!mallas.length || soloVista) return;
  const r = renderer.domElement.getBoundingClientRect();
  raycaster.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
  const [hit] = raycaster.intersectObjects(mallas.map((m) => m.mesh), false);
  quitarMarcador();
  if (!hit) return;
  const local = raiz.worldToLocal(hit.point.clone()); // coordenadas del archivo (las del servidor)
  const herr = analisis.herramientaActual();
  if (herr !== "medir") {
    if (herr && puntosHerr.length >= 2) quitarPuntosHerr();
    const html = await analisis.alTocar({ x: local.x, y: local.y, z: local.z }, datos.mmPorUnidad);
    if (html) mostrarLectura(html, "var(--amarillo)");
    return;
  }
  const delServidor = analisis.alTocar({ x: local.x, y: local.y, z: local.z }, datos.mmPorUnidad);
  if (!prof) {
    mostrarLectura("Calculando la hondura de las ranuras…");
    await calcularHondura();
  }
  const m = mallas.find((x) => x.mesh === hit.object);
  const p = hit.point.clone().multiplyScalar(datos.mmPorUnidad);
  let mejor = 0;
  vecinos(p.x, p.y, p.z, 4, (u) => (mejor = Math.max(mejor, prof.ranura[u])));
  if (!mejor) {
    const u = m.mapa[hit.face.a];
    mejor = prof.ranura[u];
  }
  const radio = 2.5 / datos.mmPorUnidad;
  marcador = new THREE.Mesh(new THREE.SphereGeometry(radio, 16, 12), new THREE.MeshBasicMaterial({ color: 0xffffff }));
  marcador.position.copy(hit.point);
  scene.add(marcador);
  if (!mejor) {
    const extra = (await delServidor) || "";
    mostrarLectura(`Esto es la superficie de la goma. <small>Toca dentro de una ranura para ver cuánto dibujo queda.</small>${extra ? "<br>" + extra : ""}`);
    return;
  }
  const s = semaforo(mejor);
  marcador.material.color.set(s[1]);
  const extra = (await delServidor) || "";
  mostrarLectura(`<b>≈ ${mm(mejor)} mm</b> de ranura · ${s[2]}<br><small>Estimado del escaneo 3D (nuevo ≈ 8 mm, mínimo legal 1,6 mm)</small>${extra ? "<br>" + extra : ""}`, s[1]);
}

function quitarPuntosHerr() {
  for (const m of puntosHerr) {
    scene.remove(m);
    m.geometry.dispose();
    m.material.dispose();
  }
  puntosHerr = [];
}

function marcarPuntoHerr(p) {
  // p en coordenadas del archivo → mundo
  if (!raiz || !datos) return;
  const bola = new THREE.Mesh(new THREE.SphereGeometry(2.5 / datos.mmPorUnidad, 16, 12), new THREE.MeshBasicMaterial({ color: 0xf6d000 }));
  bola.position.copy(raiz.localToWorld(new THREE.Vector3(p.x, p.y, p.z)));
  scene.add(bola);
  puntosHerr.push(bola);
  if (puntosHerr.length === 2) {
    const g = new THREE.BufferGeometry().setFromPoints(puntosHerr.map((b) => b.position));
    const linea = new THREE.Line(g, new THREE.LineBasicMaterial({ color: 0xf6d000 }));
    scene.add(linea);
    puntosHerr.push(linea);
  }
}

analisis.iniciar({
  alCambiarModelo: (url) => {
    const id = $("lista").value;
    abrir(id, url || "original");
  },
  marcarPunto: marcarPuntoHerr,
});

// ---------------------------------------------------------------- botones
$("lista").addEventListener("change", (e) => abrir(e.target.value));
$("modo-real").addEventListener("click", () => {
  modo = "real";
  aplicarModo();
});
$("modo-prof").addEventListener("click", async () => {
  modo = "profundidad";
  aplicarModo();
  if (datos && !mallas[0]?.prof) await calcularYColorear();
});
$("rasante").addEventListener("click", (e) => {
  rasante = !rasante;
  e.currentTarget.classList.toggle("activo", rasante);
  e.currentTarget.setAttribute("aria-pressed", rasante);
  ponerLuz();
});
$("girar").addEventListener("click", (e) => {
  controls.autoRotate = !controls.autoRotate;
  e.currentTarget.classList.toggle("activo", controls.autoRotate);
  e.currentTarget.setAttribute("aria-pressed", controls.autoRotate);
});
$("suelo").addEventListener("click", () => {
  ocultarSuelo = !ocultarSuelo;
  aplicarSuelo();
});
$("centrar").addEventListener("click", () => datos && encuadrar());

$("subir").addEventListener("change", async (e) => {
  const archivos = [...e.target.files];
  e.target.value = "";
  if (!archivos.length) return;
  const fd = new FormData();
  for (const f of archivos) fd.append("archivos", f, f.name);
  estado(`Subiendo ${archivos.length} archivo${archivos.length > 1 ? "s" : ""}…`);
  try {
    const r = await fetch("/api/escaneos", { method: "POST", body: fd });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "No se ha podido subir");
    await cargarLista(j.id);
  } catch (err) {
    estado(`${err.message}. Si es un OBJ, elige a la vez el .obj, el .mtl y el .jpg.`);
  }
});

cargarLista().catch((e) => {
  console.error(e);
  estado("No se ha podido conectar con el servidor.");
});

// Para depurar desde la consola del navegador (no lo usa la página).
window.visor3d = { datos: () => datos, prof: () => prof };
