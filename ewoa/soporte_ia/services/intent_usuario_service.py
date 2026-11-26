"""Normaliza el texto del usuario para RAG y para el LLM."""

from __future__ import annotations

import re

_PREFIJOS_PEDIDO = (
    "como ",
    "cómo ",
    "donde ",
    "dónde ",
    "quiero ",
    "necesito ",
    "ayuda ",
    "ayudame ",
    "ayúdame ",
    "explicame ",
    "explícame ",
    "dime ",
    "busco ",
    "para ",
)


def _colapsar_espacios(texto: str) -> str:
    return re.sub(r"\s+", " ", texto.strip())


def preparar_mensaje_usuario(texto: str) -> tuple[str, str]:
    """
    Devuelve (texto_para_busqueda, nota_para_el_modelo).
    No cambia el sentido; aclara intención cuando falta «?».
    """
    original = _colapsar_espacios(texto)
    if not original:
        return "", ""

    busqueda = original
    minus = busqueda.lower()
    if not busqueda.endswith("?") and "¿" not in busqueda:
        if any(minus.startswith(p) for p in _PREFIJOS_PEDIDO) or any(
            p in minus for p in (" crear ", " configurar ", " registrar ", " editar ")
        ):
            if not busqueda.endswith("."):
                busqueda = f"{busqueda}?"
    nota = (
        "El mensaje puede ser coloquial, sin signos de interrogación o con "
        "errores menores. Interpreta la intención (pregunta, cómo hacer algo, "
        "dónde está una pantalla) y responde con la documentación adjunta."
    )
    return busqueda, nota
