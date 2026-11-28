"""Nivel 1 · Descifra el código. Responsable: LIDER.

Uso:
    from backend.nivel1_codigo import parsear_codigo
    parsear_codigo("205/55 R16 91V", dot="3423")
"""

from backend.nivel1_codigo.parser import parsear_codigo, parsear_dot

__all__ = ["parsear_codigo", "parsear_dot"]
