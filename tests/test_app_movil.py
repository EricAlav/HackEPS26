"""Tests de la API de la web móvil (APP-1).

Los niveles 2 y 3 se sustituyen por dobles (sin API ni fotos reales): aquí se
prueba el flujo de la app, no la visión. Ejecutar: python -m pytest
"""

import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import app_movil
from backend.contratos import (
    CodigoNeumatico, Desperfecto, Estado, FichaEntrada, LecturaFlanco, MedidaDibujo, PistaMoneda, Seguridad, ZonaCoche,
)

BANDAS = ["banda_interior", "banda_centro", "banda_exterior"]
POSICIONES = ["DI", "TI", "TD", "DD"]


def jpeg(color=(90, 90, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture
def niveles(monkeypatch):
    """Dobles de los niveles 2 y 3; `llamadas` permite comprobar qué se analizó."""
    llamadas = {"flanco": 0, "dibujo": []}

    def leer_flanco(imagen: bytes) -> LecturaFlanco:
        llamadas["flanco"] += 1
        return LecturaFlanco(
            texto_detectado="205/55 R16 91V",
            codigo=CodigoNeumatico(texto_original="205/55 R16 91V", valido=True),
            confianza=0.9,
        )

    def medir_dibujo(imagenes, referencia, pistas=None):
        llamadas["dibujo"].append(len(imagenes))
        return MedidaDibujo(interior_mm=5.1, centro_mm=4.8, exterior_mm=2.4, minimo_mm=2.4, estado=Estado.CAMBIAR)

    monkeypatch.setattr(app_movil, "leer_flanco", leer_flanco)
    monkeypatch.setattr(app_movil, "medir_dibujo", medir_dibujo)
    monkeypatch.setattr(app_movil, "comprobar_foto_banda", lambda imagen, pista=None: [])  # foto buena
    llamadas["video"] = 0

    def analizar_video(ruta):
        llamadas["video"] += 1
        return FichaEntrada(notas=["sin daños"])

    monkeypatch.setattr(app_movil, "analizar_video", analizar_video)
    return llamadas


@pytest.fixture
def cliente(tmp_path, monkeypatch, niveles):
    monkeypatch.setenv("RODI_INSPECCIONES_DIR", str(tmp_path))
    return TestClient(app_movil.crear_app())


def crear(cliente, matricula="1234 abc"):
    r = cliente.post("/api/inspecciones", json={"matricula": matricula})
    assert r.status_code == 201
    return r.json()["id"]


def subir(cliente, id_, pos, tipo, datos=None, mime="image/jpeg"):
    return cliente.post(
        f"/api/inspecciones/{id_}/neumaticos/{pos}/{tipo}",
        files={"foto": ("f.jpg", jpeg() if datos is None else datos, mime)},
    )


def test_flujo_completo_con_analisis(cliente, niveles):
    id_ = crear(cliente)
    for pos in POSICIONES:
        for tipo in ["flanco", *BANDAS]:
            assert subir(cliente, id_, pos, tipo).status_code == 200
    r = cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"\x00" * 100, "video/mp4")})
    assert r.status_code == 200

    # 4 flancos analizados y 4 dibujos, cada uno con sus 3 fotos.
    assert niveles["flanco"] == 4
    assert niveles["dibujo"] == [3, 3, 3, 3]

    inf = cliente.get(f"/api/inspecciones/{id_}/informe").json()
    assert inf["matricula"] == "1234 ABC"
    assert inf["completa"] is True and inf["faltan"] == [] and inf["analizando"] is False
    assert [n["posicion"] for n in inf["neumaticos"]] == POSICIONES
    di = inf["neumaticos"][0]
    assert di["dibujo"]["minimo_mm"] == 2.4 and di["dibujo"]["estado"] == "cambiar"
    assert di["flanco"]["codigo"]["texto_original"] == "205/55 R16 91V"
    assert di["repetir"] == {}
    assert inf["cliente"] is not None  # nivel 4 (stub por ahora) recibe los datos

    foto = cliente.get(di["fotos"]["banda_centro"])
    assert foto.status_code == 200 and foto.content == jpeg()
    assert cliente.get(inf["video"]).status_code == 200


def test_dibujo_espera_a_las_tres_bandas(cliente, niveles):
    id_ = crear(cliente)
    subir(cliente, id_, "DI", "banda_interior")
    insp = subir(cliente, id_, "DI", "banda_centro").json()
    assert niveles["dibujo"] == []
    assert insp["analisis"]["DI"]["dibujo_estado"] == "esperando fotos"
    subir(cliente, id_, "DI", "banda_exterior")
    assert niveles["dibujo"] == [3]
    assert cliente.get(f"/api/inspecciones/{id_}").json()["analisis"]["DI"]["dibujo_estado"] == "listo"


def test_pide_repetir_la_foto_de_banda_sin_moneda(cliente, monkeypatch):
    monkeypatch.setattr(
        app_movil,
        "medir_dibujo",
        lambda imgs, ref, pistas=None: MedidaDibujo(
            interior_mm=5.0, exterior_mm=4.0, minimo_mm=4.0, errores=["foto 2 (centro): no se ve la moneda"]
        ),
    )
    id_ = crear(cliente)
    for tipo in BANDAS:
        subir(cliente, id_, "TD", tipo)
    repetir = cliente.get(f"/api/inspecciones/{id_}").json()["analisis"]["TD"]["repetir"]
    assert list(repetir) == ["banda_centro"]

    # Al repetirla, el aviso desaparece y se vuelve a medir.
    monkeypatch.setattr(app_movil, "medir_dibujo", lambda imgs, ref, pistas=None: MedidaDibujo(centro_mm=4.5, minimo_mm=4.0))
    subir(cliente, id_, "TD", "banda_centro")
    assert cliente.get(f"/api/inspecciones/{id_}").json()["analisis"]["TD"]["repetir"] == {}


def test_pide_repetir_flanco_ilegible_pero_no_si_falla_la_api(cliente, monkeypatch):
    id_ = crear(cliente)
    monkeypatch.setattr(
        app_movil, "leer_flanco",
        lambda img: LecturaFlanco(errores=["foto poco legible: repetir con luz rasante (linterna de lado)"]),
    )
    subir(cliente, id_, "DD", "flanco")
    repetir = cliente.get(f"/api/inspecciones/{id_}").json()["analisis"]["DD"]["repetir"]
    assert "rasante" in repetir["flanco"]

    monkeypatch.setattr(
        app_movil, "leer_flanco",
        lambda img: LecturaFlanco(errores=["error al llamar a la API de visión: AuthenticationError: sin key"]),
    )
    subir(cliente, id_, "DD", "flanco")
    assert cliente.get(f"/api/inspecciones/{id_}").json()["analisis"]["DD"]["repetir"] == {}


def test_comprobacion_rapida_de_banda_avisa_en_la_respuesta(cliente, monkeypatch):
    monkeypatch.setattr(
        app_movil, "comprobar_foto_banda",
        lambda img, pista=None: ["la moneda sale muy pequeña: acerca el móvil (a un palmo)"],
    )
    id_ = crear(cliente)
    insp = subir(cliente, id_, "DI", "banda_interior").json()
    assert "acerca el móvil" in insp["analisis"]["DI"]["repetir"]["banda_interior"]

    # Errores internos de la comprobación no son culpa de la foto.
    monkeypatch.setattr(app_movil, "comprobar_foto_banda", lambda img, pista=None: ["error interno al comprobar la foto: X"])
    insp = subir(cliente, id_, "DI", "banda_centro").json()
    assert "banda_centro" not in insp["analisis"]["DI"]["repetir"]

    # El flanco no pasa por la comprobación de banda.
    monkeypatch.setattr(app_movil, "comprobar_foto_banda", lambda img, pista=None: ["no se ve la moneda"])
    insp = subir(cliente, id_, "DI", "flanco").json()
    assert "flanco" not in insp["analisis"]["DI"]["repetir"]


def test_medida_buena_borra_aviso_de_la_comprobacion(cliente, monkeypatch):
    # La comprobación rápida duda de la foto exterior, pero el nivel 3 la mide bien → sin aviso.
    monkeypatch.setattr(app_movil, "comprobar_foto_banda", lambda img, pista=None: ["la foto está movida"])
    id_ = crear(cliente)
    for tipo in BANDAS:
        subir(cliente, id_, "TI", tipo)
    a = cliente.get(f"/api/inspecciones/{id_}").json()["analisis"]["TI"]
    assert a["dibujo_estado"] == "listo" and a["repetir"] == {}


def test_modo_neumatico_solo_pide_una_rueda_y_sin_video(cliente):
    r = cliente.post("/api/inspecciones", json={"modo": "neumatico"})
    assert r.status_code == 201 and r.json()["modo"] == "neumatico"
    id_ = r.json()["id"]
    for tipo in ["flanco", *BANDAS]:
        subir(cliente, id_, "DI", tipo)
    inf = cliente.get(f"/api/inspecciones/{id_}/informe").json()
    assert inf["modo"] == "neumatico" and inf["completa"] is True and inf["faltan"] == []
    assert [n["posicion"] for n in inf["neumaticos"]] == ["DI"]
    assert inf["neumaticos"][0]["dibujo"]["minimo_mm"] == 2.4


def test_modo_por_defecto_es_vehiculo_y_rechaza_modos_raros(cliente):
    id_ = crear(cliente)
    assert cliente.get(f"/api/inspecciones/{id_}").json()["modo"] == "vehiculo"
    assert cliente.post("/api/inspecciones", json={"modo": "moto"}).status_code == 422


def pista(x=0.5, y=0.5, r=0.125):
    """Campo `pista` (PistaMoneda del contrato) tal como lo manda la app."""
    return {"pista": json.dumps({"x": x, "y": y, "r": r})}


def test_guarda_la_pista_de_la_moneda_y_la_pasa_al_nivel_3(cliente, monkeypatch):
    recibido = {}

    def medir_con_pistas(imagenes, referencia, pistas=None):
        recibido["pistas"] = pistas
        return MedidaDibujo(interior_mm=5.0, centro_mm=5.0, exterior_mm=5.0, minimo_mm=5.0)

    def comprobar_con_pista(imagen, pista=None):
        recibido.setdefault("comprobar", []).append(pista)
        return []

    monkeypatch.setattr(app_movil, "medir_dibujo", medir_con_pistas)
    monkeypatch.setattr(app_movil, "comprobar_foto_banda", comprobar_con_pista)
    id_ = crear(cliente)
    url = f"/api/inspecciones/{id_}/neumaticos/DI"
    cliente.post(f"{url}/banda_interior", files={"foto": ("a.jpg", jpeg(), "image/jpeg")}, data=pista())
    cliente.post(f"{url}/banda_centro", files={"foto": ("a.jpg", jpeg(), "image/jpeg")}, data=pista(0.4, 0.6, 0.1))
    cliente.post(f"{url}/banda_exterior", files={"foto": ("a.jpg", jpeg(), "image/jpeg")})  # sin pista

    insp = cliente.get(f"/api/inspecciones/{id_}").json()
    assert insp["pistas"]["DI-banda_centro"] == {"x": 0.4, "y": 0.6, "r": 0.1}
    assert "DI-banda_exterior" not in insp["pistas"]
    p = recibido["pistas"]
    assert isinstance(p[0], PistaMoneda)  # el modelo del contrato, no un dict
    assert (p[0].x, p[1].y, p[2]) == (0.5, 0.6, None)  # alineadas con interior, centro, exterior
    assert recibido["comprobar"][0].r == 0.125 and recibido["comprobar"][2] is None


def test_sin_pistas_no_se_manda_lista_de_nones(cliente, monkeypatch):
    recibido = {}

    def medir(imagenes, referencia, pistas=None):
        recibido["pistas"] = pistas
        return MedidaDibujo(centro_mm=5.0, minimo_mm=5.0)

    monkeypatch.setattr(app_movil, "medir_dibujo", medir)
    id_ = crear(cliente)
    for tipo in BANDAS:
        subir(cliente, id_, "TD", tipo)
    assert recibido["pistas"] is None


def test_repetir_foto_sin_pista_olvida_la_pista_vieja(cliente):
    id_ = crear(cliente)
    url = f"/api/inspecciones/{id_}/neumaticos/DD/banda_centro"
    cliente.post(url, files={"foto": ("a.jpg", jpeg(), "image/jpeg")}, data=pista())
    cliente.post(url, files={"foto": ("a.jpg", jpeg(), "image/jpeg")})
    assert "DD-banda_centro" not in cliente.get(f"/api/inspecciones/{id_}").json()["pistas"]


def test_pista_de_toque_con_origen_se_acepta(cliente):
    # La app manda origen="toque" en el plan B. Hoy el contrato lo ignora; cuando VISION
    # añada PistaMoneda.origen se usará sin cambiar nada en la app.
    id_ = crear(cliente)
    r = cliente.post(
        f"/api/inspecciones/{id_}/neumaticos/DI/banda_centro",
        files={"foto": ("a.jpg", jpeg(), "image/jpeg")},
        data={"pista": json.dumps({"x": 0.47, "y": 0.36, "r": 0.1, "origen": "toque"})},
    )
    assert r.status_code == 200
    assert r.json()["pistas"]["DI-banda_centro"]["x"] == 0.47


@pytest.mark.parametrize("valor", ['{"x": 2, "y": 0.5, "r": 0.1}', '{"x": 0.5}', '{"cx": 0.5, "cy": 0.5, "r": 0.1}', "no-es-json"])
def test_pista_invalida(cliente, valor):
    id_ = crear(cliente)
    r = cliente.post(
        f"/api/inspecciones/{id_}/neumaticos/DI/banda_centro",
        files={"foto": ("a.jpg", jpeg(), "image/jpeg")}, data={"pista": valor},
    )
    assert r.status_code == 422


def test_medida_poco_fiable_no_se_da_por_buena(cliente, monkeypatch):
    # Caso real (foto del stand con fondo amarillo): el nivel 3 "mide" 2,3 mm con confianza 0,29.
    monkeypatch.setattr(
        app_movil, "medir_dibujo",
        lambda imgs, ref, pistas=None: MedidaDibujo(
            centro_mm=2.3, minimo_mm=2.3, estado=Estado.CAMBIAR, confianza=0.29, metodo="moneda_1eur"
        ),
    )
    id_ = crear(cliente)
    for tipo in BANDAS:
        subir(cliente, id_, "DI", tipo)
    a = cliente.get(f"/api/inspecciones/{id_}").json()["analisis"]["DI"]
    assert a["dibujo_fiable"] is False
    assert set(a["repetir"]) == set(BANDAS) and "poco fiable" in a["repetir"]["banda_centro"]


def test_medida_fiable_se_da_por_buena(cliente, monkeypatch):
    monkeypatch.setattr(
        app_movil, "medir_dibujo",
        lambda imgs, ref, pistas=None: MedidaDibujo(
            interior_mm=4.6, centro_mm=4.3, exterior_mm=4.4, minimo_mm=4.3,
            estado=Estado.CORRECTO, confianza=0.66, metodo="moneda_1eur",
        ),
    )
    id_ = crear(cliente)
    for tipo in BANDAS:
        subir(cliente, id_, "DI", tipo)
    a = cliente.get(f"/api/inspecciones/{id_}").json()["analisis"]["DI"]
    assert a["dibujo_fiable"] is True and a["repetir"] == {}


def test_un_nivel_que_lanza_no_rompe_la_app(cliente, monkeypatch):
    def explota(*_):
        raise RuntimeError("bug")

    monkeypatch.setattr(app_movil, "leer_flanco", explota)
    id_ = crear(cliente)
    assert subir(cliente, id_, "DI", "flanco").status_code == 200
    a = cliente.get(f"/api/inspecciones/{id_}").json()["analisis"]["DI"]
    assert a["flanco_estado"] == "listo" and a["flanco"]["errores"]
    assert a["repetir"] == {}  # es un fallo nuestro, no de la foto


def test_motivos_repetir_dibujo_sin_medidas():
    m = MedidaDibujo(errores=["no se ha detectado ninguna moneda"])
    assert set(app_movil.motivos_repetir_dibujo(m)) == set(app_movil.BANDAS)
    assert app_movil.motivos_repetir_dibujo(MedidaDibujo(errores=["nivel 3 no implementado todavía"])) == {}


def test_informe_incompleto_lista_lo_que_falta(cliente):
    id_ = crear(cliente, "")
    subir(cliente, id_, "DI", "flanco")
    inf = cliente.get(f"/api/inspecciones/{id_}/informe").json()
    assert inf["completa"] is False
    assert inf["faltan"][0] == "DI-banda_interior" and inf["faltan"][-1] == "video"
    assert inf["neumaticos"][1]["fotos"] == {}


def test_repetir_foto_sustituye_la_anterior(cliente, tmp_path):
    id_ = crear(cliente)
    subir(cliente, id_, "DD", "flanco", mime="image/png")
    cliente.post(f"/api/inspecciones/{id_}/neumaticos/DD/flanco", files={"foto": ("b.png", jpeg(), "image/png")})
    archivos = sorted(p.name for p in (tmp_path / id_).iterdir())
    assert archivos == ["DD_flanco.png", "inspeccion.json"]
    insp = cliente.get(f"/api/inspecciones/{id_}").json()
    assert insp["versiones"]["DD-flanco"] == 2


@pytest.mark.parametrize(
    "ruta, campo, tipo, codigo",
    [
        ("neumaticos/DI/flanco", "foto", "text/plain", 415),  # no es imagen
        ("neumaticos/XX/flanco", "foto", "image/jpeg", 422),  # posición inválida
        ("neumaticos/DI/banda", "foto", "image/jpeg", 422),  # tipo antiguo: ya no existe
        ("video", "video", "image/jpeg", 415),  # no es vídeo
    ],
)
def test_validaciones(cliente, ruta, campo, tipo, codigo):
    id_ = crear(cliente)
    r = cliente.post(f"/api/inspecciones/{id_}/{ruta}", files={campo: ("x", jpeg(), tipo)})
    assert r.status_code == codigo


def test_archivo_vacio(cliente):
    id_ = crear(cliente)
    assert subir(cliente, id_, "DI", "flanco", datos=b"").status_code == 400


def test_ids_y_archivos_no_validos(cliente):
    assert cliente.get("/api/inspecciones/noesunuuid/informe").status_code == 404
    id_ = crear(cliente)
    # Solo se sirven archivos registrados en la inspección.
    assert cliente.get(f"/api/inspecciones/{id_}/archivos/inspeccion.json").status_code == 404


def test_frontend_se_sirve(cliente):
    r = cliente.get("/")
    assert r.status_code == 200 and "Rodi Vision" in r.text


def test_video_se_analiza_y_la_ficha_llega_con_sus_fotos(cliente, monkeypatch):
    def analizar_video(ruta):
        (ruta.parent / "n5_video360_01.jpg").write_bytes(jpeg())  # la foto del daño, junto al vídeo
        return FichaEntrada(vehiculo="Seat Ibiza (rojo)", desperfectos=[Desperfecto(
            num=1, zona="Paragolpes delantero, esquina izquierda", descripcion="Rayada",
            seguridad=Seguridad.ALTA, tiempos=[(3.0, 5.0)], zona_id=ZonaCoche.paragolpes_del_izq,
            fotograma="n5_video360_01.jpg")])

    monkeypatch.setattr(app_movil, "analizar_video", analizar_video)
    id_ = crear(cliente)
    r = cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"\x00" * 100, "video/mp4")})
    assert r.json()["ficha_estado"] == "analizando"  # responde antes de analizar
    insp = cliente.get(f"/api/inspecciones/{id_}").json()  # TestClient ya ha corrido la tarea
    assert insp["ficha_estado"] == "listo"
    assert insp["ficha"]["desperfectos"][0]["zona_id"] == "paragolpes_del_izq"
    assert cliente.get(f"/api/inspecciones/{id_}/archivos/n5_video360_01.jpg").status_code == 200
    inf = cliente.get(f"/api/inspecciones/{id_}/informe").json()
    assert inf["ficha"]["vehiculo"] == "Seat Ibiza (rojo)" and inf["ficha_estado"] == "listo"


def test_reanalizar_video(cliente, niveles):
    id_ = crear(cliente)
    assert cliente.post(f"/api/inspecciones/{id_}/video/analizar").status_code == 409  # sin vídeo
    cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"\x00" * 100, "video/mp4")})
    r = cliente.post(f"/api/inspecciones/{id_}/video/analizar")
    assert r.status_code == 200 and niveles["video"] == 2


def test_error_del_nivel_5_no_rompe_la_revision(cliente, monkeypatch):
    def falla(ruta):
        raise RuntimeError("sin red")

    monkeypatch.setattr(app_movil, "analizar_video", falla)
    id_ = crear(cliente)
    cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"\x00" * 100, "video/mp4")})
    insp = cliente.get(f"/api/inspecciones/{id_}").json()
    assert insp["ficha_estado"] == "listo" and insp["ficha"]["errores"]


def test_modo_carroceria_solo_pide_el_video(cliente, niveles):
    r = cliente.post("/api/inspecciones", json={"matricula": "", "modo": "carroceria"})
    id_ = r.json()["id"]
    inf = cliente.get(f"/api/inspecciones/{id_}/informe").json()
    assert inf["faltan"] == ["video"] and inf["neumaticos"] == [] and inf["cliente"] is None
    cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"v" * 100, "video/mp4")})
    inf = cliente.get(f"/api/inspecciones/{id_}/informe").json()
    assert inf["completa"] and inf["ficha_estado"] == "listo" and niveles["video"] == 1


def _ficha(*zonas):
    return FichaEntrada(desperfectos=[
        Desperfecto(num=i, zona=z.value, descripcion="daño", seguridad=Seguridad.MEDIA, tiempos=[(1.0, 2.0)], zona_id=z)
        for i, z in enumerate(zonas, 1)])


def test_recepcionista_confirma_descarta_y_anade(cliente, monkeypatch):
    monkeypatch.setattr(app_movil, "analizar_video", lambda ruta: _ficha(ZonaCoche.capo, ZonaCoche.techo))
    id_ = crear(cliente)
    cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"v" * 100, "video/mp4")})
    base = f"/api/inspecciones/{id_}/ficha"
    assert cliente.put(f"{base}/revision/1", json={"estado": "confirmado"}).json()["revision_danos"] == {"1": "confirmado"}
    assert cliente.put(f"{base}/revision/2", json={"estado": "descartado"}).status_code == 200
    assert cliente.put(f"{base}/revision/9", json={"estado": "confirmado"}).status_code == 404
    r = cliente.post(f"{base}/manuales", json={"zona_id": "puerta_del_der", "descripcion": "Rayada larga"})
    assert r.status_code == 201
    manual = r.json()["danos_manuales"][0]
    assert manual["zona"] == "Puerta delantera derecha" and manual["seguridad"] == "Alta"
    assert cliente.post(f"{base}/manuales", json={"zona_id": "no_existe", "descripcion": "x"}).status_code == 422
    insp = app_movil.cargar(id_)
    assert [d.num for d in insp.danos_entrada()] == [1, 3]  # el 2 descartado; el manual va detrás
    # Volver a "pendiente" quita la marca; quitar el manual lo borra
    cliente.put(f"{base}/revision/1", json={"estado": "pendiente"})
    assert cliente.delete(f"{base}/manuales/1").json()["danos_manuales"] == []
    assert app_movil.cargar(id_).revision_danos == {"2": "descartado"}


def test_video_de_salida_marca_los_danos_nuevos(cliente, monkeypatch):
    fichas = iter([_ficha(ZonaCoche.capo), _ficha(ZonaCoche.capo, ZonaCoche.puerta_tras_izq, ZonaCoche.faro_izq)])
    monkeypatch.setattr(app_movil, "analizar_video", lambda ruta: next(fichas))
    id_ = crear(cliente)
    cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("e.mp4", b"e" * 100, "video/mp4")})
    r = cliente.post(f"/api/inspecciones/{id_}/video-salida", files={"video": ("s.mp4", b"s" * 100, "video/mp4")})
    assert r.json()["ficha_salida_estado"] == "analizando"
    inf = cliente.get(f"/api/inspecciones/{id_}/informe").json()
    estados = {c["num_salida"]: c["estado"] for c in inf["comparacion"]}
    assert estados == {1: "ya_estaba", 2: "nuevo", 3: "revisar"}  # faro izq: vecino del capó (delante)
    assert cliente.get(f"/api/inspecciones/{id_}/archivos/video360_salida.mp4").status_code == 200


def test_videos_de_ejemplo_para_la_demo(cliente, monkeypatch, tmp_path):
    ejemplos = tmp_path / "ejemplos"
    ejemplos.mkdir()
    (ejemplos / "bea.mp4").write_bytes(b"b" * 100)
    (ejemplos / "no vale.mp4").write_bytes(b"x")  # nombre raro: no se ofrece
    monkeypatch.setenv("RODI_VIDEOS_EJEMPLO", str(ejemplos))
    monkeypatch.setattr(app_movil, "ya_analizado", lambda ruta: True)
    monkeypatch.setattr(app_movil, "analizar_video", lambda ruta: _ficha(ZonaCoche.capo))
    assert cliente.get("/api/videos-ejemplo").json() == [{"nombre": "bea", "analizado": True}]
    id_ = crear(cliente)
    r = cliente.post(f"/api/inspecciones/{id_}/video-ejemplo", json={"nombre": "bea"})
    assert r.status_code == 200 and r.json()["video"] == "video360.mp4"
    insp = cliente.get(f"/api/inspecciones/{id_}").json()
    assert insp["ficha_estado"] == "listo" and len(insp["ficha"]["desperfectos"]) == 1
    assert cliente.post(f"/api/inspecciones/{id_}/video-ejemplo", json={"nombre": "../../x"}).status_code == 404
    r = cliente.post(f"/api/inspecciones/{id_}/video-ejemplo", json={"nombre": "bea", "salida": True})
    assert r.json()["video_salida"] == "video360_salida.mp4"


def test_si_gemini_esta_saturado_se_reintenta_solo(cliente, monkeypatch):
    respuestas = iter([FichaEntrada(errores=["error al analizar el vídeo: gemini-3.8-flash saturado (503)"]),
                       _ficha(ZonaCoche.techo)])
    monkeypatch.setattr(app_movil, "analizar_video", lambda ruta: next(respuestas))
    programados = []
    monkeypatch.setattr(app_movil, "_programar_reintento", lambda *a: programados.append(a))
    id_ = crear(cliente)
    cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"v" * 100, "video/mp4")})
    insp = cliente.get(f"/api/inspecciones/{id_}").json()
    assert insp["ficha_estado"] == "analizando" and "reintenta solo" in insp["avisos_n5"]["entrada"]
    id_p, salida, intento, version, espera = programados[0]
    assert (salida, intento, espera) == (False, 1, app_movil.ESPERAS_REINTENTO_S[0])
    app_movil.analizar_ficha(id_p, salida, intento, version)  # lo que haría el temporizador
    insp = cliente.get(f"/api/inspecciones/{id_}").json()
    assert insp["ficha_estado"] == "listo" and insp["avisos_n5"] == {} and insp["ficha"]["desperfectos"]


def test_sin_clave_o_sin_cuota_no_se_reintenta(cliente, monkeypatch):
    for error in ("falta GEMINI_API_KEY en el .env", "gemini-3.6-flash: cuota agotada (429)"):
        monkeypatch.setattr(app_movil, "analizar_video", lambda ruta, e=error: FichaEntrada(errores=[e]))
        monkeypatch.setattr(app_movil, "_programar_reintento", lambda *a: pytest.fail("no debe reintentar"))
        id_ = crear(cliente)
        cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"v" * 100, "video/mp4")})
        assert cliente.get(f"/api/inspecciones/{id_}").json()["ficha_estado"] == "listo"


def test_ficha_en_txt_con_la_revision(cliente, monkeypatch):
    monkeypatch.setattr(app_movil, "analizar_video", lambda ruta: _ficha(ZonaCoche.capo, ZonaCoche.techo))
    id_ = crear(cliente, matricula="1234 abc")
    assert cliente.get(f"/api/inspecciones/{id_}/ficha.txt").status_code == 409  # aún sin ficha
    cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"v" * 100, "video/mp4")})
    cliente.put(f"/api/inspecciones/{id_}/ficha/revision/2", json={"estado": "descartado"})
    cliente.post(f"/api/inspecciones/{id_}/ficha/manuales", json={"zona_id": "faro_izq", "descripcion": "Óptica rota"})
    r = cliente.get(f"/api/inspecciones/{id_}/ficha.txt")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert "Matrícula: 1234 ABC" in r.text and "Faro izquierdo" in r.text and "techo" not in r.text


def test_marcas_poco_claras_no_cuentan_hasta_confirmarlas(cliente, monkeypatch):
    """Seguridad Baja / Media-baja = «posible»: ni en la ficha, ni en el .txt, ni en la comparación,
    salvo que el recepcionista lo confirme (así no sale un daño que no existe)."""
    ficha = FichaEntrada(desperfectos=[
        Desperfecto(num=1, zona="Capó", descripcion="Raya clara", seguridad=Seguridad.ALTA, tiempos=[(1.0, 2.0)], zona_id=ZonaCoche.capo),
        Desperfecto(num=2, zona="Techo", descripcion="Puntos claros", seguridad=Seguridad.BAJA, tiempos=[(3.0, 4.0)], zona_id=ZonaCoche.techo),
        Desperfecto(num=3, zona="Luneta", descripcion="Posible marca", seguridad=Seguridad.MEDIA_BAJA, tiempos=[(5.0, 6.0)], zona_id=ZonaCoche.luneta),
    ])
    monkeypatch.setattr(app_movil, "analizar_video", lambda ruta: ficha)
    id_ = crear(cliente)
    cliente.post(f"/api/inspecciones/{id_}/video", files={"video": ("v.mp4", b"v" * 100, "video/mp4")})
    assert [d.num for d in app_movil.cargar(id_).danos_entrada()] == [1]
    txt = cliente.get(f"/api/inspecciones/{id_}/ficha.txt").text
    assert "Raya clara" in txt and "Puntos claros" not in txt
    cliente.put(f"/api/inspecciones/{id_}/ficha/revision/2", json={"estado": "confirmado"})
    assert [d.num for d in app_movil.cargar(id_).danos_entrada()] == [1, 2]
    # A la salida, una marca poco clara tampoco se compara (no sale como «nuevo»)
    cliente.post(f"/api/inspecciones/{id_}/video-salida", files={"video": ("s.mp4", b"s" * 100, "video/mp4")})
    comp = cliente.get(f"/api/inspecciones/{id_}/informe").json()["comparacion"]
    assert {c["num_salida"] for c in comp} == {1}  # el 2 (seguridad Baja) a la salida no se compara
