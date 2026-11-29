// Panel «Análisis del escaneo» del visor 3D: lo que calcula el servidor
// (backend/escaneo3d): informe por zonas, imágenes en falso color de la banda
// desarrollada, perfil de corte, medir/calibrar y ejemplos de la API.
// visor3d.js llama a abrir(esc) al cargar un escaneo y a alTocar(punto) en cada toque.

const $ = (id) => document.getElementById(id);
const mm = (x, d = 1) => (x == null ? "—" : Number(x).toFixed(d).replace(".", ","));
const SEM = {
  ilegal: ["#E03C31", "Ilegal"],
  cambiar: ["#FF7932", "Cambiar"],
  planificar: ["#F6D000", "Planificar"],
  correcto: ["#3BAA5C", "Correcto"],
};
const color = (s) => (SEM[s] || ["#8E8E93"])[0];
// Para texto sobre blanco: el amarillo de «planificar» no se lee, se oscurece.
const colorTexto = (s) => (s === "planificar" ? "#8A7400" : color(s));
const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

const IMAGENES = {
  color: ["Color real", "La banda «desenrollada»: así se ve toda la vuelta escaneada de un vistazo."],
  profundidad: ["Profundidad", "mm por debajo de la superficie de rodadura.", "turbo"],
  semaforo: ["Semáforo", "Cada ranura con el color de su estado.", "semaforo"],
  vida: ["Vida consumida", "Por zonas: 0 % = nuevo (8 mm), 100 % = límite legal (1,6 mm).", "vida"],
  relieve: ["Luz rasante", "Relieve sombreado: se ven roces, cortes y desgaste irregular."],
  altura: ["Forma", "Altura de la superficie: muestra la curvatura y los hombros.", "viridis"],
  cobertura: ["Cobertura", "Verde: escaneado · naranja: hueco rellenado · rojo: sin datos.", "cobertura"],
};
const LEYENDAS = {
  turbo: `<span class="a3-grad turbo"></span><span>0 mm</span><span>5</span><span>10 mm</span>`,
  viridis: `<span class="a3-grad viridis"></span><span>-25 mm</span><span>0 (lo más alto)</span>`,
  semaforo: Object.values(SEM).map(([c], i) => `<span><i style="background:${c}"></i>${["< 1,6 ilegal", "1,6–3 cambiar", "3–4 planificar", "> 4 correcto"][i]}</span>`).join(""),
  vida: [["#3BAA5C", "0–25 %"], ["#A0D278", "25–50 %"], ["#F6D000", "50–75 %"], ["#FF7932", "75–100 %"], ["#E03C31", "agotado"]].map(([c, t]) => `<span><i style="background:${c}"></i>${t}</span>`).join(""),
  cobertura: [["#3BAA5C", "escaneado"], ["#FF7932", "hueco rellenado"], ["#E03C31", "sin datos"]].map(([c, t]) => `<span><i style="background:${c}"></i>${t}</span>`).join(""),
};

let actual = null; // escaneo abierto
let res = null; // último análisis (resultado)
let sondeo = null;
let pestana = "informe";
let imagen = "profundidad";
let herramienta = "medir"; // medir | distancia | corte (en el 3D)
let puntos = []; // puntos 3D (coordenadas del modelo) para distancia / corte
let corteImg = null; // primer punto del corte sobre la imagen
let ultimaDistancia = null; // en mm sin escala (para calibrar)
let ultimoCorte = null;
let alCambiarModelo = null;
let marcarPunto = null;

// ---------------------------------------------------------------- API pública
export function iniciar(opciones) {
  alCambiarModelo = opciones.alCambiarModelo;
  marcarPunto = opciones.marcarPunto;
  for (const b of document.querySelectorAll("[data-pestana]")) b.addEventListener("click", () => verPestana(b.dataset.pestana));
  for (const b of document.querySelectorAll("[data-herramienta]")) b.addEventListener("click", () => elegirHerramienta(b.dataset.herramienta));
  $("a3-modelo").addEventListener("change", (e) => cambiarModelo(e.target.value));
  $("a3-recalcular").addEventListener("click", recalcular);
  $("a3-invertir").addEventListener("click", () => recalcular({ invertir_lados: !res?.parametros?.invertir_lados }));
  $("a3-img").addEventListener("click", tocarImagen);
  verPestana("informe");
  elegirHerramienta("medir");
}

export function herramientaActual() {
  return herramienta;
}

export async function abrir(e) {
  actual = e;
  res = null;
  puntos = [];
  corteImg = null;
  ultimoCorte = null;
  ultimaDistancia = null;
  document.body.classList.remove("solo-vista");
  ponerOpciones("trozo", "original");
  $("a3-titulo").textContent = "Análisis del escaneo";
  $("a3-modelo").disabled = true;
  pintarEstado("Analizando el escaneo en el servidor…");
  await consultar();
}

// El visor llama aquí cuando se toca el modelo. p = {x, y, z} en coordenadas del modelo
// (las del archivo), mmPorUnidad = escala del archivo. Devuelve HTML para la lectura o null.
export async function alTocar(p, mmPorUnidad) {
  if (herramienta === "medir") {
    if (!res) return null;
    const r = await pedir(`/api/escaneos/${actual.id}/medir?x=${p.x}&y=${p.y}&z=${p.z}`);
    if (!r?.dentro || r.profundidad_mm == null) return null;
    const z = r.zona ? ` · zona ${r.zona}` : r.en_banda ? "" : " · fuera de la banda";
    return `<small>Servidor: ${mm(r.profundidad_mm)} mm de hondura aquí${z}</small>`;
  }
  puntos.push(p);
  marcarPunto?.(p, puntos.length);
  if (puntos.length < 2) return herramienta === "distancia" ? "Toca el segundo punto" : "Toca el final del corte";
  const [a, b] = puntos;
  puntos = [];
  if (herramienta === "distancia") {
    const d = Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z) * mmPorUnidad;
    ultimaDistancia = d;
    const escala = res?.parametros?.escala || 1;
    $("a3-dist").textContent = `${mm(d * escala, 2)} mm`;
    $("a3-dist-fila").hidden = false;
    return `<b>${mm(d * escala, 1)} mm</b> en línea recta<br><small>Si es la moneda (23,25 mm) o un tramo de regla, ve a «Calibrar».</small>`;
  }
  if (!res) return "El análisis aún no está listo";
  const q = `x1=${a.x}&y1=${a.y}&z1=${a.z}&x2=${b.x}&y2=${b.y}&z2=${b.z}`;
  const corte = await pedir(`/api/escaneos/${actual.id}/perfil?${q}`);
  if (corte) {
    ultimoCorte = corte;
    pintarPerfil();
    verPestana("perfil");
    return `Corte de ${mm(corte.largo_mm, 0)} mm · hondura máx. <b>${mm(corte.profundidad_max_mm)} mm</b>`;
  }
  return null;
}

// ---------------------------------------------------------------- servidor
async function pedir(url, opciones) {
  try {
    const r = await fetch(url, opciones);
    if (!r.ok) return null;
    return await r.json();
  } catch {
    return null;
  }
}

async function consultar() {
  clearTimeout(sondeo);
  const id = actual?.id;
  if (!id) return;
  const r = await pedir(`/api/escaneos/${id}/analisis`);
  if (id !== actual?.id) return;
  if (!r) return pintarEstado("No se ha podido pedir el análisis al servidor.");
  if (r.estado === "analizando") {
    const seg = r.desde ? Math.round(Date.now() / 1000 - r.desde) : 0;
    pintarEstado(`Analizando el escaneo en el servidor… ${seg ? seg + " s" : ""} <small>(eje de la rueda, desarrollo de la banda y ranuras; tarda 10-40 s)</small>`);
    sondeo = setTimeout(consultar, 2000);
    return;
  }
  if (r.estado === "error") return pintarEstado(`El análisis ha fallado: ${esc(r.error)}`, true);
  if (r.estado === "listo") {
    res = r.resultado;
    pintarTodo();
  }
}

async function recalcular(extra = {}) {
  if (!actual) return;
  const p = res?.parametros || {};
  const medida = $("a3-medida").value.trim() || null;
  const escala = parseFloat(($("a3-escala").value || "1").replace(",", ".")) || 1;
  const cuerpo = { escala, medida, invertir_lados: !!p.invertir_lados, ...extra };
  pintarEstado("Recalculando…");
  await pedir(`/api/escaneos/${actual.id}/analisis`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(cuerpo),
  });
  res = null;
  await consultar();
}

function cambiarModelo(v) {
  if (!actual) return;
  const url = v === "original" ? null : res?.modelos?.[v];
  alCambiarModelo?.(url);
}

// ---------------------------------------------------------------- pintar
function pintarEstado(html, error = false) {
  $("a3-estado").innerHTML = html;
  $("a3-estado").classList.toggle("error", error);
  $("a3-estado").hidden = false;
  $("a3-cuerpo").hidden = true;
}

function verPestana(p) {
  pestana = p;
  for (const b of document.querySelectorAll("[data-pestana]")) {
    const on = b.dataset.pestana === p;
    b.classList.toggle("activo", on);
    b.setAttribute("aria-selected", on);
  }
  for (const s of document.querySelectorAll("[data-panel]")) s.hidden = s.dataset.panel !== p;
}

function elegirHerramienta(h) {
  herramienta = h;
  puntos = [];
  for (const b of document.querySelectorAll("[data-herramienta]")) {
    const on = b.dataset.herramienta === h;
    b.classList.toggle("activo", on);
    b.setAttribute("aria-pressed", on);
  }
  const ayuda = {
    medir: "Toca una ranura para ver sus mm.",
    distancia: "Toca dos puntos: distancia en línea recta (para calibrar con una moneda o regla).",
    corte: "Toca dos puntos de lado a lado de la banda: perfil del dibujo con sus mm.",
  };
  $("a3-ayuda-herr").textContent = ayuda[h];
}

// Opciones del selector de modelo: una rueda entera es solo para verla.
const OPCIONES = {
  trozo: [["original", "Modelo original"], ["limpio", "Modelo limpio (sin suelo ni sueltos)"], ["banda", "Banda reconstruida (huecos rellenados)"]],
  rueda: [["rueda", "Rueda reconstruida (completa)"], ["original", "Escaneo original"]],
};

function ponerOpciones(tipo, elegida) {
  const sel = $("a3-modelo");
  sel.innerHTML = OPCIONES[tipo].map(([v, t]) => `<option value="${v}">${t}</option>`).join("");
  sel.value = elegida;
}

export function soloVista() {
  return res?.tipo === "rueda entera";
}

function pintarTodo() {
  $("a3-modelo").disabled = false;
  if (soloVista()) {
    // Rueda entera: objeto para ver, sin medidas ni fiabilidad. Se abre la reconstruida.
    document.body.classList.add("solo-vista");
    $("a3-titulo").textContent = "Rueda entera";
    $("a3-estado").innerHTML = "Vista 3D completa (los huecos del escaneo están reconstruidos). Gírala con un dedo y acerca con dos. Las medidas del dibujo se toman con los escaneos de cerca de la banda.";
    $("a3-estado").classList.remove("error");
    $("a3-estado").hidden = false;
    $("a3-cuerpo").hidden = true;
    if (res.modelos?.rueda) {
      ponerOpciones("rueda", "rueda");
      alCambiarModelo?.(res.modelos.rueda);
    } else ponerOpciones("rueda", "original");
    return;
  }
  document.body.classList.remove("solo-vista");
  $("a3-estado").hidden = true;
  $("a3-cuerpo").hidden = false;
  pintarInforme();
  pintarImagenes();
  pintarPerfil();
  pintarCalibrar();
  pintarApi();
}

function tarjetaZona(z) {
  const c = color(z.semaforo);
  const vida = z.vida_consumida_pct ?? 0;
  return `<div class="a3-zona" style="border-top-color:${c}">
    <span class="a3-zona-nombre">${esc(z.zona)}</span>
    <b>${mm(z.profundidad_mm)}<small> mm</small></b>
    <span class="a3-etq" style="background:${c}">${SEM[z.semaforo]?.[1] || "Sin datos"}</span>
    <div class="a3-barra" title="Vida consumida"><i style="width:${vida}%;background:${c}"></i></div>
    <small>${z.vida_consumida_pct == null ? "" : `${vida} % de vida consumida`}${z.minima_mm != null ? `<br>tramo más gastado: ${mm(z.minima_mm)} mm` : ""}<br>${esc(z.fuente)}</small>
  </div>`;
}

function pintarInforme() {
  const r = res;
  const s = r.resumen;
  const c = color(s.semaforo);
  const m = r.medidas;
  const fiab = { alta: "Fiabilidad alta", media: "Fiabilidad media", baja: "Fiabilidad baja (aproximado)" }[s.fiabilidad] || "";
  const filas = [
    ["Tipo de escaneo", r.tipo],
    ["Diámetro de la rueda", `${mm(m.diametro_mm, 0)} mm`],
    ["Ancho de la banda de rodadura", `${mm(m.ancho_banda_mm, 0)} mm`],
    ["Ancho escaneado", `${mm(m.ancho_escaneado_mm, 0)} mm`],
    ["Vuelta escaneada", `${m.arco_escaneado_grados}° (${mm(m.largo_banda_mm / 10, 0)} cm de banda)`],
    ["Cobertura de la banda", `${mm(m.cobertura_pct, 0)} % (rellenado ${mm(m.rellenado_pct, 0)} %)`],
    ["Detalle de la rejilla", `${mm(m.resolucion_mm, 2)} mm`],
    ["Malla", `${r.malla.vertices.toLocaleString("es-ES")} vértices · ${r.malla.caras.toLocaleString("es-ES")} triángulos · ${r.malla.fragmentos_quitados} fragmentos sueltos quitados${r.malla.suelo_quitado ? " · suelo quitado" : ""}`],
    ["Escala aplicada", `× ${String(r.parametros.escala).replace(".", ",")}`],
  ];
  if (r.medida_neumatico) {
    const n = r.medida_neumatico;
    filas.push(["Medida del neumático", `${esc(n.texto)}: Ø esperado ${mm(n.diametro_mm, 0)} mm, medido ${mm(n.diametro_medido_mm, 0)} mm (${n.diferencia_pct > 0 ? "+" : ""}${mm(n.diferencia_pct)} %)`]);
  }
  $("a3-informe").innerHTML = `
    <div class="a3-resumen" style="border-left-color:${c}">
      <div><b class="a3-grande">${mm(s.profundidad_min_mm)} mm</b><span class="a3-etq" style="background:${c}">${esc(s.texto)}</span></div>
      <p>${s.margen_legal_mm == null ? "" : s.margen_legal_mm >= 0 ? `Quedan ${mm(s.margen_legal_mm)} mm hasta el mínimo legal (1,6 mm).` : `Está ${mm(-s.margen_legal_mm)} mm por debajo del mínimo legal (1,6 mm).`}
         ${s.vida_consumida_pct == null ? "" : ` Vida consumida: ${s.vida_consumida_pct} %.`}</p>
      <small>${fiab}. Zona más gastada; el semáforo usa la ranura más honda de cada zona.</small>
    </div>
    <h3>Desgaste según la zona <button id="a3-invertir2" class="a3-mini">Cambiar interior ↔ exterior</button></h3>
    <div class="a3-zonas">${r.zonas.map(tarjetaZona).join("")}</div>
    ${r.diagnostico.length ? `<h3>Diagnóstico</h3><ul class="a3-lista">${r.diagnostico.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>` : ""}
    <h3>Ranuras longitudinales</h3>
    ${r.ranuras.length ? `<div class="a3-tabla-scroll"><table class="a3-tabla"><thead><tr><th>#</th><th>Zona</th><th>Posición</th><th>Ancho</th><th>Hondura</th><th>Tramo peor</th><th>Tramo mejor</th><th>Medida a lo largo de</th></tr></thead><tbody>
      ${r.ranuras.map((x) => `<tr><td>${x.n}</td><td>${esc(x.zona || "—")}</td><td>${mm(x.centro_mm, 0)} mm</td><td>${mm(x.ancho_mm)} mm</td>
        <td><b style="color:${colorTexto(x.semaforo)}">${mm(x.profundidad_mm, 2)} mm</b></td><td>${mm(x.minima_mm)} mm</td><td>${mm(x.maxima_mm)} mm</td><td>${mm(x.largo_medido_mm / 10, 0)} cm</td></tr>`).join("")}
    </tbody></table></div>` : `<p class="a3-gris">No se ven ranuras longitudinales claras.</p>`}
    ${r.sectores.length >= 2 ? `<h3>A lo largo de la vuelta</h3>${graficaSectores(r.sectores)}` : ""}
    <h3>Medidas</h3>
    <table class="a3-tabla a3-medidas"><tbody>${filas.map(([k, v]) => `<tr><th>${k}</th><td>${v}</td></tr>`).join("")}</tbody></table>
    ${r.avisos.length ? `<h3>Avisos</h3><ul class="a3-lista a3-avisos">${r.avisos.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>` : ""}
    <p class="a3-gris"><small>Método: ${esc(r.metodo)}</small></p>
    <a class="a3-mini" href="/api/escaneos/${actual.id}/analisis/analisis.json" download="analisis_${actual.id}.json">Descargar el JSON</a>`;
  $("a3-invertir2").addEventListener("click", () => recalcular({ invertir_lados: !res?.parametros?.invertir_lados }));
}

function graficaSectores(sec) {
  const w = 640, h = 150, pad = 30;
  const vals = sec.map((s) => s.profundidad_mm);
  const max = Math.max(8, ...vals.filter((v) => v != null));
  const bw = (w - pad * 2) / sec.length;
  const y = (v) => h - pad - (v / max) * (h - pad * 1.6);
  const barras = sec.map((s, i) => s.profundidad_mm == null
    ? `<text x="${pad + i * bw + bw / 2}" y="${h - pad - 4}" class="a3-svg-t" text-anchor="middle">sin datos</text>`
    : `<rect x="${pad + i * bw + 3}" y="${y(s.profundidad_mm)}" width="${bw - 6}" height="${h - pad - y(s.profundidad_mm)}" rx="3" fill="${color(estado(s.profundidad_mm))}"/>
       <text x="${pad + i * bw + bw / 2}" y="${y(s.profundidad_mm) - 4}" class="a3-svg-t" text-anchor="middle">${mm(s.profundidad_mm)}</text>`).join("");
  const etiquetas = sec.map((s, i) => `<text x="${pad + i * bw + bw / 2}" y="${h - 10}" class="a3-svg-t" text-anchor="middle">${s.grados}°</text>`).join("");
  const lineas = [1.6, 3, 4].map((v) => `<line x1="${pad}" x2="${w - pad}" y1="${y(v)}" y2="${y(v)}" class="a3-svg-ref"/><text x="${w - pad + 2}" y="${y(v) + 4}" class="a3-svg-t">${mm(v)}</text>`).join("");
  return `<svg class="a3-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="Hondura de la ranura más honda por tramos de la vuelta">${lineas}${barras}${etiquetas}</svg>
    <small class="a3-gris">Hondura de la ranura más honda en cada tramo de 30°. Si varía más de 1 mm, el desgaste es irregular.</small>`;
}

function estado(v) {
  return v < 1.6 ? "ilegal" : v < 3 ? "cambiar" : v <= 4 ? "planificar" : "correcto";
}

function pintarImagenes() {
  const botones = Object.entries(IMAGENES)
    .filter(([k]) => res.imagenes[k])
    .map(([k, [t]]) => `<button class="v3-boton a3-img-boton ${k === imagen ? "activo" : ""}" data-img="${k}">${t}</button>`).join("");
  $("a3-img-botones").innerHTML = botones;
  for (const b of document.querySelectorAll("[data-img]")) b.addEventListener("click", () => {
    imagen = b.dataset.img;
    pintarImagenes();
  });
  const [titulo, texto, leyenda] = IMAGENES[imagen];
  $("a3-img").src = `${res.imagenes[imagen]}?t=${Date.now()}`;
  $("a3-img").alt = titulo;
  $("a3-img-texto").innerHTML = `<b>${titulo}.</b> ${texto} Horizontal: a lo largo de la vuelta · vertical: de lado a lado de la banda (las líneas marcan interior, centro y exterior).`;
  $("a3-img-leyenda").innerHTML = leyenda ? LEYENDAS[leyenda] : "";
  $("a3-img-lectura").textContent = "Toca la imagen para ver los mm de ese punto. Toca dos veces con «Corte» activado para el perfil.";
}

async function tocarImagen(e) {
  if (!res) return;
  const r = e.currentTarget.getBoundingClientRect();
  const u = (e.clientX - r.left) / r.width;
  const v = (e.clientY - r.top) / r.height;
  if ($("a3-img-corte").checked) {
    if (!corteImg) {
      corteImg = { u, v };
      $("a3-img-lectura").textContent = "Ahora toca el final del corte.";
      return;
    }
    const q = `u1=${corteImg.u}&v1=${corteImg.v}&u2=${u}&v2=${v}`;
    corteImg = null;
    const c = await pedir(`/api/escaneos/${actual.id}/perfil?${q}`);
    if (c) {
      ultimoCorte = c;
      pintarPerfil();
      verPestana("perfil");
    }
    return;
  }
  const p = await pedir(`/api/escaneos/${actual.id}/medir?u=${u}&v=${v}`);
  if (!p?.dentro) return;
  $("a3-img-lectura").innerHTML = p.profundidad_mm == null
    ? "Sin datos en este punto."
    : `<b style="color:${colorTexto(p.semaforo)}">${mm(p.profundidad_mm)} mm</b> de hondura${p.zona ? ` · zona ${p.zona}` : ""} · a ${mm(p.ancho_mm, 0)} mm del centro del ancho, a ${mm(p.arco_mm / 10, 1)} cm de la vuelta`;
}

function graficaPerfil(xs, ys, ys2, { titulo, ejeX, ejeY, invertir = false, marcas = [] }) {
  const w = 720, h = 230, pl = 46, pr = 16, pt = 16, pb = 34;
  const pares = xs.map((x, i) => [x, ys[i]]).filter(([, y]) => y != null);
  if (pares.length < 2) return `<p class="a3-gris">Sin datos suficientes para la gráfica.</p>`;
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const todos = pares.map((p) => p[1]).concat((ys2 || []).filter((v) => v != null));
  let y0 = Math.min(...todos), y1 = Math.max(...todos);
  if (y1 - y0 < 2) y1 = y0 + 2;
  const X = (x) => pl + ((x - x0) / (x1 - x0 || 1)) * (w - pl - pr);
  const Y = (y) => (invertir ? pt + ((y - y0) / (y1 - y0)) * (h - pt - pb) : h - pb - ((y - y0) / (y1 - y0)) * (h - pt - pb));
  const camino = (arr) => {
    let d = "", dentro = false;
    xs.forEach((x, i) => {
      if (arr[i] == null) return (dentro = false);
      d += `${dentro ? "L" : "M"}${X(x).toFixed(1)},${Y(arr[i]).toFixed(1)}`;
      dentro = true;
    });
    return d;
  };
  const ticks = (a, b, n) => Array.from({ length: n + 1 }, (_, i) => a + ((b - a) * i) / n);
  const tx = ticks(x0, x1, 6).map((x) => `<text x="${X(x)}" y="${h - 14}" class="a3-svg-t" text-anchor="middle">${mm(x, 0)}</text>`).join("");
  const ty = ticks(y0, y1, 4).map((y) => `<line x1="${pl}" x2="${w - pr}" y1="${Y(y)}" y2="${Y(y)}" class="a3-svg-rej"/><text x="${pl - 6}" y="${Y(y) + 4}" class="a3-svg-t" text-anchor="end">${mm(y)}</text>`).join("");
  const mk = marcas.map((m) => `<line x1="${X(m.x)}" x2="${X(m.x)}" y1="${pt}" y2="${h - pb}" class="a3-svg-ref"/><text x="${X(m.x) + 3}" y="${pt + 10}" class="a3-svg-t">${esc(m.t)}</text>`).join("");
  return `<svg class="a3-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(titulo)}">${ty}${mk}
    <path d="${camino(ys)}" class="a3-svg-linea"/>${ys2 ? `<path d="${camino(ys2)}" class="a3-svg-linea2"/>` : ""}${tx}
    <text x="${w - pr}" y="${h - 1}" class="a3-svg-t" text-anchor="end">${esc(ejeX)}</text>
    <text x="4" y="${pt - 4}" class="a3-svg-t">${esc(ejeY)}</text></svg>`;
}

function pintarPerfil() {
  if (!res) return;
  const p = res.perfil;
  let html = `<h3>Perfil de lado a lado (mediana de toda la vuelta)</h3>
    ${graficaPerfil(p.ancho_mm, p.profundidad_mm, null, { titulo: "Profundidad a lo ancho", ejeX: "ancho (mm)", ejeY: "hondura (mm)", invertir: true,
      marcas: [{ x: p.banda_desde_mm, t: "borde" }, { x: p.banda_hasta_mm, t: "borde" }] })}
    <small class="a3-gris">Cada valle es una ranura: su fondo es la hondura que queda. Entre las líneas, la banda de rodadura.</small>
    <h3>Forma de la banda (curvatura)</h3>
    ${graficaPerfil(p.ancho_mm, p.radio_mm, null, { titulo: "Forma de la banda", ejeX: "ancho (mm)", ejeY: "altura (mm)" })}`;
  if (ultimoCorte) {
    const c = ultimoCorte;
    html = `<h3>Tu corte: ${mm(c.largo_mm, 0)} mm · hondura máxima ${mm(c.profundidad_max_mm)} mm</h3>
      ${graficaPerfil(c.distancia_mm, c.altura_mm, null, { titulo: "Perfil del corte", ejeX: "distancia (mm)", ejeY: "altura (mm)" })}
      ${graficaPerfil(c.distancia_mm, c.profundidad_mm, null, { titulo: "Hondura en el corte", ejeX: "distancia (mm)", ejeY: "hondura (mm)", invertir: true })}` + html;
  }
  $("a3-perfil").innerHTML = html;
}

function pintarCalibrar() {
  const p = res.parametros;
  $("a3-escala").value = String(p.escala).replace(".", ",");
  if (p.medida && !$("a3-medida").value) $("a3-medida").value = p.medida;
  const n = res.medida_neumatico;
  $("a3-sugerida").innerHTML = n?.escala_sugerida && Math.abs(n.diferencia_pct) > 1
    ? `Con la medida ${esc(n.texto)} el diámetro debería ser ${mm(n.diametro_mm, 0)} mm y sale ${mm(n.diametro_medido_mm, 0)} mm. Escala sugerida: <b>${mm(n.escala_sugerida, 4)}</b> <button class="a3-mini" id="a3-aplicar">Aplicar</button>`
    : n ? `El diámetro cuadra con ${esc(n.texto)} (${n.diferencia_pct > 0 ? "+" : ""}${mm(n.diferencia_pct)} %).` : "";
  $("a3-aplicar")?.addEventListener("click", () => {
    $("a3-escala").value = String(n.escala_sugerida).replace(".", ",");
    recalcular();
  });
  $("a3-calibrar-dist").onclick = () => {
    const real = parseFloat(($("a3-real").value || "").replace(",", "."));
    if (!ultimaDistancia || !(real > 0)) return;
    $("a3-escala").value = String((real / ultimaDistancia).toFixed(4)).replace(".", ",");
    recalcular();
  };
}

function pintarApi() {
  const base = `${location.origin}/api/escaneos`;
  const id = actual.id;
  $("a3-api").innerHTML = `
    <p>Todo lo de esta página sale de la API (documentación interactiva en <a href="/docs" target="_blank">/docs</a>). Ejemplos en PowerShell:</p>
    <pre>curl.exe -F "archivos=@rueda.glb" ${base}</pre>
    <pre>curl.exe -F "archivos=@rueda.obj" -F "archivos=@rueda.mtl" -F "archivos=@rueda.jpg" ${base}</pre>
    <pre>curl.exe "${base}/${id}/analisis?esperar=120"</pre>
    <pre>curl.exe -X POST -H "Content-Type: application/json" -d '{"escala":1.0,"medida":"205/55 R16"}' ${base}/${id}/analisis</pre>
    <pre>curl.exe "${base}/${id}/medir?u=0.5&v=0.5"</pre>
    <pre>curl.exe "${base}/${id}/perfil?u1=0.5&v1=0.05&u2=0.5&v2=0.95"</pre>
    <pre>curl.exe -o profundidad.png ${base}/${id}/analisis/profundidad.png</pre>
    <p>Sin servidor, desde la línea de comandos:</p>
    <pre>.venv\\Scripts\\python.exe -m backend.escaneo3d rueda.glb --medida "205/55 R16" --salida salida</pre>`;
}
