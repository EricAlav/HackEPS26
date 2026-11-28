// Rodi Vision · web móvil (APP-1)
// Flujo guiado para el recepcionista: matrícula → 4 neumáticos (flanco + banda)
// → vídeo 360° → resumen → informe. Las fotos se suben en segundo plano para
// que nunca tenga que esperar entre paso y paso.
"use strict";

const API = "/api";
const OBJETIVO_SEG = 180; // < 3 min por vehículo
const CLAVE_LOCAL = "rodi_inspeccion";

const NOMBRE_POS = {
  DI: "Delantera izquierda",
  TI: "Trasera izquierda",
  TD: "Trasera derecha",
  DD: "Delantera derecha",
};
// Una vuelta al coche sin cruzar: lado izquierdo de delante a atrás, lado derecho de atrás a delante.
const ORDEN = ["DI", "TI", "TD", "DD"];

const TEXTO_FOTO = {
  flanco: {
    titulo: "Foto del flanco",
    pasos: [
      "Agáchate a la altura de la rueda.",
      "Encuadra las letras grandes (p. ej. 205/55 R16 91V) y, si puedes, el código DOT.",
      "Si hay reflejos, inclina un poco el móvil. Que se lean bien las letras.",
    ],
  },
  banda: {
    titulo: "Foto del dibujo",
    pasos: [
      "Pon una moneda de 1 € de canto en el surco central, con el rey hacia abajo.",
      "Haz la foto de frente, a un palmo de la rueda, con la moneda en el centro.",
    ],
  },
};

// ---------------------------------------------------------------- estado
const pasos = [
  { tipo: "inicio" },
  ...ORDEN.flatMap((pos) => ["flanco", "banda"].map((foto) => ({ tipo: "foto", pos, foto }))),
  { tipo: "video" },
  { tipo: "resumen" },
  { tipo: "informe" },
];
const CAPTURAS = pasos.filter((p) => p.tipo === "foto" || p.tipo === "video");
const clave = (p) => (p.tipo === "video" ? "video" : `${p.pos}-${p.foto}`);

let estado = { id: null, matricula: "", inicio: null, fin: null, paso: 0 };
// capturas[clave] = { estado: "subiendo" | "ok" | "error", url, progreso, archivo }
const capturas = {};

function guardarLocal() {
  localStorage.setItem(CLAVE_LOCAL, JSON.stringify(estado));
}

// ---------------------------------------------------------------- utilidades
const $app = document.getElementById("app");
const h = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function mmss(seg) {
  seg = Math.max(0, Math.round(seg));
  return `${Math.floor(seg / 60)}:${String(seg % 60).padStart(2, "0")}`;
}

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
    const blob = await new Promise((res) => c.toBlob(res, "image/jpeg", 0.92));
    return blob || archivo;
  } catch {
    return archivo; // navegador antiguo: se sube el original
  }
}

// Subida con barra de progreso y reintentos (la wifi del taller puede fallar).
function subir(ruta, campo, blob, nombre, alProgreso) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append(campo, blob, nombre);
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

async function subirConReintentos(paso, archivo) {
  const k = clave(paso);
  const c = (capturas[k] = { estado: "subiendo", progreso: 0, archivo, url: URL.createObjectURL(archivo) });
  pintar();
  const blob = paso.tipo === "video" ? archivo : await comprimir(archivo);
  const ruta = paso.tipo === "video"
    ? `/inspecciones/${estado.id}/video`
    : `/inspecciones/${estado.id}/neumaticos/${paso.pos}/${paso.foto}`;
  const campo = paso.tipo === "video" ? "video" : "foto";
  const nombre = paso.tipo === "video" ? archivo.name || "video360.mp4" : `${k}.jpg`;
  for (let intento = 1; intento <= 3; intento++) {
    try {
      await subir(ruta, campo, blob, nombre, (p) => { c.progreso = p; pintarProgresoSubida(k); });
      if (capturas[k] !== c) return; // la han repetido mientras subía
      c.estado = "ok"; c.progreso = 1; c.archivo = null;
      pintar();
      return;
    } catch (e) {
      c.error = e.message;
      if (intento < 3) await new Promise((r) => setTimeout(r, 1500 * intento));
    }
  }
  if (capturas[k] === c) { c.estado = "error"; pintar(); }
}

// ---------------------------------------------------------------- navegación
function irA(n) {
  estado.paso = Math.max(0, Math.min(pasos.length - 1, n));
  guardarLocal();
  pintar();
  window.scrollTo(0, 0);
}
const siguiente = () => irA(estado.paso + 1);
const anterior = () => irA(estado.paso - 1);

// ---------------------------------------------------------------- vistas
function esquemaCoche(posActiva) {
  // Vista cenital, morro hacia arriba. La izquierda del coche es la izquierda del dibujo.
  const sitio = { DI: [12, 30], DD: [108, 30], TI: [12, 150], TD: [108, 150] };
  const ruedas = ORDEN.map((p) => {
    const hecha = capturas[`${p}-flanco`]?.estado === "ok" && capturas[`${p}-banda`]?.estado === "ok";
    const cls = p === posActiva ? "activa" : hecha ? "hecha" : "";
    const [x, y] = sitio[p];
    return `<rect class="rueda ${cls}" x="${x}" y="${y}" width="20" height="40" rx="5"><title>${NOMBRE_POS[p]}</title></rect>`;
  }).join("");
  return `<svg class="esquema" viewBox="0 0 140 220" role="img" aria-label="Coche visto desde arriba">
    <text x="70" y="12" text-anchor="middle" font-size="11" fill="#5b6475">DELANTE</text>
    <rect x="26" y="18" width="88" height="190" rx="28" fill="#fff" stroke="#8a93a6" stroke-width="2"/>
    <rect x="36" y="58" width="68" height="40" rx="8" fill="#e8efff"/>
    ${ruedas}
  </svg>`;
}

let pasoPendiente = 0; // paso donde se quedó una revisión recuperada
function vistaInicio() {
  const hayPrevia = estado.id && pasoPendiente > 0;
  return `
    <p class="paso">Revisión de entrada</p>
    <h1>Nuevo vehículo</h1>
    <p>Vas a hacer <b>8 fotos</b> (2 por rueda) y <b>un vídeo</b> dando la vuelta al coche. Tardarás unos 2 minutos.</p>
    <label class="campo">Matrícula (opcional)
      <input id="matricula" autocomplete="off" inputmode="text" maxlength="12" placeholder="1234 ABC" value="${h(estado.matricula)}">
    </label>
    ${hayPrevia ? `<div class="aviso">Hay una revisión a medias${estado.matricula ? ` de <b>${h(estado.matricula)}</b>` : ""}.
      <button class="boton secundario" id="continuar" style="margin-top:8px;width:100%">Continuarla</button></div>` : ""}
    <div class="acciones"><button class="boton" id="empezar">Empezar</button></div>`;
}

function vistaFoto(p) {
  const n = CAPTURAS.indexOf(p) + 1;
  const c = capturas[clave(p)];
  const t = TEXTO_FOTO[p.foto];
  return `
    <p class="paso">Paso ${n} de ${CAPTURAS.length} · ${NOMBRE_POS[p.pos]}</p>
    <h1>${t.titulo}<br><small>${NOMBRE_POS[p.pos].toLowerCase()}</small></h1>
    ${c ? vistaPrevia(c, "img") : esquemaCoche(p.pos)}
    <ol class="instrucciones">${t.pasos.map((s) => `<li>${s}</li>`).join("")}</ol>
    <div class="acciones">
      <button class="boton secundario" id="atras" aria-label="Paso anterior">←</button>
      ${c ? `${botonCaptura("Repetir", "image/*", true)}<button class="boton" id="seguir">Siguiente</button>`
          : botonCaptura("📷 Hacer foto", "image/*")}
    </div>`;
}

function vistaVideo(p) {
  const c = capturas.video;
  return `
    <p class="paso">Paso ${CAPTURAS.length} de ${CAPTURAS.length} · Carrocería</p>
    <h1>Vídeo de 360°</h1>
    ${c ? vistaPrevia(c, "video") : ""}
    <ol class="instrucciones">
      <li>Móvil en <b>vertical</b>, a 1-2 metros del coche.</li>
      <li>Empieza por el <b>lateral derecho</b> y da <b>una vuelta completa</b> andando despacio (≈ 1 minuto).</li>
      <li>Que se vea el coche entero, también los paragolpes y la parte baja.</li>
    </ol>
    <div class="acciones">
      <button class="boton secundario" id="atras" aria-label="Paso anterior">←</button>
      ${c ? `${botonCaptura("Repetir", "video/*", true)}<button class="boton" id="seguir">Siguiente</button>`
          : botonCaptura("🎥 Grabar vídeo", "video/*")}
    </div>`;
}

function botonCaptura(texto, accept, secundario = false) {
  return `<label class="boton ${secundario ? "secundario" : ""}">${texto}
    <input type="file" id="captura" accept="${accept}" capture="environment"></label>`;
}

function vistaPrevia(c, tipo) {
  const medio = tipo === "img" ? `<img src="${c.url}" alt="Vista previa">` : `<video src="${c.url}" controls playsinline muted></video>`;
  return `<div class="vista">${medio}</div>${etiquetaEstado(c)}
    ${c.estado === "subiendo" ? `<div class="subiendo"><div data-progreso="${clave(pasos[estado.paso])}" style="width:${Math.round(c.progreso * 100)}%"></div></div>` : ""}`;
}

function etiquetaEstado(c) {
  if (!c) return `<span class="estado error">Falta</span>`;
  if (c.estado === "ok") return `<span class="estado ok">✓ Subida</span>`;
  if (c.estado === "error") return `<span class="estado error">No se ha podido subir</span>`;
  return `<span class="estado">Subiendo… ${Math.round((c.progreso || 0) * 100)} %</span>`;
}

function vistaResumen() {
  const filas = CAPTURAS.map((p, i) => {
    const c = capturas[clave(p)];
    const nombre = p.tipo === "video" ? "Vídeo 360°" : `${NOMBRE_POS[p.pos]} · ${TEXTO_FOTO[p.foto].titulo.replace("Foto del ", "")}`;
    const accion = !c ? "Hacer" : c.estado === "error" ? "Reintentar" : "Repetir";
    return `<li><span>${nombre}<br>${etiquetaEstado(c)}</span><button data-ir="${pasos.indexOf(p)}" data-reintentar="${c?.estado === "error" ? clave(p) : ""}">${accion}</button></li>`;
  }).join("");
  const faltan = CAPTURAS.filter((p) => capturas[clave(p)]?.estado !== "ok");
  const subiendo = faltan.some((p) => capturas[clave(p)]?.estado === "subiendo");
  return `
    <p class="paso">Revisión</p>
    <h1>¿Está todo?</h1>
    <ul class="lista">${filas}</ul>
    ${faltan.length && !subiendo ? `<p class="nota">Puedes generar el informe igualmente; saldrá lo que falta.</p>` : ""}
    <div class="acciones">
      <button class="boton secundario" id="atras" aria-label="Paso anterior">←</button>
      <button class="boton" id="seguir" ${subiendo ? "disabled" : ""}>${subiendo ? "Esperando subidas…" : "Ver informe"}</button>
    </div>`;
}

let informeActual = null;
function vistaInforme() {
  if (!informeActual) return `<p class="paso">Informe</p><h1>Generando informe…</h1>`;
  const inf = informeActual;
  const total = estado.fin && estado.inicio ? (estado.fin - estado.inicio) / 1000 : null;
  const tarjetas = inf.neumaticos.map((n) => `
    <div class="tarjeta">
      <h3>${NOMBRE_POS[n.posicion]} <span class="estado ${n.analisis ? "ok" : ""}">${h(n.estado)}</span></h3>
      <div class="miniaturas">${["flanco", "banda"].map((t) => n.fotos[t]
        ? `<a href="${n.fotos[t]}" target="_blank"><img src="${n.fotos[t]}" alt="${t}" loading="lazy"><span>${t}</span></a>`
        : `<a><span>Sin foto de ${t}</span></a>`).join("")}</div>
    </div>`).join("");
  return `
    <p class="paso">Informe${inf.matricula ? ` · ${h(inf.matricula)}` : ""}</p>
    <h1>Estado del vehículo</h1>
    ${total ? `<p class="nota">Revisión hecha en <b>${mmss(total)}</b>${total <= OBJETIVO_SEG ? " ✓" : ""}.</p>` : ""}
    ${inf.completa ? "" : `<div class="aviso">Falta: ${inf.faltan.map(h).join(", ")}</div>`}
    <h2>Neumáticos</h2>
    ${tarjetas}
    <h2>Carrocería (vídeo 360°)</h2>
    <div class="tarjeta">${inf.video ? `<video src="${inf.video}" controls playsinline preload="metadata" style="width:100%;border-radius:10px"></video>` : "Sin vídeo"}
      <p class="nota">${inf.danos_carroceria ? "" : "Detección de daños: pendiente de análisis."}</p></div>
    <div class="acciones"><button class="boton" id="nueva">Nuevo vehículo</button></div>`;
}

// ---------------------------------------------------------------- pintar + eventos
function pintar() {
  const p = pasos[estado.paso];
  const vistas = { inicio: vistaInicio, foto: vistaFoto, video: vistaVideo, resumen: vistaResumen, informe: vistaInforme };
  $app.innerHTML = vistas[p.tipo](p);
  const hechas = CAPTURAS.filter((c) => capturas[clave(c)]).length;
  document.getElementById("progreso").hidden = p.tipo === "inicio";
  document.getElementById("progreso-barra").style.width = `${(hechas / CAPTURAS.length) * 100}%`;
  conectar(p);
}

function pintarProgresoSubida(k) {
  const barra = document.querySelector(`[data-progreso="${k}"]`);
  if (barra) barra.style.width = `${Math.round(capturas[k].progreso * 100)}%`;
}

function conectar(p) {
  const on = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
  on("atras", anterior);
  on("seguir", async () => {
    if (p.tipo === "resumen") {
      estado.fin = estado.fin || Date.now();
      informeActual = null;
      siguiente();
      try { informeActual = await api(`/inspecciones/${estado.id}/informe`); }
      catch (e) { informeActual = null; alert("No se ha podido generar el informe: " + e.message); anterior(); return; }
      pintar();
    } else siguiente();
  });
  on("empezar", empezar);
  on("continuar", () => irA(Math.min(pasoPendiente, pasos.length - 2)));
  on("nueva", nuevaRevision);
  const input = document.getElementById("captura");
  if (input) input.onchange = () => {
    const f = input.files && input.files[0];
    if (!f) return;
    subirConReintentos(p, f);
  };
  document.querySelectorAll("[data-ir]").forEach((b) => (b.onclick = () => {
    const k = b.dataset.reintentar;
    if (k && capturas[k]?.archivo) return subirConReintentos(pasos[+b.dataset.ir], capturas[k].archivo);
    irA(+b.dataset.ir);
  }));
}

async function empezar() {
  const btn = document.getElementById("empezar");
  btn.disabled = true;
  try {
    const matricula = document.getElementById("matricula").value.trim();
    const insp = await api("/inspecciones", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ matricula }),
    });
    for (const k of Object.keys(capturas)) delete capturas[k];
    pasoPendiente = 0;
    estado = { id: insp.id, matricula: insp.matricula, inicio: Date.now(), fin: null, paso: 0 };
    siguiente();
  } catch (e) {
    alert("No hay conexión con el servidor: " + e.message);
    btn.disabled = false;
  }
}

function nuevaRevision() {
  for (const k of Object.keys(capturas)) delete capturas[k];
  informeActual = null;
  estado = { id: null, matricula: "", inicio: null, fin: null, paso: 0 };
  localStorage.removeItem(CLAVE_LOCAL);
  pintar();
}

// Algunos Android recargan la página al volver de la cámara: recuperamos la revisión del servidor.
async function recuperar() {
  try {
    const guardado = JSON.parse(localStorage.getItem(CLAVE_LOCAL) || "null");
    if (!guardado?.id) return;
    const insp = await api(`/inspecciones/${guardado.id}`);
    estado = guardado;
    for (const [pos, porTipo] of Object.entries(insp.fotos)) {
      for (const [tipo, nombre] of Object.entries(porTipo)) {
        capturas[`${pos}-${tipo}`] = { estado: "ok", progreso: 1, url: `${API}/inspecciones/${insp.id}/archivos/${nombre}` };
      }
    }
    if (insp.video) capturas.video = { estado: "ok", progreso: 1, url: `${API}/inspecciones/${insp.id}/archivos/${insp.video}` };
    if (pasos[estado.paso]?.tipo === "informe") estado.paso = pasos.length - 2;
  } catch {
    localStorage.removeItem(CLAVE_LOCAL);
  }
}

// Cronómetro visible: el objetivo son 3 minutos por vehículo.
setInterval(() => {
  const el = document.getElementById("crono");
  if (!estado.inicio) { el.hidden = true; return; }
  const seg = ((estado.fin || Date.now()) - estado.inicio) / 1000;
  el.hidden = false;
  el.textContent = mmss(seg);
  el.classList.toggle("tarde", seg > OBJETIVO_SEG);
}, 500);

recuperar().then(() => {
  // Revisión reciente (p. ej. Android recargó al volver de la cámara): se sigue sin preguntar.
  // Si es antigua, la pantalla de inicio ofrece continuarla o empezar otra.
  const reciente = estado.inicio && !estado.fin && Date.now() - estado.inicio < 15 * 60 * 1000;
  if (estado.id && estado.paso > 0 && reciente) return pintar();
  pasoPendiente = estado.paso;
  estado.paso = 0;
  pintar();
});
