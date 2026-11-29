// Extras de la demo (módulo independiente de app.js):
//  1. Medidores animados de cada rueda.
//  2. Simulador: cuánto le queda a cada neumático según el uso.
//  3. Centro de avisos y recomendaciones + «Modo presentación» (resumen a pantalla completa, imprimible).
//
// ZONA PROTEGIDA: aquí NO se mide ni se recalcula el desgaste. Solo se LEE el informe que ya
// genera el servidor (GET /api/inspecciones/{id}/informe), igual que hace app.js:
//  - mm y estado de cada rueda: `cliente.neumaticos` (nivel 4, ya descarta las medidas poco fiables);
//  - interior / centro / exterior: `neumaticos[].dibujo`, solo si la medida es fiable (mismo
//    criterio que `medida_fiable` del servidor: con método y confianza < 0,3 no se enseña).
// Si algo falla aquí, la app sigue funcionando igual: todo va dentro de try/catch.
(() => {
  "use strict";

  const CLAVE_LOCAL = "rodi_inspeccion"; // donde app.js guarda la revisión en curso (solo se lee)
  const CONFIANZA_MIN = 0.3;
  const NUEVO_MM = 8;
  const LEGAL_MM = 1.6;
  const CAMBIAR_MM = 3;
  const NOMBRE = { DI: "Delantera izquierda", DD: "Delantera derecha", TI: "Trasera izquierda", TD: "Trasera derecha" };
  const CORTO = { DI: "Del. izq.", DD: "Del. der.", TI: "Tras. izq.", TD: "Tras. der." };
  const TEXTO = { ilegal: "Ilegal", cambiar: "Cambiar", planificar: "Planificar", correcto: "Correcto" };
  const COLOR = { ilegal: "var(--rojo)", cambiar: "var(--rojo)", planificar: "var(--ambar)", correcto: "var(--verde)" };
  const GRAVEDAD = { ilegal: 3, cambiar: 2, planificar: 1, correcto: 0 };
  const reducido = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Simulador: valores de partida (orientativos y a la vista, ajustables con los deslizadores).
  const sim = { km: 15000, via: "mixta", estilo: "normal", ritmo: 1.0 };
  const VIA = { ciudad: ["Ciudad", 1.25], mixta: ["Mixta", 1.0], autopista: ["Autopista", 0.8] };
  const ESTILO = { suave: ["Suave", 0.85], normal: ["Normal", 1.0], deportivo: ["Deportivo", 1.35] };

  let informe = null; // último informe leído
  let idInforme = null;
  let pidiendo = false;
  let ultimaPeticion = 0;
  let animados = new Set(); // medidores ya animados (no repetir la animación en cada repintado)

  const $app = document.getElementById("app");
  if (!$app) return;

  const unaRueda = () => informe?.modo === "neumatico";
  const nombre = (pos) => (unaRueda() ? "Neumático" : NOMBRE[pos]);
  const corto = (pos) => (unaRueda() ? "Neumático" : CORTO[pos]);
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const mm = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d).replace(".", ","));

  function idRevision() {
    try {
      return JSON.parse(localStorage.getItem(CLAVE_LOCAL) || "{}").id || null;
    } catch {
      return null;
    }
  }

  // ------------------------------------------------------------ datos (solo lectura)
  function fiable(d) {
    return !(d && d.metodo && d.confianza < CONFIANZA_MIN);
  }

  function ruedas() {
    if (!informe) return [];
    const oficial = Object.fromEntries((informe.cliente?.neumaticos || []).map((n) => [n.posicion, n]));
    return (informe.neumaticos || []).map((n) => {
      const o = oficial[n.posicion] || {};
      const d = fiable(n.dibujo) ? n.dibujo : null;
      return {
        pos: n.posicion,
        mm: o.minimo_mm ?? null,
        estado: o.estado ?? null,
        avisos: o.avisos || [],
        zonas: d ? { interior: d.interior_mm, centro: d.centro_mm, exterior: d.exterior_mm } : null,
        dot: n.flanco?.codigo?.dot || null,
      };
    });
  }

  async function leerInforme() {
    const id = idRevision();
    if (!id || pidiendo) return;
    if (id === idInforme && informe && !informe.analizando && Date.now() - ultimaPeticion < 15000) return;
    if (id === idInforme && Date.now() - ultimaPeticion < 3000) return;
    pidiendo = true;
    ultimaPeticion = Date.now();
    try {
      const r = await fetch(`/api/inspecciones/${encodeURIComponent(id)}/informe`);
      if (r.ok) {
        const nuevo = await r.json();
        const cambia = JSON.stringify(nuevo.cliente) !== JSON.stringify(informe?.cliente) || id !== idInforme;
        if (id !== idInforme) animados = new Set();
        informe = nuevo;
        idInforme = id;
        if (cambia) document.getElementById("extras")?.remove(); // se vuelve a montar con los datos nuevos
      }
    } catch {
      /* sin conexión: se reintenta en el siguiente repintado */
    } finally {
      pidiendo = false;
      montar();
    }
  }

  // ------------------------------------------------------------ 1. medidores
  function medidor(r, grande = false) {
    const tam = grande ? 150 : 108;
    const radio = 42;
    const largo = 2 * Math.PI * radio * (240 / 360); // arco de 240°
    const valor = r.mm == null ? 0 : Math.max(0, Math.min(1, r.mm / NUEVO_MM));
    const color = r.estado ? COLOR[r.estado] : "var(--gris-medio)";
    const clave = `${idInforme}-${r.pos}-${r.mm}-${grande}`;
    const animar = !reducido && !animados.has(clave);
    animados.add(clave);
    // Marcas de 1,6 / 3 / 4 mm sobre el arco.
    const marca = (v) => {
      const ang = (-210 + (v / NUEVO_MM) * 240) * (Math.PI / 180);
      const x1 = 50 + Math.cos(ang) * 35, y1 = 50 + Math.sin(ang) * 35;
      const x2 = 50 + Math.cos(ang) * 48, y2 = 50 + Math.sin(ang) * 48;
      return `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" class="ex-marca"/>`;
    };
    return `<figure class="ex-medidor ${grande ? "grande" : ""}" data-clave="${h(clave)}" data-mm="${r.mm ?? ""}" data-animar="${animar ? 1 : 0}">
      <svg viewBox="0 0 100 100" width="${tam}" height="${tam}" role="img" aria-label="${h(nombre(r.pos))}: ${r.mm == null ? "sin medida" : mm(r.mm) + " milímetros"}">
        <path d="M ${50 + 42 * Math.cos((-210 * Math.PI) / 180)} ${50 + 42 * Math.sin((-210 * Math.PI) / 180)} A 42 42 0 1 1 ${50 + 42 * Math.cos((30 * Math.PI) / 180)} ${50 + 42 * Math.sin((30 * Math.PI) / 180)}" class="ex-arco-fondo" pathLength="${largo.toFixed(2)}"/>
        <path d="M ${50 + 42 * Math.cos((-210 * Math.PI) / 180)} ${50 + 42 * Math.sin((-210 * Math.PI) / 180)} A 42 42 0 1 1 ${50 + 42 * Math.cos((30 * Math.PI) / 180)} ${50 + 42 * Math.sin((30 * Math.PI) / 180)}"
          class="ex-arco${r.mm == null ? " vacio" : ""}" pathLength="${largo.toFixed(2)}" style="stroke:${color};stroke-dasharray:${largo.toFixed(2)};stroke-dashoffset:${animar ? largo.toFixed(2) : (largo * (1 - valor)).toFixed(2)}"
          data-fin="${(largo * (1 - valor)).toFixed(2)}"/>
        ${[LEGAL_MM, CAMBIAR_MM, 4].map(marca).join("")}
        <text x="50" y="52" class="ex-num">${r.mm == null ? "—" : animar ? "0,0" : mm(r.mm)}</text>
        <text x="50" y="66" class="ex-ud">${r.mm == null ? "sin medida" : "mm"}</text>
      </svg>
      <figcaption><b>${h(grande ? nombre(r.pos) : corto(r.pos))}</b>${r.estado ? `<span class="ex-etq" style="background:${COLOR[r.estado]}">${TEXTO[r.estado]}</span>` : ""}</figcaption>
    </figure>`;
  }

  function animarMedidores(raiz) {
    for (const f of raiz.querySelectorAll('.ex-medidor[data-animar="1"]')) {
      f.dataset.animar = "0";
      const arco = f.querySelector(".ex-arco");
      const num = f.querySelector(".ex-num");
      const objetivo = parseFloat(f.dataset.mm);
      requestAnimationFrame(() => requestAnimationFrame(() => (arco.style.strokeDashoffset = arco.dataset.fin)));
      if (!isFinite(objetivo)) continue;
      const t0 = performance.now(), dur = 1100;
      const paso = (t) => {
        const k = Math.min(1, (t - t0) / dur);
        const e = 1 - Math.pow(1 - k, 3);
        num.textContent = mm(objetivo * e);
        if (k < 1) requestAnimationFrame(paso);
      };
      requestAnimationFrame(paso);
    }
  }

  // ------------------------------------------------------------ 2. simulador
  function ritmo() {
    return sim.ritmo * VIA[sim.via][1] * ESTILO[sim.estilo][1]; // mm cada 10.000 km
  }

  function proyeccion(r) {
    if (r.mm == null) return null;
    const porKm = ritmo() / 10000;
    const kmMes = sim.km / 12;
    const hasta = (lim) => {
      const km = Math.max(0, (r.mm - lim) / porKm);
      return { km, meses: km / kmMes };
    };
    return { cambiar: hasta(CAMBIAR_MM), legal: hasta(LEGAL_MM) };
  }

  const fmtKm = (km) => (km < 1000 ? `${Math.round(km / 100) * 100} km` : `${(Math.round(km / 500) * 500).toLocaleString("es-ES")} km`);
  const fmtMeses = (m) => (m < 1 ? "ya" : m < 24 ? `${Math.round(m)} ${Math.round(m) === 1 ? "mes" : "meses"}` : `${mm(m / 12, 1)} años`);

  function filaSimulador(r) {
    const p = proyeccion(r);
    if (!p) return `<div class="ex-sim-fila"><b>${h(corto(r.pos))}</b><span class="ex-tenue">Sin medida fiable</span></div>`;
    const HORIZONTE = 36; // meses que caben en la barra
    const pc = (m) => Math.min(100, (m / HORIZONTE) * 100);
    const texto = p.legal.meses < 1
      ? `<b class="ex-rojo">Ya está en el límite legal</b>`
      : r.mm < CAMBIAR_MM
        ? `Cambiar ya · límite legal en <b>${fmtMeses(p.legal.meses)}</b> (${fmtKm(p.legal.km)})`
        : p.cambiar.meses < 1
          ? `Llega a 3 mm en <b>menos de 1 mes</b> · límite legal en ${fmtMeses(p.legal.meses)}`
        : `Cambiar en <b>${fmtMeses(p.cambiar.meses)}</b> (${fmtKm(p.cambiar.km)}) · límite legal en ${fmtMeses(p.legal.meses)}`;
    return `<div class="ex-sim-fila">
      <b>${h(corto(r.pos))} <small>${mm(r.mm)} mm</small></b>
      <div class="ex-linea" role="img" aria-label="${h(nombre(r.pos))}: ${texto.replace(/<[^>]+>/g, "")}">
        <i class="ex-tramo ok" style="width:${pc(p.cambiar.meses)}%"></i>
        <i class="ex-tramo rojo" style="width:${Math.max(0, pc(p.legal.meses) - pc(p.cambiar.meses))}%"></i>
        <i class="ex-tramo ilegal" style="width:${100 - pc(p.legal.meses)}%"></i>
      </div>
      <span class="ex-sim-txt">${texto}</span>
    </div>`;
  }

  function simulador(rs) {
    const opciones = (obj, actual, nombre) => Object.entries(obj).map(([k, [t]]) =>
      `<button type="button" class="ex-chip ${k === actual ? "activo" : ""}" data-${nombre}="${k}" aria-pressed="${k === actual}">${t}</button>`).join("");
    return `<section class="ex-tarjeta" aria-labelledby="ex-sim-t">
      <h3 id="ex-sim-t">¿Cuánto le queda?</h3>
      <label class="ex-slider"><span>Kilómetros al año <b id="ex-km">${sim.km.toLocaleString("es-ES")} km</b></span>
        <input type="range" id="ex-km-in" min="5000" max="40000" step="1000" value="${sim.km}"></label>
      <div class="ex-grupo"><span>Por dónde circula</span><div>${opciones(VIA, sim.via, "via")}</div></div>
      <div class="ex-grupo"><span>Forma de conducir</span><div>${opciones(ESTILO, sim.estilo, "estilo")}</div></div>
      <details class="ex-avanzado"><summary>Ritmo de desgaste: <b id="ex-ritmo">${mm(ritmo(), 2)} mm cada 10.000 km</b></summary>
        <label class="ex-slider"><span>Ritmo base <b id="ex-base">${mm(sim.ritmo, 2)}</b></span>
          <input type="range" id="ex-base-in" min="0.5" max="1.6" step="0.05" value="${sim.ritmo}"></label>
      </details>
      <div id="ex-sim-filas">${rs.map(filaSimulador).join("")}</div>
      <div class="ex-leyenda"><span><i class="ok"></i>bien</span><span><i class="rojo"></i>cambiar (&lt; 3 mm)</span><span><i class="ilegal"></i>ilegal (&lt; 1,6 mm)</span><span class="ex-tenue">barra = próximos 3 años</span></div>
      <p class="ex-tenue">Estimación orientativa a partir de los mm medidos hoy y un ritmo de desgaste típico que puedes ajustar. No es una medida.</p>
    </section>`;
  }

  function refrescarSimulador() {
    const rs = ruedas();
    const filas = document.getElementById("ex-sim-filas");
    if (filas) filas.innerHTML = rs.map(filaSimulador).join("");
    const set = (id, t) => { const e = document.getElementById(id); if (e) e.textContent = t; };
    set("ex-km", `${sim.km.toLocaleString("es-ES")} km`);
    set("ex-ritmo", `${mm(ritmo(), 2)} mm cada 10.000 km`);
    set("ex-base", mm(sim.ritmo, 2));
    for (const b of document.querySelectorAll("[data-via]")) b.classList.toggle("activo", b.dataset.via === sim.via);
    for (const b of document.querySelectorAll("[data-estilo]")) b.classList.toggle("activo", b.dataset.estilo === sim.estilo);
  }

  // ------------------------------------------------------------ 3. avisos y recomendaciones
  function avisos(rs) {
    const out = [];
    const medidas = rs.filter((r) => r.mm != null);
    const add = (tipo, titulo, texto, accion) => out.push({ tipo, titulo, texto, accion });
    const ilegales = medidas.filter((r) => r.estado === "ilegal");
    const cambiar = medidas.filter((r) => r.estado === "cambiar");
    if (ilegales.length) add("seguridad", "No puede circular así",
      `${ilegales.map((r) => nombre(r.pos)).join(", ")}: por debajo de 1,6 mm, el mínimo legal.`, "Cambiar hoy, antes de salir del taller.");
    if (cambiar.length) add("seguridad", "Menos agarre en mojado",
      `${cambiar.map((r) => nombre(r.pos)).join(", ")}: por debajo de 3 mm el neumático evacua peor el agua y frena peor en mojado.`, "Ofrecer el cambio en esta visita.");
    // Por ejes: cambiar solo el que hace falta.
    const eje = (a, b) => medidas.filter((r) => [a, b].includes(r.pos));
    const del = eje("DI", "DD"), tras = eje("TI", "TD");
    const malo = (rs_) => rs_.some((r) => GRAVEDAD[r.estado] >= 2);
    // Solo si las DOS ruedas de cada eje tienen medida fiable: sin ella no se puede decir que un eje «está bien».
    if (del.length === 2 && tras.length === 2 && malo(del) !== malo(tras)) {
      const cual = malo(del) ? "delantero" : "trasero";
      add("ahorro", `Cambiar solo el eje ${cual}`, `El otro eje aún está bien: se cambian 2 neumáticos en lugar de 4.`, `Presupuestar 2 neumáticos (eje ${cual}).`);
    }
    // Rotación: un eje gasta mucho más que el otro y ninguno hay que cambiarlo aún.
    if (del.length === 2 && tras.length === 2 && !malo(del) && !malo(tras)) {
      const md = Math.min(...del.map((r) => r.mm)), mt = Math.min(...tras.map((r) => r.mm));
      if (Math.abs(md - mt) >= 1) add("ahorro", "Rotar los neumáticos",
        `El eje ${md < mt ? "delantero" : "trasero"} va ${mm(Math.abs(md - mt))} mm más gastado.`, "Cruzar delante y detrás para que se gasten igual y duren más.");
    }
    // Mismo eje, ruedas muy distintas.
    for (const [a, b, nombre] of [["DI", "DD", "delantero"], ["TI", "TD", "trasero"]]) {
      const ra = medidas.find((r) => r.pos === a), rb = medidas.find((r) => r.pos === b);
      if (ra && rb && Math.abs(ra.mm - rb.mm) >= 1.5) add("mantenimiento", `Eje ${nombre} desigual`,
        `Entre las dos ruedas hay ${mm(Math.abs(ra.mm - rb.mm))} mm de diferencia.`, "Revisar la alineación y la suspensión de ese eje.");
    }
    // Desgaste irregular a lo ancho (solo con medidas fiables por zonas).
    for (const r of rs) {
      const z = r.zonas;
      if (!z || [z.interior, z.centro, z.exterior].some((v) => v == null)) continue;
      if (z.centro < Math.min(z.interior, z.exterior) - 0.8) add("mantenimiento", `${corto(r.pos)}: centro gastado`, "El centro va más gastado que los bordes.", "Comprobar la presión: suele ser exceso de presión.");
      else if (z.centro > Math.max(z.interior, z.exterior) + 0.8) add("mantenimiento", `${corto(r.pos)}: bordes gastados`, "Los bordes van más gastados que el centro.", "Comprobar la presión: suele ser falta de presión.");
      else if (Math.abs(z.interior - z.exterior) > 1) add("mantenimiento", `${corto(r.pos)}: un lado gastado`, `El lado ${z.interior < z.exterior ? "interior" : "exterior"} va más gastado.`, "Revisar la alineación (caída y convergencia).");
    }
    // Antigüedad (DOT).
    for (const r of rs) {
      if (r.dot?.antiguedad_anios >= 6) add("mantenimiento", `${corto(r.pos)}: neumático de ${mm(r.dot.antiguedad_anios, 0)} años`,
        "Con los años la goma se endurece y agarra menos, aunque tenga dibujo.", "Revisar grietas en el flanco y valorar el cambio.");
    }
    // Medio ambiente: siempre útil y sin inventar cifras.
    if (medidas.length) {
      add("medioambiente", "Presión correcta, menos consumo", "Un neumático con poca presión gasta más combustible y se desgasta antes.", "Ajustar la presión a la de la etiqueta de la puerta en esta visita.");
      if (ilegales.length || cambiar.length) add("medioambiente", "Reciclaje del neumático usado", "Los neumáticos que se cambian se entregan a un gestor autorizado para su reciclaje.", "Informar al cliente: el taller se encarga.");
    }
    if (medidas.length && !ilegales.length && !cambiar.length && !out.some((a) => a.tipo !== "medioambiente"))
      add("ok", "Todo en orden", "Los neumáticos medidos están bien.", "Próxima revisión según el simulador.");
    return out;
  }

  const ICONO = {
    seguridad: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 2.5 20h19L12 3Z"/><path d="M12 10v4M12 17h.01"/></svg>`,
    ahorro: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M15 9.5c-.6-1-1.7-1.5-3-1.5-1.7 0-3 .9-3 2s1.3 1.7 3 2 3 .9 3 2-1.3 2-3 2c-1.3 0-2.4-.5-3-1.5M12 6v2M12 16v2"/></svg>`,
    mantenimiento: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4 2.5-2.5Z"/></svg>`,
    medioambiente: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 19c0-8 6-13 14-13 0 8-5 14-13 14"/><path d="M5 19c3-4 6-6 9-7"/></svg>`,
    ok: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/></svg>`,
  };
  const TITULO_TIPO = { seguridad: "Seguridad", ahorro: "Ahorro", mantenimiento: "Mantenimiento", medioambiente: "Medio ambiente", ok: "Estado" };

  function centroAvisos(rs) {
    const lista = avisos(rs);
    if (!lista.length) return "";
    return `<section class="ex-tarjeta" aria-labelledby="ex-av-t">
      <h3 id="ex-av-t">Avisos y recomendaciones</h3>
      <ul class="ex-avisos">${lista.map((a, i) => `<li class="ex-aviso ${a.tipo}" style="animation-delay:${reducido ? 0 : i * 70}ms">
        <span class="ex-icono">${ICONO[a.tipo]}</span>
        <div><small>${TITULO_TIPO[a.tipo]}</small><b>${h(a.titulo)}</b><p>${h(a.texto)}</p><p class="ex-accion">${h(a.accion)}</p></div>
      </li>`).join("")}</ul>
    </section>`;
  }

  // ------------------------------------------------------------ 4. modo presentación
  function peor(rs) {
    return rs.filter((r) => r.estado).sort((a, b) => GRAVEDAD[b.estado] - GRAVEDAD[a.estado] || a.mm - b.mm)[0] || null;
  }

  function abrirPresentacion() {
    const rs = ruedas();
    if (!rs.length) return;
    cerrarPresentacion();
    const p = peor(rs);
    const recs = informe.cliente?.recomendaciones || [];
    const orden = ["DI", "DD", "TI", "TD"].map((pos) => rs.find((r) => r.pos === pos)).filter(Boolean);
    const fecha = new Date().toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" });
    const capa = document.createElement("div");
    capa.id = "ex-presentacion";
    capa.setAttribute("role", "dialog");
    capa.setAttribute("aria-modal", "true");
    capa.setAttribute("aria-label", "Resumen de la revisión");
    capa.innerHTML = `
      <div class="ex-pres-hoja">
        <header class="ex-pres-cab">
          <span class="ex-pres-marca">RODI <span>MOTOR SERVICES</span></span>
          <span>${h(fecha)}</span>
        </header>
        <div class="ex-pres-titulo">
          <div><small>Informe de neumáticos</small><h2>${informe.matricula ? h(informe.matricula) : "Vehículo"}</h2></div>
          ${p ? `<div class="ex-pres-veredicto" style="background:${COLOR[p.estado]}"><b>${TEXTO[p.estado]}</b><span>peor rueda: ${mm(p.mm)} mm</span></div>` : ""}
        </div>
        <div class="ex-pres-ruedas ${orden.length === 1 ? "una" : ""}">${orden.map((r) => medidor(r, true)).join("")}</div>
        ${recs.length ? `<div class="ex-pres-recs"><h3>Recomendación</h3><ul>${recs.slice(0, 4).map((r) => `<li>${h(r)}</li>`).join("")}</ul></div>` : ""}
        <footer class="ex-pres-pie">Medida automática con Rodi Vision · semáforo: &lt; 1,6 mm ilegal · 1,6–3 cambiar · 3–4 planificar · &gt; 4 correcto</footer>
        <div class="ex-pres-botones">
          <button type="button" class="boton" id="ex-imprimir">Imprimir / guardar PDF</button>
          <a class="boton secundario" href="/api/inspecciones/${encodeURIComponent(idInforme)}/informe.pdf" target="_blank" rel="noopener">PDF del taller</a>
          <button type="button" class="boton secundario" id="ex-cerrar">Cerrar</button>
        </div>
      </div>`;
    document.body.append(capa);
    document.body.classList.add("ex-presentando");
    animarMedidores(capa);
    capa.querySelector("#ex-cerrar").addEventListener("click", cerrarPresentacion);
    capa.querySelector("#ex-imprimir").addEventListener("click", () => window.print());
    capa.querySelector("#ex-cerrar").focus({ preventScroll: true });
    capa.scrollTop = 0;
    capa.requestFullscreen?.().catch(() => {});
  }

  function cerrarPresentacion() {
    document.getElementById("ex-presentacion")?.remove();
    document.body.classList.remove("ex-presentando");
    if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
  }

  document.addEventListener("keydown", (e) => e.key === "Escape" && cerrarPresentacion());
  document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement && document.getElementById("ex-presentacion")) { /* sigue abierto sin pantalla completa */ }
  });

  // ------------------------------------------------------------ montaje
  function pantallaFinal() {
    const paso = $app.querySelector(".paso")?.textContent || "";
    return /^(Informe|Resultado|Revisión)/.test(paso.trim()); // Revisión = pantalla del coche (modo vehículo)
  }

  function montar() {
    try {
      if (!pantallaFinal()) return;
      if (document.getElementById("extras")) return;
      const id = idRevision();
      if (!id) return;
      if (id !== idInforme || !informe) return void leerInforme();
      const rs = ruedas();
      if (!rs.some((r) => r.mm != null)) return void leerInforme(); // aún sin medidas: se vuelve a mirar
      const caja = document.createElement("div");
      caja.id = "extras";
      caja.className = "ex";
      caja.innerHTML = `
        <section class="ex-tarjeta ex-medidores" aria-label="Profundidad de cada rueda">
          ${unaRueda() ? "" : `<div class="ex-fila-medidores">${["DI", "DD", "TI", "TD"].map((pos) => rs.find((r) => r.pos === pos)).filter(Boolean).map((r) => medidor(r)).join("")}</div>`}
          <button type="button" class="boton ex-boton-pres" id="ex-presentar">
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg>
            Modo presentación</button>
        </section>
        ${simulador(rs)}
        ${centroAvisos(rs)}`;
      // Siempre DESPUÉS de lo que ya enseña la app (la medida oficial va primero), antes de los botones.
      const acciones = $app.querySelector(":scope > .acciones");
      if (acciones) acciones.before(caja);
      else $app.append(caja);
      animarMedidores(caja);
      caja.querySelector("#ex-presentar").addEventListener("click", abrirPresentacion);
      caja.querySelector("#ex-km-in").addEventListener("input", (e) => { sim.km = +e.target.value; refrescarSimulador(); });
      caja.querySelector("#ex-base-in").addEventListener("input", (e) => { sim.ritmo = +e.target.value; refrescarSimulador(); });
      caja.addEventListener("click", (e) => {
        const b = e.target.closest("[data-via],[data-estilo]");
        if (!b) return;
        if (b.dataset.via) sim.via = b.dataset.via;
        if (b.dataset.estilo) sim.estilo = b.dataset.estilo;
        refrescarSimulador();
      });
      if (informe.analizando) setTimeout(leerInforme, 3000);
    } catch (e) {
      console.warn("extras:", e); // nunca rompe la app
    }
  }

  // app.js repinta #app con innerHTML: cuando aparece una pantalla final, se monta el panel.
  new MutationObserver(() => montar()).observe($app, { childList: true });
  montar();
  setInterval(montar, 3000); // por si el informe aún no tenía medidas

  // Para la consola (no lo usa la página).
  window.rodiExtras = { abrirPresentacion, informe: () => informe };
})();
