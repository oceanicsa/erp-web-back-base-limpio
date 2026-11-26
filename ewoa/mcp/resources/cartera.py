"""Resources erp://cartera-cxc y erp://cartera-cxp."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import URI_CARTERA_CXC, URI_CARTERA_CXP
from ewoa.mcp.resources.base import McpResource
from ewoa.mcp.schemas.cartera import ESQUEMA_COMPLETO
from ewoa.mcp.selectors import cartera as selector_cxc
from ewoa.mcp.selectors import cxp as selector_cxp

PERMISO_VER_DOCUMENTOS = "inventory.view_documento"
MUESTRA = 10


def _leer_cartera(
    contexto: Any,
    *,
    tipo: str,
    uri: str,
    esquema: dict | None,
    etiqueta: str,
) -> dict[str, Any]:
    contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)

    if tipo == "cxc":
        consulta = selector_cxc.documentos_pendientes()
        serializar = selector_cxc.serializar_documento_cxc
        terceros = selector_cxc.terceros_con_saldo(saldo_minimo=0, limite=100)
        saldo_total = float(selector_cxc.saldo_pendiente_total())
        total_terceros = selector_cxc.contar_terceros_con_saldo(saldo_minimo=0)
    else:
        consulta = selector_cxp.documentos_pendientes()
        serializar = selector_cxp.serializar_documento_cxp
        terceros = selector_cxp.terceros_con_saldo(saldo_minimo=0, limite=100)
        saldo_total = float(selector_cxp.saldo_pendiente_total())
        total_terceros = selector_cxp.contar_terceros_con_saldo(saldo_minimo=0)

    total_docs = consulta.count()
    muestra = list(consulta[:MUESTRA])

    return {
        "empresa": contexto.empresa_nombre,
        "tipo": etiqueta,
        "uri": uri,
        "esquema": esquema or ESQUEMA_COMPLETO,
        "documentos_pendientes": total_docs,
        "terceros_con_saldo": total_terceros,
        "saldo_total": saldo_total,
        "saldo_muestra_terceros": sum(float(t["saldo_total"]) for t in terceros),
        "muestra": [serializar(doc) for doc in muestra],
        "nota": (
            f"Muestra de {min(MUESTRA, total_docs)} documentos pendientes. "
            f"Para análisis use analizar_cartera con tipo={tipo}."
        ),
    }


class ResourceCarteraCxc(McpResource):
    uri = URI_CARTERA_CXC
    nombre = "Cartera por cobrar (CxC)"
    descripcion = "Esquema de saldos con clientes, totales y muestra de pendientes."
    scope_requerido = "erp:cartera:read"
    scopes_requeridos = ("erp:cartera:read", "erp:terceros:read")
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)

    def leer(self, contexto: Any) -> dict[str, Any]:
        return _leer_cartera(
            contexto,
            tipo="cxc",
            uri=self.uri,
            esquema=ESQUEMA_COMPLETO,
            etiqueta="CxC",
        )


class ResourceCarteraCxp(McpResource):
    uri = URI_CARTERA_CXP
    nombre = "Cuentas por pagar (CxP)"
    descripcion = "Esquema de obligaciones con proveedores y muestra de pendientes."
    scope_requerido = "erp:cartera:read"
    scopes_requeridos = ("erp:cartera:read", "erp:terceros:read")
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)

    def leer(self, contexto: Any) -> dict[str, Any]:
        return _leer_cartera(
            contexto,
            tipo="cxp",
            uri=self.uri,
            esquema=ESQUEMA_COMPLETO,
            etiqueta="CxP",
        )
