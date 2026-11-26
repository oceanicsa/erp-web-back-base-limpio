"""Tools de consulta de cartera CxC."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import Sum

from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.selectors import cartera as selector_cartera
from ewoa.mcp.selectors import cxp as selector_cxp
from ewoa.mcp.tools.base import McpTool
from ewoa.mcp.utils.argumentos import normalizar_id_obligatorio, normalizar_limite
from ewoa.mcp.utils.paginacion import (
    metadatos_paginacion,
    normalizar_offset,
    paginar_queryset,
)
from ewoa.utils.date_utils import safe_parse_date

PERMISO_VER_DOCUMENTOS = "inventory.view_documento"


class ConsultarCartera(McpTool):
    nombre = "consultar_cartera"
    descripcion = (
        "Consulta saldos pendientes. Con tipo=cxc revisa lo que clientes deben; "
        "con tipo=cxp revisa obligaciones con proveedores. Filtra vencidos y "
        "antigüedad por días. Por tercero_id devuelve detalle; sin tercero lista "
        "ranking por saldo. Nota: saldo es el actual; fecha_corte filtra vencimiento."
    )
    scope_requerido = "erp:cartera:read"
    scopes_requeridos = ("erp:cartera:read", "erp:terceros:read")
    permisos_requeridos = (PERMISO_VER_DOCUMENTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "tipo": {
                "type": "string",
                "enum": ["cxc", "cxp"],
                "default": "cxc",
                "description": "cxc = cartera por cobrar; cxp = cuentas por pagar.",
            },
            "tercero_id": {
                "type": "integer",
                "description": "Cliente o proveedor específico. Si se omite, lista por saldo.",
            },
            "fecha_corte": {
                "type": "string",
                "description": (
                    "Fecha de referencia YYYY-MM-DD para filtros de vencimiento. "
                    "El saldo mostrado es el actual del sistema."
                ),
            },
            "solo_vencidos": {
                "type": "boolean",
                "default": False,
                "description": "Solo documentos con fecha_vencimiento anterior a fecha_corte.",
            },
            "dias_vencimiento_min": {
                "type": "integer",
                "minimum": 0,
                "description": "Mínimo de días vencidos respecto a fecha_corte.",
            },
            "dias_vencimiento_max": {
                "type": "integer",
                "minimum": 0,
                "description": "Máximo de días vencidos respecto a fecha_corte.",
            },
            "saldo_minimo": {
                "type": "number",
                "minimum": 0,
                "default": 0,
            },
            "limite": {
                "type": "integer",
                "minimum": 1,
                "maximum": LIMITE_FILAS_MAXIMO,
                "default": LIMITE_FILAS_POR_DEFECTO,
            },
            "offset": {"type": "integer", "minimum": 0, "default": 0},
        },
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_scopes(self.scopes_requeridos)
        contexto.exigir_permiso(PERMISO_VER_DOCUMENTOS)

        tercero_id = argumentos.get("tercero_id")
        tipo = (argumentos.get("tipo") or "cxc").strip().lower()
        if tipo not in {"cxc", "cxp"}:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                "tipo debe ser cxc o cxp.",
            )

        saldo_minimo = self._parsear_saldo(argumentos.get("saldo_minimo", 0))
        fecha_corte = self._parsear_fecha_corte(argumentos.get("fecha_corte"))
        solo_vencidos = bool(argumentos.get("solo_vencidos", False))
        dias_min = argumentos.get("dias_vencimiento_min")
        dias_max = argumentos.get("dias_vencimiento_max")
        offset = normalizar_offset(argumentos.get("offset"))
        limite = normalizar_limite(argumentos.get("limite"))

        filtros_venc = {
            "fecha_corte": fecha_corte,
            "solo_vencidos": solo_vencidos,
            "dias_vencimiento_min": dias_min,
            "dias_vencimiento_max": dias_max,
        }

        if tercero_id:
            return self._consultar_tercero(
                normalizar_id_obligatorio(tercero_id, nombre="tercero_id"),
                tipo,
                saldo_minimo,
                limite,
                offset,
                contexto,
                **filtros_venc,
            )

        return self._listar_terceros_con_deuda(
            tipo, saldo_minimo, limite, offset, contexto, **filtros_venc
        )

    def _consultar_tercero(
        self,
        tercero_id: int,
        tipo: str,
        saldo_minimo: Decimal,
        limite: int,
        offset: int,
        contexto: Any,
        *,
        fecha_corte: date,
        solo_vencidos: bool = False,
        dias_vencimiento_min: int | None = None,
        dias_vencimiento_max: int | None = None,
    ) -> dict[str, Any]:
        if tipo == "cxc":
            obtener_tercero = selector_cartera.obtener_tercero
            documentos_pendientes = selector_cartera.documentos_pendientes
            serializar = selector_cartera.serializar_documento_cxc
        else:
            obtener_tercero = selector_cxp.obtener_tercero
            documentos_pendientes = selector_cxp.documentos_pendientes
            serializar = selector_cxp.serializar_documento_cxp

        tercero = obtener_tercero(tercero_id)
        if tercero is None:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                f"No existe el tercero con id {tercero_id}.",
                datos={"tercero_id": tercero_id},
            )

        consulta = documentos_pendientes(
            tercero_id=tercero_id,
            saldo_minimo=saldo_minimo,
            fecha_corte=fecha_corte,
            solo_vencidos=solo_vencidos,
            dias_vencimiento_min=dias_vencimiento_min,
            dias_vencimiento_max=dias_vencimiento_max,
        )
        pendientes, hay_mas = paginar_queryset(consulta, offset=offset, limite=limite)

        saldo_total = documentos_pendientes(
            tercero_id=tercero_id,
            saldo_minimo=Decimal("0"),
        ).aggregate(total=Sum("saldo"))["total"] or Decimal("0")

        facturas = [serializar(doc) for doc in pendientes]
        paginacion = metadatos_paginacion(
            offset=offset,
            limite=limite,
            cantidad=len(facturas),
            hay_mas=hay_mas,
        )

        etiqueta_tipo = "por cobrar" if tipo == "cxc" else "por pagar"
        return {
            "datos": {
                "tipo": tipo,
                "tercero_id": tercero.id,
                "identificacion": tercero.identificacion,
                "razon_social": tercero.descripcion,
                "saldo_total": float(saldo_total),
                "fecha_corte": fecha_corte.isoformat(),
                "nota_saldo": (
                    "El saldo refleja el estado actual del sistema, no un snapshot histórico."
                ),
                "facturas_pendientes": facturas,
                **paginacion,
            },
            "resumen": (
                f"{tercero.descripcion} — cartera {etiqueta_tipo}: {saldo_total:,.2f} "
                f"({len(facturas)} documentos pendientes) en {contexto.empresa_nombre}."
            ),
        }

    def _listar_terceros_con_deuda(
        self,
        tipo: str,
        saldo_minimo: Decimal,
        limite: int,
        offset: int,
        contexto: Any,
        *,
        fecha_corte: date,
        solo_vencidos: bool = False,
        dias_vencimiento_min: int | None = None,
        dias_vencimiento_max: int | None = None,
    ) -> dict[str, Any]:
        if tipo == "cxc":
            agregados = selector_cartera.terceros_con_saldo(
                saldo_minimo=saldo_minimo,
                fecha_corte=fecha_corte,
                solo_vencidos=solo_vencidos,
                dias_vencimiento_min=dias_vencimiento_min,
                dias_vencimiento_max=dias_vencimiento_max,
                offset=offset,
                limite=limite + 1,
            )
            etiqueta = "clientes"
        else:
            agregados = selector_cxp.terceros_con_saldo(
                saldo_minimo=saldo_minimo,
                fecha_corte=fecha_corte,
                solo_vencidos=solo_vencidos,
                dias_vencimiento_min=dias_vencimiento_min,
                dias_vencimiento_max=dias_vencimiento_max,
                offset=offset,
                limite=limite + 1,
            )
            etiqueta = "proveedores"
        hay_mas = len(agregados) > limite
        visibles = agregados[:limite]

        clientes = [
            {
                "tercero_id": fila["tercero_id"],
                "identificacion": fila["identificacion"],
                "razon_social": fila["razon_social"],
                "saldo_total": float(fila["saldo_total"]),
            }
            for fila in visibles
        ]

        paginacion = metadatos_paginacion(
            offset=offset,
            limite=limite,
            cantidad=len(clientes),
            hay_mas=hay_mas,
        )

        return {
            "datos": {
                "tipo": tipo,
                "terceros": clientes,
                "fecha_corte": fecha_corte.isoformat(),
                "nota_saldo": (
                    "El saldo refleja el estado actual del sistema, no un snapshot histórico."
                ),
                "saldo_minimo": float(saldo_minimo),
                **paginacion,
            },
            "resumen": self._resumen_listado(
                len(clientes), etiqueta, tipo, saldo_minimo, hay_mas, contexto
            ),
        }

    @staticmethod
    def _parsear_saldo(valor: Any) -> Decimal:
        try:
            return Decimal(str(valor or 0))
        except (InvalidOperation, ValueError) as error:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                "saldo_minimo no es un número válido.",
            ) from error

    @staticmethod
    def _parsear_fecha_corte(valor: Any) -> date:
        if not valor:
            from django.utils import timezone

            return timezone.localdate()
        try:
            return safe_parse_date(str(valor).strip())
        except ValueError as error:
            raise ErrorMcp(
                CodigoError.PARAMETROS_INVALIDOS,
                f"fecha_corte inválida: {valor}. Use YYYY-MM-DD.",
            ) from error

    @staticmethod
    def _resumen_listado(
        cantidad: int,
        etiqueta: str,
        tipo: str,
        saldo_minimo: Decimal,
        hay_mas: bool,
        contexto: Any,
    ) -> str:
        tipo_texto = "por cobrar" if tipo == "cxc" else "por pagar"
        if cantidad == 0:
            return (
                f"No hay {etiqueta} con cartera {tipo_texto} mayor a "
                f"{saldo_minimo:,.2f} en {contexto.empresa_nombre}."
            )

        sufijo = " Hay más resultados disponibles." if hay_mas else ""
        return (
            f"Se encontraron {cantidad} {etiqueta} con cartera {tipo_texto} "
            f"mayor a {saldo_minimo:,.2f} en {contexto.empresa_nombre}.{sufijo}"
        )
