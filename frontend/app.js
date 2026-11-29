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
const OBJETIVO_SEG = { vehiculo: 180, neumatico: 60, carroceria: 90 };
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
  pdf: svg('<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>'),
  cubo: svg('<path d="M12 2l9 5v10l-9 5-9-5V7z"/><path d="M3 7l9 5 9-5M12 12v10"/>', "ico grande"),
};

// Plantilla de la banda (proporciones de la foto final; r respecto al ANCHO). Acordado con VISION.
const LINEA_GOMA = 0.6; // la línea "borde de la goma" va a y + 0.6·r (justo encima del borde de abajo)
// La moneda va un poco por encima del centro para que la línea de la goma quede JUSTO en el centro de la
// foto (eje de la cámara): así, con el nivel en verde, el rayo hacia el borde de la goma es rasante.
const PLANTILLA = { x: 0.5, y: +(0.5 - LINEA_GOMA * 0.125 * (3 / 4)).toFixed(5), r: 0.125 }; // = PistaMoneda (x, r: ancho; y: alto)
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
    titulo: `Testigo de desgaste · ranura ${ranura}`,
    corto: `dibujo ${ranura}`,
    // Texto definitivo de VISION (Geiss). Las 2 últimas líneas hablan de la plantilla:
    // sin cámara integrada no hay círculo ni línea, y se cambian por `sinPlantilla`.
    pasos: [
      `Busca en la ranura <b>${ranura}</b> un <b>testigo de desgaste</b>: un tope de goma dentro de la ranura (en el lateral lo señala un ▲ o «TWI»).`,
      "Foto <b>de cerca</b>, desde arriba en diagonal: que se vean la pared de la ranura y el testigo. El ángulo da igual.",
      "Después tocarás 3 puntos en la foto.",
    ],
  }])),
};

// ---------------------------------------------------------------- pasos según el modo
function construirPasos(modo) {
  if (modo === "carroceria") return [{ tipo: "inicio" }, { tipo: "video" }, { tipo: "danos" }]; // solo nivel 5
  if (modo === "neumatico") {
    return [{ tipo: "inicio" }, ...FOTOS.map((foto) => ({ tipo: "foto", pos: "DI", foto })), { tipo: "resultado" }];
  }
  return [
    { tipo: "inicio" },
    { tipo: "coche" }, // las 4 ruedas: se elige una, se hacen sus fotos y se vuelve aquí; abajo, el panel
    ...ORDEN.flatMap((pos) => FOTOS.map((foto) => ({ tipo: "foto", pos, foto }))),
    { tipo: "video" },
    { tipo: "danos" }, // nivel 5: ficha de daños del vídeo 360° (se abre desde el coche)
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
  if (esBanda(p)) { // testigo de desgaste: solo un recuadro orientativo
    return `<svg class="plantilla" viewBox="0 0 300 400" preserveAspectRatio="none" aria-hidden="true">
      <rect x="60" y="110" width="180" height="180" rx="14" class="aro"/>
      <text x="150" y="100" text-anchor="middle" class="etiqueta">testigo aquí, de cerca</text>
    </svg>`;
  }
  if (false) {
    const cx = PLANTILLA.x * 300, cy = PLANTILLA.y * 400, r = PLANTILLA.r * 300;
    const yl = cy + LINEA_GOMA * r;
    return `<svg class="plantilla" viewBox="0 0 300 400" preserveAspectRatio="none" aria-hidden="true">
      <circle cx="${cx}" cy="${cy}" r="${r}" class="aro"/>
      <line x1="20" x2="280" y1="${yl}" y2="${yl}" class="goma"/>
      <text x="150" y="${yl + 22}" text-anchor="middle" class="etiqueta">borde de la goma</text>
      <text x="150" y="${cy - r - 12}" text-anchor="middle" class="etiqueta">moneda aquí</text>
      ${conNivel(p) ? `<line id="horizonte" x1="0" x2="300" y1="200" y2="200" class="horizonte"/>` : ""}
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
    for (const [k, v] of Object.entries(campos)) {
      if (v == null) continue;
      if (Array.isArray(v) && Array.isArray(v[0])) v.forEach((x) => fd.append(k, ...x)); // varios archivos (ráfaga)
      else if (Array.isArray(v)) fd.append(k, ...v);
      else fd.append(k, v);
    }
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

async function subirConReintentos(paso, archivoOPromesa, moneda = null, extrasPromesas = null, marcas = null) {
  const k = clave(paso);
  if (capturas[k]?.url?.startsWith("blob:")) URL.revokeObjectURL(capturas[k].url);
  // Se registra YA (aunque el JPEG aún se esté codificando) para que el progreso y el resumen lo vean.
  const c = (capturas[k] = { estado: "subiendo", progreso: 0, archivo: null, moneda, marcas, url: null });
  informeActual = null; // cambia una foto: el informe (y sus avisos) se vuelve a pedir
  let archivo;
  try { archivo = await archivoOPromesa; } catch { if (capturas[k] === c) { c.estado = "error"; refrescar(); } return; }
  if (capturas[k] !== c) return;
  c.archivo = archivo;
  c.url = URL.createObjectURL(archivo);
  refrescar();
  const esVideo = paso.tipo === "video";
  const blob = esVideo ? archivo : await comprimir(archivo);
  const extras = extrasPromesas ? (await Promise.allSettled(extrasPromesas)).filter((x) => x.status === "fulfilled").map((x) => x.value) : [];
  const ruta = esVideo ? `/inspecciones/${estado.id}/video` : `/inspecciones/${estado.id}/neumaticos/${paso.pos}/${paso.foto}`;
  const campos = esVideo
    ? { video: [blob, archivo.name || "video360.mp4"] }
    : { foto: [blob, `${k}.jpg`], pista: moneda ? JSON.stringify(moneda) : null, extras: extras.length ? extras.map((e, i) => [e, `${k}_r${i}.jpg`]) : null,
        marcas: marcas ? JSON.stringify(marcas) : null };
  for (let intento = 1; intento <= 3; intento++) {
    try {
      const insp = await subir(ruta, campos, (p) => { c.progreso = p; pintarProgresoSubida(k); });
      if (capturas[k] !== c) return; // la han repetido mientras subía
      servidor = insp;
      c.estado = "ok"; c.progreso = 1; c.archivo = null;
      // El vídeo tarda en subir: si ya estamos en la ficha de daños (o el informe), se vuelve a pedir.
      if (informeActual && ["informe", "danos"].includes(pasos[estado.paso]?.tipo)) informeActual = { ...informeActual, analizando: true };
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
// Atrás con sentido según la pantalla (nunca deja atrapado): marcar → foto; foto → anterior o el coche;
// coche → inicio; informe/vídeo → coche. Lo usan el botón de la barra, los «←» y el atrás del navegador.
function atras() {
  if (marcando) {
    if (capturas.marcar?.url) URL.revokeObjectURL(capturas.marcar.url);
    delete capturas.marcar; marcando = null;
    const b = document.getElementById("disparar"); if (b) b.disabled = false;
    return pintar();
  }
  const p = pasos[estado.paso];
  volverA = null;
  if (!p || p.tipo === "inicio") return;
  if (estado.modo === "vehiculo") {
    if (p.tipo === "coche") return irA(0);
    if (p.tipo === "foto" && p.foto !== "flanco") return irA(estado.paso - 1);
    return irA(idx("coche"));
  }
  if (p.tipo === "resultado") return irA(idx("resultado") - 1);
  return irA(estado.paso - 1);
}
const anterior = atras;
// Atrás del navegador / del móvil: siempre hay una entrada de historial "propia" que lo recoge.
history.replaceState({ rodi: 1 }, "");
history.pushState({ rodi: 2 }, "");
window.addEventListener("popstate", () => { history.pushState({ rodi: 2 }, ""); atras(); });
document.getElementById("volver-barra")?.addEventListener("click", atras);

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
  if (estado.modo === "carroceria") return verDanos(); // directo a la ficha de daños
  return irA(idx("coche"));
  if (hayProblemas()) return irA(idx("resumen"));
  verInforme();
}

const nombreCaptura = (p) => (p.tipo === "video" ? "Vídeo" : `${nombrePos(p.pos)} · ${TEXTO_FOTO[p.foto].corto}`);

function trasCaptura(p, archivo, moneda, extras = null, marcas = null) {
  subirConReintentos(p, archivo, moneda, extras, marcas);
  vibrar(30);
  const alCoche = estado.modo === "vehiculo" && (p.foto === "banda_exterior" || p.tipo === "video");
  const destino = volverA ?? (alCoche ? idx("coche") : pasos.indexOf(p) + 1);
  volverA = null;
  const sig = pasos[destino];
  if (sig && !["foto", "video", "coche"].includes(sig.tipo)) { mostrarAviso(p, `${ICONO.ok} ${h(nombreCaptura(p))}`, false); return irAlFinal(); }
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
  const enInforme = ["informe", "danos"].includes(p.tipo);
  // Nivel 5: mientras se analiza el vídeo (entrada o salida) también se refresca, para que el botón
  // «Daños de carrocería» del coche pase de «analizando…» al número de daños sin tocar nada.
  const videoAnalizando = ["ficha_estado", "ficha_salida_estado"].some((c) => servidor?.[c] === "analizando");
  const pendiente = enInforme ? (!informeActual || informeActual.analizando) : analizandoAlgo() || videoAnalizando;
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

// ---------------------------------------------------------------- nivel 5: daños de carrocería
// Dónde va el punto de cada ZonaCoche (contratos.py) en el coche visto desde arriba, morro arriba.
// Izquierda/derecha DEL COCHE (sentado al volante) = izquierda/derecha del dibujo.
const PUNTO_ZONA = {
  paragolpes_del_izq: [42, 22], paragolpes_del_centro: [70, 18], paragolpes_del_der: [98, 22],
  paragolpes_tras_izq: [42, 206], paragolpes_tras_centro: [70, 210], paragolpes_tras_der: [98, 206],
  faro_izq: [36, 32], faro_der: [104, 32], piloto_izq: [36, 196], piloto_der: [104, 196],
  capo: [70, 40], parabrisas: [70, 62], techo: [70, 112], luneta: [70, 160], porton: [70, 186],
  aleta_del_izq: [28, 58], aleta_del_der: [112, 58], aleta_tras_izq: [28, 168], aleta_tras_der: [112, 168],
  puerta_del_izq: [28, 94], puerta_del_der: [112, 94], puerta_tras_izq: [28, 132], puerta_tras_der: [112, 132],
  estribo_izq: [22, 114], estribo_der: [118, 114], retrovisor_izq: [14, 70], retrovisor_der: [126, 70],
  rueda_del_izq: [22, 50], rueda_del_der: [118, 50], rueda_tras_izq: [22, 170], rueda_tras_der: [118, 170],
};
const NIVEL_SEG = { Alta: "alta", "Media-alta": "alta", Media: "media", "Media-baja": "baja", Baja: "baja" };
const urlArchivo = (nombre) => `${API}/inspecciones/${estado.id}/archivos/${encodeURIComponent(nombre)}`;
// Nombre de cada zona (igual que backend/nivel5_360/zonas.py · NOMBRE_ZONA), para añadir daños a mano.
const NOMBRE_ZONA = {
  paragolpes_del_izq: "Paragolpes delantero, esquina izquierda", paragolpes_del_centro: "Paragolpes delantero, centro",
  paragolpes_del_der: "Paragolpes delantero, esquina derecha", paragolpes_tras_izq: "Paragolpes trasero, esquina izquierda",
  paragolpes_tras_centro: "Paragolpes trasero, centro", paragolpes_tras_der: "Paragolpes trasero, esquina derecha",
  capo: "Capó", techo: "Techo", porton: "Portón trasero", parabrisas: "Parabrisas", luneta: "Luneta trasera",
  aleta_del_izq: "Aleta delantera izquierda", aleta_del_der: "Aleta delantera derecha",
  aleta_tras_izq: "Aleta trasera izquierda", aleta_tras_der: "Aleta trasera derecha",
  puerta_del_izq: "Puerta delantera izquierda", puerta_del_der: "Puerta delantera derecha",
  puerta_tras_izq: "Puerta trasera izquierda", puerta_tras_der: "Puerta trasera derecha",
  estribo_izq: "Estribo izquierdo", estribo_der: "Estribo derecho",
  retrovisor_izq: "Retrovisor izquierdo", retrovisor_der: "Retrovisor derecho",
  faro_izq: "Faro izquierdo", faro_der: "Faro derecho", piloto_izq: "Piloto trasero izquierdo", piloto_der: "Piloto trasero derecho",
  rueda_del_izq: "Rueda delantera izquierda", rueda_del_der: "Rueda delantera derecha",
  rueda_tras_izq: "Rueda trasera izquierda", rueda_tras_der: "Rueda trasera derecha",
};
let anadiendoDano = false; // formulario «añadir un daño» abierto
let videosEjemplo = []; // vídeos de RODI del servidor (data/videos-360): demo sin coche
let subidaSalida = null; // { progreso } o { error } mientras se sube el vídeo de salida

// Daños de ENTRADA tras la revisión del recepcionista: los de la IA (con su marca) + los añadidos a mano.
function danosEntrada(inf) {
  const ia = inf.ficha?.desperfectos || [];
  const base = ia.reduce((m, d) => Math.max(m, d.num), 0);
  return [
    ...ia.map((d) => ({ ...d, origen: "ia", rev: inf.revision_danos?.[d.num] || null })),
    ...(inf.danos_manuales || []).map((d, i) => ({ ...d, num: base + i + 1, origen: "manual", indice: i + 1, rev: "confirmado" })),
  ];
}
const claseEntrada = (d) => (d.rev === "confirmado" ? "s-alta" : `s-${NIVEL_SEG[d.seguridad]}`);
// «Posible» = seguridad Baja / Media-baja: la marca no está clara. No cuenta como daño (ni en el dibujo, ni
// en el PDF) hasta que el recepcionista lo confirma; se enseña aparte para que lo mire a simple vista.
const SEG_POSIBLE = new Set(["Baja", "Media-baja"]);
const esPosible = (d) => d.origen !== "manual" && SEG_POSIBLE.has(d.seguridad) && d.rev !== "confirmado";

function esquemaDanos(danos, { prefijo, clase, leyenda }) {
  const usados = {};
  const puntos = danos.map((d) => {
    const base = PUNTO_ZONA[d.zona_id];
    if (!base) return "";
    const k = (usados[d.zona_id] = (usados[d.zona_id] || 0) + 1) - 1; // varios daños en la misma zona
    const x = base[0] + (k % 2 ? 9 : 0), y = base[1] + Math.floor((k + 1) / 2) * 9 * (base[1] > 110 ? -1 : 1);
    return `<g class="punto-dano ${clase(d)}" data-dano="${prefijo}${d.num}" tabindex="0" role="button" aria-label="Daño ${d.num}: ${h(d.zona)}">
      <circle cx="${x}" cy="${y}" r="7.5"/><text x="${x}" y="${y + 3.2}" text-anchor="middle">${d.num}</text></g>`;
  }).join("");
  const sinZona = danos.filter((d) => !PUNTO_ZONA[d.zona_id]).length;
  return `<div class="esquema-danos">
    <svg id="esquema-${prefijo}" viewBox="0 0 140 220" role="img" aria-label="Coche visto desde arriba con los daños numerados">
      <text x="70" y="9" text-anchor="middle" font-size="8" fill="#636368">DELANTE</text>
      ${[[12, 30], [108, 30], [12, 150], [108, 150]].map(([x, y]) => `<rect x="${x}" y="${y}" width="20" height="40" rx="5" fill="#36373A"/>`).join("")}
      <rect x="26" y="14" width="88" height="198" rx="28" fill="#fff" stroke="#8E8E93" stroke-width="2"/>
      <path d="M38 50 Q70 40 102 50 L98 76 Q70 70 42 76 Z" fill="#dfe6f0"/>
      <rect x="40" y="82" width="60" height="64" rx="10" fill="#f0f0f2"/>
      <path d="M42 150 Q70 156 98 150 L100 170 Q70 178 40 170 Z" fill="#dfe6f0"/>
      <rect x="10" y="66" width="10" height="7" rx="2" fill="#8E8E93"/><rect x="120" y="66" width="10" height="7" rx="2" fill="#8E8E93"/>
      <text x="14" y="217" text-anchor="middle" font-size="7" font-weight="700" fill="#636368">IZQ.</text>
      <text x="126" y="217" text-anchor="middle" font-size="7" font-weight="700" fill="#636368">DCHA.</text>
      ${puntos}
    </svg>
    <ul class="leyenda-seg">${leyenda.map(([c, t]) => `<li><i class="${c}"></i>${t}</li>`).join("")}
      <li class="nota-lado">Izq./dcha. del coche, como sentado al volante</li></ul>
    ${sinZona ? `<p class="nota">${sinZona} sin zona en el dibujo: mira la lista.</p>` : ""}
  </div>`;
}

function motivoNivel5(error) {
  if (/api[_ ]?key|clave|credential|authentication|GEMINI/i.test(error)) return "Falta la clave de Gemini en el servidor (GEMINI_API_KEY en el archivo .env).";
  if (/cuota|429|quota/i.test(error)) return "Se ha gastado la cuota gratuita de hoy del servicio que analiza el vídeo.";
  if (/saturad|503|504|tiempo|timeout|tarda/i.test(error)) return "El servicio que analiza el vídeo está saturado ahora mismo: prueba otra vez en un minuto.";
  if (/connect|network|red\b|resolve/i.test(error)) return "No hay conexión con el servicio que analiza el vídeo.";
  if (/no se puede leer el vídeo/i.test(error)) return "El vídeo no se puede leer: grábalo otra vez.";
  return "No se ha podido analizar el vídeo.";
}

// Una fila de la lista de daños (entrada o salida). `extra`: botones de revisión o marca de la comparación.
function filaDano(d, { prefijo, clase, video, extra = "", etiqueta = null }) {
  return `<li class="dano ${d.rev === "descartado" ? "descartado" : ""}" data-dano="${prefijo}${d.num}">
    <span class="num ${clase(d)}">${d.num}</span>
    <div class="dano-texto">
      <b>${h(d.zona)}</b>
      <span>${h(d.descripcion)}</span>
      <span class="dano-meta">${etiqueta ?? `<span class="seg s-${NIVEL_SEG[d.seguridad]}">${h(d.seguridad)}</span>`}
      ${(d.tiempos || []).map(([a, b]) => `<button type="button" class="ver-tiempo" data-video="${video}" data-t="${a}">▶ ${mmss(a)}${b > a ? `–${mmss(b)}` : ""}</button>`).join("")}</span>
      ${extra}
    </div>
    ${d.fotograma ? `<img class="foto-dano" src="${urlArchivo(d.fotograma)}" alt="Foto del daño ${d.num}" loading="lazy">` : ""}
  </li>`;
}

function botonesRevision(d) {
  if (d.origen === "manual") {
    return `<span class="revision"><button type="button" class="rev-btn quitar-manual" data-indice="${d.indice}">✕ Quitar</button></span>`;
  }
  const b = (est, txt) => `<button type="button" class="rev-btn ${d.rev === est ? "activo " + est : ""}" data-num="${d.num}"
    data-estado="${d.rev === est ? "pendiente" : est}" aria-pressed="${d.rev === est}">${txt}</button>`;
  return `<span class="revision">${b("confirmado", "✓ Confirmar")}${b("descartado", "✕ No es daño")}</span>`;
}

function formularioDano() {
  if (!anadiendoDano) return `<button type="button" class="boton secundario anadir-dano" id="abrir-anadir">+ Añadir un daño que falte</button>`;
  return `<form class="form-dano" id="form-dano">
    <p class="nota">Toca en el dibujo del coche dónde está, o elige la zona:</p>
    <select id="zona-dano" required>${Object.entries(NOMBRE_ZONA).map(([v, t]) => `<option value="${v}">${t}</option>`).join("")}</select>
    <input id="desc-dano" required maxlength="200" placeholder="Qué se ve (p. ej. rayada larga)" autocomplete="off">
    <div class="form-botones"><button type="button" class="boton secundario" id="cancelar-anadir">Cancelar</button>
      <button class="boton" type="submit">Añadir</button></div>
  </form>`;
}

function seccionCarroceria(inf) {
  if (!inf.video) {
    const c = capturas.video; // el vídeo pesa: puede seguir subiendo cuando ya estamos aquí
    if (c?.estado === "subiendo") {
      return `<div class="tarjeta carroceria"><p><b>Subiendo el vídeo…</b></p>
        <div class="subiendo"><div data-progreso="video" style="width:${Math.round((c.progreso || 0) * 100)}%"></div></div>
        <p class="nota">Después se buscan los daños (1-2 minutos).</p></div>`;
    }
    if (c?.estado === "ok") {
      return `<div class="tarjeta carroceria"><div class="analizando-video"><div class="spinner" role="progressbar" aria-label="Empezando"></div>
        <p><b>Vídeo subido</b><br><small>Empezando a buscar daños…</small></p></div></div>`;
    }
    if (c?.estado === "error") {
      return `<div class="tarjeta carroceria"><div class="aviso">${ICONO.aviso} No se ha podido subir el vídeo.
        <button class="boton secundario" data-clave="video" style="margin-top:8px;width:100%">Reintentar</button></div></div>`;
    }
    return `<div class="tarjeta">Sin vídeo</div>`;
  }
  const ficha = inf.ficha;
  const video = `<video id="video-360" src="${inf.video}" controls playsinline preload="metadata"></video>`;
  if (inf.ficha_atascada) {
    return `<div class="tarjeta carroceria">${video}
      <div class="aviso">${ICONO.aviso} El análisis no ha terminado (la IA no ha respondido a tiempo o el servidor se reinició).
        <button class="boton" id="reanalizar" style="margin-top:8px;width:100%">Volver a analizar</button></div></div>`;
  }
  if (inf.ficha_estado === "analizando" || (!ficha && inf.ficha_estado !== "listo")) {
    const inicio = inf.inicio_video?.entrada ? Date.parse(inf.inicio_video.entrada) : null;
    return `<div class="tarjeta carroceria">${video}
      <div class="analizando-video"><div class="spinner" role="progressbar" aria-label="Analizando"></div>
      <p><b>La IA está viendo el vídeo…</b> <span class="tiempo-ia" data-desde="${inicio || ""}">${inicio ? mmss((Date.now() - inicio) / 1000) : ""}</span><br>
      <small>${inf.avisos_n5?.entrada ? h(inf.avisos_n5.entrada) : "Suele tardar 1-3 minutos (Gemini ve el vídeo entero). Puedes ir enseñando los neumáticos."}</small></p></div></div>`;
  }
  if (!ficha || ficha.errores?.length) {
    const err = ficha?.errores?.[0] || "";
    return `<div class="tarjeta carroceria">${video}
      <div class="aviso">${ICONO.aviso} ${h(motivoNivel5(err))}
        <button class="boton secundario" id="reanalizar" style="margin-top:8px;width:100%">Volver a analizar</button></div>
      ${err ? `<details><summary>Detalle técnico</summary><p class="nota">${h(err)}</p></details>` : ""}</div>`;
  }
  const todos = danosEntrada(inf);
  const posibles = todos.filter((d) => esPosible(d) && d.rev !== "descartado");
  const danos = todos.filter((d) => !esPosible(d));
  const vigentes = danos.filter((d) => d.rev !== "descartado");
  const n = vigentes.length;
  const pendientes = danos.filter((d) => d.origen === "ia" && !d.rev).length;
  const coche = [ficha.vehiculo, ficha.matricula].filter(Boolean).map(h).join(" · ");
  return `<div class="tarjeta carroceria">
    ${coche ? `<p class="nota">${coche}</p>` : ""}
    <p class="total-danos ${n ? "" : "limpio"}">${n ? `<b>${n}</b> ${n === 1 ? "daño" : "daños"} en la ficha` : `${ICONO.ok} Sin daños claros en el vídeo`}</p>
    ${pendientes ? `<p class="nota revisa">Revisa con el cliente: confirma o descarta los ${pendientes} que ha propuesto la app.</p>` : danos.length ? `<p class="nota">${ICONO.ok} Ficha revisada.</p>` : ""}
    ${esquemaDanos(vigentes, { prefijo: "e", clase: claseEntrada, leyenda: [["s-alta", "Confirmado / seguro"], ["s-media", "Probable"], ["s-baja", "Dudoso"]] })}
    ${video}
    ${danos.length ? `<ol class="danos">${danos.map((d) => filaDano(d, {
      prefijo: "e", clase: claseEntrada, video: "video-360", extra: botonesRevision(d),
      etiqueta: d.origen === "manual" ? `<span class="seg manual">Añadido a mano</span>` : null,
    })).join("")}</ol>` : ""}
    ${posibles.length ? `<details class="posibles"><summary>${posibles.length} ${posibles.length === 1 ? "marca poco clara" : "marcas poco claras"} sin confirmar
        <small>(no cuentan como daños: míralas a simple vista y confírmalas solo si lo son)</small></summary>
      <ol class="danos">${posibles.map((d) => filaDano(d, { prefijo: "e", clase: claseEntrada, video: "video-360", extra: botonesRevision(d) })).join("")}</ol>
    </details>` : ""}
    ${formularioDano()}
    <a class="enlace txt-ficha" href="${API}/inspecciones/${encodeURIComponent(estado.id)}/ficha.txt" download>Descargar la ficha en formato RODI (.txt)</a>
    ${ficha.notas?.length ? `<details><summary>Notas del análisis</summary><ul class="nota">${ficha.notas.map((x) => `<li>${h(x)}</li>`).join("")}</ul></details>` : ""}
  </div>
  ${seccionSalida(inf)}`;
}

// Extra del nivel 5: vídeo a la SALIDA del taller y qué daños son nuevos.
const ESTADO_COMP = { nuevo: ["s-alta", "Nuevo"], revisar: ["s-media", "Revisar"], ya_estaba: ["s-baja", "Ya estaba"] };

function seccionSalida(inf) {
  const cab = `<h2>Salida del taller <small class="extra">extra</small></h2>`;
  if (!inf.video_salida) {
    if (subidaSalida?.error) {
      return `${cab}<div class="tarjeta"><div class="aviso">${ICONO.aviso} No se ha podido subir el vídeo de salida: ${h(subidaSalida.error)}</div>${botonesSalida()}</div>`;
    }
    if (subidaSalida) {
      return `${cab}<div class="tarjeta"><p><b>Subiendo el vídeo de salida…</b></p>
        <div class="subiendo"><div id="progreso-salida" style="width:${Math.round((subidaSalida.progreso || 0) * 100)}%"></div></div></div>`;
    }
    return `${cab}<div class="tarjeta"><p>Al devolver el coche, graba otra vuelta igual: la app marca qué daños son <b>nuevos</b>
      y cuáles ya estaban a la entrada («¿esta rayada ya estaba?»).</p>${botonesSalida()}</div>`;
  }
  const ficha = inf.ficha_salida;
  const video = `<video id="video-salida" src="${inf.video_salida}" controls playsinline preload="metadata"></video>`;
  if (inf.ficha_salida_estado === "analizando" || !ficha) {
    return `${cab}<div class="tarjeta carroceria">${video}<div class="analizando-video"><div class="spinner" role="progressbar" aria-label="Analizando"></div>
      <p><b>Comparando con la entrada…</b><br><small>${inf.avisos_n5?.salida ? h(inf.avisos_n5.salida) : "Suele tardar 1-2 minutos."}</small></p></div></div>`;
  }
  if (ficha.errores?.length) {
    return `${cab}<div class="tarjeta carroceria">${video}<div class="aviso">${ICONO.aviso} ${h(motivoNivel5(ficha.errores[0]))}
      <button class="boton secundario" id="reanalizar-salida" style="margin-top:8px;width:100%">Volver a analizar</button></div></div>`;
  }
  const comp = Object.fromEntries((inf.comparacion || []).map((c) => [c.num_salida, c]));
  const clase = (d) => ESTADO_COMP[comp[d.num]?.estado || "nuevo"][0];
  const claros = ficha.desperfectos.filter((d) => !SEG_POSIBLE.has(d.seguridad));
  const pocoClaros = ficha.desperfectos.length - claros.length;
  const nuevos = claros.filter((d) => comp[d.num]?.estado === "nuevo").length;
  const revisar = claros.filter((d) => comp[d.num]?.estado === "revisar").length;
  return `${cab}<div class="tarjeta carroceria">
    <p class="total-danos ${nuevos ? "" : "limpio"}">${nuevos ? `<b>${nuevos}</b> ${nuevos === 1 ? "daño nuevo" : "daños nuevos"} respecto a la entrada`
      : `${ICONO.ok} Ningún daño nuevo respecto a la entrada`}</p>
    ${revisar ? `<p class="nota revisa">${revisar} en una zona donde ya había algo: compruébalo a simple vista.</p>` : ""}
    ${pocoClaros ? `<p class="nota">${pocoClaros} ${pocoClaros === 1 ? "marca poco clara no se compara" : "marcas poco claras no se comparan"}.</p>` : ""}
    ${claros.length ? esquemaDanos(claros, { prefijo: "s", clase, leyenda: Object.values(ESTADO_COMP) }) : ""}
    ${video}
    ${claros.length ? `<ol class="danos">${claros.map((d) => {
      const c = comp[d.num];
      const [cl, texto] = ESTADO_COMP[c?.estado || "nuevo"];
      return filaDano(d, { prefijo: "s", clase, video: "video-salida",
        etiqueta: `<span class="seg ${cl}">${texto}${c?.num_entrada ? ` (entrada nº ${c.num_entrada})` : ""}</span>` });
    }).join("")}</ol>` : ""}
    <label class="enlace galeria">¿Otro vídeo de salida? <u>Elegir otro</u><input type="file" id="captura-salida-galeria" accept="video/*"></label>
  </div>`;
}

const botonesSalida = () => `<div class="botones-salida">
  <label class="boton">${ICONO.video} Grabar salida<input type="file" id="captura-salida" accept="video/*" capture="environment"></label>
  <label class="boton secundario">Elegir vídeo<input type="file" id="captura-salida-galeria" accept="video/*"></label></div>
  ${videosEjemplo.length ? `<p class="nota">O un vídeo de ejemplo:</p>${chipsEjemplo(true)}` : ""}`;

// Botones con los vídeos de ejemplo (borde amarillo = ya analizado: sale al instante y sin gastar cuota).
const chipsEjemplo = (salida = false) => `<div class="chips-ejemplo">${videosEjemplo.map((v) =>
  `<button type="button" class="chip-ejemplo${v.analizado ? " analizado" : ""}" data-ejemplo="${h(v.nombre)}" data-salida="${salida ? 1 : 0}">${h(v.nombre)}</button>`).join("")}</div>`;

async function usarEjemplo(nombre, salida) {
  document.querySelectorAll(".chip-ejemplo").forEach((b) => (b.disabled = true));
  try {
    servidor = await api(`/inspecciones/${estado.id}/video-ejemplo`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ nombre, salida }) });
  } catch (e) {
    alert("No se ha podido usar el vídeo de ejemplo: " + e.message);
    return pintar();
  }
  if (salida) {
    informeActual = await api(`/inspecciones/${estado.id}/informe`).catch(() => informeActual);
    return pintar();
  }
  capturas.video = { estado: "ok", progreso: 1, url: null };
  informeActual = null;
  irAlFinal();
}

async function subirSalida(archivo) {
  subidaSalida = { progreso: 0 };
  pintar();
  try {
    servidor = await subir(`/inspecciones/${estado.id}/video-salida`, { video: [archivo, archivo.name || "salida.mp4"] }, (p) => {
      subidaSalida.progreso = p;
      const barra = document.getElementById("progreso-salida");
      if (barra) barra.style.width = `${Math.round(p * 100)}%`;
    });
    subidaSalida = null;
    informeActual = await api(`/inspecciones/${estado.id}/informe`);
  } catch (e) {
    subidaSalida = { error: e.message };
  }
  pintar();
}

// Cambios del recepcionista en la ficha: se guardan y se vuelve a pedir el informe (la comparación depende de ellos).
async function cambiarFicha(ruta, opciones) {
  try {
    servidor = await api(ruta, { headers: { "Content-Type": "application/json" }, ...opciones });
    informeActual = await api(`/inspecciones/${estado.id}/informe`);
    pintar();
  } catch (e) { alert("No se ha podido guardar el cambio: " + e.message); }
}

function elegirDano(clave, { saltar = false } = {}) {
  document.querySelectorAll("[data-dano]").forEach((el) => el.classList.toggle("elegido", el.dataset.dano === String(clave)));
  const item = document.querySelector(`.dano[data-dano="${clave}"]`);
  if (saltar) {
    const b = item?.querySelector(".ver-tiempo");
    if (b) verEnVideo(+b.dataset.t, b.dataset.video);
  }
  item?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  vibrar(15);
}

function verEnVideo(t, id = "video-360") {
  const v = document.getElementById(id);
  if (!v) return;
  v.currentTime = Math.max(0, t - 0.5); // medio segundo antes, para verlo llegar
  v.play().catch(() => {});
  v.scrollIntoView({ behavior: "smooth", block: "center" });
}

// Zona más cercana a un toque en el dibujo del coche (para añadir un daño a mano).
function zonaEnDibujo(svg, evento) {
  const p = svg.createSVGPoint();
  p.x = evento.clientX; p.y = evento.clientY;
  const q = p.matrixTransform(svg.getScreenCTM().inverse());
  let mejor = null, dist = Infinity;
  for (const [zona, [x, y]] of Object.entries(PUNTO_ZONA)) {
    const d = (x - q.x) ** 2 + (y - q.y) ** 2;
    if (d < dist) { dist = d; mejor = zona; }
  }
  return mejor;
}

// Pantalla «Daños de carrocería»: la ficha del nivel 5 (en el modo vehículo se abre desde el coche).
const botonFichaPdf = (inf) => (inf.analizando || !inf.ficha || inf.ficha.errores?.length ? "" :
  `<a class="boton boton-pdf" href="ficha.html?id=${encodeURIComponent(estado.id)}&imprimir=1" target="_blank" rel="noopener">${ICONO.pdf} Ficha PDF</a>`);

function textoBotonDanos() {
  const f = servidor?.ficha;
  if (servidor?.ficha_estado === "analizando" || (capturas.video && capturas.video.estado !== "ok")) return "Daños: analizando…";
  if (!f || f.errores?.length) return "Daños de carrocería";
  const n = (f.desperfectos || []).filter((d) => !["Baja", "Media-baja"].includes(d.seguridad)).length;
  return `Daños de carrocería (${n})`;
}

function vistaDanos() {
  if (!informeActual) return `<p class="paso">Carrocería</p><h1>Cargando la ficha…</h1>`;
  const inf = informeActual;
  return `
    <p class="paso">Ficha de entrada${inf.matricula ? ` · ${h(inf.matricula)}` : ""}</p>
    <h1>Daños de carrocería</h1>
    ${seccionCarroceria(inf)}
    <div class="acciones">
      ${estado.modo === "vehiculo" ? `<button class="boton secundario" id="volver-coche">← Coche</button>` : `<button class="boton secundario" id="nueva">Otro vehículo</button>`}
      ${botonFichaPdf(inf)}
    </div>`;
}

async function verDanos() {
  estado.fin = estado.fin || Date.now();
  informeActual = null;
  irA(idx("danos"));
  try {
    informeActual = await api(`/inspecciones/${estado.id}/informe`);
  } catch (e) { alert("No se ha podido cargar la ficha de daños: " + e.message); return; }
  if (pasos[estado.paso].tipo === "danos") pintar();
}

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
  const num = (v) => String(v.toFixed(1)).replace(".", ",");
  const colorMm = (v) => (v < 3 ? "error" : v <= 4 ? "ambar" : "ok"); // mismo semáforo que el servidor
  const dato = (etq, val) => `<div class="rc-dato"><span>${etq}</span><b>${val}</b></div>`;
  const ficha = cod?.valido
    ? `<div class="rc-ficha"><div class="rc-ficha-tit">${h(cod.texto_original)}</div><div class="rc-datos">
        ${dato("Anchura", `${cod.anchura_mm} mm`)}${dato("Perfil", `${cod.perfil_pct} %`)}${dato("Llanta", `${String(cod.llanta_pulgadas).replace(".", ",")}"`)}
        ${cod.carga_max_kg ? dato("Carga", `${String(cod.carga_max_kg).replace(".", ",")} kg`) : ""}
        ${cod.velocidad_max_kmh ? dato("Velocidad", `${cod.velocidad_max_kmh} km/h`) : ""}
        ${dato("Fabricación", cod.dot ? `${cod.dot.semana}/${cod.dot.anio} · ${String(cod.dot.antiguedad_anios).replace(".", ",")} años` : "No visible")}
      </div></div>`
    : a.flanco?.texto_detectado ? `<div class="rc-ficha"><div class="rc-ficha-tit tenue">Lectura dudosa: ${h(a.flanco.texto_detectado)}</div></div>`
    : a.flanco_estado === "analizando" ? `<div class="rc-ficha"><div class="rc-ficha-tit tenue">Leyendo el flanco…</div></div>` : "";
  const zonas = [["Interior", d?.interior_mm], ["Centro", d?.centro_mm], ["Exterior", d?.exterior_mm]];
  const barras = zonas.some(([, v]) => v != null) ? `<div class="rc-zonas">${zonas.map(([n, v]) => `
      <div class="rc-zona"><div class="rc-col"><div class="rc-barra ${v != null ? colorMm(v) : ""}" style="height:${v != null ? Math.max(6, Math.min(100, (v / 8) * 100)) : 0}%"></div></div>
      <b>${v != null ? num(v) : "—"}</b><span>${n}</span></div>`).join("")}</div>` : "";
  const marcador = d?.minimo_mm != null ? Math.max(0, Math.min(100, (d.minimo_mm / 8) * 100)) : null;
  return `<div class="rc ${estado_ ? `rc-${COLOR_ESTADO[estado_]}` : ""}">
    <div class="rc-cab"><span class="rc-pos">${h(nombrePos(pos))}</span>${sem}</div>
    ${d?.minimo_mm != null ? `<div class="rc-cuerpo">
      <div class="rc-mm"><span class="rc-num">${num(d.minimo_mm)}</span><span class="rc-ud">mm</span><small>profundidad mínima</small></div>
      ${barras}</div>
      <div class="rc-escala"><i class="e-il"></i><i class="e-ca"></i><i class="e-pl"></i><i class="e-ok"></i><em style="left:${marcador}%"></em></div>
      <div class="rc-escala-txt"><span>0</span><span>1,6</span><span>3</span><span>4</span><span>8 mm</span></div>
      <p class="rc-consejo">${CONSEJO_ESTADO[estado_] || ""}</p>` : analizando ? `<div class="rc-cargando"><div class="spinner"></div>Midiendo el dibujo…</div>` : ""}
    ${ficha}
  </div>`;
}

// ---------------------------------------------------------------- vistas
function vistaInicio() {
  return `
    <div class="hero"><p class="paso">Revisión de entrada</p>
      <h1 class="titular">Rodi Vision</h1>
      <p>Neumáticos y carrocería analizados con la cámara del móvil: profundidad, ficha del neumático, daños e informe para el cliente.</p></div>
    <h2>¿Qué vas a revisar?</h2>
    <button class="opcion" id="modo-vehiculo"><span><b>El vehículo completo</b><br><small>Coche con las 4 ruedas: 4 fotos por rueda + vídeo opcional · unos 2-3 minutos</small></span>
    </button>
    <button class="opcion" id="modo-carroceria"><span><b>Solo la carrocería</b><br><small>Vídeo dando la vuelta al coche (o uno de ejemplo) → ficha de daños · 1 minuto</small></span>
    </button>
    <button class="opcion" id="modo-neumatico"><span><b>Un neumático</b><br><small>1 foto de las letras + 3 de la banda (testigo de desgaste) · menos de 1 minuto</small></span>
    </button>
    <a class="opcion" id="ver-3d" href="visor3d.html"><span><b>Extra: la rueda en 3D</b><br><small>Además de la revisión: escaneo con Scaniverse para girar la rueda y ver las ranuras</small></span>
    </a>
    <label class="campo">Matrícula <small>(opcional)</small>
      <input id="matricula" autocomplete="off" maxlength="12" placeholder="1234 ABC" value="">
    </label>
`;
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

// ---------------------------------------------------------------- nivel de ángulo (frontend/nivel.js)
// Solo en las fotos de banda con la cámara integrada y si el móvil da la inclinación.
const USAR_NIVEL = false; // método de la moneda + nivel: desactivado (ahora se mide con el testigo de desgaste)
const usaNivel = (p) => USAR_NIVEL && esBanda(p) && !!camara.stream && Nivel.hay() && !Nivel.saltado(clave(p));
const conNivel = (p) => usaNivel(p) && Nivel.calibrado(clave(p));
// La foto la decide SIEMPRE el usuario (el disparador solo funciona con el ángulo en verde). Al tocarlo se
// guardan unos fotogramas durante RAFAGA_MS, solo los que siguen con el ángulo bueno: el servidor mide
// cada uno y se queda con la mediana (un fotograma movido no estropea la medida).
const RAFAGA_N = 5, RAFAGA_MS = 900;
let rafaga = null; // { paso, fin, fotos: [{ lienzo, eps }], ultimo } mientras dura la ráfaga

function vistaCalibrar(p) {
  const ranura = RANURA[p.foto];
  return `${cabeceraFoto(p)}
    <div class="calibrar">
      <svg viewBox="0 0 200 90" aria-hidden="true"><rect x="10" y="52" width="180" height="30" rx="6" fill="#3a3a3e"/>
        <rect x="96" y="52" width="8" height="14" fill="#1f1f22"/><rect x="40" y="38" width="120" height="12" rx="4" fill="#F6D000"/>
        <text x="100" y="30" text-anchor="middle" font-size="12" fill="currentColor">móvil plano sobre la banda</text></svg>
    </div>
    <ol class="instrucciones">
      <li>Neumático <b>de pie</b> (como en el coche, no tumbado). La moneda va en la <b>parte de arriba</b>.</li>
      <li>Apoya el móvil <b>plano encima</b> de la banda (pantalla hacia arriba), a lo largo de la ranura <b>${ranura}</b>, justo donde va la moneda (sácala si ya está).</li>
      <li>Sin moverlo, toca <b>Listo</b>. Así la app sabe cómo está la banda y luego te dirá el ángulo exacto para la foto.</li>
    </ol>
    <p id="calibrar-error" class="aviso" hidden></p>
    <div class="acciones">
      <button class="boton secundario" id="atras" aria-label="Paso anterior">←</button>
      <button class="boton secundario" id="sin-nivel">Sin nivel</button>
      <button class="boton" id="calibrar">Listo, está apoyado</button>
    </div>`;
}

function pintarNivel(p) {
  const badge = document.getElementById("nivel-estado");
  if (!badge || pasos[estado.paso] !== p) return false;
  const l = Nivel.lectura(clave(p));
  const linea = document.getElementById("horizonte");
  const boton = document.getElementById("disparar");
  if (!l) { badge.textContent = "Esperando el sensor…"; badge.className = "nivel-estado"; return true; }
  if (linea) { linea.setAttribute("y1", l.yHorizonte); linea.setAttribute("y2", l.yHorizonte); linea.classList.toggle("ok", l.ok); }
  const grados = `${Math.abs(l.eps).toFixed(1).replace(".", ",")}°`;
  badge.className = `nivel-estado ${l.ok ? "ok" : "mal"}`;
  badge.textContent = Math.abs(l.eps) > 25 ? "Mira la moneda de frente, con el móvil a la altura de la goma (o vuelve a calibrar ⟲)"
    : l.girado ? "Gira el móvil: la goma tiene que verse horizontal"
    : l.ok ? `✓ Ángulo correcto (${grados})`
    : l.yHorizonte < 200 ? `↑ Apunta un poco más arriba (${grados})` : `↓ Apunta un poco más abajo (${grados})`;
  if (boton) boton.classList.toggle("listo", l.ok);
  if (rafaga?.paso === p) { // ráfaga en marcha (el usuario ha tocado el disparador)
    const ahora = performance.now();
    badge.textContent = `¡Quieto! ${rafaga.fotos.length}/${RAFAGA_N}`;
    badge.className = "nivel-estado ok";
    if (l.ok && ahora - rafaga.ultimo > RAFAGA_MS / RAFAGA_N) {
      const lienzo = congelarVisor();
      if (lienzo) { rafaga.fotos.push({ lienzo, eps: l.eps }); rafaga.ultimo = ahora; }
    }
    if (rafaga.fotos.length >= RAFAGA_N || ahora > rafaga.fin) { enviarRafaga(p); return false; }
  }
  return true;
}

function enviarRafaga(p) {
  const r = rafaga;
  rafaga = null;
  if (!r || !r.fotos.length) { // se ha movido durante toda la ráfaga
    const b = document.getElementById("disparar");
    if (b) b.disabled = false;
    vibrar([30, 40, 30]);
    return;
  }
  const b = document.getElementById("disparar");
  if (b) b.disabled = true;
  // La principal = la de ángulo más cercano a 0; el resto van como extras.
  const orden = [...r.fotos].sort((a, c) => Math.abs(a.eps) - Math.abs(c.eps));
  const pista = { ...PLANTILLA, angulo: +orden[0].eps.toFixed(1) };
  vibrar([60, 40, 60]);
  trasCaptura(p, jpegDeLienzo(orden[0].lienzo), pista, orden.slice(1).map((f) => jpegDeLienzo(f.lienzo)));
}

function bucleNivel(p) {
  if (pintarNivel(p)) requestAnimationFrame(() => bucleNivel(p));
}

function disparar(p, angulo = null) {
  const b = document.getElementById("disparar");
  if (!b || b.disabled) return;
  b.disabled = true;
  const lienzo = congelarVisor();
  if (!lienzo) { b.disabled = false; return; }
  if (esBanda(p)) { // testigo: primero se marcan los 3 puntos
    return jpegDeLienzo(lienzo).then((f) => irAMarcar(p, f)).catch(() => { b.disabled = false; });
  }
  trasCaptura(p, jpegDeLienzo(lienzo), null);
}

// ---------------------------------------------------------------- testigo de desgaste: 3 toques
// Mismo cálculo que backend/nivel3_dibujo/testigo.py (aquí solo para enseñar la medida al momento).
const ALTURA_TESTIGO = 1.6;
const MARCAS = [
  { id: "goma", texto: "el borde de <b>ARRIBA de la goma</b>", color: "#F6D000" },
  { id: "testigo", texto: "la parte de arriba del <b>TESTIGO</b>", color: "#ff9f1a" },
  { id: "fondo", texto: "el <b>FONDO</b> de la ranura, al pie del testigo", color: "#ff4d4d" },
];

function irAMarcar(p, archivo) {
  capturas.marcar = { url: URL.createObjectURL(archivo), archivo, puntos: [], ia: "no", iaMensaje: "" };
  marcando = p;
  sugerirIA(p); // la IA (con los ejemplos del taller) propone los puntos en 1-2 s; el mecánico revisa
}

// Gemini propone los 3 puntos (con ejemplos marcados por el taller: ver backend/nivel3_dibujo/testigo_ia.py).
// Error medio ~0,85 mm en las pruebas: es una PROPUESTA; el recepcionista revisa y arrastra.
function sugerirIA(p) {
  const m = capturas.marcar;
  if (!m || m.ia === "buscando") return;
  m.ia = "buscando"; m.iaMensaje = ""; m.inicio = Date.now();
  pintar();
  const reloj = setInterval(() => { // segundos buscando, para que se vea que la IA trabaja
    if (capturas.marcar !== m || m.ia !== "buscando") return clearInterval(reloj);
    const el = document.getElementById("ia-segundos");
    if (el) el.textContent = `${Math.round((Date.now() - m.inicio) / 1000)} s`;
  }, 1000);
  const fd = new FormData();
  fd.append("foto", m.archivo, "banda.jpg");
  fetch(`${API}/testigo/puntos`, { method: "POST", body: fd })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`Error ${r.status}`))))
    .then((r) => {
      if (capturas.marcar !== m) return;
      m.iaMensaje = r.mensaje || "";
      if (r.marcas && !m.puntos.length) {
        m.puntos = MARCAS.map((x) => r.marcas[x.id].map((v) => +(+v).toFixed(4)));
        m.ia = "ok";
        vibrar(20);
      } else m.ia = "no";
    })
    .catch(() => { if (capturas.marcar === m) { m.ia = "no"; m.iaMensaje = "La IA no responde: marca los 3 puntos a mano."; } })
    .finally(() => { if (capturas.marcar === m && marcando === p) pintar(); });
}

function calcularTestigo(puntos, ancho, alto) {
  if (puntos.length < 3) return null;
  const [g, t, f] = puntos.map(([x, y]) => [x * ancho, y * alto]);
  const vx = t[0] - f[0], vy = t[1] - f[1], largo = Math.hypot(vx, vy);
  if (largo < 12) return { error: "El testigo sale muy pequeño: haz la foto más de cerca." };
  const prop = ((g[0] - f[0]) * vx + (g[1] - f[1]) * vy) / (largo * largo);
  if (prop < 0.9) return { error: "La goma tiene que quedar por ENCIMA del testigo. Deshaz y marca otra vez." };
  const mm = ALTURA_TESTIGO * prop;
  if (mm > 9.5) return { error: "Sale más de 9,5 mm: revisa los puntos." };
  return { mm };
}

// Dibujo de ejemplo: corte de la ranura con el testigo y los 3 puntos.
const EJEMPLO_TESTIGO = `<svg class="ejemplo-testigo" viewBox="0 0 260 100" aria-hidden="true">
  <path d="M6 14 H56 V86 H106 V14 H136 V94 H6 Z" fill="#3a3a3e"/>
  <rect x="68" y="64" width="26" height="22" fill="#6b6b73"/>
  <line x1="56" y1="14" x2="150" y2="14" stroke="#F6D000" stroke-dasharray="3 3"/>
  <line x1="81" y1="64" x2="150" y2="50" stroke="#ff9f1a" stroke-dasharray="3 3"/>
  <line x1="81" y1="86" x2="150" y2="86" stroke="#ff4d4d" stroke-dasharray="3 3"/>
  <circle cx="56" cy="14" r="5" fill="#F6D000"/><circle cx="81" cy="64" r="5" fill="#ff9f1a"/><circle cx="81" cy="86" r="5" fill="#ff4d4d"/>
  <text x="154" y="18" font-size="12" font-weight="700" fill="currentColor">1 · borde de la goma</text>
  <text x="154" y="54" font-size="12" font-weight="700" fill="currentColor">2 · arriba del testigo</text>
  <text x="154" y="90" font-size="12" font-weight="700" fill="currentColor">3 · fondo</text>
</svg>`;

function vistaMarcarTestigo(p) {
  const m = capturas.marcar;
  const n = m.puntos.length;
  const siguiente = MARCAS[n];
  const puntos = m.puntos.map(([x, y], i) =>
    `<div class="punto-testigo" style="left:${x * 100}%;top:${y * 100}%;border-color:${MARCAS[i].color}"><span>${i + 1}</span></div>`).join("");
  const titulo = m.ia === "buscando" && !n ? "Buscando el testigo…"
    : siguiente ? `Toca ${n + 1} de 3: ${siguiente.texto}`
    : m.ia === "ok" ? "¿Están bien los 3 puntos?" : "Medida";
  return `<p class="paso">${h(nombrePos(p.pos))} · ${h(TEXTO_FOTO[p.foto].corto)}</p>
    <h1>${titulo}</h1>
    ${m.ia === "buscando" && !n ? `<p class="nota">La IA está colocando los puntos… <b id="ia-segundos">${Math.round((Date.now() - m.inicio) / 1000)} s</b> (1-5 s). Si quieres, márcalos tú directamente.</p>` : ""}
    ${m.iaMensaje && m.ia !== "buscando" ? `<p class="nota ${m.ia === "ok" ? "" : "aviso-suave"}">${h(m.iaMensaje)}</p>` : ""}
    ${n === 0 && m.ia !== "buscando" ? EJEMPLO_TESTIGO + `<p class="nota">Mantén el dedo y muévelo: la lupa enseña dónde cae el punto. Los 3 puntos, uno encima de otro.</p>` : ""}
    ${n === 3 ? `<p class="nota">Para corregir un punto, arrástralo (la lupa te ayuda).</p>` : ""}
    ${n === 0 && m.ia !== "buscando" ? `<button class="boton secundario boton-ia" id="probar-ia">Sugerir puntos con IA (orientativo)</button>` : ""}
    <div class="marcar" id="marcar-zona"><img id="img-testigo" src="${m.url}" alt="Foto de la ranura" draggable="false">${puntos}
      <div id="lupa" class="lupa" hidden></div></div>
    <div id="resultado-testigo"></div>
    <div class="acciones">
      <button class="boton secundario" id="otra-foto">Otra foto</button>
      <button class="boton secundario" id="deshacer" ${n ? "" : "disabled"}>Deshacer</button>
      <button class="boton" id="usar-medida" ${n === 3 ? "" : "disabled"}>Usar</button>
    </div>`;
}

function pintarResultadoTestigo() {
  const img = document.getElementById("img-testigo");
  const zona = document.getElementById("resultado-testigo");
  const m = capturas.marcar;
  if (!img || !zona || !m || m.puntos.length < 3) return;
  const r = calcularTestigo(m.puntos, img.naturalWidth || 1000, img.naturalHeight || 1000);
  zona.innerHTML = r?.error ? `<div class="aviso">${h(r.error)}</div>`
    : `<div class="mini-resultado"><b>Profundidad</b><span class="mm-grande">${mm(r.mm)}</span></div>`;
  document.getElementById("usar-medida").disabled = !!r?.error;
}

function vistaFoto(p) {
  if (marcando === p && esBanda(p)) return vistaMarcarTestigo(p);
  if (marcando === p) return vistaMarcarMoneda(p);
  if (usaNivel(p) && !Nivel.calibrado(clave(p))) return vistaCalibrar(p);
  const motivo = motivoRepetir(p.pos, p.foto);
  const t = TEXTO_FOTO[p.foto];
  const aviso = motivo ? `<div class="aviso">Repite esta foto: ${h(motivo)}</div>` : "";
  // Sin cámara integrada no hay círculo: la última línea dice qué hacer en su lugar.
  const lineas = !camara.stream && t.sinPlantilla ? [...t.pasos.slice(0, -t.lineasPlantilla), t.sinPlantilla] : t.pasos;
  const instrucciones = `<ol class="instrucciones">${lineas.map((s) => `<li>${s}</li>`).join("")}</ol>`;
  if (camara.stream) {
    return `${cabeceraFoto(p)}${aviso}
      <ol class="instrucciones compactas">${t.pasos.map((s) => `<li>${s}</li>`).join("")}${conNivel(p) ? `<li>Inclina el móvil hasta que la línea se ponga <b>verde</b> y la moneda llene el círculo. Entonces toca el botón y <b>no te muevas</b> un segundo.</li>` : ""}</ol>
      <div class="visor">
        <video id="visor-video" autoplay playsinline muted></video>
        ${plantillaSVG(p)}
        ${conNivel(p) ? `<div id="nivel-estado" class="nivel-estado">Esperando el sensor…</div><button type="button" id="recalibrar" class="recalibrar">⟲ nivel</button>` : ""}
        <div class="destello" id="destello"></div>
      </div>
      <div class="acciones camara">
        <button class="boton secundario" id="atras" aria-label="Paso anterior">←</button>
        <button class="disparador" id="disparar" aria-label="Hacer foto"></button>
        ${tieneLinterna() ? `<button class="boton secundario ${camara.linterna ? "encendida" : ""}" id="linterna" aria-label="Linterna">${ICONO.linterna}</button>` : `<span class="hueco"></span>`}
      </div>
      ${botonSubirArchivo()}`;
  }
  const esquema = estado.modo === "vehiculo" && p.foto === "flanco" ? esquemaCoche(p.pos) : esBanda(p) ? esquemaBanda(p.foto) : "";
  return `${cabeceraFoto(p)}${aviso}${esquema}${instrucciones}
    <div class="acciones">
      <button class="boton secundario" id="atras" aria-label="Paso anterior">←</button>
      <label class="boton">Hacer foto<input type="file" id="captura" accept="image/*" capture="environment"></label>
    </div>
    ${botonSubirArchivo()}`;
}

// Subir una foto ya hecha (desde el ordenador o la galería): mismo camino que la cámara.
const botonSubirArchivo = () => `<label class="subir-archivo">Subir foto desde archivo<input type="file" id="subir-archivo" accept="image/*"></label>`;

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

// ---------------------------------------------------------------- coche: 4 ruedas + panel + semáforo
const fotosHechas = (pos) => FOTOS.filter((f) => capturas[`${pos}-${f}`]?.estado === "ok").length;
const semaforoEstado = { firma: null, enviando: false, mensaje: "", ok: null };

function cocheGrande() {
  // Vista cenital, morro arriba. Cada rueda: color del semáforo si ya está medida; si no, cuántas fotos lleva.
  const sitio = { DI: [18, 52], DD: [212, 52], TI: [18, 232], TD: [212, 232] };
  const ruedas = ORDEN.map((pos) => {
    const a = analisisDe(pos);
    const d = a?.dibujo_fiable === false ? null : a?.dibujo;
    const n = fotosHechas(pos);
    const cls = d?.estado ? `sem-${COLOR_ESTADO[d.estado]}` : n === FOTOS.length ? "hecha" : n ? "a-medias" : "";
    const [x, y] = sitio[pos];
    const tx = pos.endsWith("I") ? x - 6 : x + 56;
    const anclaje = pos.endsWith("I") ? "end" : "start";
    const linea1 = d?.minimo_mm != null ? mm(d.minimo_mm) : a?.dibujo_estado === "analizando" ? "analizando…" : `${n}/${FOTOS.length} fotos`;
    return `<g class="rueda-boton" data-rueda="${pos}" role="button" tabindex="0" aria-label="${NOMBRE_POS[pos]}">
      <rect class="rueda ${cls}" x="${x}" y="${y}" width="50" height="86" rx="12"/>
      ${n === FOTOS.length ? `<text x="${x + 25}" y="${y + 52}" text-anchor="middle" class="marca-ok">✓</text>` : ""}
      <text x="${tx}" y="${y + 38}" text-anchor="${anclaje}" class="rueda-nombre">${pos}</text>
      <text x="${tx}" y="${y + 58}" text-anchor="${anclaje}" class="rueda-dato">${linea1}</text>
    </g>`;
  }).join("");
  return `<svg class="coche-grande" viewBox="-70 0 420 360" role="img" aria-label="Coche visto desde arriba: toca una rueda">
    <text x="140" y="20" text-anchor="middle" class="rueda-dato">DELANTE</text>
    <rect x="58" y="30" width="164" height="310" rx="50" class="carroceria"/>
    <rect x="78" y="100" width="124" height="70" rx="14" class="cristal"/>
    <rect x="78" y="250" width="124" height="44" rx="12" class="cristal"/>
    ${ruedas}
  </svg>`;
}

// Descarga directa del informe PDF (Content-Disposition: attachment). Deshabilitado sin medidas.
const botonPdf = (deshabilitado) => deshabilitado
  ? `<button class="boton" disabled>Informe PDF</button>`
  : `<a class="boton" href="${API}/inspecciones/${estado.id}/informe.pdf?descargar=1" download="informe-rodi.pdf">Descargar PDF</a>`;

function vistaCoche() {
  const medidas = ORDEN.filter((pos) => analisisDe(pos)?.dibujo);
  const todas = ORDEN.every((pos) => fotosHechas(pos) === FOTOS.length);
  const s = semaforoEstado;
  return `<p class="paso">Revisión${estado.matricula ? ` · ${h(estado.matricula)}` : ""}</p>
    <h1>${todas ? "Ruedas revisadas" : "Toca una rueda para hacer sus fotos"}</h1>
    ${cocheGrande()}
    <p class="nota centro">Por rueda: 1 foto de las letras + 3 de la banda. Se pueden hacer en cualquier orden.</p>
    <h2>Panel</h2>
    ${medidas.length ? ORDEN.map((pos) => tarjetaRueda(pos)).join("") : `<div class="tarjeta"><p class="nota">Aquí saldrá el estado de cada rueda en cuanto tenga sus fotos.</p></div>`}
    <div class="tarjeta semaforo-tarjeta">
      <h3>Semáforo del mostrador</h3>
      <p class="nota" id="semaforo-msg">${s.enviando ? "Enviando…" : s.mensaje ? `${s.ok ? ICONO.ok : ICONO.aviso} ${h(s.mensaje)}` : "Se envía solo cuando hay medidas nuevas."}</p>
      <button class="boton secundario" id="enviar-semaforo" ${medidas.length && !s.enviando ? "" : "disabled"}>Enviar al semáforo</button>
    </div>
    ${tarjetaCarroceria()}
    <div class="acciones">
      <button class="boton secundario" id="ir-video">Vídeo 360°${capturas.video?.estado === "ok" ? " ✓" : ""}</button>
      ${botonPdf(!medidas.length)}
    </div>`;
}

// Panel del coche: la carrocería (nivel 5) como una tarjeta más, con su acceso a la ficha de daños.
function tarjetaCarroceria() {
  const hayVideo = capturas.video || servidor?.video;
  return `<div class="tarjeta carroceria-tarjeta">
      <h3>Carrocería · vídeo 360°</h3>
      ${hayVideo
        ? `<p class="carroceria-dato">${h(textoBotonDanos())}</p>
           <button class="boton" id="ver-danos">Ver daños</button>`
        : `<p class="nota">Graba una vuelta al coche con «Vídeo 360°» y aquí saldrán los daños detectados.</p>`}
    </div>`;
}

// Firma de lo medido: si cambia (y no queda nada analizándose), se manda al semáforo.
const firmaMedidas = () => JSON.stringify(ORDEN.map((pos) => {
  const d = analisisDe(pos)?.dibujo;
  return d ? [d.interior_mm, d.centro_mm, d.exterior_mm] : null;
}));

async function enviarSemaforo(manual = false) {
  const s = semaforoEstado;
  if (s.enviando || !estado.id) return;
  const firma = firmaMedidas();
  if (!manual && (firma === s.firma || analizandoAlgo() || !ORDEN.some((pos) => analisisDe(pos)?.dibujo))) return;
  s.enviando = true; s.firma = firma;
  if (pasos[estado.paso]?.tipo === "coche") pintar();
  try {
    const r = await api(`/inspecciones/${estado.id}/semaforo`, { method: "POST" });
    s.ok = r.ok; s.mensaje = r.mensaje;
  } catch (e) { s.ok = false; s.mensaje = e.message; }
  s.enviando = false;
  if (pasos[estado.paso]?.tipo === "coche") pintar();
}

function vistaVideo() {
  const soloCarroceria = estado.modo === "carroceria";
  return `
    <p class="paso">${soloCarroceria ? "Carrocería" : "Último paso · Carrocería"}</p>
    <h1>Vídeo de 360°</h1>
    ${esquemaCoche(null)}
    <ol class="instrucciones">
      <li>Móvil en <b>vertical</b>, a 1-2 metros del coche.</li>
      <li>Empieza por el <b>lateral derecho</b> y da <b>una vuelta completa</b> despacio (≈ 1 minuto).</li>
    </ol>
    <label class="enlace galeria">¿Ya tienes el vídeo grabado? <u>Elígelo de la galería</u><input type="file" id="captura-galeria" accept="video/*"></label>
    ${videosEjemplo.length ? `<div class="ejemplos"><p class="nota">O usa un vídeo de ejemplo de RODI <small>(en amarillo: al instante)</small>:</p>${chipsEjemplo()}</div>` : ""}
    <div class="acciones">
      ${soloCarroceria ? `<button class="boton secundario" id="atras">←</button>` : `<button class="boton secundario" id="saltar-video">Saltar</button>`}
      <label class="boton">Grabar vídeo<input type="file" id="captura" accept="video/*" capture="environment"></label>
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
      <button class="boton secundario" id="nueva">Revisar otro</button>
      ${botonPdf(!tarjeta)}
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
    ${seccionCarroceria(inf)}
    <div class="acciones"><button class="boton secundario" id="nueva">Nuevo vehículo</button>${botonPdf(false)}</div>`;
}

// ---------------------------------------------------------------- pintar + eventos
// El sensor de inclinación tarda un momento en dar la primera lectura: si estamos en una foto de banda, repintar.
Nivel.est.alAparecer = () => { const p = pasos[estado.paso]; if (esBanda(p) && camara.stream && !marcando) pintar(); };

const VISTAS = { danos: vistaDanos, coche: vistaCoche, inicio: vistaInicio, foto: vistaFoto, video: vistaVideo, resumen: vistaResumen, resultado: vistaResultado, informe: vistaInforme };

function pintar() {
  const p = pasos[estado.paso];
  if (p.tipo !== "foto") apagarCamara();
  // En las pantallas finales los problemas ya salen en la lista: fuera el aviso flotante.
  if (["resumen", "resultado", "informe", "danos"].includes(p.tipo)) document.getElementById("aviso-flotante").hidden = true;
  $app.innerHTML = VISTAS[p.tipo](p);
  const vb = document.getElementById("volver-barra");
  if (vb) vb.hidden = p.tipo === "inicio" && !marcando;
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
  // Solo se repinta si han cambiado los datos: repintar recrea el <video> (vuelve a cargarse y
  // salta de tamaño) y cierra lo que el usuario estuviera mirando.
  const firma = JSON.stringify([p.tipo, informeActual, servidor]);
  if (firma === ultimaFirma) return;
  ultimaFirma = firma;
  pintar();
}
let ultimaFirma = null;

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
  on("modo-carroceria", () => empezar("carroceria"));
  on("ver-danos", verDanos);
  on("volver-coche", () => irA(idx("coche")));
  on("continuar", () => irA(Math.min(pasoPendiente, pasos.length - 1)));
  on("nueva", nuevaRevision);
  on("ver-informe", verInforme);
  on("saltar-video", () => { estado.sinVideo = true; irAlFinal(); });
  on("ir-video", () => irA(idx("video")));
  on("enviar-semaforo", () => enviarSemaforo(true));
  document.querySelectorAll("[data-rueda]").forEach((g) => (g.onclick = () => {
    const pos = g.dataset.rueda;
    const pendiente = FOTOS.find((f) => capturas[`${pos}-${f}`]?.estado !== "ok") || "flanco";
    irA(pasos.findIndex((x) => x.tipo === "foto" && x.pos === pos && x.foto === pendiente));
  }));
  if (p.tipo === "coche") enviarSemaforo();
  on("linterna", alternarLinterna);

  // Cámara integrada: enganchar el vídeo y el disparador.
  const v = document.getElementById("visor-video");
  if (v) ajustarVisor();
  if (v && camara.stream) {
    v.srcObject = camara.stream;
    v.play().catch(() => {});
    on("disparar", () => {
      if (!conNivel(p)) return disparar(p);
      if (rafaga?.paso === p) return; // ya está haciendo la ráfaga
      const l = Nivel.lectura(clave(p));
      if (!l?.ok) { // nunca se hace la foto con el ángulo mal
        vibrar([30, 40, 30]);
        const badge = document.getElementById("nivel-estado");
        badge?.classList.add("parpadeo");
        setTimeout(() => badge?.classList.remove("parpadeo"), 600);
        return;
      }
      document.getElementById("disparar").disabled = true;
      vibrar(20);
      rafaga = { paso: p, fin: performance.now() + RAFAGA_MS, fotos: [], ultimo: 0 };
    });
    if (conNivel(p)) { rafaga = null; bucleNivel(p); }
  }
  on("recalibrar", () => { Nivel.olvidar(clave(p)); pintar(); });
  on("sin-nivel", () => { Nivel.saltar(clave(p)); pintar(); });
  on("calibrar", () => {
    const b = document.getElementById("calibrar");
    const err = document.getElementById("calibrar-error");
    b.disabled = true; b.textContent = "Midiendo…"; err.hidden = true;
    Nivel.calibrar(clave(p)).then(() => { vibrar([40, 60, 40]); pintar(); }).catch((e) => {
      b.disabled = false; b.textContent = "Listo, está apoyado"; err.textContent = e.message; err.hidden = false;
    });
  });

  // Nivel 5: daños de carrocería (puntos del esquema, lista, tiempos del vídeo, fotos).
  document.querySelectorAll(".punto-dano").forEach((g) => {
    g.onclick = (e) => { e.stopPropagation(); elegirDano(g.dataset.dano, { saltar: true }); };
    g.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); g.onclick(e); } };
  });
  document.querySelectorAll(".dano").forEach((li) => (li.onclick = (e) => {
    if (e.target.closest(".ver-tiempo, .foto-dano, .rev-btn")) return;
    elegirDano(li.dataset.dano);
  }));
  document.querySelectorAll(".ver-tiempo").forEach((b) => (b.onclick = () => {
    elegirDano(b.closest(".dano").dataset.dano);
    verEnVideo(+b.dataset.t, b.dataset.video);
  }));
  document.querySelectorAll(".foto-dano").forEach((img) => (img.onclick = () => img.classList.toggle("grande")));
  const relanzar = (ruta, campo) => async () => {
    try {
      servidor = await api(ruta, { method: "POST" });
      informeActual = { ...informeActual, [campo]: "analizando", analizando: true };
      pintar();
    } catch (e) { alert("No se ha podido relanzar el análisis: " + e.message); }
  };
  on("reanalizar", relanzar(`/inspecciones/${estado.id}/video/analizar`, "ficha_estado"));
  on("reanalizar-salida", relanzar(`/inspecciones/${estado.id}/video-salida/analizar`, "ficha_salida_estado"));

  // Revisión del recepcionista: confirmar / descartar / quitar / añadir daños.
  document.querySelectorAll(".rev-btn[data-num]").forEach((b) => (b.onclick = () => {
    vibrar(20);
    cambiarFicha(`/inspecciones/${estado.id}/ficha/revision/${b.dataset.num}`, { method: "PUT", body: JSON.stringify({ estado: b.dataset.estado }) });
  }));
  document.querySelectorAll(".quitar-manual").forEach((b) => (b.onclick = () => {
    if (confirm("¿Quitar este daño de la ficha?")) cambiarFicha(`/inspecciones/${estado.id}/ficha/manuales/${b.dataset.indice}`, { method: "DELETE" });
  }));
  on("abrir-anadir", () => { anadiendoDano = true; pintar(); document.getElementById("form-dano")?.scrollIntoView({ block: "center" }); });
  on("cancelar-anadir", () => { anadiendoDano = false; pintar(); });
  const form = document.getElementById("form-dano");
  if (form) {
    document.getElementById("desc-dano").focus({ preventScroll: true });
    form.onsubmit = (e) => {
      e.preventDefault();
      anadiendoDano = false;
      cambiarFicha(`/inspecciones/${estado.id}/ficha/manuales`, { method: "POST", body: JSON.stringify({
        zona_id: document.getElementById("zona-dano").value, descripcion: document.getElementById("desc-dano").value.trim() }) });
    };
    const svg = document.getElementById("esquema-e");
    if (svg) {
      svg.classList.add("eligiendo");
      svg.onclick = (e) => {
        const zona = zonaEnDibujo(svg, e);
        if (zona) { document.getElementById("zona-dano").value = zona; vibrar(15); }
      };
    }
  }
  document.querySelectorAll(".chip-ejemplo").forEach((b) => (b.onclick = () => usarEjemplo(b.dataset.ejemplo, b.dataset.salida === "1")));
  document.querySelectorAll("#captura-salida, #captura-salida-galeria").forEach((input) => (input.onchange = () => {
    const f = input.files && input.files[0];
    if (f) subirSalida(f);
  }));

  // Vídeo 360° elegido de la galería (en vez de grabarlo ahora).
  const galeria = document.getElementById("captura-galeria");
  if (galeria) galeria.onchange = () => { const f = galeria.files && galeria.files[0]; if (f) trasCaptura(p, f, null); };

  // Cámara del sistema (sin HTTPS o sin permiso) o archivo subido.
  const archivoSubido = document.getElementById("subir-archivo");
  const input = document.getElementById("captura");
  if (archivoSubido) archivoSubido.onchange = () => {
    const f = archivoSubido.files && archivoSubido.files[0];
    if (!f) return;
    if (esBanda(p)) return irAMarcar(p, f);
    trasCaptura(p, f, null);
  };
  if (input) input.onchange = () => {
    const f = input.files && input.files[0];
    if (!f) return;
    if (p.tipo === "video") return trasCaptura(p, f, null);
    if (esBanda(p)) return irAMarcar(p, f);
    trasCaptura(p, f, null);
  };

  // Marcar el testigo: 3 toques con lupa.
  const imgT = document.getElementById("img-testigo");
  if (imgT) {
    const lupa = document.getElementById("lupa");
    const ZOOM = 3;
    let ultimo = null;
    const posicion = (e) => {
      const r = imgT.getBoundingClientRect();
      const x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
      const y = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
      ultimo = [x, y];
      // Lupa por encima del dedo, con la zona ampliada y una cruz en el centro
      const tam = 130;
      lupa.hidden = false;
      lupa.style.left = `${x * r.width - tam / 2}px`;
      const arriba = y * r.height - tam - 40;
      lupa.style.top = `${arriba >= 0 ? arriba : y * r.height + 40}px`; // si no cabe encima, debajo
      lupa.style.backgroundImage = `url("${imgT.src}")`;
      lupa.style.backgroundSize = `${r.width * ZOOM}px ${r.height * ZOOM}px`;
      lupa.style.backgroundPosition = `${-(x * r.width * ZOOM - tam / 2)}px ${-(y * r.height * ZOOM - tam / 2)}px`;
    };
    imgT.style.touchAction = "none";
    let arrastrando = null; // índice del punto que se está moviendo
    const cercano = (e) => { // punto ya puesto a menos de 36 px del dedo
      const r = imgT.getBoundingClientRect();
      let mejor = null, dmin = 36;
      capturas.marcar.puntos.forEach(([x, y], i) => {
        const d = Math.hypot(r.left + x * r.width - e.clientX, r.top + y * r.height - e.clientY);
        if (d < dmin) { dmin = d; mejor = i; }
      });
      return mejor;
    };
    imgT.onpointerdown = (e) => {
      arrastrando = cercano(e);
      if (arrastrando == null && capturas.marcar.puntos.length >= 3) return;
      imgT.setPointerCapture(e.pointerId);
      posicion(e);
    };
    imgT.onpointermove = (e) => {
      if (lupa.hidden) return;
      posicion(e);
      if (arrastrando != null) { // mover el punto en vivo
        const el = document.querySelectorAll(".punto-testigo")[arrastrando];
        if (el) { el.style.left = `${ultimo[0] * 100}%`; el.style.top = `${ultimo[1] * 100}%`; }
      }
    };
    imgT.onpointerup = () => {
      lupa.hidden = true;
      if (!ultimo) return;
      const punto = [+ultimo[0].toFixed(4), +ultimo[1].toFixed(4)];
      if (arrastrando != null) capturas.marcar.puntos[arrastrando] = punto;
      else if (capturas.marcar.puntos.length < 3) capturas.marcar.puntos.push(punto);
      else return;
      arrastrando = null; ultimo = null;
      vibrar(15);
      pintar();
    };
    imgT.onpointercancel = () => { lupa.hidden = true; ultimo = null; arrastrando = null; };
    if (imgT.complete) pintarResultadoTestigo(); else imgT.onload = pintarResultadoTestigo;
    on("deshacer", () => { capturas.marcar.puntos.pop(); capturas.marcar.ia = "no"; pintar(); });
    on("probar-ia", () => sugerirIA(p));
    on("otra-foto", () => { URL.revokeObjectURL(capturas.marcar.url); delete capturas.marcar; marcando = null; pintar(); });
    on("usar-medida", () => {
      const { archivo, url, puntos } = capturas.marcar;
      delete capturas.marcar;
      marcando = null;
      const marcas = Object.fromEntries(MARCAS.map((m, i) => [m.id, puntos[i]]));
      trasCaptura(p, archivo, null, null, marcas);
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    });
  }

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
    if (capturas[k]?.estado === "error" && capturas[k].archivo) return subirConReintentos(paso, capturas[k].archivo, capturas[k].moneda, null, capturas[k].marcas);
    volverA = estado.paso;
    irA(pasoDe(k));
  }));

  // Encender la cámara al entrar en una foto (la primera vez repinta con el visor).
  if (p.tipo === "foto" && !camara.stream && !marcando && hayCamaraIntegrada()) {
    encenderCamara().then((ok) => { if (ok && pasos[estado.paso] === p) pintar(); });
  }
}

async function empezar(modo) {
  const permisoNivel = Nivel.pedirPermiso(); // iOS: tiene que ser lo primero dentro del toque
  Nivel.reiniciar();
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
    // pedir permiso de cámara con el toque del usuario (el vídeo usa la cámara del sistema: no hace falta)
    if (modo !== "carroceria" && hayCamaraIntegrada()) await encenderCamara();
    await permisoNivel;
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
  informeActual = null; servidor = null; pasoPendiente = 0; marcando = null; anadiendoDano = false; subidaSalida = null;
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
    if (["informe", "danos"].includes(pasos[estado.paso]?.tipo) && estado.modo !== "carroceria") {
      estado.paso = estado.modo === "vehiculo" ? idx("coche") : Math.max(1, idx("resumen"));
    }
    // «Solo carrocería»: si el vídeo ya está subido se vuelve a la ficha; si no, a grabarlo.
    if (estado.modo === "carroceria") estado.paso = insp.video ? idx("danos") : idx("video");
  } catch {
    localStorage.removeItem(CLAVE_LOCAL);
  }
}

// Cronómetro visible: objetivo < 3 min por vehículo (< 1 min por neumático).
setInterval(() => {
  const el = document.getElementById("crono");
  if (!el) return; // quitado de la barra (lo pidió el equipo); el tiempo total sigue saliendo en el informe
  if (!estado.inicio) { el.hidden = true; return; }
  const seg = ((estado.fin || Date.now()) - estado.inicio) / 1000;
  el.hidden = false;
  el.textContent = mmss(seg);
  el.classList.toggle("tarde", seg > OBJETIVO_SEG[estado.modo]);
}, 500);

// Vídeos de ejemplo del servidor (data/videos-360, los de RODI): para la demo sin coche.
api("/videos-ejemplo").then((v) => {
  videosEjemplo = v;
  if (["video", "danos", "informe"].includes(pasos[estado.paso]?.tipo)) pintar();
}).catch(() => {});

recuperar().then(() => {
  // Revisión reciente (p. ej. Android recargó al volver de la cámara): se sigue sin preguntar.
  const reciente = estado.inicio && !estado.fin && Date.now() - estado.inicio < 15 * 60 * 1000;
  if (estado.id && reciente && estado.modo === "carroceria" && servidor?.video) return verDanos(); // directo a la ficha
  if (estado.id && estado.paso > 0 && reciente) return pintar();
  pasoPendiente = estado.paso;
  estado.paso = 0;
  pintar();
});

// Tiempo que lleva la IA con el vídeo: se actualiza solo el texto (sin repintar la pantalla).
setInterval(() => {
  for (const el of document.querySelectorAll(".tiempo-ia[data-desde]")) {
    const desde = +el.dataset.desde;
    if (desde) el.textContent = mmss((Date.now() - desde) / 1000);
  }
}, 1000);
