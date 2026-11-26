"""Resolución de datos por informe_codigo (misma lógica que PDF/JSON)."""

from __future__ import annotations

from typing import Any, Callable, Dict

from ewoa.ia.errors.errores_ia import (
    IaInformeAnalisisInvalidoError,
    MENSAJE_ANALISIS_SIN_DATOS,
)
from ewoa.ia.services.informe_ia_resolver.contexto_datos import contexto_a_datos_ia
from ewoa.ia.services.informe_ia_resolver.filtros import (
    aplicar_alias_query,
    normalizar_claves_filtros,
)
from ewoa.ia.services.informe_ia_resolver.request_adapter import adaptar_request


def _mensaje_usuario_filtros(motivo: str) -> str:
    texto = (motivo or "").lower()
    if "producto" in texto:
        return "Seleccione un producto para generar el análisis."
    return MENSAJE_ANALISIS_SIN_DATOS


def _fallo_filtros(mensaje: str) -> None:
    raise IaInformeAnalisisInvalidoError(
        motivo=mensaje,
        field="filtros",
        mensaje_usuario=_mensaje_usuario_filtros(mensaje),
    )


def _resolver_con_request(
    request,
    filtros: Dict[str, Any] | None,
    *,
    alias: Dict[str, str] | None = None,
    fetch: Callable,
) -> Dict[str, Any]:
    params = normalizar_claves_filtros(filtros)
    if alias:
        params = aplicar_alias_query(params, alias)
    req = adaptar_request(request, params)
    ctx = fetch(req)
    datos = contexto_a_datos_ia(ctx)
    if not datos.get("filas") and not datos.get("totales") and not (
        datos.get("texto_resumen") or ""
    ).strip():
        _fallo_filtros("el informe no devolvió datos con los filtros indicados")
    return datos


def resolve_resumen_ventas(request, _user, filtros):
    from ewoa.inventory.services.resumen_ventas_service import ResumenVentasService
    from ewoa.inventory.views.resumen_ventas import _validar_y_preparar_params

    alias = {
        "cliente_id": "tercero",
        "documento_ids": "tipos_documento",
        "vendedor_ids": "vendedores",
        "forma_pago_ids": "formas_pago",
        "grupo_ids": "grupos",
        "subgrupo_ids": "subgrupos",
        "bodega_ids": "bodegas",
    }
    params = aplicar_alias_query(normalizar_claves_filtros(filtros), alias)
    req = adaptar_request(request, params)
    dto, err = _validar_y_preparar_params(req)
    if err is not None:
        _fallo_filtros("filtros inválidos para resumen de ventas")
    raw = ResumenVentasService.obtener_datos_informe(req, dto)
    return contexto_a_datos_ia(raw)


def resolve_productos_mas_vendidos(request, _user, filtros):
    from ewoa.inventory.services.productos_mas_vendidos_service import (
        ProductosMasVendidosService,
    )
    from ewoa.inventory.views.productos_mas_vendidos import _params_dto_o_error

    alias = {"grupo_ids": "grupos", "bodega_ids": "bodegas"}
    req = adaptar_request(
        request, aplicar_alias_query(normalizar_claves_filtros(filtros), alias)
    )
    dto, err = _params_dto_o_error(req)
    if err is not None:
        _fallo_filtros("filtros inválidos para productos más vendidos")
    raw = ProductosMasVendidosService.respuesta_json_datos(dto)
    return contexto_a_datos_ia(raw)


def resolve_grafico_ventas(request, _user, filtros):
    from ewoa.inventory.services.grafico_ventas_service import GraficoVentasService
    from ewoa.inventory.views.grafico_ventas import _validar_y_crear_dto

    alias = {"documento_ids": "tipos_documento", "bodega_ids": "bodegas"}
    req = adaptar_request(
        request, aplicar_alias_query(normalizar_claves_filtros(filtros), alias)
    )
    ok, result = _validar_y_crear_dto(req)
    if not ok:
        _fallo_filtros("filtros inválidos para gráfico de ventas")
    raw = GraficoVentasService.obtener_datos_informe(req, result)
    return contexto_a_datos_ia(raw)


def resolve_saldos_detallado(request, _user, filtros):
    from ewoa.inventory.services.saldos_detallado_service import SaldosDetalladoService
    from ewoa.inventory.views.saldos_detallado import _build_params_dto

    params = aplicar_alias_query(
        normalizar_claves_filtros(filtros),
        {
            "incluir_con_costos": "incluir_costos",
            "tipo_inventario_id": "tipo_inventario_ids",
            "unidad_medida_id": "unidad_medida_ids",
        },
    )
    if params.get("subgrupo_id") and "subgrupo_ids" not in params:
        params["subgrupo_ids"] = [params.pop("subgrupo_id")]
    req = adaptar_request(request, params)
    try:
        dto = _build_params_dto(req)
    except ValueError as exc:
        _fallo_filtros(str(exc))
    calc = SaldosDetalladoService.calcular_datos(req, dto)
    ctx = {
        "bodegas": calc.bodegas_data,
        "total_productos": calc.total_productos,
        "total_general_cantidad": calc.total_cantidad,
        "total_general_costo": calc.total_costo,
    }
    return contexto_a_datos_ia(ctx)


def resolve_saldos_resumidos(request, _user, filtros):
    from ewoa.inventory.services.saldos_resumido_service import SaldosResumidoService
    from ewoa.inventory.views.saldos_resumido import (
        _parse_saldos_resumido_params,
        _validate_and_build_dto,
    )

    req = adaptar_request(request, normalizar_claves_filtros(filtros))
    parsed = _parse_saldos_resumido_params(req)
    dto, err = _validate_and_build_dto(parsed)
    if err is not None:
        _fallo_filtros("filtros inválidos para saldos resumidos")
    calc = SaldosResumidoService.calcular_datos(req, dto)
    ctx = {"bodegas": getattr(calc, "bodegas_data", [])}
    return contexto_a_datos_ia(ctx)


def _resolve_kardex(request, filtros, consolidado: bool):
    if consolidado:
        from ewoa.inventory.services.kardex_consolidado_service import (
            KardexConsolidadoParamsDTO,
            KardexConsolidadoService,
        )
        from ewoa.inventory.views.kardex_consolidado import _parse_kardex_params

        svc = KardexConsolidadoService
        dto_cls = KardexConsolidadoParamsDTO
    else:
        from ewoa.inventory.services.kardex_detallado_service import (
            KardexDetalladoParamsDTO,
            KardexDetalladoService,
        )
        from ewoa.inventory.views.kardex_detallado import _parse_kardex_params

        svc = KardexDetalladoService
        dto_cls = KardexDetalladoParamsDTO

    req = adaptar_request(request, normalizar_claves_filtros(filtros))
    params = _parse_kardex_params(req)
    if not params.get("producto_id"):
        _fallo_filtros("falta producto en filtros de kardex")
    dto = dto_cls(
        producto_id=params["producto_id"],
        periodo_desde=params["periodo_desde"],
        periodo_hasta=params["periodo_hasta"],
        bodegas_ids=params["bodegas_ids"],
        tipos_documento_ids=params["tipos_documento_ids"],
    )
    calc = svc.calcular_datos(req, dto)
    ctx = getattr(calc, "__dict__", {}) or {}
    return contexto_a_datos_ia(ctx)


def resolve_kardex_detallado(request, _user, filtros):
    return _resolve_kardex(request, filtros, consolidado=False)


def resolve_kardex_consolidado(request, _user, filtros):
    from ewoa.inventory.services.kardex_consolidado_service import (
        KardexConsolidadoParamsDTO,
        KardexConsolidadoService,
    )
    from ewoa.inventory.views.kardex_consolidado import (
        _parse_kardex_consolidado_params,
    )

    req = adaptar_request(request, normalizar_claves_filtros(filtros))
    params = _parse_kardex_consolidado_params(req)
    if not params.get("fecha_desde") or not params.get("fecha_hasta"):
        _fallo_filtros("faltan fechas en kardex consolidado")
    dto = KardexConsolidadoParamsDTO(
        fecha_desde=params["fecha_desde"],
        fecha_hasta=params["fecha_hasta"],
        bodegas_ids=params["bodegas_ids"],
        producto_id=params.get("producto_id"),
        grupos_ids=params.get("grupos_ids"),
        subgrupos_ids=params.get("subgrupos_ids"),
        tipos_inventarios_ids=params.get("tipos_inventarios_ids"),
        tipos_documento_ids=params.get("tipos_documento_ids"),
        unidades_medida_ids=params.get("unidades_medida_ids"),
        referencia=params.get("referencia"),
        incluir_sin_existencias=params.get("incluir_sin_existencias"),
    )
    calc = KardexConsolidadoService.calcular_datos(req, dto)
    return contexto_a_datos_ia(getattr(calc, "__dict__", {}))


def resolve_informe_gastos(request, _user, filtros):
    from ewoa.inventory.services.informe_gastos_service import InformeGastosService

    return _resolver_con_request(
        request, filtros, fetch=InformeGastosService.build_report_context
    )


def resolve_compras_activo_fijo(request, _user, filtros):
    from ewoa.contabilidad.services.informe_compras_activo_fijo_service import (
        InformeComprasActivoFijoService,
    )

    return _resolver_con_request(
        request,
        filtros,
        fetch=InformeComprasActivoFijoService.build_report_context,
    )


def resolve_informes_varios(request, _user, filtros):
    from ewoa.inventory.services.informes_varios_service import (
        InformesVariosParamsDTO,
        InformesVariosService,
    )
    from ewoa.inventory.views.informes_varios import _parse_informes_varios_params

    req = adaptar_request(request, normalizar_claves_filtros(filtros))
    params = _parse_informes_varios_params(req)
    if not params.get("fecha_desde") or not params.get("fecha_hasta"):
        _fallo_filtros("faltan fechas en informes varios")
    dto = InformesVariosParamsDTO(
        reporte=params.get("reporte") or 1,
        fecha_desde=params["fecha_desde"],
        fecha_hasta=params["fecha_hasta"],
        numero_desde=params.get("numero_desde"),
        numero_hasta=params.get("numero_hasta"),
        prefijo=params.get("prefijo"),
        prefijos=params.get("prefijos"),
        tipos_documento_ids=params.get("tipos_documento_ids"),
        tercero_id=params.get("tercero_id"),
        vendedores_ids=params.get("vendedores_ids"),
        formas_pago_ids=params.get("formas_pago_ids"),
        bodegas_ids=params.get("bodegas_ids"),
        bodegas_destino_ids=params.get("bodegas_destino_ids"),
        producto_id=params.get("producto_id"),
        grupos_ids=params.get("grupos_ids"),
        subgrupos_ids=params.get("subgrupos_ids"),
        tipos_inventarios_ids=params.get("tipos_inventarios_ids"),
        unidades_medida_ids=params.get("unidades_medida_ids"),
        referencia=params.get("referencia"),
        option_key=params.get("option_key") or "",
    )
    docs = InformesVariosService._obtener_documentos_filtrados(dto)
    if dto.reporte == 2:
        raw = InformesVariosService.calcular_datos_detallado(docs)
    else:
        raw = InformesVariosService.calcular_datos_totalizado(docs)
    return contexto_a_datos_ia(raw)


def resolve_cxp_proveedor_edades(request, _user, filtros):
    from ewoa.cxp.services.cuentas_por_pagar_edades_service import (
        CuentasPorPagarEdadesService,
    )

    return _resolver_con_request(
        request,
        filtros,
        fetch=CuentasPorPagarEdadesService.build_report_context,
    )


def resolve_cxc_cartera_edades(request, _user, filtros):
    from ewoa.cxc.services.cartera_edades_cxc_service import CarteraEdadesCxcService

    return _resolver_con_request(
        request,
        filtros,
        fetch=CarteraEdadesCxcService.build_report_context,
    )


def resolve_cxp_movimiento(request, _user, filtros):
    from ewoa.cxp.services.movimiento_cxp_service import MovimientoCxpService

    return _resolver_con_request(
        request,
        filtros,
        fetch=MovimientoCxpService.build_bundle_pdf_consulta,
    )


def resolve_cxp_extracto(request, _user, filtros):
    from ewoa.cxp.services.extracto_cliente_cxp_service import ExtractoClienteCxpService

    return _resolver_con_request(
        request,
        filtros,
        fetch=ExtractoClienteCxpService.build_informe_bundle,
    )


def resolve_cxp_listado_pagos(request, _user, filtros):
    from ewoa.cxp.services.listado_comprobante_egreso_cxp_service import (
        ListadoComprobanteEgresoCxpService,
    )

    return _resolver_con_request(
        request,
        filtros,
        fetch=ListadoComprobanteEgresoCxpService.build_informe_bundle,
    )


def resolve_cxc_extracto(request, _user, filtros):
    from ewoa.cxc.services.extracto_cliente_cxc_service import ExtractoClienteCxcService

    return _resolver_con_request(
        request,
        filtros,
        fetch=ExtractoClienteCxcService.build_informe_bundle,
    )


def resolve_cxc_listado_recibos(request, _user, filtros):
    from ewoa.cxc.services.listado_recibos_cxc_service import ListadoRecibosCxcService

    return _resolver_con_request(
        request,
        filtros,
        fetch=ListadoRecibosCxcService.build_informe_bundle,
    )


def resolve_cxc_movimiento(request, _user, filtros):
    from ewoa.cxc.services.movimiento_cxc_service import MovimientoCxcService

    return _resolver_con_request(
        request,
        filtros,
        fetch=MovimientoCxcService.build_bundle_pdf_consulta,
    )


def resolve_ctb_balance_general(request, user, filtros):
    from ewoa.contabilidad.services.balance_general_service import BalanceGeneralService

    req = adaptar_request(request, normalizar_claves_filtros(filtros))
    ctx = BalanceGeneralService.build_report_context(
        user, req.query_params, request=req
    )
    return contexto_a_datos_ia(ctx)


def resolve_ctb_balance_prueba(request, _user, filtros):
    from ewoa.contabilidad.services.balance_prueba_service import BalancePruebaService

    return _resolver_con_request(
        request,
        filtros,
        fetch=BalancePruebaService.build_report_context,
    )


def resolve_ctb_estado_resultados(request, user, filtros):
    from ewoa.contabilidad.services.estado_resultados_service import (
        EstadoResultadosService,
    )

    req = adaptar_request(request, normalizar_claves_filtros(filtros))
    ctx = EstadoResultadosService.build_report_context(
        user, req.query_params, request=req
    )
    return contexto_a_datos_ia(ctx)


def resolve_ctb_saldos_fecha(request, user, filtros):
    from ewoa.contabilidad.services.saldos_fecha_cuenta_service import (
        SaldosFechaCuentaService,
    )

    req = adaptar_request(request, normalizar_claves_filtros(filtros))
    raw = SaldosFechaCuentaService.consultar(user, req.query_params)
    return contexto_a_datos_ia(raw)


def resolve_ctb_movimiento(request, user, filtros):
    from ewoa.contabilidad.services.movimiento_consulta_service import (
        MovimientoConsultaService,
    )

    req = adaptar_request(request, normalizar_claves_filtros(filtros))
    raw = MovimientoConsultaService.consultar(user, req.query_params)
    return contexto_a_datos_ia(raw)


def resolve_ctb_auxiliar(request, _user, filtros):
    from ewoa.contabilidad.services.auxiliar_contable_service import (
        AuxiliarContableService,
    )

    return _resolver_con_request(
        request,
        filtros,
        fetch=AuxiliarContableService.build_report_context,
    )


def resolve_ctb_comparativo(request, user, filtros):
    from ewoa.contabilidad.services.comparativo_cuenta_periodo_service import (
        ComparativoCuentaPeriodoService,
    )
    from ewoa.contabilidad.services.comparativo_cuentas_rango_periodos_service import (
        ComparativoCuentasRangoPeriodosService,
    )
    from ewoa.contabilidad.services.comparativo_grupos_cuentas_service import (
        ComparativoGruposCuentasService,
    )
    from ewoa.contabilidad.services.comparativo_tercero_service import (
        ComparativoTerceroService,
    )

    normalizados = normalizar_claves_filtros(filtros)
    tipo = str(normalizados.get("tipo") or "cuenta-periodo")
    servicios = {
        "tercero": ComparativoTerceroService,
        "cuenta-periodo": ComparativoCuentaPeriodoService,
        "grupos-cuentas": ComparativoGruposCuentasService,
        "cuentas-rango-periodos": ComparativoCuentasRangoPeriodosService,
    }
    servicio = servicios.get(tipo, ComparativoCuentaPeriodoService)
    req = adaptar_request(request, normalizados)
    ctx = servicio.build_report_context(user, req.query_params, request=req)
    return contexto_a_datos_ia(ctx)


from ewoa.ia.services.informe_ia_resolver.pos_handlers import POS_INFORME_IA_HANDLERS

INFORME_IA_HANDLERS: Dict[str, Callable] = {
    "resumen_ventas": resolve_resumen_ventas,
    "productos_mas_vendidos": resolve_productos_mas_vendidos,
    "grafico_ventas": resolve_grafico_ventas,
    "saldos_detallado": resolve_saldos_detallado,
    "saldos_resumidos": resolve_saldos_resumidos,
    "kardex_detallado": resolve_kardex_detallado,
    "kardex_consolidado": resolve_kardex_consolidado,
    "informe_gastos": resolve_informe_gastos,
    "compras_activo_fijo": resolve_compras_activo_fijo,
    "informes_varios": resolve_informes_varios,
    "cxp_proveedor_edades": resolve_cxp_proveedor_edades,
    "cxc_cartera_edades": resolve_cxc_cartera_edades,
    "cxp_movimiento": resolve_cxp_movimiento,
    "cxp_extracto_factura": resolve_cxp_extracto,
    "cxp_listado_pagos": resolve_cxp_listado_pagos,
    "cxc_extracto_factura": resolve_cxc_extracto,
    "cxc_listado_recibos": resolve_cxc_listado_recibos,
    "cxc_movimiento": resolve_cxc_movimiento,
    "ctb_balance_general": resolve_ctb_balance_general,
    "ctb_balance_prueba": resolve_ctb_balance_prueba,
    "ctb_estado_resultados": resolve_ctb_estado_resultados,
    "ctb_saldos_fecha": resolve_ctb_saldos_fecha,
    "ctb_movimiento": resolve_ctb_movimiento,
    "ctb_auxiliar": resolve_ctb_auxiliar,
    "ctb_comparativo": resolve_ctb_comparativo,
}
INFORME_IA_HANDLERS.update(POS_INFORME_IA_HANDLERS)
