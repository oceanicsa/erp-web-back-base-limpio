"""Códigos y alias de informes IA (MCP)."""

from __future__ import annotations

_INFORME_ALIASES: dict[str, str] = {
    "cuadre_caja": "pos_cuadre_caja",
    "cuadre_de_caja": "pos_cuadre_caja",
    "inventario_cuadre_caja": "pos_cuadre_caja",
    "cuadre de caja": "pos_cuadre_caja",
}

_ACCION_ALIASES: dict[str, str] = {
    "inventario_cuadre_caja_pdf": "pos_cuadre_caja_pdf",
    "cuadre_caja_pdf": "pos_cuadre_caja_pdf",
    "cuadre_de_caja_pdf": "pos_cuadre_caja_pdf",
}


def normalizar_codigo_accion(nombre: str) -> str:
    limpio = (nombre or "").strip()
    clave = limpio.lower().replace(" ", "_")
    return _ACCION_ALIASES.get(clave, _ACCION_ALIASES.get(limpio.lower(), limpio))


_INFORME_ETIQUETAS: dict[str, str] = {
    "pos_cuadre_caja": "POS — Cuadre de caja",
    "pos_resumen_ventas": "POS — Resumen de ventas",
    "resumen_ventas": "Inventario — Resumen de ventas",
    "inventario_resumen_ventas_pdf": (
        "PDF resumen ventas inventario (acción report_catalog)"
    ),
    "pos_cuadre_caja_pdf": "PDF cuadre de caja POS (tirilla)",
}


def normalizar_codigo_informe(codigo: str) -> str:
    limpio = (codigo or "").strip()
    clave = limpio.lower().replace(" ", "_")
    return _INFORME_ALIASES.get(clave, _INFORME_ALIASES.get(limpio.lower(), limpio))


def etiqueta_informe(codigo: str) -> str:
    return _INFORME_ETIQUETAS.get(codigo, codigo)
