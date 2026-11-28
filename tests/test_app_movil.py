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
from backend.contratos import CodigoNeumatico, Estado, LecturaFlanco, MedidaDibujo, PistaMoneda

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
