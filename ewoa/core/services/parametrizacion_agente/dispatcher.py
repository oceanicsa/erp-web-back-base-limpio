"""Despacha acciones al servicio que ya usa el wizard. Sin reglas nuevas."""

from __future__ import annotations

from typing import Any, Callable

from rest_framework.exceptions import APIException

from ewoa.common.serializers.vendedor import VendedorSerializer
from ewoa.common.services.vendedor_services import VendedorService
from ewoa.core.services.parametrizacion_inicial_service import (
    ParametrizacionInicialService,
)
from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian
from ewoa.inventory.serializers.forma_pago import FormaDePagoSerializer
from ewoa.inventory.services.forma_pago_services import FormaPagoService

Handler = Callable[..., dict[str, Any]]


class AccionNoPermitidaError(ValueError):
    """La acción no está en la whitelist de despacho ERP."""


def despachar(user, request, accion: dict[str, Any]) -> dict[str, Any]:
    nombre = accion["action"]
    handler = HANDLERS.get(nombre)
    if handler is None:
        raise AccionNoPermitidaError(nombre)
    return handler(user, request, accion.get("params") or {})


def mensaje_excepcion(exc: Exception) -> str:
    if isinstance(exc, APIException):
        detail = exc.detail
        if isinstance(detail, dict):
            mensaje = detail.get("message") or detail.get("detail")
            if mensaje:
                return str(mensaje)
        return str(detail)
    return str(exc)


def _datos_generales(user, request, params: dict[str, Any]) -> dict[str, Any]:
    del request
    return ParametrizacionInicialService.actualizar_datos_generales(user, params)


def _iva(user, request, params: dict[str, Any]) -> dict[str, Any]:
    return ParametrizacionInicialService.actualizar_responsable_iva(
        user,
        request,
        responsable_iva=bool(params["responsable_iva"]),
        tarifa_iva_id=params.get("tarifa_iva_id"),
    )


def _inc(user, request, params: dict[str, Any]) -> dict[str, Any]:
    return ParametrizacionInicialService.actualizar_responsable_inc(
        user,
        request,
        responsable_inc=bool(params["responsable_inc"]),
        tarifa_inc_id=params.get("tarifa_inc_id"),
    )


def _fe(user, request, params: dict[str, Any]) -> dict[str, Any]:
    return ParametrizacionInicialService.actualizar_facturacion_electronica(
        user,
        request,
        maneja_facturacion_electronica=bool(
            params["maneja_facturacion_electronica"]
        ),
    )


def _caja_diaria(user, request, params: dict[str, Any]) -> dict[str, Any]:
    return ParametrizacionInicialService.actualizar_proceso_diario(
        user,
        request,
        maneja_caja_diaria=bool(params["maneja_caja_diaria"]),
        negocio_restaurante=None,
    )


def _tipo_operacion(user, request, params: dict[str, Any]) -> dict[str, Any]:
    proceso = ParametrizacionInicialService.obtener_proceso_diario(user, request)
    if not proceso.get("usa_proceso_diario"):
        raise ValueError(
            "Primero hay que activar la caja diaria / proceso diario."
        )
    return ParametrizacionInicialService.actualizar_proceso_diario(
        user,
        request,
        maneja_caja_diaria=True,
        negocio_restaurante=bool(params["negocio_restaurante"]),
    )


def _inventario(user, request, params: dict[str, Any]) -> dict[str, Any]:
    return ParametrizacionInicialService.actualizar_manejo_inventario(
        user,
        request,
        maneja_existencias=bool(params["maneja_existencias"]),
    )


def _propina(user, request, params: dict[str, Any]) -> dict[str, Any]:
    return ParametrizacionInicialService.actualizar_manejo_propina(
        user,
        request,
        maneja_propina=bool(params["maneja_propina"]),
    )


def _bolsa(user, request, params: dict[str, Any]) -> dict[str, Any]:
    return ParametrizacionInicialService.actualizar_manejo_bolsa(
        user,
        request,
        maneja_bolsa=bool(params["maneja_bolsa"]),
    )


def _domicilio(user, request, params: dict[str, Any]) -> dict[str, Any]:
    return ParametrizacionInicialService.actualizar_manejo_domicilio(
        user,
        request,
        maneja_domicilio=bool(params["maneja_domicilio"]),
    )


def _vendedores(user, request, params: dict[str, Any]) -> dict[str, Any]:
    del request
    creados = []
    for item in params["vendedores"]:
        data = {"nombre": item["nombre"], "activo": True}
        for campo in ("identificacion", "email", "telefono"):
            if item.get(campo):
                data[campo] = item[campo]
        serializer = VendedorSerializer(data=data)
        resultado = VendedorService.create_vendedor(user, serializer)
        creados.append(resultado["data"]["nombre"])
    return {"creados": creados}


def _formas_pago(user, request, params: dict[str, Any]) -> dict[str, Any]:
    del request
    creadas = []
    for item in params["formas_pago"]:
        metodo = int(item["metodo_pago_dian"])
        es_credito = metodo == int(ValoresMetodoDePagoDian.CREDITO)
        plazos = (
            [FormaPagoService.plazo_credito_parametrizacion()]
            if es_credito
            else []
        )
        data: dict[str, Any] = {
            "descripcion": item["descripcion"],
            "activo": True,
            "para_ventas": True,
            "para_compras": True,
            "metodo_pago_dian": metodo,
            "plazos": plazos,
        }
        serializer = FormaDePagoSerializer(data=data)
        resultado = FormaPagoService.create_forma_pago(user, serializer)
        creadas.append(resultado["data"]["descripcion"])
    return {"creadas": creadas}


HANDLERS: dict[str, Handler] = {
    "actualizar_datos_generales": _datos_generales,
    "actualizar_responsable_iva": _iva,
    "actualizar_responsable_inc": _inc,
    "actualizar_facturacion_electronica": _fe,
    "actualizar_caja_diaria": _caja_diaria,
    "actualizar_tipo_operacion": _tipo_operacion,
    "actualizar_manejo_inventario": _inventario,
    "actualizar_manejo_propina": _propina,
    "actualizar_manejo_bolsa": _bolsa,
    "actualizar_manejo_domicilio": _domicilio,
    "crear_vendedores": _vendedores,
    "crear_formas_pago": _formas_pago,
}
