// Rodi Vision · web móvil (APP-1 + APP-3)
//
// Dos modos:
//   · "neumatico": revisar UN neumático (stand / rueda suelta): flanco + 3 fotos de la banda → resultado.
//   · "vehiculo":  revisión completa: 4 ruedas (16 fotos) + vídeo 360° → informe.
// Cámara integrada (si hay HTTPS): se ve dentro de la app con una PLANTILLA encima y se dispara de un toque.
// La plantilla dice dónde está la moneda; se manda al servidor con la foto para que el nivel 3 no tenga
// que buscarla. Sin cámara integrada se usa la del sistema y, en las fotos de banda, «toca la moneda».
// Al hacer una foto se pasa SOLA al paso siguiente; subida y análisis van en segundo plano y el resultado
// de cada rueda aparece en cuanto está.
"use strict";

const API = "/api";
const OBJETIVO_SEG = { vehiculo: 180, neumatico: 60 };
const CLAVE_LOCAL = "rodi_inspeccion";
const SONDEO_MS = 2000;

// Iconos de línea (SVG, sin emojis): toman el color del texto (currentColor).
const svg = (cuerpo, clase = "ico") =>
  `<svg class="${clase}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${cuerpo}</svg>`;
const ICONO = {
  neumatico: svg('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>', "ico grande"),
  coche: svg('<path d="M3 13l2-5a2 2 0 0 1 1.9-1.4h10.2A2 2 0 0 1 19 8l2 5v4a1 1 0 0 1-1 1h-1M3 13v4a1 1 0 0 0 1 1h1M3 13h18M9 18h6"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>', "ico grande"),
  camara: svg('<path d="M4 8h3l2-3h6l2 3h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="3.5"/>'),
  video: svg('<rect x="3" y="6" width="13" height="12" rx="2"/><path d="M16 10l5-3v10l-5-3z"/>'),
  linterna: svg('<path d="M9 2h6v5l-2 3v12h-2V10L9 7z"/><path d="M12 13v2"/>'),
  aviso: svg('<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18h.01"/>'),
  ok: svg('<path d="M5 12l5 5L20 7"/>'),
  cubo: svg('<path d="M12 2l9 5v10l-9 5-9-5V7z"/><path d="M3 7l9 5 9-5M12 12v10"/>', "ico grande"),
};

// Plantilla de la banda (proporciones de la foto final; r respecto al ANCHO). Acordado con VISION.
const PLANTILLA = { x: 0.5, y: 0.5, r: 0.125 }; // = PistaMoneda del contrato (x, r: ancho; y: alto)
const LINEA_GOMA = 0.6; // la línea "borde de la goma" va a y + 0.6·r (justo encima del borde de abajo)
const R_TOQUE = 0.1; // radio aproximado cuando la moneda se marca con un toque
const ASPECTO = 3 / 4; // visor y foto final en vertical 3:4

const NOMBRE_POS = { DI: "Delantera izquierda", TI: "Trasera izquierda", TD: "Trasera derecha", DD: "Delantera derecha" };
const ORDEN = ["DI", "TI", "TD", "DD"]; // una vuelta al coche sin cruzar
const FOTOS = ["flanco", "banda_interior", "banda_centro", "banda_exterior"];
const RANURA = { banda_interior: "interior", banda_centro: "central", banda_exterior: "exterior" };

// Todos los textos de las fotos en un solo sitio (VISION pasará el definitivo del nivel 3).
const TEXTO_FOTO = {
  flanco: {
    titulo: "Letras del neumático (sin moneda)",
    corto: "flanco",
    pasos: [
      "Esta foto va <b>sin moneda</b>. Agáchate a la altura de la rueda.",
      "Encaja las letras grandes (p. ej. <b>205/55 R16 91V</b>) en el recuadro.",
      "¿No se leen? Enciende la linterna e ilumina de lado.",
    ],
  },
  ...Object.fromEntries(Object.entries(RANURA).map(([tipo, ranura]) => [tipo, {
    titulo: `Moneda en la ranura ${ranura}`,
    corto: `dibujo ${ranura}`,
    // Texto definitivo de VISION (Geiss). Las 2 últimas líneas hablan de la plantilla:
    // sin cámara integrada no hay círculo ni línea, y se cambian por `sinPlantilla`.
    pasos: [
      `Mete la moneda de 1 € de canto en la ranura <b>${ranura}</b>, hasta el fondo.`,
      "Suéltala, o sujétala por un lado (nunca por arriba).",
      "Pon el móvil a la altura de la goma y encaja la moneda en el círculo.",
      "Que el borde de la goma quede sobre la línea.",
    ],
    lineasPlantilla: 2,
    sinPlantilla: "Pon el móvil a la altura de la goma, de frente a la moneda. Después, toca la moneda en la foto.",
  }])),
};

// ---------------------------------------------------------------- pasos según el modo
function construirPasos(modo) {
  if (modo === "neumatico") {
    return [{ tipo: "inicio" }, ...FOTOS.map((foto) => ({ tipo: "foto", pos: "DI", foto })), { tipo: "resultado" }];
  }
  return [
    { tipo: "inicio" },
    ...ORDEN.flatMap((pos) => FOTOS.map((foto) => ({ tipo: "foto", pos, foto }))),
    { tipo: "video" },
    { tipo: "resumen" },
    { tipo: "informe" },
  ];
}

let estado = { id: null, modo: "vehiculo", matricula: "", inicio: null, fin: null, paso: 0 };
let pasos = construirPasos("vehiculo");
const capturas = {}; // capturas[clave] = { estado: "subiendo" | "ok" | "error", url, progreso, archivo, moneda }
let servidor = null; // última Inspeccion recibida (incluye el análisis)
let informeActual = null;
let volverA = null; // paso al que volver tras repetir una foto
let pasoPendiente = 0; // paso donde se quedó una revisión recuperada
let marcando = null; // foto (sin cámara integrada) esperando el toque en la moneda

const capturasDe = () => pasos.filter((p) => p.tipo === "foto" || p.tipo === "video");
const idx = (tipo) => pasos.findIndex((p) => p.tipo === tipo);
const clave = (p) => (p.tipo === "video" ? "video" : `${p.pos}-${p.foto}`);
const pasoDe = (k) => pasos.findIndex((p) => (p.tipo === "foto" || p.tipo === "video") && clave(p) === k);
const esBanda = (p) => p?.tipo === "foto" && p.foto.startsWith("banda");
const nombrePos = (pos) => (estado.modo === "neumatico" ? "Neumático" : NOMBRE_POS[pos]);
const guardarLocal = () => localStorage.setItem(CLAVE_LOCAL, JSON.stringify(estado));

// ---------------------------------------------------------------- utilidades
const $app = document.getElementById("app");
const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mmss = (seg) => { seg = Math.max(0, Math.round(seg)); return `${Math.floor(seg / 60)}:${String(seg % 60).padStart(2, "0")}`; };
const mm = (v) => (v == null ? "—" : `${v.toFixed(1).replace(".", ",")} mm`);
const vibrar = (patron) => { try { navigator.vibrate?.(patron); } catch {} };

async function api(ruta, opciones = {}) {
  const r = await fetch(API + ruta, opciones);
  if (!r.ok) {
    let msg = `Error ${r.status}`;
    try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

// Reduce la foto a ≤ 2560 px de lado para subirla rápido sin perder legibilidad del flanco.
async function comprimir(archivo, lado = 2560) {
  try {
    const bmp = await createImageBitmap(archivo, { imageOrientation: "from-image" });
    const k = Math.min(1, lado / Math.max(bmp.width, bmp.height));
    if (k === 1 && archivo.size < 3e6) return archivo;
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k);
    c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    return (await new Promise((res) => c.toBlob(res, "image/jpeg", 0.92))) || archivo;
  } catch {
    return archivo; // navegador antiguo: se sube el original
  }
}

// ---------------------------------------------------------------- cámara integrada
// Solo existe con HTTPS (o localhost). Si no, la app usa la cámara del sistema.
const camara = { stream: null, track: null, linterna: false, fallo: false };
const hayCamaraIntegrada = () => !!navigator.mediaDevices?.getUserMedia && window.isSecureContext && !camara.fallo;

async function encenderCamara() {
  if (camara.stream || !hayCamaraIntegrada()) return !!camara.stream;
  try {
    camara.stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1440 } },
      audio: false,
    });
    camara.track = camara.stream.getVideoTracks()[0];
    return true;
  } catch (e) {
    console.warn("Cámara integrada no disponible:", e);
    camara.fallo = true; // permiso denegado u otro error: cámara del sistema
    return false;
  }
}

function apagarCamara() {
  camara.stream?.getTracks().forEach((t) => t.stop());
  camara.stream = camara.track = null;
  camara.linterna = false;
}

const tieneLinterna = () => !!camara.track?.getCapabilities?.().torch;
async function alternarLinterna() {
  if (!tieneLinterna()) return;
  camara.linterna = !camara.linterna;
  try { await camara.track.applyConstraints({ advanced: [{ torch: camara.linterna }] }); } catch { camara.linterna = false; }
  const b = document.getElementById("linterna");
  if (b) b.classList.toggle("encendida", camara.linterna);
}

// Foto = exactamente lo que se ve en el visor (recorte 3:4 del vídeo), así la plantilla coincide con la foto.
// Se congela el fotograma AL INSTANTE (síncrono) y el JPEG se codifica después, sin hacer esperar.
function congelarVisor() {
  const v = document.getElementById("visor-video");
  if (!v || !v.videoWidth) return null;
  const vw = v.videoWidth, vh = v.videoHeight;
  let cw = vw, ch = vh;
  if (vw / vh > ASPECTO) cw = vh * ASPECTO; else ch = vw / ASPECTO;
  const k = Math.min(1, 1920 / ch);
  const c = document.createElement("canvas");
  c.width = Math.round(cw * k);
  c.height = Math.round(ch * k);
  c.getContext("2d").drawImage(v, (vw - cw) / 2, (vh - ch) / 2, cw, ch, 0, 0, c.width, c.height);
  return c;
}
const jpegDeLienzo = (c) => new Promise((res, rej) =>
  c.toBlob((b) => (b ? res(new File([b], "foto.jpg", { type: "image/jpeg" })) : rej(new Error("No se ha podido guardar la foto"))), "image/jpeg", 0.92));

function plantillaSVG(p) {
  // viewBox 300x400 = proporción 3:4 del visor; x y r respecto al ancho, y respecto al alto.
  if (esBanda(p)) {
    const cx = PLANTILLA.x * 300, cy = PLANTILLA.y * 400, r = PLANTILLA.r * 300;
    const yl = cy + LINEA_GOMA * r;
    return `<svg class="plantilla" viewBox="0 0 300 400" preserveAspectRatio="none" aria-hidden="true">
      <circle cx="${cx}" cy="${cy}" r="${r}" class="aro"/>
      <line x1="20" x2="280" y1="${yl}" y2="${yl}" class="goma"/>
      <text x="150" y="${yl + 22}" text-anchor="middle" class="etiqueta">borde de la goma</text>
      <text x="150" y="${cy - r - 12}" text-anchor="middle" class="etiqueta">moneda aquí</text>
    </svg>`;
  }
  return `<svg class="plantilla" viewBox="0 0 300 400" preserveAspectRatio="none" aria-hidden="true">
    <rect x="20" y="150" width="260" height="100" rx="14" class="aro"/>
    <text x="150" y="140" text-anchor="middle" class="etiqueta">letras aquí</text>
  </svg>`;
}

// ---------------------------------------------------------------- subida
function subir(ruta, campos, alProgreso) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    for (const [k, v] of Object.entries(campos)) if (v != null) Array.isArray(v) ? fd.append(k, ...v) : fd.append(k, v);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", API + ruta);
    xhr.upload.onprogress = (e) => e.lengthComputable && alProgreso(e.loaded / e.total);
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) return resolve(JSON.parse(xhr.responseText));
      let msg = `Error ${xhr.status}`;
      try { msg = JSON.parse(xhr.responseText).detail || msg; } catch {}
      reject(new Error(msg));
    };
    xhr.onerror = () => reject(new Error("Sin conexión"));
    xhr.send(fd);
  });
}

async function subirConReintentos(paso, archivoOPromesa, moneda = null) {
  const k = clave(paso);
  if (capturas[k]?.url?.startsWith("blob:")) URL.revokeObjectURL(capturas[k].url);
  // Se registra YA (aunque el JPEG aún se esté codificando) para que el progreso y el resumen lo vean.
  const c = (capturas[k] = { estado: "subiendo", progreso: 0, archivo: null, moneda, url: null });
  informeActual = null; // cambia una foto: el informe (y sus avisos) se vuelve a pedir
  let archivo;
  try { archivo = await archivoOPromesa; } catch { if (capturas[k] === c) { c.estado = "error"; refrescar(); } return; }
  if (capturas[k] !== c) return;
  c.archivo = archivo;
  c.url = URL.createObjectURL(archivo);
  refrescar();
  const esVideo = paso.tipo === "video";
  const blob = esVideo ? archivo : await comprimir(archivo);
  const ruta = esVideo ? `/inspecciones/${estado.id}/video` : `/inspecciones/${estado.id}/neumaticos/${paso.pos}/${paso.foto}`;
  const campos = esVideo
    ? { video: [blob, archivo.name || "video360.mp4"] }
    : { foto: [blob, `${k}.jpg`], pista: moneda ? JSON.stringify(moneda) : null };
  for (let intento = 1; intento <= 3; intento++) {
    try {
      const insp = await subir(ruta, campos, (p) => { c.progreso = p; pintarProgresoSubida(k); });
      if (capturas[k] !== c) return; // la han repetido mientras subía
      servidor = insp;
      c.estado = "ok"; c.progreso = 1; c.archivo = null;
      // Banda: el servidor la comprueba al recibirla (VISION). Si está mal, se avisa ya.
      const motivo = esBanda(paso) && motivoRepetir(paso.pos, paso.foto);
      if (motivo && !["resumen", "resultado"].includes(pasos[estado.paso].tipo)) {
        vibrar([80, 60, 80]);
        mostrarAviso(paso, `${ICONO.aviso} ${h(motivo)}`, true);
      }
      refrescar();
      programarSondeo();
      return;
    } catch (e) {
      c.error = e.message;
      if (intento < 3) await new Promise((r) => setTimeout(r, 1500 * intento));
    }
  }
  if (capturas[k] === c) { c.estado = "error"; refrescar(); }
}

// ---------------------------------------------------------------- navegación
function irA(n) {
  estado.paso = Math.max(0, Math.min(pasos.length - 1, n));
  guardarLocal();
  pintar();
  window.scrollTo(0, 0);
}
const anterior = () => irA(estado.paso - 1);

const hayProblemas = () => capturasDe().some((p) => {
  if (p.tipo === "video" && estado.sinVideo) return false; // lo han saltado a propósito
  const c = capturas[clave(p)];
  return !c || c.estado !== "ok" || (p.tipo === "foto" && motivoRepetir(p.pos, p.foto));
});

// Al acabar las capturas: si todo está bien, directo al informe (menos pantallas); si no, al resumen.
function irAlFinal() {
  if (estado.modo === "neumatico") {
    estado.fin = estado.fin || Date.now();
    return irA(idx("resultado"));
  }
  if (hayProblemas()) return irA(idx("resumen"));
  verInforme();
}

const nombreCaptura = (p) => (p.tipo === "video" ? "Vídeo" : `${nombrePos(p.pos)} · ${TEXTO_FOTO[p.foto].corto}`);

function trasCaptura(p, archivo, moneda) {
  subirConReintentos(p, archivo, moneda);
  vibrar(30);
  const destino = volverA ?? pasos.indexOf(p) + 1;
  volverA = null;
  const sig = pasos[destino];
  if (sig && !["foto", "video"].includes(sig.tipo)) { mostrarAviso(p, `${ICONO.ok} ${h(nombreCaptura(p))}`, false); return irAlFinal(); }
  irA(destino);
  const d = document.getElementById("destello"); // "clic" visual en el visor de la foto siguiente
  if (d) { d.classList.remove("activo"); void d.offsetWidth; d.classList.add("activo"); }
  mostrarAviso(p, `${ICONO.ok} ${h(nombreCaptura(p))}`, false);
}

// Aviso flotante con botón "Repetir". Los avisos de foto mala duran más.
let temporizadorAviso = null;
function mostrarAviso(p, html, malo) {
  const el = document.getElementById("aviso-flotante");
  el.innerHTML = `<span>${malo ? `<b>${h(nombreCaptura(p))}</b><br>` : ""}${html}</span><button type="button">Repetir</button>`;
  el.classList.toggle("malo", malo);
  el.hidden = false;
  el.querySelector("button").onclick = () => {
    el.hidden = true;
    volverA = estado.paso; // tras repetirla, vuelve a donde estaba
    irA(pasos.indexOf(p));
  };
  clearTimeout(temporizadorAviso);
  temporizadorAviso = setTimeout(() => (el.hidden = true), malo ? 15000 : 3000);
}

// ---------------------------------------------------------------- análisis del servidor
const analisisDe = (pos) => servidor?.analisis?.[pos];
// Texto para el usuario: sin el prefijo técnico «foto 2 (centro): » que pone el nivel 3.
const limpiarMotivo = (m) => (m ? m.replace(/^\s*foto \d+ \([^)]*\):\s*/i, "").replace(/^./, (c) => c.toUpperCase()) : m);
const motivoRepetir = (pos, foto) => limpiarMotivo(analisisDe(pos)?.repetir?.[foto]);
const analizandoAlgo = () => servidor?.analisis &&
  Object.values(servidor.analisis).some((a) => a.flanco_estado === "analizando" || a.dibujo_estado === "analizando");

let sondeo = null;
function programarSondeo() {
  clearTimeout(sondeo);
  const p = pasos[estado.paso];
  if (!estado.id || p.tipo === "inicio") return;
  const subiendo = Object.values(capturas).some((c) => c.estado === "subiendo");
  const enInforme = p.tipo === "informe";
  const pendiente = enInforme ? (!informeActual || informeActual.analizando) : analizandoAlgo();
  if (p.tipo === "resultado" && !subiendo && !pendiente && !informeActual) {
    // Análisis terminado: pedir al nivel 4 los avisos (desgaste irregular, antigüedad…) una vez.
    api(`/inspecciones/${estado.id}/informe`).then((inf) => { informeActual = inf; if (pasos[estado.paso] === p) pintar(); }).catch(() => {});
    return;
  }
  if (!subiendo && !pendiente) return;
  sondeo = setTimeout(async () => {
    try {
      if (enInforme) informeActual = await api(`/inspecciones/${estado.id}/informe`);
      servidor = await api(`/inspecciones/${estado.id}`); // las tarjetas de rueda se pintan con esto
      if (pasos[estado.paso] === p) refrescar();
    } catch {}
    programarSondeo();
  }, SONDEO_MS);
}

// ---------------------------------------------------------------- piezas de vista
const COLOR_ESTADO = { ilegal: "error", cambiar: "error", planificar: "ambar", correcto: "ok" };
const TEXTO_ESTADO = { ilegal: "Ilegal", cambiar: "Cambiar", planificar: "Planificar cambio", correcto: "Correcto" };
const CONSEJO_ESTADO = {
  ilegal: "No puede circular así: hay que cambiarlo ya.",
  cambiar: "Hay que cambiarlo pronto: pierde agarre en mojado.",
  planificar: "Aún vale, pero conviene cambiarlo en los próximos meses.",
  correcto: "Está bien. No hace falta hacer nada.",
};

function esquemaCoche(posActiva) {
  // Vista cenital, morro hacia arriba. Rueda en curso en azul; analizadas, con el color del semáforo.
  const sitio = { DI: [12, 30], DD: [108, 30], TI: [12, 150], TD: [108, 150] };
  const ruedas = ORDEN.map((p) => {
    const est = analisisDe(p)?.dibujo_fiable === false ? null : analisisDe(p)?.dibujo?.estado;
    const cls = p === posActiva ? "activa" : est ? `sem-${COLOR_ESTADO[est]}` : FOTOS.every((f) => capturas[`${p}-${f}`]) ? "hecha" : "";
    const [x, y] = sitio[p];
    return `<rect class="rueda ${cls}" x="${x}" y="${y}" width="20" height="40" rx="5"><title>${NOMBRE_POS[p]}</title></rect>`;
  }).join("");
  return `<svg class="esquema" viewBox="0 0 140 220" role="img" aria-label="Coche visto desde arriba; rueda marcada: ${NOMBRE_POS[posActiva] || ""}">
    <text x="70" y="12" text-anchor="middle" font-size="11" fill="#5b6475">DELANTE</text>
    <rect x="26" y="18" width="88" height="190" rx="28" fill="#fff" stroke="#8a93a6" stroke-width="2"/>
    <rect x="36" y="58" width="68" height="40" rx="8" fill="#e8efff"/>
    ${ruedas}
  </svg>`;
}

function esquemaBanda(foto) {
  const ranuras = ["banda_interior", "banda_centro", "banda_exterior"];
  const xs = [40, 90, 140];
  return `<svg class="esquema banda" viewBox="0 0 180 120" role="img" aria-label="Moneda en la ranura ${RANURA[foto]}">
    <rect x="10" y="10" width="160" height="80" rx="10" fill="#3a3f4b"/>
    ${ranuras.map((r, i) => `<rect x="${xs[i] - 6}" y="10" width="12" height="80" fill="${r === foto ? "#f2b705" : "#1f232b"}"/>`).join("")}
    ${ranuras.map((r, i) => r === foto ? `<circle cx="${xs[i]}" cy="50" r="13" fill="#d9a400" stroke="#fff" stroke-width="2"/><text x="${xs[i]}" y="55" text-anchor="middle" font-size="13" font-weight="700" fill="#3a3f4b">1€</text>` : "").join("")}
    <text x="40" y="110" text-anchor="middle" font-size="11" fill="#5b6475">interior</text>
    <text x="90" y="110" text-anchor="middle" font-size="11" fill="#5b6475">central</text>
    <text x="140" y="110" text-anchor="middle" font-size="11" fill="#5b6475">exterior</text>
  </svg>`;
}

// Resultado de una rueda en cuanto está (se usa en las fotos, el resultado y el informe).
function tarjetaRueda(pos, { compacta = false } = {}) {
  const a = analisisDe(pos) || {};
  // Medida poco fiable (confianza baja): NUNCA se enseñan esos mm ni su semáforo.
  const poco_fiable = a.dibujo && a.dibujo_fiable === false;
  const d = poco_fiable ? null : a.dibujo;
  const cod = a.flanco?.codigo;
  const analizando = a.dibujo_estado === "analizando" || a.flanco_estado === "analizando";
  if (!d && !cod && !analizando && !poco_fiable) return "";
  const estado_ = d?.estado;
  const sem = estado_ ? `<span class="estado ${COLOR_ESTADO[estado_]}">${TEXTO_ESTADO[estado_]}</span>`
    : `<span class="estado ${poco_fiable ? "error" : ""}">${analizando ? "Analizando…" : poco_fiable ? "Medida poco fiable" : "Sin medida"}</span>`;
  if (compacta) {
    return `<div class="mini-resultado"><b>${h(nombrePos(pos))}</b> ${sem}
      ${d?.minimo_mm != null ? `<span class="mm-grande">${mm(d.minimo_mm)}</span>` : ""}</div>`;
  }
  const codigo = cod?.valido
    ? `<p class="codigo"><b>${h(cod.texto_original)}</b>${cod.dot ? ` · fabricado en ${cod.dot.anio} (${String(cod.dot.antiguedad_anios).replace(".", ",")} años)` : ""}</p>`
    : a.flanco?.texto_detectado ? `<p class="codigo">Leído: ${h(a.flanco.texto_detectado)}</p>`
    : a.flanco_estado === "analizando" ? `<p class="codigo nota">Leyendo las letras…</p>` : "";
  return `<div class="tarjeta resultado ${estado_ ? `borde-${COLOR_ESTADO[estado_]}` : ""}">
    <h3>${h(nombrePos(pos))} ${sem}</h3>
    ${d?.minimo_mm != null ? `<p class="mm-enorme">${mm(d.minimo_mm)}</p><p class="consejo">${CONSEJO_ESTADO[estado_] || ""}</p>` : ""}
    ${[d?.interior_mm, d?.centro_mm, d?.exterior_mm].some((v) => v != null) ? `<table class="zonas"><tr><th>Interior</th><th>Centro</th><th>Exterior</th></tr>
      <tr><td>${mm(d?.interior_mm)}</td><td>${mm(d?.centro_mm)}</td><td>${mm(d?.exterior_mm)}</td></tr></table>` : ""}
    ${codigo}
  </div>`;
}

// ---------------------------------------------------------------- vistas
function vistaInicio() {
  const hayPrevia = estado.id && pasoPendiente > 0;
  return `
    <p class="paso">Revisión de entrada</p>
    <h1>¿Qué vas a revisar?</h1>
    <button class="opcion" id="modo-neumatico">
      <span class="icono">${ICONO.neumatico}</span><span><b>Un neumático</b><br><small>1 foto de las letras (sin moneda) + 3 de la banda con la moneda · menos de 1 minuto</small></span>
    </button>
    <button class="opcion" id="modo-vehiculo">
      <span class="icono">${ICONO.coche}</span><span><b>El vehículo completo</b><br><small>Lo mismo en las 4 ruedas + un vídeo dando la vuelta · unos 2-3 minutos</small></span>
    </button>
    <a class="opcion" id="ver-3d" href="visor3d.html">
      <span class="icono">${ICONO.cubo}</span><span><b>Extra: la rueda en 3D</b><br><small>Además de la revisión: escaneo con Scaniverse para girar la rueda y ver las ranuras</small></span>
    </a>
    <label class="campo">Matrícula <small>(opcional)</small>
      <input id="matricula" autocomplete="off" maxlength="12" placeholder="1234 ABC" value="${h(estado.matricula)}">
    </label>
    <p class="nota">Ten a mano una moneda de 1 € (solo para las fotos de la banda).</p>
    ${hayPrevia ? `<div class="aviso">Hay una revisión a medias${estado.matricula ? ` de <b>${h(estado.matricula)}</b>` : ""}.
      <button class="boton secundario" id="continuar" style="margin-top:8px;width:100%">Continuarla</button></div>` : ""}`;
}

function cabeceraFoto(p) {
  const fotos = capturasDe().filter((x) => x.tipo === "foto");
  const n = fotos.indexOf(p) + 1;
  // Resultado de la rueda anterior, en cuanto llega (modo vehículo).
  const anterior_ = estado.modo === "vehiculo" && p.foto === "flanco" ? ORDEN[ORDEN.indexOf(p.pos) - 1] : null;
  return `<p class="paso">Foto ${n} de ${fotos.length}${estado.modo === "vehiculo" ? ` · ${NOMBRE_POS[p.pos]}` : ""}</p>
    <div id="zona-resultado">${anterior_ ? tarjetaRueda(anterior_, { compacta: true }) : ""}</div>
    <h1>${TEXTO_FOTO[p.foto].titulo}</h1>`;
}

function vistaFoto(p) {
  if (marcando === p) return vistaMarcarMoneda(p);
  const motivo = motivoRepetir(p.pos, p.foto);
  const t = TEXTO_FOTO[p.foto];
  const aviso = motivo ? `<div class="aviso">Repite esta foto: ${h(motivo)}</div>` : "";
  // Sin cámara integrada no hay círculo: la última línea dice qué hacer en su lugar.
  const lineas = !camara.stream && t.sinPlantilla ? [...t.pasos.slice(0, -t.lineasPlantilla), t.sinPlantilla] : t.pasos;
  const instrucciones = `<ol class="instrucciones">${lineas.map((s) => `<li>${s}</li>`).join("")}</ol>`;
  if (camara.stream) {
    return `${cabeceraFoto(p)}${aviso}
      <ol class="instrucciones compactas">${t.pasos.map((s) => `<li>${s}</li>`).join("")}</ol>
      <div class="visor">
        <video id="visor-video" autoplay playsinline muted></video>
        ${plantillaSVG(p)}
        <div class="destello" id="destello"></div>
      </div>
      <div class="acciones camara">
        <button class="boton secundario" id="atras" aria-label="Paso anterior">←</button>
        <button class="disparador" id="disparar" aria-label="Hacer foto"></button>
        ${tieneLinterna() ? `<button class="boton secundario ${camara.linterna ? "encendida" : ""}" id="linterna" aria-label="Linterna">${ICONO.linterna}</button>` : `<span class="hueco"></span>`}
      </div>`;
  }
  const esquema = estado.modo === "vehiculo" && p.foto === "flanco" ? esquemaCoche(p.pos) : esBanda(p) ? esquemaBanda(p.foto) : "";
  return `${cabeceraFoto(p)}${aviso}${esquema}${instrucciones}
    <div class="acciones">
      <button class="boton secundario" id="atras" aria-label="Paso anterior">←</button>
      <label class="boton">${ICONO.camara} Hacer foto<input type="file" id="captura" accept="image/*" capture="environment"></label>
    </div>`;
}

// Sin cámara integrada: tras la foto de banda, el usuario toca la moneda (el nivel 3 ya sabe dónde está).
function vistaMarcarMoneda(p) {
  const c = capturas[`marcar`];
  return `<p class="paso">${h(nombrePos(p.pos))}</p>
    <h1>Toca el centro de la moneda</h1>
    <div class="marcar"><img id="img-marcar" src="${c.url}" alt="Foto recién hecha"><div id="punto" class="punto" hidden></div></div>
    <div class="acciones">
      <button class="boton secundario" id="otra-foto">Otra foto</button>
      <button class="boton secundario" id="sin-moneda">No se ve</button>
    </div>`;
}

function vistaVideo() {
  return `
    <p class="paso">Último paso · Carrocería</p>
    <h1>Vídeo de 360°</h1>
    ${esquemaCoche(null)}
    <ol class="instrucciones">
      <li>Móvil en <b>vertical</b>, a 1-2 metros del coche.</li>
      <li>Empieza por el <b>lateral derecho</b> y da <b>una vuelta completa</b> despacio (≈ 1 minuto).</li>
    </ol>
    <div class="acciones">
      <button class="boton secundario" id="saltar-video">Saltar</button>
      <label class="boton">${ICONO.video} Grabar<input type="file" id="captura" accept="video/*" capture="environment"></label>
    </div>`;
}

function filaResumen(p) {
  const k = clave(p);
  const c = capturas[k];
  const nombre = p.tipo === "video" ? "Vídeo 360°" : TEXTO_FOTO[p.foto].titulo;
  const motivo = p.tipo === "foto" ? motivoRepetir(p.pos, p.foto) : null;
  const detalle = motivo ? h(motivo)
    : !c ? "Falta esta foto"
    : c.estado === "error" ? "No se ha podido subir: toca para reintentar"
    : `Subiendo… ${Math.round((c.progreso || 0) * 100)} %`;
  return `<li><button data-clave="${k}" ${c?.estado === "subiendo" ? "disabled" : ""}><b>${nombre}</b><span>${detalle}</span></button></li>`;
}

function vistaResumen() {
  // Solo se llega aquí si hay algo que arreglar: solo se listan los problemas, agrupados por rueda.
  const malas = capturasDe().filter((p) => {
    if (p.tipo === "video" && estado.sinVideo) return false;
    const c = capturas[clave(p)];
    return !c || c.estado !== "ok" || (p.tipo === "foto" && motivoRepetir(p.pos, p.foto));
  });
  const subiendo = malas.some((p) => capturas[clave(p)]?.estado === "subiendo");
  const grupos = {};
  for (const p of malas) (grupos[p.tipo === "video" ? "Carrocería" : NOMBRE_POS[p.pos]] ||= []).push(p);
  return `
    <p class="paso">Antes del informe</p>
    <h1>${malas.length ? `Revisa ${malas.length === 1 ? "1 foto" : `${malas.length} fotos`}` : "Todo listo"}</h1>
    ${Object.entries(grupos).map(([titulo, ps]) => `<h2>${h(titulo)}</h2><ul class="repetir">${ps.map(filaResumen).join("")}</ul>`).join("")}
    <p class="nota">Puedes ver el informe igualmente; saldrá lo que falta.</p>
    <div class="acciones">
      <button class="boton" id="ver-informe" ${subiendo ? "disabled" : ""}>${subiendo ? "Esperando subidas…" : "Ver informe"}</button>
    </div>`;
}

function vistaResultado() {
  // Modo neumático: el resultado aparece en esta pantalla en cuanto el servidor lo tiene.
  const repetir = FOTOS.filter((f) => motivoRepetir("DI", f));
  const pendientes = FOTOS.filter((f) => capturas[`DI-${f}`]?.estado !== "ok");
  const tarjeta = tarjetaRueda("DI");
  const avisos = informeActual?.cliente?.neumaticos?.find((n) => n.posicion === "DI")?.avisos || [];
  return `
    <p class="paso">Resultado</p>
    <h1>${tarjeta ? "Estado del neumático" : "Analizando…"}</h1>
    <div id="zona-resultado">${tarjeta || `<div class="tarjeta cargando"><div class="spinner" role="progressbar" aria-label="Midiendo"></div><p>Midiendo el dibujo…</p></div>`}</div>
    ${avisos.length ? `<div class="tarjeta avisos"><h3>A tener en cuenta</h3><ul>${avisos.map((a) => `<li>${h(a)}</li>`).join("")}</ul></div>` : ""}
    ${repetir.length ? `<h2>${repetir.length === 1 ? "Repite esta foto" : `Repite estas ${repetir.length} fotos`}</h2>
      <ul class="repetir">${repetir.map((f) => `<li><button data-clave="DI-${f}">
        <b>${TEXTO_FOTO[f].titulo}</b><span>${h(motivoRepetir("DI", f))}</span></button></li>`).join("")}</ul>` : ""}
    ${pendientes.some((f) => capturas[`DI-${f}`]?.estado === "error") ? `<div class="aviso">Alguna foto no se ha podido subir. <button class="enlace" data-clave="DI-${pendientes[0]}">Reintentar</button></div>` : ""}
    <div class="acciones">
      <button class="boton" id="nueva">Revisar otro</button>
    </div>`;
}

function vistaInforme() {
  if (!informeActual) return `<p class="paso">Informe</p><h1>Generando informe…</h1>`;
  const inf = informeActual;
  const cli = inf.cliente;
  const total = estado.fin && estado.inicio ? (estado.fin - estado.inicio) / 1000 : null;
  return `
    <p class="paso">Informe${inf.matricula ? ` · ${h(inf.matricula)}` : ""}</p>
    <h1>Estado del vehículo</h1>
    ${total ? `<p class="nota">Revisión hecha en <b>${mmss(total)}</b>${total <= OBJETIVO_SEG.vehiculo ? ` ${ICONO.ok}` : ""}.</p>` : ""}
    ${inf.analizando ? `<div class="aviso">Aún se están analizando fotos; el informe se actualiza solo.</div>` : ""}
    ${cli?.recomendaciones?.length ? `<div class="tarjeta destacada"><h3>Recomendación</h3><ul>${cli.recomendaciones.map((r) => `<li>${h(r)}</li>`).join("")}</ul></div>` : ""}
    ${cli?.resumen ? `<p>${h(cli.resumen)}</p>` : ""}
    ${esquemaCoche(null)}
    <h2>Neumáticos</h2>
    ${inf.neumaticos.map((n) => tarjetaRueda(n.posicion) || `<div class="tarjeta"><h3>${NOMBRE_POS[n.posicion]} <span class="estado">Sin medida</span></h3></div>`).join("")}
    ${inf.completa ? "" : `<p class="nota">Falta: ${inf.faltan.map(h).join(", ")}</p>`}
    ${cli?.html ? `<details><summary>Informe completo para el cliente</summary><iframe class="informe-html" sandbox title="Informe para el cliente" srcdoc="${h(cli.html)}"></iframe></details>` : ""}
    <h2>Carrocería (vídeo 360°)</h2>
    <div class="tarjeta">${inf.video ? `<video src="${inf.video}" controls playsinline preload="metadata" style="width:100%;border-radius:10px"></video>` : "Sin vídeo"}
      <p class="nota">Detección de daños: próximamente (nivel 5).</p></div>
    <div class="acciones"><button class="boton" id="nueva">Nuevo vehículo</button></div>`;
}

// ---------------------------------------------------------------- pintar + eventos
const VISTAS = { inicio: vistaInicio, foto: vistaFoto, video: vistaVideo, resumen: vistaResumen, resultado: vistaResultado, informe: vistaInforme };

function pintar() {
  const p = pasos[estado.paso];
  if (p.tipo !== "foto") apagarCamara();
  // En las pantallas finales los problemas ya salen en la lista: fuera el aviso flotante.
  if (["resumen", "resultado", "informe"].includes(p.tipo)) document.getElementById("aviso-flotante").hidden = true;
  $app.innerHTML = VISTAS[p.tipo](p);
  const total = capturasDe().length;
  const hechas = capturasDe().filter((c) => capturas[clave(c)]).length;
  document.getElementById("progreso").hidden = p.tipo === "inicio";
  document.getElementById("progreso-barra").style.width = `${(hechas / total) * 100}%`;
  conectar(p);
  programarSondeo();
}

// Actualización por datos nuevos (subida, análisis) SIN rehacer la pantalla de cámara (no parpadea).
function refrescar() {
  const p = pasos[estado.paso];
  if (p.tipo === "inicio") return;
  if (p.tipo === "foto" && !marcando) {
    const zona = document.getElementById("zona-resultado");
    const anterior_ = estado.modo === "vehiculo" && p.foto === "flanco" ? ORDEN[ORDEN.indexOf(p.pos) - 1] : null;
    if (zona && anterior_) zona.innerHTML = tarjetaRueda(anterior_, { compacta: true });
    return;
  }
  if (p.tipo === "foto") return;
  pintar();
}

// El visor (3:4 SIEMPRE, la foto se recorta igual) ocupa el hueco real entre las instrucciones y los
// botones de abajo, sea cual sea el móvil: así nunca queda tapado.
function ajustarVisor() {
  const visor = document.querySelector(".visor");
  const acciones = document.querySelector(".acciones");
  if (!visor || !acciones) return;
  visor.style.width = "";
  const libre = acciones.getBoundingClientRect().top - visor.getBoundingClientRect().top - 8;
  const ancho = Math.max(180, Math.min(visor.parentElement.clientWidth, libre * ASPECTO));
  visor.style.width = `${Math.floor(ancho)}px`;
}
window.addEventListener("resize", ajustarVisor);

function pintarProgresoSubida(k) {
  const barra = document.querySelector(`[data-progreso="${k}"]`);
  if (barra) barra.style.width = `${Math.round(capturas[k].progreso * 100)}%`;
}

function conectar(p) {
  const on = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
  on("atras", anterior);
  on("modo-neumatico", () => empezar("neumatico"));
  on("modo-vehiculo", () => empezar("vehiculo"));
  on("continuar", () => irA(Math.min(pasoPendiente, pasos.length - 1)));
  on("nueva", nuevaRevision);
  on("ver-informe", verInforme);
  on("saltar-video", () => { estado.sinVideo = true; irAlFinal(); });
  on("linterna", alternarLinterna);

  // Cámara integrada: enganchar el vídeo y el disparador.
  const v = document.getElementById("visor-video");
  if (v) ajustarVisor();
  if (v && camara.stream) {
    v.srcObject = camara.stream;
    v.play().catch(() => {});
    on("disparar", async () => {
      const b = document.getElementById("disparar");
      if (b.disabled) return;
      b.disabled = true;
      const lienzo = congelarVisor();
      if (!lienzo) { b.disabled = false; return; }
      trasCaptura(p, jpegDeLienzo(lienzo), esBanda(p) ? { ...PLANTILLA } : null);
    });
  }

  // Cámara del sistema (sin HTTPS o sin permiso).
  const input = document.getElementById("captura");
  if (input) input.onchange = () => {
    const f = input.files && input.files[0];
    if (!f) return;
    if (p.tipo === "video") return trasCaptura(p, f, null);
    if (esBanda(p)) {
      capturas.marcar = { url: URL.createObjectURL(f), archivo: f };
      marcando = p;
      return pintar();
    }
    trasCaptura(p, f, null);
  };

  // Marcar la moneda con un toque.
  const img = document.getElementById("img-marcar");
  if (img) {
    const terminar = (moneda) => {
      const { archivo, url } = capturas.marcar;
      delete capturas.marcar;
      marcando = null;
      trasCaptura(p, archivo, moneda);
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    };
    img.onclick = (e) => {
      const r = img.getBoundingClientRect();
      const cx = (e.clientX - r.left) / r.width, cy = (e.clientY - r.top) / r.height;
      const punto = document.getElementById("punto");
      punto.style.left = `${cx * 100}%`; punto.style.top = `${cy * 100}%`; punto.hidden = false;
      // origen "toque": el nivel 3 prueba varios radios (el de un toque no se sabe); r es solo orientativo.
      setTimeout(() => terminar({ x: +cx.toFixed(4), y: +cy.toFixed(4), r: R_TOQUE, origen: "toque" }), 250);
    };
    on("sin-moneda", () => terminar(null));
    on("otra-foto", () => { delete capturas.marcar; marcando = null; pintar(); });
  }

  document.querySelectorAll("[data-clave]").forEach((b) => (b.onclick = () => {
    const k = b.dataset.clave;
    const paso = pasos[pasoDe(k)];
    if (capturas[k]?.estado === "error" && capturas[k].archivo) return subirConReintentos(paso, capturas[k].archivo, capturas[k].moneda);
    volverA = estado.paso;
    irA(pasoDe(k));
  }));

  // Encender la cámara al entrar en una foto (la primera vez repinta con el visor).
  if (p.tipo === "foto" && !camara.stream && !marcando && hayCamaraIntegrada()) {
    encenderCamara().then((ok) => { if (ok && pasos[estado.paso] === p) pintar(); });
  }
}

async function empezar(modo) {
  document.querySelectorAll(".opcion").forEach((b) => (b.disabled = true));
  try {
    const matricula = document.getElementById("matricula").value.trim();
    const insp = await api("/inspecciones", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ matricula, modo }),
    });
    for (const k of Object.keys(capturas)) delete capturas[k];
    servidor = insp; pasoPendiente = 0; informeActual = null; marcando = null;
    estado = { id: insp.id, modo, matricula: insp.matricula, inicio: Date.now(), fin: null, paso: 0 };
    pasos = construirPasos(modo);
    if (hayCamaraIntegrada()) await encenderCamara(); // pedir permiso con el toque del usuario
    irA(1);
  } catch (e) {
    alert("No hay conexión con el servidor: " + e.message);
    document.querySelectorAll(".opcion").forEach((b) => (b.disabled = false));
  }
}

async function verInforme() {
  estado.fin = estado.fin || Date.now();
  informeActual = null;
  irA(idx("informe"));
  try {
    informeActual = await api(`/inspecciones/${estado.id}/informe`);
    servidor = await api(`/inspecciones/${estado.id}`);
  } catch (e) { alert("No se ha podido generar el informe: " + e.message); return irA(idx("resumen")); }
  if (pasos[estado.paso].tipo === "informe") pintar();
}

function nuevaRevision() {
  for (const k of Object.keys(capturas)) delete capturas[k];
  informeActual = null; servidor = null; pasoPendiente = 0; marcando = null;
  estado = { id: null, modo: "vehiculo", matricula: "", inicio: null, fin: null, paso: 0 };
  pasos = construirPasos("vehiculo");
  localStorage.removeItem(CLAVE_LOCAL);
  pintar();
}

// Algunos Android recargan la página al volver de la cámara: recuperamos la revisión del servidor.
async function recuperar() {
  try {
    const guardado = JSON.parse(localStorage.getItem(CLAVE_LOCAL) || "null");
    if (!guardado?.id) return;
    const insp = await api(`/inspecciones/${guardado.id}`);
    estado = { modo: insp.modo || "vehiculo", ...guardado };
    pasos = construirPasos(estado.modo);
    servidor = insp;
    for (const [pos, porTipo] of Object.entries(insp.fotos)) {
      for (const [tipo, nombre] of Object.entries(porTipo)) {
        capturas[`${pos}-${tipo}`] = { estado: "ok", progreso: 1, url: `${API}/inspecciones/${insp.id}/archivos/${nombre}` };
      }
    }
    if (insp.video) capturas.video = { estado: "ok", progreso: 1, url: `${API}/inspecciones/${insp.id}/archivos/${insp.video}` };
    if (pasos[estado.paso]?.tipo === "informe") estado.paso = Math.max(1, idx("resumen"));
  } catch {
    localStorage.removeItem(CLAVE_LOCAL);
  }
}

// Cronómetro visible: objetivo < 3 min por vehículo (< 1 min por neumático).
setInterval(() => {
  const el = document.getElementById("crono");
  if (!estado.inicio) { el.hidden = true; return; }
  const seg = ((estado.fin || Date.now()) - estado.inicio) / 1000;
  el.hidden = false;
  el.textContent = mmss(seg);
  el.classList.toggle("tarde", seg > OBJETIVO_SEG[estado.modo]);
}, 500);

recuperar().then(() => {
  // Revisión reciente (p. ej. Android recargó al volver de la cámara): se sigue sin preguntar.
  const reciente = estado.inicio && !estado.fin && Date.now() - estado.inicio < 15 * 60 * 1000;
  if (estado.id && estado.paso > 0 && reciente) return pintar();
  pasoPendiente = estado.paso;
  estado.paso = 0;
  pintar();
});
