"""Nivel 5 sin llamar a la API: zonas, fichas de RODI, ficha a partir de lo que ve Gemini
(cliente falso), fotos de los daños y comparación con las fichas anotadas."""
import shutil
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from backend.contratos import Desperfecto, FichaEntrada, Seguridad
from backend.nivel5_360 import analizar_video, construir_ficha
from backend.nivel5_360.banco import comparar
from backend.nivel5_360.deteccion import DanoVideo, LecturaVideo
from backend.nivel5_360.ficha_txt import parsear_ficha, parsear_tiempos
from backend.contratos import ZonaCoche
from backend.nivel5_360.zonas import compatibles, zona_desde_texto

VIDEOS = Path(__file__).resolve().parent.parent / "data" / "videos-360"


# ------------------------------------------------------------------- zonas


@pytest.mark.parametrize("texto,zona", [
    ("Puerta delantera derecha, zona delantera", ZonaCoche.puerta_del_der),
    ("Paragolpes trasero, centro", ZonaCoche.paragolpes_tras_centro),
    ("Paragolpes delantero, esquina dcha.", ZonaCoche.paragolpes_del_der),
    ("Bajo de puerta / estribo izquierdo", ZonaCoche.estribo_izq),
    ("Llanta delantera derecha", ZonaCoche.rueda_del_der),
    ("Capó", ZonaCoche.capo),
    ("Portón trasero, a la izquierda del logo", ZonaCoche.porton),
    ("Retrovisor derecho", ZonaCoche.retrovisor_der),
    ("algo raro", None),
])
def test_zona_desde_texto(texto, zona):
    assert zona_desde_texto(texto) == zona


def test_zonas_compatibles():
    assert compatibles(ZonaCoche.paragolpes_tras_der, ZonaCoche.piloto_der)
    assert compatibles(ZonaCoche.paragolpes_tras_centro, ZonaCoche.paragolpes_tras_der)
    assert not compatibles(ZonaCoche.paragolpes_tras_der, ZonaCoche.paragolpes_del_der)
    assert not compatibles(ZonaCoche.puerta_del_izq, ZonaCoche.puerta_del_der)


# ------------------------------------------------------------ fichas de RODI

FICHA = """FICHA DE ENTRADA - DESPERFECTOS DETECTADOS
Vehículo: Renault Clio V (azul)
Matrícula: 1543 LBN
Recorrido: trasera > lateral izquierdo > frontal
#  | Zona | Desperfecto | Seguridad | Dónde se ve
---|------|-------------|-----------|-------------
1  | Paragolpes delantero, esquina izquierda | Rozaduras | Media | 0:10-0:13
2  | Techo (entero) | Pintura quemada | Alta | Todo el vídeo
3  | Retrovisores (los dos) | Descoloridos | Media-alta | 0:10-0:14 y 0:46-0:48
Notas:
- Coche mojado.
"""


def test_parsear_ficha():
    f = parsear_ficha(FICHA)
    assert f.vehiculo == "Renault Clio V (azul)" and f.matricula == "1543 LBN"
    assert f.recorrido == ["trasera", "lateral izquierdo", "frontal"]
    assert [d.num for d in f.desperfectos] == [1, 2, 3]
    assert f.desperfectos[0].tiempos == [(10, 13)] and f.desperfectos[1].seguridad == Seguridad.ALTA
    assert f.desperfectos[2].tiempos == [(10, 14), (46, 48)] and f.notas == ["Coche mojado."]


def test_parsear_tiempos_sueltos():
    assert parsear_tiempos("0:00 y 1:14") == [(0, 0), (74, 74)]


@pytest.mark.skipif(not (VIDEOS / "jordi.txt").exists(), reason="datos de RODI no disponibles (data/ no está en git)")
def test_fichas_reales_de_rodi():
    esperados = {"angel": 2, "bea": 3, "elisenda": 6, "jordi": 10, "sergi": 8}
    for nombre, n in esperados.items():
        f = parsear_ficha((VIDEOS / f"{nombre}.txt").read_text(encoding="utf-8"))
        assert len(f.desperfectos) == n
        assert all(zona_desde_texto(d.zona) for d in f.desperfectos)


# --------------------------------------------- ficha a partir de lo que ve Gemini


def video_sintetico(ruta: Path, segundos=4, fps=10):
    w = cv2.VideoWriter(str(ruta), cv2.VideoWriter_fourcc(*"mp4v"), fps, (160, 120))
    for i in range(segundos * fps):
        img = np.full((120, 160, 3), (i * 5) % 255, np.uint8)
        w.write(img)
    w.release()
    return ruta


LECTURA = LecturaVideo(
    vehiculo="Toyota C-HR (gris)", recorrido=["frontal", "lateral izquierdo"],
    desperfectos=[
        DanoVideo(zona_id=ZonaCoche.puerta_del_der, zona="Puerta delantera derecha", descripcion="Picotazos",
                  seguridad=Seguridad.MEDIA, inicio_s=2.5, fin_s=3.0, mejor_s=2.8),
        DanoVideo(zona_id=ZonaCoche.paragolpes_del_izq, zona="Paragolpes delantero, esquina izquierda",
                  descripcion="Rayada", seguridad=Seguridad.MEDIA_BAJA, inicio_s=0.5, fin_s=99, mejor_s=50),
    ],
)


def test_construir_ficha_ordena_numera_y_saca_fotos(tmp_path):
    ruta = video_sintetico(tmp_path / "vid.mp4")
    f = construir_ficha(LECTURA, ruta)
    assert [d.descripcion for d in f.desperfectos] == ["Rayada", "Picotazos"]  # por orden de aparición
    assert [d.num for d in f.desperfectos] == [1, 2]
    assert f.desperfectos[0].tiempos[0][1] <= 4.0  # recortado a la duración real
    if "fotograma" in Desperfecto.model_fields:
        assert all((tmp_path / d.fotograma).exists() and "/" not in d.fotograma for d in f.desperfectos)
    if "zona_id" in Desperfecto.model_fields:
        assert f.desperfectos[1].zona_id == ZonaCoche.puerta_del_der


class GeminiVideoFalso:
    def __init__(self, salida=None, error=None):
        self.peticion = None
        self._salida, self._error = salida, error
        self.models = SimpleNamespace(generate_content=self._generar)

    def _generar(self, model, contents, config):
        self.peticion = dict(model=model, contents=contents, config=config)
        if self._error:
            raise self._error
        return SimpleNamespace(text=self._salida.model_dump_json() if self._salida else None)


def test_analizar_video_con_gemini_falso(tmp_path):
    ruta = video_sintetico(tmp_path / "coche.mp4")
    cli = GeminiVideoFalso(LECTURA)
    f = analizar_video(ruta, client=cli)
    assert f.errores == [] and len(f.desperfectos) == 2 and f.vehiculo == "Toyota C-HR (gris)"
    parte_video = cli.peticion["contents"][0]
    assert parte_video.inline_data.mime_type == "video/mp4"
    assert cli.peticion["config"].response_schema is LecturaVideo


def test_analizar_video_no_lanza(tmp_path):
    assert analizar_video(tmp_path / "no-existe.mp4").errores
    roto = tmp_path / "roto.mp4"
    roto.write_bytes(b"esto no es un video")
    assert "no se puede leer el vídeo" in analizar_video(roto).errores[0]
    ruta = video_sintetico(tmp_path / "v.mp4")
    f = analizar_video(ruta, client=GeminiVideoFalso(error=RuntimeError("sin red")))
    assert "sin red" in f.errores[0] and f.desperfectos == []


@pytest.mark.skipif(not (VIDEOS / "angel.mp4").exists(), reason="vídeos de RODI no disponibles (data/ no está en git)")
def test_fotos_de_un_video_real_de_rodi(tmp_path):
    ruta = Path(shutil.copy(VIDEOS / "angel.mp4", tmp_path / "angel.mp4"))
    lectura = LecturaVideo(desperfectos=[DanoVideo(
        zona_id=ZonaCoche.paragolpes_del_izq, zona="Paragolpes delantero, esquina izquierda",
        descripcion="Rozaduras bajo el faro", seguridad=Seguridad.MEDIA, inicio_s=10, fin_s=13, mejor_s=11.5)])
    f = construir_ficha(lectura, ruta)
    if "fotograma" in Desperfecto.model_fields:
        foto = cv2.imread(str(tmp_path / f.desperfectos[0].fotograma))
        assert foto is not None and foto.shape[0] == 832  # vídeo vertical 464x832


# ------------------------------------------------------- comparar con las fichas


def test_comparar_con_ficha():
    real = parsear_ficha(FICHA)
    det = FichaEntrada(desperfectos=[
        Desperfecto(num=1, zona="Paragolpes delantero izquierdo", descripcion="x", seguridad=Seguridad.MEDIA, tiempos=[(11, 12)]),
        Desperfecto(num=2, zona="Puerta trasera derecha", descripcion="y", seguridad=Seguridad.BAJA, tiempos=[(30, 31)]),
    ])
    r = comparar(real, det)
    assert r["aciertos"] == 1 and r["parejas"] == [(1, 1)] and r["no_encontrados"] == [2, 3]
    assert r["cobertura"] == 0.33 and r["precision"] == 0.5


@pytest.mark.parametrize("nombre", ["../x.jpg", "a/b.jpg", "A.JPG", "foto 1.jpg", "..jpg"])
def test_fotograma_solo_nombres_seguros(nombre):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Desperfecto(num=1, zona="z", descripcion="d", seguridad=Seguridad.MEDIA, fotograma=nombre)


def test_nombre_de_foto_seguro_aunque_el_video_tenga_mayusculas_y_espacios(tmp_path):
    ruta = video_sintetico(tmp_path / "IMG 1234 (Copia).mp4")
    f = construir_ficha(LECTURA, ruta)
    assert f.desperfectos[0].fotograma == "n5_img_1234_copia_01.jpg"
    assert (tmp_path / f.desperfectos[0].fotograma).exists()


# ------------------------------------- vídeos grandes (Files API) y tiempo máximo


class GeminiConFicheros(GeminiVideoFalso):
    """Además de generar, sube/procesa/borra ficheros como la Files API."""

    def __init__(self, salida=None, error=None):
        super().__init__(salida, error)
        self.borrados, self.subidos = [], []
        self.files = SimpleNamespace(upload=self._subir, get=self._get, delete=self._borrar)

    def _subir(self, file, config):
        self.subidos.append(file)
        return SimpleNamespace(name="files/abc", state=SimpleNamespace(name="PROCESSING"))

    def _get(self, name):
        return SimpleNamespace(name=name, uri="https://gemini/files/abc", state=SimpleNamespace(name="ACTIVE"))

    def _borrar(self, name):
        self.borrados.append(name)


@pytest.mark.parametrize("error", [None, RuntimeError("sin red")])
def test_video_grande_se_sube_y_se_borra_siempre(tmp_path, monkeypatch, error):
    from backend.nivel5_360 import deteccion

    monkeypatch.setattr(deteccion, "MAX_INLINE_BYTES", 0)  # cualquier vídeo cuenta como grande
    monkeypatch.setattr(deteccion.time, "sleep", lambda s: None)
    ruta = video_sintetico(tmp_path / "grande.mp4")
    cli = GeminiConFicheros(LECTURA, error=error)
    f = analizar_video(ruta, client=cli)
    assert cli.subidos == [str(ruta)] and cli.borrados == ["files/abc"]
    assert bool(f.errores) == (error is not None)


def test_limite_total_corta_aunque_queden_modelos(monkeypatch):
    from backend.nivel2_flanco.gemini_vision import LimiteSuperado, generar_estructurado

    class Saturado(Exception):
        code = 503

    def generar(**kw):
        raise Saturado("high demand")

    t = iter(range(0, 10_000, 100))  # cada consulta al reloj avanza 100 s
    cli = SimpleNamespace(models=SimpleNamespace(generate_content=generar))
    monkeypatch.setenv("GEMINI_VISION_MODEL", "a,b,c")
    with pytest.raises(LimiteSuperado):
        generar_estructurado(cli, ["x"], LecturaVideo, esperar=lambda s: None, limite_s=250, reloj=lambda: next(t))


def test_limite_total_configurable(monkeypatch):
    from backend.nivel5_360.deteccion import limite_total_s

    monkeypatch.setenv("GEMINI_LIMITE_VIDEO_S", "90")
    assert limite_total_s() == 90
    monkeypatch.setenv("GEMINI_LIMITE_VIDEO_S", "5")
    assert limite_total_s() == 30  # mínimo razonable


# --------------------------------------------- mejoras tras la prueba real con Gemini


def test_video_con_fps_y_resolucion(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_FPS_VIDEO", "3")
    monkeypatch.setenv("GEMINI_RESOLUCION_VIDEO", "high")
    cli = GeminiVideoFalso(LECTURA)
    analizar_video(video_sintetico(tmp_path / "v.mp4"), client=cli)
    parte = cli.peticion["contents"][0]
    assert parte.video_metadata.fps == 3
    assert cli.peticion["config"].media_resolution.name == "MEDIA_RESOLUTION_HIGH"


def test_ficha_anota_el_modelo_usado(tmp_path):
    f = analizar_video(video_sintetico(tmp_path / "v.mp4"), client=GeminiVideoFalso(LECTURA))
    assert any(n.startswith("Analizado con ") for n in f.notas)


def test_foto_del_dano_recuadrada_y_ampliada():
    from backend.nivel5_360.fotogramas import COLOR, marcar_dano

    img = np.zeros((800, 450, 3), np.uint8)
    out = marcar_dano(img, [700, 50, 740, 90])  # daño pequeño abajo a la izquierda
    assert tuple(int(v) for v in out[560, 30]) == COLOR  # borde de arriba del recuadro (y=0,7·800, x≈0,07·450)
    assert (out[:300, :] == COLOR).all(axis=2).any()  # ampliación arriba (mitad contraria)
    assert marcar_dano(img, None) is img and marcar_dano(img, [1, 2]) is img


def test_instrucciones_no_empujan_a_inventar_ni_copiar_por_simetria():
    """Antes decían «NO devuelvas la lista vacía» y «un coche usado casi siempre tiene algo»: con un coche
    sano el modelo se inventaba «posibles» daños. Ahora la lista vacía es una respuesta válida."""
    from backend.nivel5_360.deteccion import INSTRUCCIONES_VIDEO

    assert "NO devuelvas la lista vacía" not in INSTRUCCIONES_VIDEO
    assert "devuelve la lista vacía" in INSTRUCCIONES_VIDEO and "simetría" in INSTRUCCIONES_VIDEO
    assert "\n- " in INSTRUCCIONES_VIDEO and ".- " not in INSTRUCCIONES_VIDEO  # cada regla en su línea


def test_con_recuadro_se_usa_el_fotograma_exacto(tmp_path, monkeypatch):
    """La caja es del instante mejor_s: buscar otro fotograma más nítido la desplaza."""
    from backend.nivel5_360 import fotogramas

    leidos = []
    original = fotogramas._leer
    monkeypatch.setattr(fotogramas, "_leer", lambda cap, t: leidos.append(t) or original(cap, t))
    ruta = video_sintetico(tmp_path / "v.mp4")
    assert fotogramas.extraer_fotograma(ruta, 2.0, tmp_path / "con.jpg", inicio=1, fin=3, caja=[100, 100, 300, 300])
    assert leidos == [2.0]
    leidos.clear()
    assert fotogramas.extraer_fotograma(ruta, 2.0, tmp_path / "sin.jpg", inicio=1, fin=3)
    assert len(leidos) > 1  # sin caja sí busca el más nítido alrededor


# ------------------------------------------- ficha guardada (ahorra cuota en la demo)


def test_segunda_vez_usa_la_ficha_guardada_sin_llamar_a_la_api(tmp_path):
    from backend.nivel5_360 import ruta_ficha_guardada

    ruta = video_sintetico(tmp_path / "demo.mp4")
    cli = GeminiVideoFalso(LECTURA)
    primera = analizar_video(ruta, client=cli)
    assert primera.errores == [] and ruta_ficha_guardada(ruta).exists()
    otro = GeminiVideoFalso(error=RuntimeError("no debería llamarse"))
    segunda = analizar_video(ruta, client=otro)
    assert otro.peticion is None and segunda == primera
    # --de-nuevo: sí llama
    assert "no debería llamarse" in analizar_video(ruta, client=otro, usar_guardada=False).errores[0]


def test_ficha_guardada_no_vale_si_cambia_el_video_o_faltan_fotos(tmp_path):
    ruta = video_sintetico(tmp_path / "demo.mp4")
    primera = analizar_video(ruta, client=GeminiVideoFalso(LECTURA))
    # faltan las fotos → se rehacen desde el vídeo, SIN volver a llamar a la API (caché por contenido)
    (tmp_path / primera.desperfectos[0].fotograma).unlink()
    cli = GeminiVideoFalso(error=RuntimeError("no debería llamarse"))
    otra = analizar_video(ruta, client=cli)
    assert cli.peticion is None and (tmp_path / otra.desperfectos[0].fotograma).exists()
    # otro vídeo con el mismo nombre → se vuelve a analizar
    video_sintetico(ruta, segundos=3)
    cli2 = GeminiVideoFalso(LECTURA)
    analizar_video(ruta, client=cli2)
    assert cli2.peticion is not None


def test_errores_no_se_guardan(tmp_path):
    from backend.nivel5_360 import ruta_ficha_guardada

    ruta = video_sintetico(tmp_path / "v.mp4")
    analizar_video(ruta, client=GeminiVideoFalso(error=RuntimeError("cuota")))
    assert not ruta_ficha_guardada(ruta).exists()


# ------------------------------------------- caché por contenido (mismo vídeo en otra carpeta)


@pytest.fixture(autouse=True)
def _cache_aislada(tmp_path_factory, monkeypatch):
    """Cada test con su propia caché: nunca se escribe en data/cache_n5 del repo."""
    monkeypatch.setenv("RODI_N5_CACHE", str(tmp_path_factory.mktemp("cache_n5")))


def test_mismo_video_en_otra_carpeta_sale_al_instante_sin_api(tmp_path):
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    ruta_a = video_sintetico(tmp_path / "a" / "coche.mp4")
    primera = analizar_video(ruta_a, client=GeminiVideoFalso(LECTURA))
    ruta_b = tmp_path / "b" / "video360.mp4"
    ruta_b.write_bytes(ruta_a.read_bytes())  # el mismo vídeo, subido a otra revisión con otro nombre
    cli = GeminiVideoFalso(error=RuntimeError("no debería llamarse"))
    segunda = analizar_video(ruta_b, client=cli)
    assert cli.peticion is None and segunda.errores == []
    assert [d.descripcion for d in segunda.desperfectos] == [d.descripcion for d in primera.desperfectos]
    assert all((tmp_path / "b" / d.fotograma).exists() for d in segunda.desperfectos)  # fotos en SU carpeta
    assert any("sin gastar cuota" in n for n in segunda.notas)


def test_de_nuevo_ignora_la_cache(tmp_path):
    ruta = video_sintetico(tmp_path / "v.mp4")
    analizar_video(ruta, client=GeminiVideoFalso(LECTURA))
    cli = GeminiVideoFalso(LECTURA)
    analizar_video(ruta, client=cli, usar_guardada=False)
    assert cli.peticion is not None


def test_la_cache_guarda_las_fotos_marcadas_del_analisis(tmp_path):
    """Las fotos del análisis llevan el daño recuadrado: al sacar la ficha de la caché se reutilizan
    (no se rehacen sin recuadro)."""
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    ruta_a = video_sintetico(tmp_path / "a" / "coche.mp4")
    primera = analizar_video(ruta_a, client=GeminiVideoFalso(LECTURA))
    original = (tmp_path / "a" / primera.desperfectos[0].fotograma).read_bytes()
    ruta_b = tmp_path / "b" / "video360.mp4"
    ruta_b.write_bytes(ruta_a.read_bytes())
    segunda = analizar_video(ruta_b, client=GeminiVideoFalso(error=RuntimeError("no debería llamarse")))
    assert (tmp_path / "b" / segunda.desperfectos[0].fotograma).read_bytes() == original


def test_ficha_a_txt_tiene_el_formato_de_rodi_y_se_vuelve_a_leer():
    from backend.nivel5_360.ficha_txt import ficha_a_txt, parsear_ficha

    ficha = FichaEntrada(vehiculo="Seat Ibiza (rojo)", matricula="1234 ABC", recorrido=["frontal", "lateral izquierdo"],
                         desperfectos=[Desperfecto(num=1, zona="Capó | delantero", descripcion="Rayada\nlarga",
                                                   seguridad=Seguridad.ALTA, tiempos=[(5.0, 7.0), (61.0, 61.0)])],
                         notas=["Poca luz"])
    txt = ficha_a_txt(ficha, "v.mp4")
    assert txt.startswith("FICHA DE ENTRADA - DESPERFECTOS DETECTADOS") and "0:05-0:07 y 1:01" in txt
    otra = parsear_ficha(txt)
    assert otra.vehiculo == "Seat Ibiza (rojo)" and otra.recorrido == ["frontal", "lateral izquierdo"]
    d = otra.desperfectos[0]
    assert (d.num, d.zona, d.descripcion, d.seguridad) == (1, "Capó / delantero", "Rayada larga", Seguridad.ALTA)
    assert d.tiempos == [(5.0, 7.0), (61.0, 61.0)] and otra.notas == ["Poca luz"]
