// Rodi Vision · Ficha de entrada imprimible (PDF)
//
// ficha.html?id=<inspección>[&imprimir=1]
// Mismo esquema que el informe de RODI: datos del vehículo + resumen, detalle de cada daño con su
// foto, neumáticos (si se revisaron) y conformidad del cliente con firmas. Se guarda como PDF con
// la impresión del navegador (Android: «Guardar como PDF»; iPhone: compartir la vista previa).
"use strict";

const API = "/api";
const parametros = new URLSearchParams(location.search);
const id = parametros.get("id");
const $doc = document.getElementById("documento");
const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mmss = (seg) => { seg = Math.max(0, Math.round(seg)); return `${Math.floor(seg / 60)}:${String(seg % 60).padStart(2, "0")}`; };
const mm = (v) => (v == null ? "—" : `${v.toFixed(1).replace(".", ",")} mm`);
const archivo = (n) => `${API}/inspecciones/${encodeURIComponent(id)}/archivos/${encodeURIComponent(n)}`;

// Seguridad del daño → estado en la ficha (como RODI: lo seguro se confirma, lo dudoso se revisa con el cliente).
const CONFIRMADO = new Set(["Alta", "Media-alta"]);
// Marcas poco claras (seguridad Baja / Media-baja): no salen en el documento si recepción no las confirma.
const SEG_POSIBLE = new Set(["Baja", "Media-baja"]);
// Revisión del recepcionista: lo que confirma (o añade a mano) va como confirmado; lo descartado no sale.
const estadoDano = (d) => (d.rev === "confirmado" || CONFIRMADO.has(d.seguridad) ? "Confirmado" : "Pendiente de verificar");
const claseDano = (d) => (d.rev === "confirmado" ? "s-alta" : `s-${NIVEL_SEG[d.seguridad]}`);

function danosEntrada(inf) {
  const ia = inf.ficha?.desperfectos || [];
  const base = ia.reduce((m, d) => Math.max(m, d.num), 0);
  return [
    ...ia.map((d) => ({ ...d, rev: inf.revision_danos?.[d.num] || null })),
    ...(inf.danos_manuales || []).map((d, i) => ({ ...d, num: base + i + 1, rev: "confirmado", manual: true })),
  ].filter((d) => d.rev === "confirmado" || (d.rev !== "descartado" && !SEG_POSIBLE.has(d.seguridad)));
}
const NIVEL_SEG = { Alta: "alta", "Media-alta": "alta", Media: "media", "Media-baja": "baja", Baja: "baja" };

const NOMBRE_POS = { DI: "Delantera izquierda", DD: "Delantera derecha", TI: "Trasera izquierda", TD: "Trasera derecha" };
const ORDEN_POS = ["DI", "DD", "TI", "TD"];
const TEXTO_ESTADO = { ilegal: "Ilegal", cambiar: "Cambiar", planificar: "Planificar cambio", correcto: "Correcto" };

// Mismas posiciones que el esquema de la app (app.js · PUNTO_ZONA): coche visto desde arriba, morro arriba.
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

function esquema(danos, clase = claseDano) {
  const usados = {};
  const puntos = danos.map((d) => {
    const base = PUNTO_ZONA[d.zona_id];
    if (!base) return "";
    const k = (usados[d.zona_id] = (usados[d.zona_id] || 0) + 1) - 1;
    const x = base[0] + (k % 2 ? 9 : 0), y = base[1] + Math.floor((k + 1) / 2) * 9 * (base[1] > 110 ? -1 : 1);
    return `<g class="p ${clase(d)}"><circle cx="${x}" cy="${y}" r="7.5"/><text x="${x}" y="${y + 3.2}" text-anchor="middle">${d.num}</text></g>`;
  }).join("");
  return `<svg class="esquema" viewBox="0 0 140 220" role="img" aria-label="Coche visto desde arriba con los daños numerados">
    <text x="70" y="9" text-anchor="middle" class="rotulo">DELANTE</text>
    ${[[12, 30], [108, 30], [12, 150], [108, 150]].map(([x, y]) => `<rect x="${x}" y="${y}" width="20" height="40" rx="5" fill="#36373A"/>`).join("")}
    <rect x="26" y="14" width="88" height="198" rx="28" fill="#fff" stroke="#8E8E93" stroke-width="2"/>
    <path d="M38 50 Q70 40 102 50 L98 76 Q70 70 42 76 Z" fill="#dfe6f0"/>
    <rect x="40" y="82" width="60" height="64" rx="10" fill="#f0f0f2"/>
    <path d="M42 150 Q70 156 98 150 L100 170 Q70 178 40 170 Z" fill="#dfe6f0"/>
    <rect x="10" y="66" width="10" height="7" rx="2" fill="#8E8E93"/><rect x="120" y="66" width="10" height="7" rx="2" fill="#8E8E93"/>
      <text x="14" y="217" text-anchor="middle" font-size="7" font-weight="700" fill="#636368">IZQ.</text>
      <text x="126" y="217" text-anchor="middle" font-size="7" font-weight="700" fill="#636368">DCHA.</text>
    ${puntos}
  </svg>`;
}

const linea = '<span class="linea"></span>';

function resumenTexto(danos) {
  if (!danos.length) return "No se han detectado desperfectos en el exterior del vehículo en el vídeo de inspección.";
  const conf = danos.filter((d) => estadoDano(d) === "Confirmado").length;
  const pend = danos.length - conf;
  return `Se ${danos.length === 1 ? "ha" : "han"} detectado <b>${danos.length} ${danos.length === 1 ? "desperfecto" : "desperfectos"}</b> en el exterior del vehículo`
    + (conf ? `: ${conf} ${conf === 1 ? "confirmado" : "confirmados"}` : "")
    + (pend ? `${conf ? " y " : ": "}${pend} pendiente${pend === 1 ? "" : "s"} de verificar` : "")
    + "." + (pend ? " Los puntos pendientes de verificar se revisarán junto al cliente antes de firmar." : "");
}

function neumaticos(insp) {
  const filas = ORDEN_POS.map((pos) => {
    const a = insp.analisis?.[pos];
    const d = a && a.dibujo_fiable !== false ? a.dibujo : null;
    if (!d || d.minimo_mm == null) return null;
    return `<tr><td>${NOMBRE_POS[pos]}</td><td>${mm(d.interior_mm)}</td><td>${mm(d.centro_mm)}</td><td>${mm(d.exterior_mm)}</td>
      <td><b>${mm(d.minimo_mm)}</b></td><td class="est-${d.estado}">${TEXTO_ESTADO[d.estado] || "—"}</td></tr>`;
  }).filter(Boolean);
  if (!filas.length) return "";
  return `<h2>Neumáticos</h2>
    <table class="tabla"><thead><tr><th>Rueda</th><th>Interior</th><th>Centro</th><th>Exterior</th><th>Mínimo</th><th>Estado</th></tr></thead>
    <tbody>${filas.join("")}</tbody></table>`;
}

// En el documento del cliente no van las notas técnicas internas (modelo usado, caché, orientación).
const notasCliente = (f) => (f.notas || []).filter((n) => !/^(Analizado con|Orientación:|Ficha de un análisis anterior)/.test(n));

function pagina(contenido, matricula) {
  return `<section class="pagina">
    <header class="cabecera"><b><span class="rodi">RODI</span> MOTOR SERVICES</b><span>Informe de inspección de entrada${matricula ? ` · ${h(matricula)}` : ""}</span></header>
    ${contenido}
    <footer class="pie">Documento generado a partir del vídeo de inspección 360° del vehículo.</footer>
  </section>`;
}

function render(insp, inf) {
  const f = insp.ficha || { desperfectos: [], notas: [] };
  const danos = danosEntrada(inf || insp);
  const matricula = f.matricula || insp.matricula || "";
  const fecha = new Date(insp.creada || Date.now()).toLocaleDateString("es-ES");
  document.title = `Ficha de entrada ${matricula || ""} ${fecha.replaceAll("/", "-")}`.replace(/\s+/g, " ").trim();

  const portada = pagina(`
    <h1>Informe de estado del vehículo</h1>
    <p class="subtitulo">Revisión exterior a la entrada en taller</p>
    <table class="datos">
      <tr><th>Matrícula</th><td>${h(matricula) || linea}</td><th>Fecha del informe</th><td>${fecha}</td></tr>
      <tr><th>Vehículo</th><td>${h(f.vehiculo) || linea}</td><th>Nº de orden</th><td>${linea}</td></tr>
      <tr><th>Recorrido</th><td>${h((f.recorrido || []).join(" › ")) || "—"}</td><th>Kilómetros</th><td>${linea}</td></tr>
      <tr><th>Cliente</th><td>${linea}</td><th>Centro</th><td>${linea}</td></tr>
    </table>
    <div class="resumen">
      <div>
        <h2>Resumen</h2>
        <p>${resumenTexto(danos)}</p>
        ${danos.length ? `<table class="tabla"><thead><tr><th>Nº</th><th>Zona</th><th>Estado</th></tr></thead><tbody>
          ${danos.map((d) => `<tr><td><b>${d.num}</b></td><td>${h(d.zona)}</td><td class="${estadoDano(d) === "Confirmado" ? "conf" : "pend"}">${estadoDano(d)}</td></tr>`).join("")}
        </tbody></table>` : ""}
      </div>
      <figure>${esquema(danos)}
        <figcaption><span class="s-alta">●</span> Confirmado <span class="s-media">●</span> Probable <span class="s-baja">●</span> Dudoso
          <br>Izquierda/derecha del coche, como sentado al volante</figcaption>
      </figure>
    </div>
    ${neumaticos(insp)}`, matricula);

  // Detalle: 3 daños por página.
  const detalles = [];
  for (let i = 0; i < danos.length; i += 3) {
    detalles.push(pagina(`<h2>Detalle de los desperfectos${i ? " (cont.)" : ""}</h2>
      ${danos.slice(i, i + 3).map((d) => `<article class="dano">
        ${d.fotograma ? `<img src="${archivo(d.fotograma)}" alt="Foto del desperfecto ${d.num}">` : `<div class="sin-foto">Sin foto</div>`}
        <div>
          <h3><span class="num">${d.num}</span> ${h(d.zona)}</h3>
          <p>${h(d.descripcion)}</p>
          <p class="estado"><b>Estado:</b> <span class="${estadoDano(d) === "Confirmado" ? "conf" : "pend"}">${estadoDano(d)}</span>
            <span class="seg">${d.manual ? "(añadido en recepción)" : d.rev === "confirmado" ? "(confirmado en recepción)" : `(seguridad ${h(d.seguridad).toLowerCase()})`}</span></p>
          ${d.tiempos?.length ? `<p class="nota">Se ve en el vídeo: ${d.tiempos.map(([a, b]) => `${mmss(a)}${b > a ? `–${mmss(b)}` : ""}`).join(", ")}</p>` : ""}
        </div>
      </article>`).join("")}`, matricula));
  }

  const conformidad = pagina(`
    <h2>Conformidad del cliente</h2>
    <p>El cliente declara haber revisado el vehículo junto al personal del taller y está conforme con el estado
      descrito en este informe a la entrada en taller. Cualquier desperfecto no recogido aquí deberá indicarse
      en el apartado de observaciones antes de firmar.</p>
    <p class="casilla">☐ Conforme con el informe</p>
    <p class="casilla">☐ Conforme con observaciones (indicadas abajo)</p>
    <p class="etiqueta">Observaciones</p>
    <div class="renglones"><span></span><span></span><span></span><span></span></div>
    <div class="firmas">
      ${["Cliente", "Recepción · taller"].map((t) => `<div class="firma"><b>${t}</b>
        <p>Nombre y apellidos</p><p>DNI / NIE</p><p>Fecha</p><p class="alta">Firma</p></div>`).join("")}
    </div>
    ${notasCliente(f).length ? `<p class="etiqueta">Notas del análisis</p><ul class="notas">${notasCliente(f).map((n) => `<li>${h(n)}</li>`).join("")}</ul>` : ""}`,
  matricula);

  $doc.innerHTML = portada + detalles.join("") + paginaSalida(inf, matricula) + conformidad;
}

// Extra: revisión a la SALIDA del taller (qué daños son nuevos respecto a la entrada).
const ESTADO_COMP = { nuevo: ["s-alta", "Nuevo"], revisar: ["s-media", "Revisar"], ya_estaba: ["s-baja", "Ya estaba"] };

function paginaSalida(inf, matricula) {
  const fs = inf?.ficha_salida;
  if (!fs || inf.ficha_salida_estado !== "listo" || fs.errores?.length) return "";
  const comp = Object.fromEntries((inf.comparacion || []).map((c) => [c.num_salida, c]));
  const est = (d) => comp[d.num]?.estado || "nuevo";
  fs.desperfectos = fs.desperfectos.filter((d) => !SEG_POSIBLE.has(d.seguridad));
  const nuevos = fs.desperfectos.filter((d) => est(d) === "nuevo");
  return pagina(`
    <h1>Revisión de salida</h1>
    <p class="subtitulo">Comparación con el estado del vehículo a la entrada en taller</p>
    <div class="resumen">
      <div>
        <h2>Resumen</h2>
        <p>${nuevos.length ? `A la salida se ${nuevos.length === 1 ? "ve <b>1 daño nuevo</b>" : `ven <b>${nuevos.length} daños nuevos</b>`} que no ${nuevos.length === 1 ? "figuraba" : "figuraban"} en la ficha de entrada.`
          : "No se ven daños nuevos respecto a la ficha de entrada."}</p>
        ${fs.desperfectos.length ? `<table class="tabla"><thead><tr><th>Nº</th><th>Zona</th><th>Desperfecto</th><th>Comparación</th></tr></thead><tbody>
          ${fs.desperfectos.map((d) => `<tr><td><b>${d.num}</b></td><td>${h(d.zona)}</td><td>${h(d.descripcion)}</td>
            <td class="${est(d) === "nuevo" ? "conf" : est(d) === "revisar" ? "pend" : ""}">${ESTADO_COMP[est(d)][1]}${comp[d.num]?.num_entrada ? ` (entrada nº ${comp[d.num].num_entrada})` : ""}</td></tr>`).join("")}
        </tbody></table>` : ""}
      </div>
      <figure>${esquema(fs.desperfectos, (d) => ESTADO_COMP[est(d)][0])}
        <figcaption><span class="s-alta">●</span> Nuevo <span class="s-media">●</span> Revisar <span class="s-baja">●</span> Ya estaba</figcaption>
      </figure>
    </div>
    ${nuevos.filter((d) => d.fotograma).slice(0, 2).map((d) => `<article class="dano">
      <img src="${archivo(d.fotograma)}" alt="Foto del daño nuevo ${d.num}">
      <div><h3><span class="num">${d.num}</span> ${h(d.zona)}</h3><p>${h(d.descripcion)}</p><p class="estado"><b>Estado:</b> <span class="conf">Nuevo</span></p></div>
    </article>`).join("")}`, matricula);
}

async function imprimirCuandoCargue() {
  await Promise.all([...document.images].map((img) => (img.complete ? null : new Promise((r) => { img.onload = img.onerror = r; }))));
  if (document.fonts?.ready) await document.fonts.ready;
  window.print();
}

document.getElementById("guardar").onclick = () => window.print();

(async () => {
  if (!id) { $doc.innerHTML = `<p class="cargando">Falta la revisión (abre la ficha desde la app).</p>`; return; }
  try {
    const base = `${API}/inspecciones/${encodeURIComponent(id)}`;
    const [r, ri] = await Promise.all([fetch(base), fetch(`${base}/informe`)]);
    if (!r.ok) throw new Error(`Error ${r.status}`);
    render(await r.json(), ri.ok ? await ri.json() : null);
    if (parametros.get("imprimir") === "1") imprimirCuandoCargue();
  } catch (e) {
    $doc.innerHTML = `<p class="cargando">No se ha podido cargar la revisión: ${h(e.message)}</p>`;
  }
})();
