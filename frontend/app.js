// Rodi Vision · web móvil (APP-1)
// Flujo guiado para el recepcionista: matrícula → por rueda 1 foto del flanco +
// 3 de la banda (moneda en la ranura interior, central, exterior) → vídeo 360°
// → resumen (con lo que el análisis pide repetir) → informe.
// Al hacer una foto se pasa SOLO al paso siguiente; la subida y el análisis van
// en segundo plano para que el recepcionista no espere nunca.
"use strict";

const API = "/api";
const OBJETIVO_SEG = 180; // < 3 min por vehículo
const CLAVE_LOCAL = "rodi_inspeccion";
const SONDEO_MS = 2000;

const NOMBRE_POS = { DI: "Delantera izquierda", TI: "Trasera izquierda", TD: "Trasera derecha", DD: "Delantera derecha" };
// Una vuelta al coche sin cruzar: lado izquierdo de delante a atrás, lado derecho de atrás a delante.
const ORDEN = ["DI", "TI", "TD", "DD"];
const FOTOS = ["flanco", "banda_interior", "banda_centro", "banda_exterior"];
const RANURA = { banda_interior: "interior", banda_centro: "central", banda_exterior: "exterior" };

const TEXTO_FOTO = {
  flanco: {
    titulo: "Foto del flanco",
    corto: "flanco",
    pasos: [
      "Agáchate a la altura de la rueda.",
      "Encuadra las letras grandes (p. ej. 205/55 R16 91V) y, si puedes, el código DOT.",
      "Si no se leen las letras en relieve, ilumínalas de lado con una linterna (luz rasante).",
    ],
  },
  ...Object.fromEntries(Object.entries(RANURA).map(([tipo, ranura]) => [tipo, {
    titulo: `Dibujo: ranura ${ranura}`,
    corto: `dibujo ${ranura}`,
    pasos: [
      `Mete una moneda de 1 € de canto en la ranura <b>${ranura}</b>, apoyada al fondo.`,
      "Pon el móvil a la altura de la banda, de lado, de frente a la cara de la moneda, a un palmo.",
    ],
  }])),
};

// ---------------------------------------------------------------- estado
const pasos = [
  { tipo: "inicio" },
  ...ORDEN.flatMap((pos) => FOTOS.map((foto) => ({ tipo: "foto", pos, foto }))),
  { tipo: "video" },
  { tipo: "resumen" },
  { tipo: "informe" },
];
const CAPTURAS = pasos.filter((p) => p.tipo === "foto" || p.tipo === "video");
const IDX_RESUMEN = pasos.findIndex((p) => p.tipo === "resumen");
const clave = (p) => (p.tipo === "video" ? "video" : `${p.pos}-${p.foto}`);
const pasoDe = (k) => pasos.findIndex((p) => (p.tipo === "foto" || p.tipo === "video") && clave(p) === k);

let estado = { id: null, matricula: "", inicio: null, fin: null, paso: 0 };
// capturas[clave] = { estado: "subiendo" | "ok" | "error", url, progreso, archivo }
const capturas = {};
let servidor = null; // última Inspeccion recibida (incluye el análisis)
let informeActual = null;
let volverA = null; // paso al que volver tras repetir una foto (resumen o donde se estaba)
let pasoPendiente = 0; // paso donde se quedó una revisión recuperada

const guardarLocal = () => localStorage.setItem(CLAVE_LOCAL, JSON.stringify(estado));

// ---------------------------------------------------------------- utilidades
const $app = document.getElementById("app");
const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mmss = (seg) => { seg = Math.max(0, Math.round(seg)); return `${Math.floor(seg / 60)}:${String(seg % 60).padStart(2, "0")}`; };
const mm = (v) => (v == null ? "—" : `${v.toFixed(1).replace(".", ",")} mm`);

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

// Subida con barra de progreso (la wifi del taller puede ser lenta).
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
  if (capturas[k]?.url?.startsWith("blob:")) URL.revokeObjectURL(capturas[k].url);
  const c = (capturas[k] = { estado: "subiendo", progreso: 0, archivo, url: URL.createObjectURL(archivo) });
  pintarSiAfecta();
  const esVideo = paso.tipo === "video";
  const blob = esVideo ? archivo : await comprimir(archivo);
  const ruta = esVideo ? `/inspecciones/${estado.id}/video` : `/inspecciones/${estado.id}/neumaticos/${paso.pos}/${paso.foto}`;
  for (let intento = 1; intento <= 3; intento++) {
    try {
      const insp = await subir(ruta, esVideo ? "video" : "foto", blob, esVideo ? archivo.name || "video360.mp4" : `${k}.jpg`,
        (p) => { c.progreso = p; pintarProgresoSubida(k); });
      if (capturas[k] !== c) return; // la han repetido mientras subía
      servidor = insp;
      c.estado = "ok"; c.progreso = 1; c.archivo = null;
      pintarSiAfecta();
      // Banda: el servidor la comprueba al recibirla (VISION). Si está mal, se avisa ya.
      const motivo = paso.tipo === "foto" && paso.foto.startsWith("banda") && motivoRepetir(paso.pos, paso.foto);
      if (motivo && pasos[estado.paso].tipo !== "resumen") mostrarAviso(paso, `⚠ ${h(motivo)}`, true);
      return;
    } catch (e) {
      c.error = e.message;
      if (intento < 3) await new Promise((r) => setTimeout(r, 1500 * intento));
    }
  }
  if (capturas[k] === c) { c.estado = "error"; pintarSiAfecta(); }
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

const nombreCaptura = (p) => (p.tipo === "video" ? "Vídeo" : `${NOMBRE_POS[p.pos]} · ${TEXTO_FOTO[p.foto].corto}`);

// Tras hacer una foto: al paso siguiente (o adonde estaba si estaba repitiendo) con aviso breve y "Repetir".
function trasCaptura(p) {
  const destino = volverA ?? (p.tipo === "video" ? IDX_RESUMEN : pasos.indexOf(p) + 1);
  volverA = null;
  irA(destino);
  mostrarAviso(p, `✓ ${h(nombreCaptura(p))} guardado`, false);
}

// Aviso flotante con botón "Repetir". Los avisos de foto mala no se van solos.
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
  temporizadorAviso = malo ? setTimeout(() => (el.hidden = true), 15000) : setTimeout(() => (el.hidden = true), 4000);
}

// ---------------------------------------------------------------- análisis del servidor
const analisisDe = (pos) => servidor?.analisis?.[pos];
const motivoRepetir = (pos, foto) => analisisDe(pos)?.repetir?.[foto];

function estadoAnalisis(pos, foto) {
  const a = analisisDe(pos);
  if (!a) return null;
  return foto === "flanco" ? a.flanco_estado : a.dibujo_estado;
}

let sondeo = null;
function programarSondeo() {
  clearTimeout(sondeo);
  const p = pasos[estado.paso];
  if (!estado.id || !["resumen", "informe"].includes(p.tipo)) return;
  const subiendo = Object.values(capturas).some((c) => c.estado === "subiendo");
  const analizando = p.tipo === "informe" ? informeActual?.analizando : servidor?.analisis &&
    Object.values(servidor.analisis).some((a) => a.flanco_estado === "analizando" || a.dibujo_estado === "analizando");
  if (!subiendo && !analizando) return;
  sondeo = setTimeout(async () => {
    try {
      if (p.tipo === "informe") informeActual = await api(`/inspecciones/${estado.id}/informe`);
      else servidor = await api(`/inspecciones/${estado.id}`);
      if (pasos[estado.paso] === p) pintar();
    } catch { programarSondeo(); }
  }, SONDEO_MS);
}

// ---------------------------------------------------------------- vistas
function esquemaCoche(posActiva) {
  // Vista cenital, morro hacia arriba. La izquierda del coche es la izquierda del dibujo.
  const sitio = { DI: [12, 30], DD: [108, 30], TI: [12, 150], TD: [108, 150] };
  const ruedas = ORDEN.map((p) => {
    const hecha = FOTOS.every((f) => capturas[`${p}-${f}`]);
    const cls = p === posActiva ? "activa" : hecha ? "hecha" : "";
    const [x, y] = sitio[p];
    return `<rect class="rueda ${cls}" x="${x}" y="${y}" width="20" height="40" rx="5"><title>${NOMBRE_POS[p]}</title></rect>`;
  }).join("");
  return `<svg class="esquema" viewBox="0 0 140 220" role="img" aria-label="Coche visto desde arriba, rueda ${NOMBRE_POS[posActiva] || ""} marcada">
    <text x="70" y="12" text-anchor="middle" font-size="11" fill="#5b6475">DELANTE</text>
    <rect x="26" y="18" width="88" height="190" rx="28" fill="#fff" stroke="#8a93a6" stroke-width="2"/>
    <rect x="36" y="58" width="68" height="40" rx="8" fill="#e8efff"/>
    ${ruedas}
  </svg>`;
}

// Banda vista de frente con las 3 ranuras; se marca dónde va la moneda.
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
  </svg>
  <p class="nota centrado">Interior = lado que mira hacia debajo del coche · Exterior = lado que ves desde fuera</p>`;
}

function vistaInicio() {
  const hayPrevia = estado.id && pasoPendiente > 0;
  return `
    <p class="paso">Revisión de entrada</p>
    <h1>Nuevo vehículo</h1>
    <p>Vas a hacer <b>4 fotos por rueda</b> (flanco y dibujo con una moneda de 1 €) y <b>un vídeo</b> dando la vuelta al coche.</p>
    <p class="nota">Ten a mano una moneda de 1 €. Al hacer cada foto se pasa sola a la siguiente.</p>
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
  const motivo = motivoRepetir(p.pos, p.foto);
  return `
    <p class="paso">Foto ${n} de ${CAPTURAS.length - 1} · ${NOMBRE_POS[p.pos]}</p>
    <h1>${t.titulo}</h1>
    ${motivo ? `<div class="aviso">Repite esta foto: ${h(motivo)}</div>` : ""}
    ${c ? vistaPrevia(c, "img") : p.foto === "flanco" ? esquemaCoche(p.pos) : esquemaBanda(p.foto)}
    <ol class="instrucciones">${t.pasos.map((s) => `<li>${s}</li>`).join("")}</ol>
    <div class="acciones">
      <button class="boton secundario" id="atras" aria-label="Paso anterior">←</button>
      ${c ? `${botonCaptura("Repetir", "image/*", true)}<button class="boton" id="seguir">Siguiente</button>`
          : botonCaptura("📷 Hacer foto", "image/*")}
    </div>`;
}

function vistaVideo() {
  const c = capturas.video;
  return `
    <p class="paso">Último paso · Carrocería</p>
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

const botonCaptura = (texto, accept, secundario = false) =>
  `<label class="boton ${secundario ? "secundario" : ""}">${texto}<input type="file" id="captura" accept="${accept}" capture="environment"></label>`;

function vistaPrevia(c, tipo) {
  const medio = tipo === "img" ? `<img src="${c.url}" alt="Vista previa">` : `<video src="${c.url}" controls playsinline muted></video>`;
  return `<div class="vista">${medio}</div>${etiquetaSubida(c)}
    ${c.estado === "subiendo" ? `<div class="subiendo"><div data-progreso="${clave(pasos[estado.paso])}" style="width:${Math.round(c.progreso * 100)}%"></div></div>` : ""}`;
}

function etiquetaSubida(c) {
  if (!c) return `<span class="estado error">Falta</span>`;
  if (c.estado === "ok") return `<span class="estado ok">✓ Subida</span>`;
  if (c.estado === "error") return `<span class="estado error">No se ha podido subir</span>`;
  return `<span class="estado">Subiendo… ${Math.round((c.progreso || 0) * 100)} %</span>`;
}

function filaResumen(p) {
  const k = clave(p);
  const c = capturas[k];
  const nombre = p.tipo === "video" ? "Vídeo 360°" : TEXTO_FOTO[p.foto].corto;
  const motivo = p.tipo === "foto" ? motivoRepetir(p.pos, p.foto) : null;
  const analiza = p.tipo === "foto" && c?.estado === "ok" && estadoAnalisis(p.pos, p.foto) === "analizando";
  let etiqueta = etiquetaSubida(c);
  if (motivo) etiqueta = `<span class="estado error">Repetir</span> <span class="motivo">${h(motivo)}</span>`;
  else if (analiza) etiqueta = `<span class="estado">Analizando…</span>`;
  const accion = !c ? "Hacer" : c.estado === "error" ? "Reintentar" : "Repetir";
  return `<li class="${motivo ? "mal" : ""}"><span>${nombre}<br>${etiqueta}</span>
    <button data-clave="${k}" class="${motivo || !c ? "importante" : ""}">${accion}</button></li>`;
}

function vistaResumen() {
  const grupos = ORDEN.map((pos) => `<h2>${NOMBRE_POS[pos]}</h2><ul class="lista">${
    pasos.filter((p) => p.pos === pos).map(filaResumen).join("")}</ul>`).join("");
  const pendientes = CAPTURAS.filter((p) => capturas[clave(p)]?.estado !== "ok");
  const subiendo = pendientes.some((p) => capturas[clave(p)]?.estado === "subiendo");
  const nRepetir = CAPTURAS.filter((p) => p.tipo === "foto" && motivoRepetir(p.pos, p.foto)).length;
  return `
    <p class="paso">Revisión</p>
    <h1>¿Está todo?</h1>
    ${nRepetir ? `<div class="aviso">${nRepetir === 1 ? "Hay 1 foto" : `Hay ${nRepetir} fotos`} que conviene repetir.</div>` : ""}
    ${grupos}
    <h2>Carrocería</h2><ul class="lista">${filaResumen(pasos[pasoDe("video")])}</ul>
    ${pendientes.length && !subiendo ? `<p class="nota">Puedes generar el informe igualmente; saldrá lo que falta.</p>` : ""}
    <div class="acciones">
      <button class="boton" id="seguir" ${subiendo ? "disabled" : ""}>${subiendo ? "Esperando subidas…" : "Ver informe"}</button>
    </div>`;
}

const COLOR_ESTADO = { ilegal: "error", cambiar: "error", planificar: "ambar", correcto: "ok" };
const TEXTO_ESTADO = { ilegal: "Ilegal", cambiar: "Cambiar", planificar: "Planificar cambio", correcto: "Correcto" };

function tarjetaNeumatico(n, cliente) {
  const d = n.dibujo;
  const cod = n.flanco?.codigo;
  const avisos = cliente?.neumaticos?.find((x) => x.posicion === n.posicion)?.avisos || [];
  const estadoTxt = d?.estado ? `<span class="estado ${COLOR_ESTADO[d.estado]}">${TEXTO_ESTADO[d.estado]}</span>`
    : `<span class="estado">${informeActual.analizando ? "Analizando…" : "Sin medida"}</span>`;
  const codigo = cod?.valido
    ? `<p><b>${h(cod.texto_original)}</b>${cod.carga_max_kg ? ` · ${cod.carga_max_kg} kg` : ""}${cod.velocidad_max_kmh ? ` · ${cod.velocidad_max_kmh} km/h` : ""}${cod.dot ? ` · ${String(cod.dot.antiguedad_anios).replace(".", ",")} años` : ""}</p>`
    : n.flanco?.texto_detectado ? `<p>Leído: ${h(n.flanco.texto_detectado)}</p>` : "";
  const fotos = Object.entries(n.fotos).map(([t, url]) =>
    `<a href="${url}" target="_blank"><img src="${url}" alt="${t}" loading="lazy"><span>${TEXTO_FOTO[t]?.corto || t}</span></a>`).join("");
  return `<div class="tarjeta">
    <h3>${NOMBRE_POS[n.posicion]} ${estadoTxt}</h3>
    ${codigo}
    <table class="zonas"><tr><th>Interior</th><th>Centro</th><th>Exterior</th></tr>
      <tr><td>${mm(d?.interior_mm)}</td><td>${mm(d?.centro_mm)}</td><td>${mm(d?.exterior_mm)}</td></tr></table>
    ${avisos.map((a) => `<p class="motivo">⚠ ${h(a)}</p>`).join("")}
    ${Object.keys(n.repetir || {}).length ? `<p class="motivo">Fotos a repetir: ${Object.keys(n.repetir).map((t) => TEXTO_FOTO[t]?.corto || t).join(", ")}</p>` : ""}
    ${fotos ? `<details><summary>Fotos (${Object.keys(n.fotos).length})</summary><div class="miniaturas">${fotos}</div></details>` : ""}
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
    ${total ? `<p class="nota">Revisión hecha en <b>${mmss(total)}</b>${total <= OBJETIVO_SEG ? " ✓" : ""}.</p>` : ""}
    ${inf.analizando ? `<div class="aviso">Aún se están analizando fotos; el informe se actualiza solo.</div>` : ""}
    ${inf.completa ? "" : `<div class="aviso">Falta: ${inf.faltan.map(h).join(", ")}</div>`}
    ${cli?.resumen ? `<p>${h(cli.resumen)}</p>` : ""}
    ${cli?.recomendaciones?.length ? `<div class="tarjeta"><h3>Recomendaciones</h3><ul>${cli.recomendaciones.map((r) => `<li>${h(r)}</li>`).join("")}</ul></div>` : ""}
    ${cli?.html ? `<iframe class="informe-html" sandbox title="Informe para el cliente" srcdoc="${h(cli.html)}"></iframe>` : ""}
    <h2>Neumáticos</h2>
    ${inf.neumaticos.map((n) => tarjetaNeumatico(n, cli)).join("")}
    <h2>Carrocería (vídeo 360°)</h2>
    <div class="tarjeta">${inf.video ? `<video src="${inf.video}" controls playsinline preload="metadata" style="width:100%;border-radius:10px"></video>` : "Sin vídeo"}
      <p class="nota">Detección de daños: pendiente (nivel 5).</p></div>
    <div class="acciones"><button class="boton secundario" id="atras">Volver</button><button class="boton" id="nueva">Nuevo vehículo</button></div>`;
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
  programarSondeo();
}

// Repinta solo si la pantalla actual muestra estados de subida (no interrumpe al escribir la matrícula).
function pintarSiAfecta() {
  if (pasos[estado.paso].tipo !== "inicio") pintar();
}

function pintarProgresoSubida(k) {
  const barra = document.querySelector(`[data-progreso="${k}"]`);
  if (barra) barra.style.width = `${Math.round(capturas[k].progreso * 100)}%`;
}

function conectar(p) {
  const on = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
  on("atras", anterior);
  on("seguir", async () => {
    if (p.tipo !== "resumen") return siguiente();
    estado.fin = estado.fin || Date.now();
    informeActual = null;
    siguiente();
    try { informeActual = await api(`/inspecciones/${estado.id}/informe`); }
    catch (e) { alert("No se ha podido generar el informe: " + e.message); return irA(IDX_RESUMEN); }
    pintar();
  });
  on("empezar", empezar);
  on("continuar", () => irA(Math.min(pasoPendiente, IDX_RESUMEN)));
  on("nueva", nuevaRevision);
  const input = document.getElementById("captura");
  if (input) input.onchange = () => {
    const f = input.files && input.files[0];
    if (!f) return;
    subirConReintentos(p, f);
    trasCaptura(p);
  };
  document.querySelectorAll("[data-clave]").forEach((b) => (b.onclick = () => {
    const k = b.dataset.clave;
    const paso = pasos[pasoDe(k)];
    if (capturas[k]?.estado === "error" && capturas[k].archivo) return subirConReintentos(paso, capturas[k].archivo);
    volverA = IDX_RESUMEN;
    irA(pasoDe(k));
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
    servidor = insp; pasoPendiente = 0; informeActual = null;
    estado = { id: insp.id, matricula: insp.matricula, inicio: Date.now(), fin: null, paso: 0 };
    siguiente();
  } catch (e) {
    alert("No hay conexión con el servidor: " + e.message);
    btn.disabled = false;
  }
}

function nuevaRevision() {
  for (const k of Object.keys(capturas)) delete capturas[k];
  informeActual = null; servidor = null; pasoPendiente = 0;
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
    servidor = insp;
    for (const [pos, porTipo] of Object.entries(insp.fotos)) {
      for (const [tipo, nombre] of Object.entries(porTipo)) {
        capturas[`${pos}-${tipo}`] = { estado: "ok", progreso: 1, url: `${API}/inspecciones/${insp.id}/archivos/${nombre}` };
      }
    }
    if (insp.video) capturas.video = { estado: "ok", progreso: 1, url: `${API}/inspecciones/${insp.id}/archivos/${insp.video}` };
    if (pasos[estado.paso]?.tipo === "informe") estado.paso = IDX_RESUMEN;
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
