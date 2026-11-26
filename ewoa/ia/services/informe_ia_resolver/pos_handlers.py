"""Handlers IA — informes POS (catálogo front)."""

from __future__ import annotations

from typing import Any, Dict

from ewoa.ia.services.informe_ia_resolver.contexto_datos import contexto_a_datos_ia
from ewoa.ia.services.informe_ia_resolver.filtros import normalizar_claves_filtros
from ewoa.ia.errors.errores_ia import IaInformeAnalisisInvalidoError
from ewoa.ia.services.informe_ia_resolver.request_adapter import adaptar_request


def _req_pos(request, filtros: Dict[str, Any] | None) -> Any:
    params = normalizar_claves_filtros(filtros)
    params["imprimir"] = False
    return adaptar_request(request, params)


def _unwrap(raw: Any) -> Any:
    if isinstance(raw, dict) and "data" in raw:
        return raw["data"]
    return raw


def resolve_pos_cuadre_caja(request, user, filtros):
    from ewoa.pos.services.informe_cuadre_caja_service import InformeCuadreCajaService

    req = _req_pos(request, filtros)
    data = InformeCuadreCajaService.datos_desde_peticion(user, req)
    return contexto_a_datos_ia(data)


def resolve_pos_domicilios(request, user, filtros):
    from ewoa.pos.services.informe_domicilios_service import InformeDomiciliosService

    req = _req_pos(request, filtros)
    params = InformeDomiciliosService.params_desde_query(req.query_params)
    payload = InformeDomiciliosService._build_payload(user, params)
    return contexto_a_datos_ia(payload)


def resolve_pos_propinas(request, user, filtros):
    from ewoa.pos.services.informe_propinas_service import InformePropinasService

    req = _req_pos(request, filtros)
    params = InformePropinasService.params_desde_query(req.query_params)
    payload = InformePropinasService._build_payload(user, params)
    return contexto_a_datos_ia(payload)


def resolve_pos_ventas_forma_pago(request, user, filtros):
    from ewoa.pos.services.informe_ventas_forma_pago_servicio import (
        construir_servicio_desde_query,
    )

    req = _req_pos(request, filtros)
    servicio = construir_servicio_desde_query(req.query_params)
    ctx = servicio._construir_contexto(user)
    return contexto_a_datos_ia(ctx)


def resolve_pos_ventas_producto_grupo(request, user, filtros):
    from ewoa.pos.services.informe_ventas_pos_service import (
        InformeVentasPosService,
        build_params_from_dict,
    )

    merged = normalizar_claves_filtros(filtros)
    params = build_params_from_dict(merged, None)
    out = InformeVentasPosService.generar(user, params)
    return contexto_a_datos_ia(_unwrap(out))


def resolve_pos_facturas_detalladas(request, user, filtros):
    from ewoa.pos.services.facturas_detalladas_pos_service import (
        FacturasDetalladasPosService,
    )

    req = _req_pos(request, filtros)
    raw = FacturasDetalladasPosService.respuesta_desde_peticion(user, req)
    return contexto_a_datos_ia(_unwrap(raw))


def resolve_pos_facturas_no_pagadas(request, user, filtros):
    from ewoa.pos.services.informe_facturas_no_pagadas_anuladas_service import (
        InformeFacturasNoPagadasAnuladasService,
    )

    req = _req_pos(request, filtros)
    raw = InformeFacturasNoPagadasAnuladasService.respuesta_desde_peticion(user, req)
    return contexto_a_datos_ia(_unwrap(raw))


def resolve_pos_auditorias(request, user, filtros):
    from ewoa.pos.services.informe_consecutivos_faltantes_service import (
        InformeConsecutivosFaltantesService,
    )

    req = _req_pos(request, filtros)
    params = InformeConsecutivosFaltantesService.params_desde_query(req.query_params)
    payload = InformeConsecutivosFaltantesService._build_payload(user, params)
    return contexto_a_datos_ia(payload)


def resolve_pos_tirilla_cierre(request, user, filtros):
    from ewoa.pos.services.informe_tirilla_cierre_service import (
        InformeTirillaCierreService,
    )

    req = _req_pos(request, filtros)
    data = InformeTirillaCierreService.datos_desde_peticion(user, req)
    return contexto_a_datos_ia(data)


def resolve_pos_rendimiento_kds(request, user, filtros):
    from ewoa.pos.services.informe_kds_tiempos_service import InformeKdsTiemposService
    from ewoa.pos.views.informe_kds_tiempos import parse_informe_kds_params

    req = _req_pos(request, filtros)
    params = parse_informe_kds_params(req.query_params)
    data = InformeKdsTiemposService.generar_informe(params)
    return contexto_a_datos_ia(data)


def resolve_pos_monedero_aperturas(request, user, filtros):
    from ewoa.pos.services.monedero_apertura_services import MonederoAperturaService

    req = _req_pos(request, filtros)
    qp = req.query_params
    limite = qp.get("limite", 100)
    data = MonederoAperturaService.listar(
        user,
        fecha_desde=qp.get("fecha_desde"),
        fecha_hasta=qp.get("fecha_hasta"),
        bodega_id=qp.get("bodega_id"),
        origen=qp.get("origen"),
        limite=int(limite) if str(limite).isdigit() else 100,
    )
    return contexto_a_datos_ia(data)


def resolve_pos_resumen_ventas(request, user, filtros):
    from ewoa.pos.services.resumen_ventas_pos_service import ResumenVentasPosService

    req = _req_pos(request, filtros)
    raw = ResumenVentasPosService.respuesta_desde_peticion(user, req)
    if hasattr(raw, "get"):
        return contexto_a_datos_ia(raw)
    if isinstance(raw, dict):
        return contexto_a_datos_ia(_unwrap(raw))
    raise IaInformeAnalisisInvalidoError(
        motivo="resumen ventas POS sin datos JSON",
        field="filtros",
    )


POS_INFORME_IA_HANDLERS = {
    "pos_cuadre_caja": resolve_pos_cuadre_caja,
    "pos_resumen_ventas": resolve_pos_resumen_ventas,
    "pos_domicilios": resolve_pos_domicilios,
    "pos_propinas": resolve_pos_propinas,
    "pos_ventas_forma_pago": resolve_pos_ventas_forma_pago,
    "pos_ventas_producto_grupo": resolve_pos_ventas_producto_grupo,
    "pos_facturas_detalladas": resolve_pos_facturas_detalladas,
    "pos_facturas_no_pagadas": resolve_pos_facturas_no_pagadas,
    "pos_auditorias": resolve_pos_auditorias,
    "pos_tirilla_cierre": resolve_pos_tirilla_cierre,
    "pos_rendimiento_kds": resolve_pos_rendimiento_kds,
    "pos_monedero_aperturas": resolve_pos_monedero_aperturas,
}
