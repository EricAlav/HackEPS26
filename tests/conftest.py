"""Configuración común de los tests."""

import pytest

from backend import semaforo


@pytest.fixture(autouse=True)
def sin_placa(monkeypatch):
    """Los tests nunca hablan con el Arduino real (analizar_dibujo manda al semáforo solo)."""
    monkeypatch.setattr(semaforo, "enviar_a_placa", lambda datos: (False, "placa desactivada en los tests"))
