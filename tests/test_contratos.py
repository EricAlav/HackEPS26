import pytest

from backend.contratos import Estado, estado_por_profundidad


@pytest.mark.parametrize(
    "mm, esperado",
    [
        (0.0, Estado.ILEGAL),
        (1.59, Estado.ILEGAL),
        (1.6, Estado.CAMBIAR),
        (2.99, Estado.CAMBIAR),
        (3.0, Estado.PLANIFICAR),
        (4.0, Estado.PLANIFICAR),
        (4.01, Estado.CORRECTO),
        (8.0, Estado.CORRECTO),
    ],
)
def test_semaforo(mm, esperado):
    assert estado_por_profundidad(mm) == esperado


def test_stubs_cumplen_firmas():
    """Todos los niveles se pueden importar y devuelven su modelo sin lanzar excepciones."""
    from pathlib import Path

    from backend.contratos import EntradaInforme, NeumaticoAnalizado, Posicion
    from backend.nivel1_codigo import parsear_codigo
    from backend.nivel2_flanco import leer_flanco
    from backend.nivel3_dibujo import medir_dibujo
    from backend.nivel4_informe import generar_informe
    from backend.nivel5_360 import analizar_video

    assert parsear_codigo("205/55 R16 91V").texto_original == "205/55 R16 91V"
    assert leer_flanco(b"") is not None
    assert medir_dibujo([]) is not None
    entrada = EntradaInforme(neumaticos=[NeumaticoAnalizado(posicion=p) for p in Posicion])
    assert len(generar_informe(entrada).neumaticos) == 4
    assert analizar_video(Path("no-existe.mp4")) is not None
