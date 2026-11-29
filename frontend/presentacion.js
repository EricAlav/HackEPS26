// Presentación interactiva de Rodi Vision.
// Usa datos REALES del servidor cuando los hay (escaneos 3D y su análisis) y no modifica nada:
// solo lee /api/escaneos y /api/escaneos/{id}/analisis, /medir.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";

const $ = (id) => document.getElementById(id);
const mm = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d).replace(".", ","));
const h = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const SEM = { ilegal: ["#E03C31", "Ilegal"], cambiar: ["#FF7932", "Cambiar"], planificar: ["#F6D000", "Planificar"], correcto: ["#3BAA5C", "Correcto"] };
const estadoMm = (v) => (v < 1.6 ? "ilegal" : v < 3 ? "cambiar" : v <= 4 ? "planificar" : "correcto");
const reducido = matchMedia("(prefers-reduced-motion: reduce)").matches;

// Tablas del nivel 1 (copiadas de backend/nivel1_codigo/tablas.py).
const CARGA = {"0": 45, "1": 46.2, "2": 47.5, "3": 48.7, "4": 50, "5": 51.5, "6": 53, "7": 54.5, "8": 56, "9": 58, "10": 60, "11": 61.5, "12": 63, "13": 65, "14": 67, "15": 69, "16": 71, "17": 73, "18": 75, "19": 77.5, "20": 80, "21": 82.5, "22": 85, "23": 87.5, "24": 90, "25": 92.5, "26": 95, "27": 97.5, "28": 100, "29": 103, "30": 106, "31": 109, "32": 112, "33": 115, "34": 118, "35": 121, "36": 125, "37": 128, "38": 132, "39": 136, "40": 140, "41": 145, "42": 150, "43": 155, "44": 160, "45": 165, "46": 170, "47": 175, "48": 180, "49": 185, "50": 190, "51": 195, "52": 200, "53": 206, "54": 212, "55": 218, "56": 224, "57": 230, "58": 236, "59": 243, "60": 250, "61": 257, "62": 265, "63": 272, "64": 280, "65": 290, "66": 300, "67": 307, "68": 315, "69": 325, "70": 335, "71": 345, "72": 355, "73": 365, "74": 375, "75": 387, "76": 400, "77": 412, "78": 425, "79": 437, "80": 450, "81": 462, "82": 475, "83": 487, "84": 500, "85": 515, "86": 530, "87": 545, "88": 560, "89": 580, "90": 600, "91": 615, "92": 630, "93": 650, "94": 670, "95": 690, "96": 710, "97": 730, "98": 750, "99": 775, "100": 800, "101": 825, "102": 850, "103": 875, "104": 900, "105": 925, "106": 950, "107": 975, "108": 1000, "109": 1030, "110": 1060, "111": 1090, "112": 1120, "113": 1150, "114": 1180, "115": 1215, "116": 1250, "117": 1285, "118": 1320, "119": 1360, "120": 1400, "121": 1450, "122": 1500, "123": 1550, "124": 1600, "125": 1650, "126": 1700, "127": 1750, "128": 1800, "129": 1850, "130": 1900, "131": 1950, "132": 2000, "133": 2060, "134": 2120, "135": 2180, "136": 2240, "137": 2300, "138": 2360, "139": 2430, "140": 2500, "141": 2575, "142": 2650, "143": 2725, "144": 2800, "145": 2900, "146": 3000, "147": 3075, "148": 3150, "149": 3250, "150": 3350};
const VELOCIDAD = {"A1": 5, "A2": 10, "A3": 15, "A4": 20, "A5": 25, "A6": 30, "A7": 35, "A8": 40, "B": 50, "C": 60, "D": 65, "E": 70, "F": 80, "G": 90, "J": 100, "K": 110, "L": 120, "M": 130, "N": 140, "P": 150, "Q": 160, "R": 170, "S": 180, "T": 190, "U": 200, "H": 210, "V": 240, "W": 270, "Y": 300};

// ================================================================== navegación
const diapos = [...document.querySelectorAll(".diapo")];
let actual = 0;
const alEntrar = {}; // índice → función al llegar a la diapositiva
// Índice de cada diapositiva por su título (data-titulo): no depende del orden.
const D = (titulo) => diapos.findIndex((d) => d.dataset.titulo === titulo);
const DI = { flanco: D("Nivel 2 · El flanco"), testigo: D("Nivel 3 · Profundidad"), rueda: D("3D · La rueda"),
  desenrollar: D("3D · Desenrollar"), cero: D("3D · Desde cero"), zonas: D("3D · Zonas"), guia: D("Qué hacer"), n5: D("Nivel 5 · 360°") };

diapos.forEach((d) => d.querySelectorAll(".entra").forEach((e, i) => e.style.setProperty("--i", i)));
document.querySelectorAll(".tubo .etapa").forEach((e, i) => e.style.setProperty("--i", i));

function ir(n) {
  n = Math.max(0, Math.min(diapos.length - 1, n));
  diapos[actual].classList.remove("activa");
  actual = n;
  const d = diapos[n];
  // Volver a lanzar las animaciones de entrada.
  void d.offsetWidth;
  d.classList.add("activa");
  $("contador").textContent = `${n + 1} / ${diapos.length}`;
  $("prog").style.width = `${((n + 1) / diapos.length) * 100}%`;
  history.replaceState(null, "", `#${n + 1}`);
  pintarNotas();
  contar(d);
  try { alEntrar[n]?.(); } catch (e) { console.warn(e); }
}

document.addEventListener("keydown", (e) => {
  if (e.target.matches("input, textarea")) return;
  if (["ArrowRight", "PageDown", " "].includes(e.key)) { e.preventDefault(); ir(actual + 1); }
  else if (["ArrowLeft", "PageUp"].includes(e.key)) { e.preventDefault(); ir(actual - 1); }
  else if (e.key === "Home") ir(0);
  else if (e.key === "End") ir(diapos.length - 1);
  else if (e.key.toLowerCase() === "n") alternarNotas();
  else if (e.key.toLowerCase() === "f") pantallaCompleta();
  else if (e.key.toLowerCase() === "g") abrirGuion();
  else if (e.key === "Escape") $("guion").hidden = true;
});
$("ant").addEventListener("click", () => ir(actual - 1));
$("sig").addEventListener("click", () => ir(actual + 1));
$("b-notas").addEventListener("click", alternarNotas);
$("b-guion").addEventListener("click", abrirGuion);
$("b-pantalla").addEventListener("click", pantallaCompleta);
$("guion-cerrar").addEventListener("click", () => ($("guion").hidden = true));
let toqueX = null;
document.addEventListener("touchstart", (e) => (toqueX = e.target.closest("canvas, input, .comparar") ? null : e.touches[0].clientX), { passive: true });
document.addEventListener("touchend", (e) => {
  if (toqueX == null) return;
  const dx = e.changedTouches[0].clientX - toqueX;
  if (Math.abs(dx) > 60) ir(actual + (dx < 0 ? 1 : -1));
  toqueX = null;
});

function pantallaCompleta() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen?.();
}
function alternarNotas() {
  $("notas").hidden = !$("notas").hidden;
  pintarNotas();
}
function pintarNotas() {
  const d = diapos[actual];
  $("notas-t").textContent = `${actual + 1}. ${d.dataset.titulo}`;
  $("notas-p").textContent = d.dataset.notas || "";
}
function abrirGuion() {
  $("guion-lista").innerHTML = diapos.map((d) => `<li><b>${h(d.dataset.titulo)}.</b> ${h(d.dataset.notas)}</li>`).join("");
  $("guion").hidden = false;
}

// Números que cuentan hacia arriba al llegar.
function contar(d) {
  for (const el of d.querySelectorAll(".contar")) {
    const hasta = parseFloat(el.dataset.hasta), dec = +(el.dataset.dec || 0);
    const pre = el.dataset.pre ? el.dataset.pre.replace("&lt;", "<") : "", suf = el.dataset.suf || "";
    const fmt = (v) => `${pre}${v.toFixed(dec).replace(".", ",")}${suf}`;
    if (reducido) { el.textContent = fmt(hasta); continue; }
    const t0 = performance.now();
    const paso = (t) => {
      const k = Math.min(1, (t - t0) / 1300);
      el.textContent = fmt(hasta * (1 - Math.pow(1 - k, 3)));
      if (k < 1 && d.classList.contains("activa")) requestAnimationFrame(paso);
      else el.textContent = fmt(hasta);
    };
    requestAnimationFrame(paso);
  }
}

// ================================================================== 3D
const visores = [];

function crearVisor(caja, { girar = true, distancia = 1.15, inclinacion = 0.32 } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  caja.prepend(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 1, 0.01, 100);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x404858, 1.5));
  const luz = new THREE.DirectionalLight(0xffffff, 2.2);
  luz.position.set(2, 3, 2.5);
  scene.add(luz);
  const contra = new THREE.DirectionalLight(0xf6d000, 0.6);
  contra.position.set(-3, 1, -2);
  scene.add(contra);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.autoRotate = girar && !reducido;
  controls.autoRotateSpeed = 1.6;
  controls.enableZoom = true;
  const v = { caja, renderer, scene, camera, controls, objeto: null, distancia, inclinacion };
  new ResizeObserver(() => {
    const w = caja.clientWidth, hh = caja.clientHeight;
    if (!w || !hh) return;
    renderer.setSize(w, hh, false);
    camera.aspect = w / hh;
    camera.updateProjectionMatrix();
  }).observe(caja);
  visores.push(v);
  return v;
}

function poner(v, obj) {
  if (v.objeto) {
    v.scene.remove(v.objeto);
    v.objeto.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); [].concat(o.material).forEach((m) => { m.map?.dispose(); m.dispose(); }); } });
  }
  obj.traverse((o) => {
    if (!o.isMesh) return;
    if (!o.geometry.attributes.normal) o.geometry.computeVertexNormals();
    const viejo = [].concat(o.material)[0];
    o.material = new THREE.MeshStandardMaterial({
      map: viejo?.map || null, color: viejo?.map ? 0xffffff : 0x2c2d31, roughness: 0.88, metalness: 0, side: THREE.DoubleSide,
    });
    if (o.material.map) o.material.map.colorSpace = THREE.SRGBColorSpace;
  });
  const caja3 = new THREE.Box3().setFromObject(obj);
  const centro = caja3.getCenter(new THREE.Vector3());
  const esfera = caja3.getBoundingSphere(new THREE.Sphere());
  const grupo = new THREE.Group();
  obj.position.sub(centro);
  grupo.add(obj);
  v.scene.add(grupo);
  v.objeto = grupo;
  const r = esfera.radius;
  const d = (r / Math.sin(THREE.MathUtils.degToRad(v.camera.fov / 2))) * v.distancia;
  v.camera.near = r / 50;
  v.camera.far = r * 50;
  v.camera.updateProjectionMatrix();
  v.camera.position.set(d * 0.75, d * v.inclinacion, d * 0.62);
  v.controls.target.set(0, 0, 0);
  v.controls.update();
}

function ruedaDeMentira() {
  // Si en este portátil no hay escaneos: una rueda dibujada (perfil de neumático con ranuras) para que la portada no quede vacía.
  const puntos = [];
  const R = 0.31, W = 0.2, r0 = 0.2;
  const perfil = [[r0, -W / 2], [R - 0.03, -W / 2], [R, -W / 2 + 0.03]];
  for (let s = -W / 2 + 0.03; s <= W / 2 - 0.03; s += 0.004) {
    const ranura = [-0.06, -0.02, 0.02, 0.06].some((c) => Math.abs(s - c) < 0.006);
    perfil.push([ranura ? R - 0.007 : R, s]);
  }
  perfil.push([R - 0.03, W / 2], [r0, W / 2]);
  for (const [x, y] of perfil) puntos.push(new THREE.Vector2(x, y));
  const g = new THREE.LatheGeometry(puntos, 160);
  g.rotateX(Math.PI / 2);
  return new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: 0x2a2b2f }));
}

async function cargarModelo(url, nombre, base) {
  const ext = nombre.split(".").pop().toLowerCase();
  if (ext === "glb") return (await new GLTFLoader().loadAsync(url)).scene;
  if (ext === "obj") {
    const texto = await (await fetch(url)).text();
    const loader = new OBJLoader();
    const mtl = texto.match(/^mtllib\s+(.+?)\s*$/m);
    if (mtl) {
      try {
        const mats = await new MTLLoader().setPath(base).loadAsync(mtl[1]);
        mats.preload();
        loader.setMaterials(mats);
      } catch { /* sin textura */ }
    }
    return loader.parse(texto);
  }
  throw new Error("formato");
}

// Un solo bucle: solo se dibujan los visores de la diapositiva activa.
function bucle() {
  for (const v of visores) {
    if (!v.caja.closest(".diapo")?.classList.contains("activa")) continue;
    v.controls.update();
    v.renderer.render(v.scene, v.camera);
  }
  requestAnimationFrame(bucle);
}
requestAnimationFrame(bucle);

// ================================================================== datos reales
// Dos fuentes, por este orden:
//  1. La API en directo (escaneos importados en este portátil): todo se calcula en el momento.
//  2. Los datos empaquetados en el repo (presentacion-datos/, ver herramientas/exportar_demo_presentacion.py):
//     los mismos escaneos ya analizados, para que la presentación funcione en cualquier portátil.
// Forma común:  banda = { nombre, enVivo, imagenes, perfil, ranuras, zonas, diagnostico, medir(u, v) }
//               rueda = { nombre, reconstruida, original: { url, nombre, base } }
let cargaDatos = null;
let datos = {};

async function json(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(r.status);
  return r.json();
}

async function desdeAPI() {
  const out = {};
  const lista = await json("/api/escaneos");
  // Primero los de la demo, luego el resto.
  lista.sort((a, b) => (/cerca 1|entera 1/i.test(b.nombre) ? 1 : 0) - (/cerca 1|entera 1/i.test(a.nombre) ? 1 : 0));
  for (const esc of lista) {
    if (out.rueda && out.banda) break;
    let a;
    try { a = await json(`/api/escaneos/${esc.id}/analisis`); } catch { continue; }
    if (a.estado !== "listo") continue;
    const res = a.resultado;
    if (!out.rueda && res.modelos?.rueda) {
      out.rueda = { nombre: esc.nombre, reconstruida: res.modelos.rueda, original: { url: esc.url, nombre: esc.modelo, base: `/api/escaneos/${esc.id}/` } };
    }
    if (!out.banda && res.tipo === "trozo de banda" && res.resumen?.fiabilidad === "alta" && res.ranuras?.length) {
      out.banda = {
        nombre: esc.nombre, enVivo: true, imagenes: res.imagenes, perfil: res.perfil, ranuras: res.ranuras, zonas: res.zonas, diagnostico: res.diagnostico,
        medir: (u, v) => json(`/api/escaneos/${esc.id}/medir?u=${u}&v=${v}`),
      };
    }
  }
  return out;
}

function cargarImagen(url) {
  return new Promise((ok, mal) => { const i = new Image(); i.onload = () => ok(i); i.onerror = mal; i.src = url; });
}

async function bandaEmpaquetada() {
  const b = await json("presentacion-datos/banda/banda.json");
  // Profundidad de cada punto (WebP sin pérdidas, 1 nivel = paso_mm; 255 = sin datos).
  const img = await cargarImagen(b.valores);
  const lienzo = document.createElement("canvas");
  lienzo.width = img.naturalWidth;
  lienzo.height = img.naturalHeight;
  const ctx = lienzo.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(img, 0, 0);
  const px = ctx.getImageData(0, 0, lienzo.width, lienzo.height).data;
  const W = lienzo.width, H = lienzo.height;
  const valor = (x, y) => px[(y * W + x) * 4];
  const zonaDe = (s) => b.zonas.find((z) => s >= z.desde_mm && s <= z.hasta_mm)?.zona || null;
  b.enVivo = false;
  b.medir = async (u, v) => {
    // Igual que la API: el fondo de la ranura cerca del toque (±1,5 mm).
    const cx = Math.round(u * (W - 1)), cy = Math.round(v * (H - 1));
    const r = Math.max(1, Math.round(1.5 / b.res_mm));
    let max = -1;
    for (let y = Math.max(0, cy - r); y <= Math.min(H - 1, cy + r); y++)
      for (let x = Math.max(0, cx - r); x <= Math.min(W - 1, cx + r); x++) { const q = valor(x, y); if (q !== 255 && q > max) max = q; }
    const prof = max < 0 ? null : max * b.paso_mm;
    const s = b.s0_mm + (1 - v) * (b.ancho_celdas - 1) * b.res_mm; // de arriba abajo = de lado a lado
    return { dentro: true, profundidad_mm: prof, zona: zonaDe(s), semaforo: prof != null && prof > 0.8 ? estadoMm(prof) : null };
  };
  return b;
}

function buscarEscaneos() {
  cargaDatos ??= (async () => {
    try { Object.assign(datos, await desdeAPI()); } catch (e) { console.info("API sin escaneos:", e.message); }
    if (!datos.banda) { try { datos.banda = await bandaEmpaquetada(); } catch (e) { console.warn("sin banda empaquetada", e); } }
    if (!datos.rueda) { try { datos.rueda = await json("presentacion-datos/rueda.json"); datos.rueda.original = { url: datos.rueda.original, nombre: "original.glb" }; } catch (e) { console.warn("sin rueda empaquetada", e); } }
    return datos;
  })();
  return cargaDatos;
}

// ================================================================== 1 · portada y cierre
let vPortada = null, vCierre = null;
async function rellenarRueda(v) {
  const d = await buscarEscaneos();
  try {
    if (d.rueda) poner(v, await cargarModelo(d.rueda.reconstruida, "rueda.glb"));
    else poner(v, ruedaDeMentira());
  } catch {
    poner(v, ruedaDeMentira());
  }
}
alEntrar[0] = () => {
  if (!vPortada) { vPortada = crearVisor($("v-portada"), { distancia: 0.95 }); rellenarRueda(vPortada); }
};
alEntrar[diapos.length - 1] = () => {
  // En el portátil sale «localhost»: en el móvil se usa la IP que da herramientas/https_local.py.
  $("url-app").textContent = /^(localhost|127\.)/.test(location.hostname) ? "https://<IP del portátil>:8444" : location.host;
  if (!vCierre) { vCierre = crearVisor($("v-cierre"), { distancia: 1.0 }); rellenarRueda(vCierre); }
};

// ================================================================== 2 · cronómetro
{
  let corriendo = null;
  const total = 180, largo = 553;
  $("crono").addEventListener("click", () => {
    if (corriendo) { cancelAnimationFrame(corriendo); corriendo = null; return; }
    const t0 = performance.now();
    const acelerado = 12; // la demo corre 12× más rápida: 3 min en 15 s
    const paso = (t) => {
      const seg = Math.min(total, ((t - t0) / 1000) * acelerado);
      const queda = total - seg;
      $("crono-num").textContent = `${Math.floor(queda / 60)}:${String(Math.floor(queda % 60)).padStart(2, "0")}`;
      $("crono-arco").style.strokeDashoffset = (largo * seg) / total;
      $("crono-arco").style.stroke = queda < 30 ? "#E03C31" : queda < 90 ? "#FF7932" : "#3BAA5C";
      corriendo = seg < total ? requestAnimationFrame(paso) : null;
    };
    corriendo = requestAnimationFrame(paso);
  });
}

// ================================================================== 3 · pasos
{
  const ICO = {
    coche: `<svg viewBox="0 0 64 64" fill="none" stroke="#F6D000" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M8 40V30l6-12h36l6 12v10"/><path d="M8 40h48"/><circle cx="18" cy="44" r="6"/><circle cx="46" cy="44" r="6"/></svg>`,
    camara: `<svg viewBox="0 0 64 64" fill="none" stroke="#F6D000" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><rect x="16" y="6" width="32" height="52" rx="6"/><circle cx="32" cy="28" r="8"/><path d="M28 50h8"/></svg>`,
    analiza: `<svg viewBox="0 0 64 64" fill="none" stroke="#F6D000" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><circle cx="28" cy="28" r="16"/><path d="M40 40l14 14"/><path d="M20 28h16M28 20v16"/></svg>`,
    informe: `<svg viewBox="0 0 64 64" fill="none" stroke="#F6D000" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M16 6h24l10 10v42H16z"/><path d="M40 6v10h10"/><path d="M24 34l6 6 12-14"/></svg>`,
  };
  const PASOS = [
    [ICO.coche, "Llega el coche", "El recepcionista abre la web en su móvil. Sin instalar nada y sin formación: la app le dice qué foto hacer en cada momento."],
    [ICO.camara, "Fotos guiadas + vuelta en vídeo", "Por rueda: 1 foto de las letras y 3 de la banda (interior, centro y exterior). Y un vídeo dando la vuelta al coche. Si una foto sale mal, se avisa al momento."],
    [ICO.analiza, "Lee, mide y detecta", "El servidor lee el código del flanco, mide los mm de dibujo de cada zona y busca golpes en el vídeo. Todo en segundo plano, mientras sigue haciendo fotos."],
    [ICO.informe, "Informe y ficha", "Informe claro para el cliente (mm, semáforo y qué cambiar), PDF para el taller y un semáforo físico en el mostrador."],
  ];
  const pintar = (i) => {
    document.querySelectorAll(".paso-s").forEach((b, k) => b.classList.toggle("activo", k === i));
    const [ico, t, p] = PASOS[i];
    $("paso-detalle").innerHTML = `<div class="anim">${ico}</div><div class="anim"><h3>${t}</h3><p>${p}</p></div>`;
  };
  document.querySelectorAll(".paso-s").forEach((b) => {
    b.addEventListener("click", () => pintar(+b.dataset.paso));
    b.addEventListener("mouseenter", () => pintar(+b.dataset.paso));
  });
  pintar(0);
}

// ================================================================== 4 · nivel 1
{
  const COL = { ancho: "#3BAA5C", perfil: "#4a90d9", const: "#8E8E93", llanta: "#9b59b6", carga: "#FF7932", vel: "#E03C31", dot: "#F6D000" };
  function decodificar(txt) {
    const t = txt.toUpperCase();
    const m = t.match(/(\d{3})\s*\/\s*(\d{2})\s*(Z?R|-)?\s*F?\s*(\d{2}(?:[.,]5)?)\s*(?:(\d{2,3})(?:\/\d{2,3})?\s*\(?([A-Z]\d?)\)?)?/);
    if (!m) return null;
    const [, ancho, perfil, cons, llanta, carga, vel] = m;
    const dotTxt = t.includes("DOT") ? t.split("DOT")[1] : t.slice(m.index + m[0].length);
    const dots = dotTxt.match(/\d{4}/g);
    return { ancho: +ancho, perfil: +perfil, cons: cons || "", llanta: parseFloat(llanta.replace(",", ".")), carga: carga ? +carga : null, vel: vel || null, dot: dots ? dots[dots.length - 1] : null };
  }
  function pintar() {
    const c = decodificar($("codigo").value);
    if (!c) {
      $("codigo-trozos").innerHTML = `<span class="codigo-error">No reconozco una medida (p. ej. 205/55 R16 91V)</span>`;
      $("codigo-fichas").innerHTML = "";
      return;
    }
    const trozos = [["ancho", c.ancho], ["perfil", `/${c.perfil}`], ["const", c.cons || "R"], ["llanta", c.llanta], ...(c.carga ? [["carga", ` ${c.carga}`]] : []), ...(c.vel ? [["vel", c.vel]] : []), ...(c.dot ? [["dot", ` DOT ${c.dot}`]] : [])];
    $("codigo-trozos").innerHTML = trozos.map(([k, v]) => `<span class="trozo" data-k="${k}" style="--c:${COL[k]}">${h(v)}</span>`).join("");
    const flanco = Math.round(c.ancho * c.perfil) / 100;
    const diam = c.llanta * 25.4 + 2 * flanco;
    const fichas = [
      ["ancho", "Anchura", `${c.ancho} mm`, "de lado a lado"],
      ["perfil", "Perfil", `${c.perfil} %`, `flanco de ${mm(flanco)} mm`],
      ["const", "Construcción", c.cons.includes("Z") ? "Radial ZR" : c.cons === "-" ? "Diagonal" : "Radial", c.cons.includes("Z") ? "apto para > 240 km/h" : "la más común"],
      ["llanta", "Llanta", `${String(c.llanta).replace(".", ",")}"`, `${mm(c.llanta * 25.4, 0)} mm · Ø total ${mm(diam, 0)} mm`],
    ];
    if (c.carga != null) fichas.push(["carga", "Índice de carga", CARGA[c.carga] ? `${String(CARGA[c.carga]).replace(".", ",")} kg` : "fuera de tabla", `índice ${c.carga}, por neumático`]);
    if (c.vel) fichas.push(["vel", "Velocidad máx.", VELOCIDAD[c.vel] ? `${VELOCIDAD[c.vel]} km/h` : "desconocida", `código ${c.vel}`]);
    if (c.dot) {
      const sem = +c.dot.slice(0, 2), anio = 2000 + +c.dot.slice(2);
      const valido = sem >= 1 && sem <= 53;
      const fecha = new Date(anio, 0, 1 + (sem - 1) * 7);
      const edad = (Date.now() - fecha) / (365.25 * 864e5);
      fichas.push(["dot", "Fabricación", valido ? `${sem}/${anio}` : "DOT no válido", valido ? `${mm(edad)} años${edad >= 6 ? " · revisar por edad" : ""}` : "semana 1-53"]);
    }
    $("codigo-fichas").innerHTML = fichas.map(([k, t, v, s]) => `<div class="ficha" data-k="${k}" style="--c:${COL[k]}"><small>${t}</small><b>${h(v)}</b><span>${h(s)}</span></div>`).join("");
  }
  $("codigo").addEventListener("input", pintar);
  const foco = (k, on) => document.querySelectorAll(`.diapo [data-k="${k}"]`).forEach((e) => e.classList.toggle("foco", on));
  for (const zona of [$("codigo-trozos"), $("codigo-fichas")]) {
    zona.addEventListener("mouseover", (e) => { const k = e.target.closest("[data-k]")?.dataset.k; if (k) foco(k, true); });
    zona.addEventListener("mouseout", (e) => { const k = e.target.closest("[data-k]")?.dataset.k; if (k) foco(k, false); });
  }
  pintar();
}

// ================================================================== 5 · nivel 2
$("realzar").addEventListener("click", (e) => {
  const on = $("flanco").classList.toggle("realzado");
  e.currentTarget.setAttribute("aria-pressed", on);
});
alEntrar[DI.flanco] = () => {
  $("flanco").classList.remove("realzado");
  $("realzar").setAttribute("aria-pressed", false);
  if (!reducido) setTimeout(() => { if (actual === DI.flanco) { $("flanco").classList.add("realzado"); $("realzar").setAttribute("aria-pressed", true); } }, 1800);
};

// ================================================================== 6 · nivel 3 (testigo)
{
  const PX_MM = 30 / 1.6; // el testigo mide 30 px = 1,6 mm
  const pintar = () => {
    const v = +$("twi-in").value / 100;
    const prof = 8 - v * 6.9; // de 8 mm (nuevo) a 1,1 mm (ilegal)
    const y = 200 - prof * PX_MM;
    for (const id of ["twi-goma-i", "twi-goma-d"]) { $(id).setAttribute("y", y); $(id).setAttribute("height", 220 - y); }
    $("twi-l-goma").setAttribute("y1", y); $("twi-l-goma").setAttribute("y2", y);
    $("twi-p-goma").setAttribute("cy", y);
    $("twi-t-goma").setAttribute("y", y + 4);
    $("twi-prop").textContent = mm(prof / 1.6, 2);
    $("twi-mm").textContent = `${mm(prof)} mm`;
    const est = estadoMm(prof);
    $("twi-sem").textContent = SEM[est][1];
    $("twi-sem").style.background = SEM[est][0];
    $("twi-sem").style.color = est === "planificar" ? "#1F1F22" : "#fff";
  };
  $("twi-in").addEventListener("input", pintar);
  pintar();
  let anim = null;
  alEntrar[DI.testigo] = () => {
    if (reducido) return;
    cancelAnimationFrame(anim);
    const t0 = performance.now();
    const paso = (t) => { // demostración: el neumático se gasta solo
      const k = Math.min(1, (t - t0) / 2600);
      $("twi-in").value = 5 + 60 * Math.sin((k * Math.PI) / 2); // de casi nuevo a «cambiar»
      pintar();
      if (k < 1 && actual === DI.testigo) anim = requestAnimationFrame(paso);
    };
    anim = requestAnimationFrame(paso);
  };
}

// ================================================================== 7 · rueda 3D
{
  let v = null, modelo = "rueda";
  async function pintar() {
    const d = await buscarEscaneos();
    const estado = $("v-rueda-estado");
    if (!d.rueda) { estado.textContent = "Sin escaneos: faltan los datos de presentacion-datos/."; poner(v, ruedaDeMentira()); return; }
    estado.textContent = "Cargando el escaneo…";
    try {
      const r = d.rueda;
      const obj = modelo === "rueda"
        ? await cargarModelo(r.reconstruida, "rueda.glb")
        : await cargarModelo(r.original.url, r.original.nombre, r.original.base);
      poner(v, obj);
      estado.textContent = "";
    } catch (e) {
      console.warn(e);
      estado.textContent = "No se ha podido cargar el escaneo.";
    }
  }
  alEntrar[DI.rueda] = () => { if (!v) { v = crearVisor($("v-rueda"), { distancia: 1.05, inclinacion: 0.25 }); pintar(); } };
  document.querySelectorAll("[data-modelo]").forEach((b) => b.addEventListener("click", () => {
    modelo = b.dataset.modelo;
    document.querySelectorAll("[data-modelo]").forEach((x) => x.classList.toggle("activo", x === b));
    if (v) pintar();
  }));
  document.querySelector("[data-girar]").addEventListener("click", (e) => {
    if (!v) return;
    v.controls.autoRotate = !v.controls.autoRotate;
    e.currentTarget.setAttribute("aria-pressed", v.controls.autoRotate);
  });
}

// ================================================================== 8 · desenrollar (comparador + medir en vivo)
{
  let listo = false, pos = 0.5, arrastrando = false;
  const caja = $("comparar");
  const cajaImg = () => {
    // Rectángulo real de la imagen dentro de la caja (object-fit: contain).
    const img = $("cmp-b"), r = caja.getBoundingClientRect();
    const ar = (img.naturalWidth || 1) / (img.naturalHeight || 1);
    let w = r.width, hh = r.width / ar;
    if (hh > r.height) { hh = r.height; w = hh * ar; }
    return { x: r.left + (r.width - w) / 2, y: r.top + (r.height - hh) / 2, w, h: hh, r };
  };
  const ponerDivisor = (p) => {
    pos = Math.max(0, Math.min(1, p));
    $("cmp-a-caja").style.clipPath = `inset(0 ${(1 - pos) * 100}% 0 0)`;
    $("cmp-div").style.left = `${pos * 100}%`;
  };
  $("cmp-div").addEventListener("pointerdown", (e) => { arrastrando = true; caja.setPointerCapture(e.pointerId); e.stopPropagation(); });
  caja.addEventListener("pointermove", (e) => { if (arrastrando) { const r = caja.getBoundingClientRect(); ponerDivisor((e.clientX - r.left) / r.width); } });
  caja.addEventListener("pointerup", async (e) => {
    if (arrastrando) { arrastrando = false; return; }
    if (!listo) return;
    const b = cajaImg();
    const u = (e.clientX - b.x) / b.w, vv = (e.clientY - b.y) / b.h;
    if (u < 0 || u > 1 || vv < 0 || vv > 1) return;
    const burbuja = $("cmp-burbuja");
    burbuja.style.left = `${e.clientX - b.r.left}px`;
    burbuja.style.top = `${e.clientY - b.r.top}px`;
    burbuja.hidden = false;
    burbuja.textContent = "midiendo…";
    try {
      const p = await datos.banda.medir(u, vv);
      burbuja.textContent = p.profundidad_mm == null ? "sin datos aquí" : `${mm(p.profundidad_mm)} mm${p.zona ? ` · ${p.zona}` : ""}`;
      burbuja.style.borderBottom = p.semaforo ? `4px solid ${SEM[p.semaforo][0]}` : "";
    } catch { burbuja.textContent = "sin conexión"; }
  });
  document.querySelectorAll("[data-capa]").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll("[data-capa]").forEach((x) => x.classList.toggle("activo", x === b));
    if (datos.banda) $("cmp-b").src = datos.banda.imagenes[b.dataset.capa];
  }));
  alEntrar[DI.desenrollar] = async () => {
    ponerDivisor(0.5);
    if (listo) {
      if (!reducido) { // pequeño barrido para que se vea que es interactivo
        const t0 = performance.now();
        const paso = (t) => { const k = Math.min(1, (t - t0) / 1800); ponerDivisor(0.5 + 0.3 * Math.sin(k * Math.PI * 2)); if (k < 1 && actual === DI.desenrollar) requestAnimationFrame(paso); };
        requestAnimationFrame(paso);
      }
      return;
    }
    const d = await buscarEscaneos();
    if (!d.banda) { $("cmp-estado").textContent = "Sin escaneos de cerca en este portátil."; return; }
    $("cmp-a").src = d.banda.imagenes.color;
    $("cmp-b").src = d.banda.imagenes.profundidad;
    $("cmp-pie").textContent = d.banda.enVivo
      ? `Pulsa sobre la imagen: mm en ese punto, calculados en directo por la API · ${d.banda.nombre}`
      : `Pulsa sobre la imagen: mm en ese punto, del análisis del escaneo · ${d.banda.nombre}`;
    $("cmp-b").onload = () => { $("cmp-estado").textContent = ""; listo = true; };
  };
}

// ================================================================== 9 · perfil real
alEntrar[DI.cero] = async () => {
  const d = await buscarEscaneos();
  const svg = $("perfil-svg");
  if (!d.banda || svg.dataset.hecho) return;
  svg.dataset.hecho = 1;
  const res = d.banda;
  $("perfil-nombre").textContent = `· ${res.nombre}`;
  const p = res.perfil;
  const pts = p.ancho_mm.map((x, i) => [x, p.profundidad_mm[i]]).filter(([x, y]) => y != null && x >= p.banda_desde_mm && x <= p.banda_hasta_mm);
  if (pts.length < 3) return;
  const W = 640, H = 200, pl = 34, pr = 10, pt = 14, pb = 26;
  const x0 = pts[0][0], x1 = pts[pts.length - 1][0];
  const ymax = Math.max(5, ...pts.map((q) => q[1])) * 1.1;
  const X = (x) => pl + ((x - x0) / (x1 - x0)) * (W - pl - pr);
  const Y = (y) => pt + (y / ymax) * (H - pt - pb);
  const linea = pts.map(([x, y], i) => `${i ? "L" : "M"}${X(x).toFixed(1)},${Y(y).toFixed(1)}`).join("");
  const rej = [0, 2, 4, 6, 8].filter((v) => v <= ymax).map((v) => `<line x1="${pl}" x2="${W - pr}" y1="${Y(v)}" y2="${Y(v)}" class="perfil-rej"/><text x="${pl - 6}" y="${Y(v) + 4}" text-anchor="end" class="perfil-t">${v}</text>`).join("");
  const etiquetas = (res.ranuras || []).map((r) => `<text x="${X(r.centro_mm)}" y="${Y(r.profundidad_mm) + 16}" text-anchor="middle" class="perfil-t" style="fill:#F6D000;font-weight:700">${mm(r.profundidad_mm)} mm</text>`).join("");
  svg.innerHTML = `${rej}<path d="${linea}L${X(x1)},${Y(0)}L${X(x0)},${Y(0)}Z" class="perfil-area"/><path d="${linea}" class="perfil-linea"/>${etiquetas}
    <text x="${W - pr}" y="${H - 6}" text-anchor="end" class="perfil-t">de lado a lado de la banda (mm) · hondura hacia abajo</text>`;
};

// ================================================================== 10 · zonas reales
alEntrar[DI.zonas] = async () => {
  const d = await buscarEscaneos();
  const caja = $("zonas");
  if (!d.banda) { caja.innerHTML = `<div class="visor-estado">Sin escaneos de cerca en este portátil.</div>`; return; }
  const res = d.banda;
  caja.innerHTML = res.zonas.map((z) => {
    const c = SEM[z.semaforo]?.[0] || "#8E8E93";
    return `<div class="zona" style="--c:${c}"><small>${h(z.zona)}</small><b>${mm(z.profundidad_mm)}<em> mm</em></b>
      <span class="etq" style="color:${z.semaforo === "planificar" ? "#1F1F22" : "#fff"}">${SEM[z.semaforo]?.[1] || "Sin datos"}</span>
      <span class="vida-t">${z.vida_consumida_pct ?? "—"} % de vida consumida</span><div class="vida"><i data-w="${z.vida_consumida_pct || 0}"></i></div></div>`;
  }).join("");
  $("diagnostico").innerHTML = (res.diagnostico || []).map((t) => `<li>${h(t)}</li>`).join("");
  requestAnimationFrame(() => requestAnimationFrame(() => caja.querySelectorAll(".vida i").forEach((i) => (i.style.width = `${i.dataset.w}%`))));
};

// ================================================================== 10b · qué hacer según el desgaste
{
  const ROJO = "#E03C31";
  // Corte del neumático de lado a lado: 4 nervios (mm de dibujo: interior, centro, centro, exterior).
  function corte(alt) {
    const Y = (v) => 118 - v * 9; // 8 mm = nuevo
    const nervios = [[20, 78], [96, 150], [168, 222], [240, 298]];
    const top = [alt[0], alt[1], alt[1], alt[2]];
    let gastado = "";
    let goma = `M14 140 L14 ${Y(top[0]) + 6}`;
    nervios.forEach(([a, b], k) => {
      const y = Y(top[k]);
      goma += ` L${a} ${y} L${b} ${y} L${b} 118` + (k < 3 ? ` L${nervios[k + 1][0]} 118` : "");
      gastado += `<rect x="${a}" y="${Y(8)}" width="${b - a}" height="${y - Y(8)}" class="g-gastado"/>`;
    });
    goma += ` L304 ${Y(top[3]) + 6} L304 140 Z`;
    const etq = ["interior", "centro", "exterior"].map((n, i) => `<text x="${[49, 160, 269][i]}" y="136" text-anchor="middle" class="g-t">${n}</text>`).join("");
    const mmT = top.map((v, k) => `<text x="${(nervios[k][0] + nervios[k][1]) / 2}" y="${Y(v) - 6}" text-anchor="middle" class="g-mm">${String(v).replace(".", ",")}</text>`).join("");
    return `<svg viewBox="0 0 320 150" class="g-svg" aria-hidden="true">
      <path d="${goma}" class="g-goma"/>${gastado}
      <line x1="14" x2="304" y1="${Y(8)}" y2="${Y(8)}" class="g-nuevo"/><text x="306" y="${Y(8) + 4}" class="g-t">nuevo</text>
      ${mmT}${etq}</svg>`;
  }
  // Vista lateral de la rueda con «calvas» a lo largo de la vuelta.
  function vuelta() {
    const pts = [];
    for (let k = 0; k <= 360; k += 3) {
      const a = (k * Math.PI) / 180;
      const r = 62 - 7 * Math.pow(Math.max(0, Math.sin(a * 4)), 6);
      pts.push(`${(160 + r * Math.cos(a)).toFixed(1)},${(75 + r * Math.sin(a)).toFixed(1)}`);
    }
    const marcas = [0, 1, 2, 3].map((k) => {
      const a = ((k * 90 + 22.5) * Math.PI) / 180;
      return `<circle cx="${(160 + 70 * Math.cos(a)).toFixed(1)}" cy="${(75 + 70 * Math.sin(a)).toFixed(1)}" r="5" fill="${ROJO}"/>`;
    }).join("");
    return `<svg viewBox="0 0 320 150" class="g-svg" aria-hidden="true">
      <polygon points="${pts.join(" ")}" class="g-goma"/><circle cx="160" cy="75" r="34" fill="#f3f3f4"/><circle cx="160" cy="75" r="62" class="g-nuevo" fill="none"/>
      ${marcas}<text x="160" y="146" text-anchor="middle" class="g-t">calvas a lo largo de la vuelta</text></svg>`;
  }
  // Tacos vistos de lado: cada uno más gastado por un lado (diente de sierra).
  function sierra() {
    const tacos = [0, 1, 2, 3, 4, 5].map((k) => {
      const x = 22 + k * 48;
      return `<path d="M${x} 118 L${x} 52 L${x + 36} 72 L${x + 36} 118 Z" class="g-goma"/><path d="M${x} 52 L${x + 36} 52 L${x + 36} 72 Z" class="g-gastado"/>`;
    }).join("");
    return `<svg viewBox="0 0 320 150" class="g-svg" aria-hidden="true">${tacos}
      <line x1="14" x2="304" y1="52" y2="52" class="g-nuevo"/><text x="160" y="140" text-anchor="middle" class="g-t">tacos vistos de lado · sentido de giro →</text></svg>`;
  }
  const GUIA = [
    { nombre: "Centro gastado", dibujo: () => corte([6.5, 2.5, 6.5]), causa: "Exceso de presión: el neumático se abomba y apoya solo en el centro.",
      accion: ["Ajustar la presión a la de la etiqueta de la puerta", "Volver a medir en la próxima visita"], detecta: ["Fotos de la app (3 zonas)", "Escaneo 3D", "Aviso automático en el informe"] },
    { nombre: "Bordes gastados", dibujo: () => corte([2.5, 6.5, 2.5]), causa: "Falta de presión: el centro se hunde y trabajan los hombros.",
      accion: ["Inflar a la presión correcta", "Buscar un pinchazo lento o una válvula que pierda", "Con carga habitual, usar la presión de carga"], detecta: ["Fotos de la app (3 zonas)", "Escaneo 3D", "Aviso automático en el informe"] },
    { nombre: "Un lado gastado", dibujo: () => corte([2.2, 5, 6.8]), causa: "Alineación: la rueda no va recta (caída o convergencia fuera de cota).",
      accion: ["Alinear la dirección (caída y convergencia)", "Revisar rótulas y silentblocks", "Si baja de 3 mm, cambiar el par del eje"], detecta: ["Fotos de la app (3 zonas)", "Escaneo 3D", "Aviso automático en el informe"] },
    { nombre: "Calvas en la vuelta", dibujo: vuelta, causa: "La rueda rebota o está desequilibrada: amortiguadores gastados, equilibrado o un frenazo con bloqueo.",
      accion: ["Revisar los amortiguadores", "Equilibrar las ruedas", "Comprobar los frenos (plano de frenada)"], detecta: ["Escaneo 3D (tramos de 20 mm a lo largo de la vuelta)"] },
    { nombre: "Tacos en diente de sierra", dibujo: sierra, causa: "Cada taco se gasta más por un lado: convergencia o neumáticos que nunca se rotan.",
      accion: ["Revisar la convergencia", "Rotar los neumáticos", "Revisar la suspensión"], detecta: ["Visor 3D con luz rasante (a ojo)"] },
    { nombre: "Uniforme y bajo", dibujo: () => corte([2.4, 2.4, 2.4]), causa: "Desgaste normal por kilómetros: el coche está bien, el neumático ha llegado al final.",
      accion: ["Por debajo de 3 mm, cambiar", "Cambiar por ejes (las dos ruedas del eje)", "Planificar con el simulador de cuánto le queda"], detecta: ["Fotos de la app", "Semáforo e informe", "Simulador"] },
  ];
  let elegido = 0, ciclo = null;
  $("guia-lista").innerHTML = GUIA.map((g, i) => `<button type="button" role="tab" class="guia-item" data-g="${i}">${g.dibujo()}<b>${g.nombre}</b></button>`).join("");
  function pintar(i) {
    elegido = i;
    document.querySelectorAll(".guia-item").forEach((b, k) => { b.classList.toggle("activo", k === i); b.setAttribute("aria-selected", k === i); });
    const g = GUIA[i];
    $("guia-detalle").innerHTML = `<div class="anim guia-dibujo">${g.dibujo()}</div>
      <div class="anim"><small>Causa</small><p class="guia-causa">${g.causa}</p>
      <small>Qué hacer en el taller</small><ol class="guia-acciones">${g.accion.map((a) => `<li>${a}</li>`).join("")}</ol>
      <small>Lo detecta</small><div class="guia-tags">${g.detecta.map((d) => `<span>${d}</span>`).join("")}</div></div>`;
  }
  document.querySelectorAll(".guia-item").forEach((b) => b.addEventListener("click", () => { clearInterval(ciclo); pintar(+b.dataset.g); }));
  pintar(0);
  alEntrar[DI.guia] = () => {
    clearInterval(ciclo);
    pintar(0);
    if (reducido) return;
    ciclo = setInterval(() => { if (actual !== DI.guia) return clearInterval(ciclo); pintar((elegido + 1) % GUIA.length); }, 4500);
  };
}

// ================================================================== 11 · simulador
{
  document.querySelectorAll(".rueda-sim").forEach((r) => (r.style.fill = SEM[estadoMm(+r.dataset.mm)][0]));
  const pintar = () => {
    const km = +$("sim-km").value, prof = +$("sim-mm").value;
    $("sim-km-t").textContent = km.toLocaleString("es-ES");
    $("sim-mm-t").textContent = `${mm(prof)} mm`;
    const kmMes = km / 12, porKm = 1 / 10000;
    const meses = (lim) => Math.max(0, (prof - lim) / porKm / kmMes);
    const m3 = meses(3), m16 = meses(1.6), H = 36;
    const pc = (m) => Math.min(100, (m / H) * 100);
    $("sim-ok").style.width = `${pc(m3)}%`;
    $("sim-ambar").style.width = `${Math.max(0, pc(m16) - pc(m3))}%`;
    $("sim-rojo").style.width = `${100 - pc(m16)}%`;
    const f = (m) => (m < 1 ? "ya" : m < 24 ? `${Math.round(m)} meses` : `${mm(m / 12)} años`);
    $("sim-txt").innerHTML = prof <= 1.6 ? `<b style="color:#E03C31">Ilegal: cambiar hoy</b>`
      : m3 < 1 ? `Cambiar <b>ya</b> · límite legal en <b>${f(m16)}</b>`
      : `Cambiar en <b>${f(m3)}</b> · límite legal en ${f(m16)}`;
  };
  $("sim-km").addEventListener("input", pintar);
  $("sim-mm").addEventListener("input", pintar);
  pintar();
}

// ================================================================== 12 · 360
{
  const zonas = [...document.querySelectorAll(".zona-c")];
  let ciclo = null, i = 0;
  const marcar = (z) => { zonas.forEach((x) => x.classList.toggle("foco", x === z)); $("zona-nombre").textContent = z ? z.dataset.z : "Pasa por una zona"; };
  zonas.forEach((z) => z.addEventListener("mouseenter", () => { clearInterval(ciclo); marcar(z); }));
  alEntrar[DI.n5] = () => {
    clearInterval(ciclo);
    if (reducido) return;
    ciclo = setInterval(() => { if (actual !== DI.n5) return clearInterval(ciclo); marcar(zonas[i++ % zonas.length]); }, 900);
  };
}

// ================================================================== arranque
const inicial = parseInt(location.hash.slice(1), 10);
diapos[0].classList.remove("activa");
ir(Number.isFinite(inicial) ? inicial - 1 : 0);
buscarEscaneos(); // se va cargando mientras se presenta la portada
