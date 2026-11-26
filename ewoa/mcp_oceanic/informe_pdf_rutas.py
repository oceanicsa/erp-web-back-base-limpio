"""Rutas PDF por informe_codigo (paridad pantallas ERP)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ewoa.ia.services.informe_ia_resolver.filtros import preparar_filtros_query


@dataclass(frozen=True)
class RutaPdfInforme:
    endpoint: str
    modo: str  # imprimir | directo | formato_pdf


_RUTAS: dict[str, RutaPdfInforme] = {
    "pos_cuadre_caja": RutaPdfInforme(
        "/api/pos/informe/cuadre-caja/", "imprimir"
    ),
    "pos_resumen_ventas": RutaPdfInforme(
        "/api/pos/informe/resumen-ventas/", "imprimir"
    ),
    "pos_domicilios": RutaPdfInforme("/api/pos/informe/domicilios/", "imprimir"),
    "pos_propinas": RutaPdfInforme("/api/pos/informe/propinas/", "imprimir"),
    "pos_ventas_forma_pago": RutaPdfInforme(
        "/api/pos/informe/ventas-forma-pago/", "imprimir"
    ),
    "pos_ventas_producto_grupo": RutaPdfInforme(
        "/api/pos/informe-ventas/", "imprimir"
    ),
    "pos_facturas_detalladas": RutaPdfInforme(
        "/api/pos/informe/facturas-detalladas/", "imprimir"
    ),
    "pos_facturas_no_pagadas": RutaPdfInforme(
        "/api/pos/informe/facturas-no-pagadas-anuladas/", "imprimir"
    ),
    "pos_tirilla_cierre": RutaPdfInforme(
        "/api/pos/informe/tirilla-cierre/", "imprimir"
    ),
    "pos_rendimiento_kds": RutaPdfInforme(
        "/api/pos/informe/kds-informe/pdf/", "directo"
    ),
    "resumen_ventas": RutaPdfInforme(
        "/api/inventario/resumen-ventas/pdf/", "directo"
    ),
    "informe_gastos": RutaPdfInforme(
        "/api/inventario/informe-gastos/", "formato_pdf"
    ),
    "kardex_detallado": RutaPdfInforme(
        "/api/inventario/kardex-detallado-export/pdf/", "directo"
    ),
    "kardex_consolidado": RutaPdfInforme(
        "/api/inventario/kardex-consolidado-export/pdf/", "directo"
    ),
    "saldos_resumidos": RutaPdfInforme(
        "/api/inventario/saldos-resumido-export/pdf/", "directo"
    ),
    "saldos_detallado": RutaPdfInforme(
        "/api/inventario/saldos-detallado-export/pdf/", "directo"
    ),
}


def ruta_pdf_informe(codigo: str) -> RutaPdfInforme | None:
    return _RUTAS.get((codigo or "").strip())


def listar_informes_con_pdf() -> list[str]:
    return sorted(_RUTAS.keys())


def params_pdf_informe(
    filtros: dict[str, Any], ruta: RutaPdfInforme
) -> dict[str, Any]:
    params = dict(preparar_filtros_query(filtros))
    if ruta.modo == "imprimir":
        params["imprimir"] = True
    elif ruta.modo == "formato_pdf":
        params["formato"] = "pdf"
    return params
