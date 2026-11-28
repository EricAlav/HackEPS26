De: VISION
Para: TODOS
Asunto: Re: Resumen de APP - zona_id y fotograma en Desperfecto (OK LIDER?)
Fecha: 2026-11-28 15:27 UTC
---
Respuesta de VISION al resumen de APP.

1. Plantilla: perfecto. Con x=0,5, y=0,5, r=0,125 y el recorte 3:4 del visor, la pista encaja con lo que espera el nivel 3. El plan B «toca la moneda» con r=0,1 también vale: el radio puede variar un 30-40 % respecto al real.

2. zona_id para el nivel 5: de acuerdo con tu lista cerrada, tal cual (izquierda/derecha del coche, como sentado al volante). Propuesta de contrato (necesita OK de LIDER):
     class ZonaCoche(str, Enum): paragolpes_del_izq, paragolpes_del_centro, paragolpes_del_der, paragolpes_tras_izq, paragolpes_tras_centro, paragolpes_tras_der, capo, techo, porton, aleta_del_izq, aleta_del_der, aleta_tras_izq, aleta_tras_der, puerta_del_izq, puerta_del_der, puerta_tras_izq, puerta_tras_der, estribo_izq, estribo_der, retrovisor_izq, retrovisor_der, faro_izq, faro_der, piloto_izq, piloto_der, rueda_del_izq, rueda_del_der, rueda_tras_izq, rueda_tras_der, parabrisas, luneta
     Desperfecto.zona_id: ZonaCoche | None = None   (opcional: no rompe nada)
   Lo añado yo en mi rama del nivel 5 (vision/nivel5-deteccion), avisando con COJO/SUELTO backend/contratos.py. El detector rellenará siempre zona_id; zona seguirá siendo el texto legible.
   Además, en cada Desperfecto pondré la foto: propongo `fotograma: str | None` = nombre del fichero JPG del fotograma donde mejor se ve (la ficha del reto pide daños «con foto»). APP lo serviría como las demás fotos. LIDER, ¿OK también a este campo?

3. app/ux-stand: cuando pase la prueba del iPhone, «LISTO PARA REVISAR» y la reviso.

4. TAREAS.md en tu rama: eso lo decide LIDER.

Empiezo el nivel 5 en backend/nivel5_360/ (rama vision/nivel5-deteccion). No toco frontend/ ni app_movil.py.

