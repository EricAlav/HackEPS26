// Rodi Vision · nivel de ángulo para las fotos de la banda (nivel 3).
//
// Por qué: con la moneda de canto en la ranura, lo que tapa la parte de abajo de la moneda es el borde
// de la goma que hay DELANTE (a unos mm de la moneda). Si la foto se hace desde arriba, se ve "por encima"
// de ese borde y la moneda parece menos hundida: unos 0,1 mm de error por cada grado (con 3-6 mm entre
// el borde y la moneda). Por eso las monedas "dependían del ángulo".
//
// Solución: la línea de visión hacia el borde de la goma tiene que ir RASANTE a la banda.
//   1) Calibrar: el móvil se apoya plano sobre la banda, junto a donde va la moneda → normal de la banda.
//   2) Al encuadrar: eje de la cámara (−z del móvil) ⟂ normal  ⇔  ε = asin(cámara · normal) ≈ 0.
//      Como la línea "borde de la goma" de la plantilla está en el CENTRO de la foto, ε ≈ 0 garantiza
//      que el rayo hacia el borde es rasante, sea cual sea la postura del neumático (en el coche, de pie
//      o tumbado), porque todo se mide respecto a la banda, no respecto al suelo.
// Sensores: evento "deviceorientation" (relativo, giroscopio + acelerómetro; no usa la brújula, que se
// vuelve loca junto a un coche). Matriz W3C: R = Rz(α)·Rx(β)·Ry(γ), del móvil a la Tierra.
"use strict";

const Nivel = (() => {
  const RAD = Math.PI / 180;
  const TOLERANCIA = 2; // grados: ~0,2 mm de error como mucho
  const FOCAL = 1.05; // focal aproximada de la cámara principal, en anchos de la foto 3:4 (para dibujar)

  const est = {
    R: null, t: 0, alAparecer: null, // última orientación
    normales: {}, // clave de la foto → normal de la banda (Tierra)
    saltados: {}, // clave → el usuario ha decidido no usar el nivel en esa foto
    eps: null, // ángulo suavizado (grados)
  };

  function matriz(a, b, g) {
    const [ca, sa, cb, sb, cg, sg] = [Math.cos(a * RAD), Math.sin(a * RAD), Math.cos(b * RAD), Math.sin(b * RAD), Math.cos(g * RAD), Math.sin(g * RAD)];
    // Rz(a)·Rx(b)·Ry(g)
    return [
      [ca * cg - sa * sb * sg, -sa * cb, ca * sg + sa * sb * cg],
      [sa * cg + ca * sb * sg, ca * cb, sa * sg - ca * sb * cg],
      [-cb * sg, sb, cb * cg],
    ];
  }
  const columnaZ = (R) => [R[0][2], R[1][2], R[2][2]]; // pantalla del móvil, en la Tierra
  const dot = (u, v) => u[0] * v[0] + u[1] * v[1] + u[2] * v[2];
  const norm = (u) => { const l = Math.hypot(...u) || 1; return u.map((x) => x / l); };
  const aMovil = (R, v) => [0, 1, 2].map((i) => R[0][i] * v[0] + R[1][i] * v[1] + R[2][i] * v[2]); // Rᵀ·v

  window.addEventListener("deviceorientation", (e) => {
    if (e.alpha == null || e.beta == null || e.gamma == null) return;
    const primera = !est.R;
    est.R = matriz(e.alpha, e.beta, e.gamma);
    est.t = performance.now();
    if (primera && est.alAparecer) est.alAparecer();
  });

  // iOS pide permiso, y SOLO dentro de un toque del usuario: llamar al principio del manejador del clic.
  function pedirPermiso() {
    const D = window.DeviceOrientationEvent;
    if (D && typeof D.requestPermission === "function") return D.requestPermission().catch(() => "denied");
    return Promise.resolve("granted");
  }

  const hay = () => !!est.R && performance.now() - est.t < 1500;

  // Media de ~0,6 s con el móvil apoyado. Falla si se ha movido (> 1,5°).
  function calibrar(k, duracion = 600) {
    return new Promise((ok, mal) => {
      if (!hay()) return mal(new Error("Este móvil no da la inclinación"));
      const muestras = [];
      const t0 = performance.now();
      const tomar = () => {
        if (est.R) muestras.push(columnaZ(est.R));
        if (performance.now() - t0 < duracion) return setTimeout(tomar, 30);
        const n = norm(muestras.reduce((s, v) => s.map((x, i) => x + v[i]), [0, 0, 0]));
        const peor = Math.max(...muestras.map((v) => Math.acos(Math.min(1, dot(v, n))) / RAD));
        if (muestras.length < 5 || peor > 1.5) return mal(new Error("El móvil se ha movido: déjalo quieto sobre la banda y vuelve a tocar «Listo»"));
        // La banda tiene que estar arriba (móvil casi horizontal): con el neumático tumbado, la moneda
        // queda plana y habría que hacer la foto mirando al techo o al suelo.
        if (Math.abs(n[2]) < 0.8) return mal(new Error("El móvil no está horizontal: pon el neumático DE PIE y apoya el móvil encima de la banda, arriba del todo"));
        est.normales[k] = n;
        delete est.saltados[k];
        est.eps = null;
        ok(n);
      };
      tomar();
    });
  }

  // Estado actual respecto a la banda calibrada para la foto k, o null si no aplica.
  //   eps: grados entre el eje de la cámara y la banda (0 = rasante)
  //   yHorizonte: dónde se dibuja la línea de nivel (viewBox 300×400; 200 = centro = línea de la goma)
  //   girado: la banda no sale horizontal en la foto (móvil de lado)
  function lectura(k) {
    const n = est.normales[k];
    if (!n || !hay()) return null;
    const camara = columnaZ(est.R).map((x) => -x); // la cámara trasera mira por la espalda del móvil
    const crudo = Math.asin(Math.max(-1, Math.min(1, dot(camara, n)))) / RAD;
    est.eps = est.eps == null ? crudo : est.eps + 0.35 * (crudo - est.eps); // suavizado
    const np = aMovil(est.R, n); // normal vista desde el móvil (x derecha, y arriba de la pantalla)
    const girado = Math.abs(np[1]) < 0.75 * Math.hypot(np[0], np[1]);
    const signo = np[1] >= 0 ? 1 : -1;
    // El horizonte de la banda sube en la foto cuando la cámara mira hacia la goma (eps < 0).
    const yHorizonte = 200 - signo * FOCAL * 300 * Math.tan(-est.eps * RAD);
    return { eps: est.eps, girado, ok: !girado && Math.abs(est.eps) <= TOLERANCIA, yHorizonte: Math.max(8, Math.min(392, yHorizonte)) };
  }

  return {
    est, pedirPermiso, hay, calibrar, lectura, TOLERANCIA,
    calibrado: (k) => !!est.normales[k],
    saltar: (k) => { est.saltados[k] = true; },
    saltado: (k) => !!est.saltados[k],
    olvidar: (k) => { delete est.normales[k]; est.eps = null; },
    reiniciar: () => { est.normales = {}; est.saltados = {}; est.eps = null; },
  };
})();
