"""
Ingesta de comandos en el buzón del tenant.
"""

from __future__ import annotations

import uuid
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from ewoa.integraciones.constants import OPERACION_DOCUMENTOS_CREAR
from ewoa.integraciones.errors.errores_integracion import IntegracionValidacionError
from ewoa.integraciones.models.mensaje import (
    EstadoIntegracionMensaje,
    IntegracionMensaje,
)
from ewoa.integraciones.registry.entidades import (
    ENTIDAD_DOCUMENTOS,
    ENTIDAD_PRODUCTOS,
    ENTIDAD_RECIBOS_CAJA,
    ENTIDAD_TERCEROS,
    entidad_a_operacion_crear,
    es_entidad_entrada_valida,
    obligatorios_entidad,
)
from ewoa.integraciones.services.autenticacion_service import ContextoIntegracionAuth
from ewoa.integraciones.services.cola_integracion import publicar_procesar_mensaje
from ewoa.integraciones.services.integracion_entrada_documento_payload import (
    es_payload_api_documento,
)
from ewoa.integraciones.services.tenant_ejecucion import bind_tenant_integracion

_PAYLOAD_KEY = {
    ENTIDAD_DOCUMENTOS: "documentos",
    "terceros": "terceros",
    "productos": "productos",
    "recibos-caja": "recibos_caja",
}


def _errores_validacion_terceros(indice: int, item: dict[str, Any]) -> list[dict]:
    errores: list[dict] = []
    nombre = (
        item.get("primerNombre")
        or item.get("nombre")
        or item.get("primer_nombre")
        or ""
    )
    if not str(nombre).strip():
        errores.append(
            {
                "indice": indice,
                "campo": "primerNombre",
                "code": "obligatorio",
                "message": "Falta nombre (primerNombre o nombre)",
            }
        )
    apellido = (
        item.get("apellido")
        or item.get("primer_apellido")
        or item.get("primerApellido")
        or ""
    )
    if not str(apellido).strip():
        errores.append(
            {
                "indice": indice,
                "campo": "apellido",
                "code": "obligatorio",
                "message": "Falta apellido (apellido o primer_apellido)",
            }
        )
    return errores


def _errores_validacion_productos(indice: int, item: dict[str, Any]) -> list[dict]:
    errores: list[dict] = []
    tiene_tarifa = item.get("tarifa_iva") not in (None, "")
    tiene_pct = item.get("porcentaje_iva") not in (None, "")
    if not tiene_tarifa and not tiene_pct:
        errores.append(
            {
                "indice": indice,
                "campo": "tarifa_iva",
                "code": "obligatorio",
                "message": (
                    "Falta tarifa_iva (id) o porcentaje_iva " "(ej. 19 para IVA 19%)"
                ),
            }
        )
    return errores


def _errores_validacion_recibos_caja(indice: int, item: dict[str, Any]) -> list[dict]:
    errores: list[dict] = []
    for campo in ("tipo_documento", "fecha"):
        val = item.get(campo)
        if val is None or val == "":
            errores.append(
                {
                    "indice": indice,
                    "campo": campo,
                    "code": "obligatorio",
                    "message": f"Falta {campo}",
                }
            )
    tercero_ok = item.get("tercero") not in (None, "")
    if not tercero_ok:
        tercero_ok = bool(
            str(item.get("tercero_nit") or "").strip()
            or str(item.get("tercero_identificacion") or "").strip()
        )
    if not tercero_ok:
        errores.append(
            {
                "indice": indice,
                "campo": "tercero",
                "code": "obligatorio",
                "message": "Falta tercero (id, {nit} o tercero_nit)",
            }
        )
    tipo = str(item.get("tipo_documento") or "").strip().lower()
    if tipo != "recibo":
        return errores
    if item.get("bodega") in (None, ""):
        errores.append(
            {
                "indice": indice,
                "campo": "bodega",
                "code": "obligatorio",
                "message": "Falta bodega",
            }
        )
    cuentas = (
        item.get("valor_cuenta_bancaria")
        or item.get("cuentas_bancarias")
        or item.get("cuentas")
    )
    if not cuentas or not isinstance(cuentas, list):
        errores.append(
            {
                "indice": indice,
                "campo": "valor_cuenta_bancaria",
                "code": "obligatorio",
                "message": "Falta valor_cuenta_bancaria",
            }
        )
    return errores


def _errores_validacion_documentos(
    indice: int,
    item: dict[str, Any],
    obligatorios: tuple[str, ...],
) -> list[dict]:
    errores: list[dict] = []
    if es_payload_api_documento(item):
        checks = (
            ("tipo_de_documento", item.get("tipo_de_documento")),
            ("numero_documento", item.get("numero_documento")),
            ("fecha", item.get("fecha")),
        )
        items_key = item.get("items") or item.get("documento_items")
        for campo, val in checks:
            if val is None or val == "":
                errores.append(
                    {
                        "indice": indice,
                        "campo": campo,
                        "code": "obligatorio",
                        "message": f"Falta {campo}",
                    }
                )
        if not items_key or not isinstance(items_key, list):
            errores.append(
                {
                    "indice": indice,
                    "campo": "items",
                    "code": "obligatorio",
                    "message": "Falta items",
                }
            )
        return errores
    for campo in obligatorios:
        val = item.get(campo)
        if val is None or val == "":
            errores.append(
                {
                    "indice": indice,
                    "campo": campo,
                    "code": "obligatorio",
                    "message": f"Falta {campo}",
                }
            )
    items = item.get("documento_items")
    if not items or not isinstance(items, list):
        errores.append(
            {
                "indice": indice,
                "campo": "documento_items",
                "code": "obligatorio",
                "message": "Falta documento_items",
            }
        )
    return errores


class IntegracionMensajeIngestaService:
    @classmethod
    def aceptar_documentos(
        cls,
        ctx: ContextoIntegracionAuth,
        payload: Any,
        llave_idempotencia: str,
    ) -> dict[str, Any]:
        return cls.aceptar_entrada(
            ctx,
            ENTIDAD_DOCUMENTOS,
            payload,
            llave_idempotencia,
        )

    @classmethod
    def aceptar_entrada(
        cls,
        ctx: ContextoIntegracionAuth,
        entidad: str,
        payload: Any,
        llave_idempotencia: str,
    ) -> dict[str, Any]:
        if not es_entidad_entrada_valida(entidad):
            raise IntegracionValidacionError(f"Entidad no soportada: {entidad}")

        operacion = entidad_a_operacion_crear(entidad)
        if not operacion:
            raise IntegracionValidacionError(f"Sin operación para entidad: {entidad}")

        llave = (llave_idempotencia or "").strip()
        if not llave:
            raise IntegracionValidacionError("Idempotency-Key es requerido")

        bind_tenant_integracion(ctx.empresa)
        existente = IntegracionMensaje.objects.filter(
            cliente_id=ctx.cliente.client_id,
            llave_idempotencia=llave,
        ).first()
        if existente is not None:
            return cls.serializar_mensaje(existente)

        cls._validar_payload_entrada(entidad, payload)
        payload_key = _PAYLOAD_KEY.get(entidad, entidad)
        ahora = timezone.now()
        mensaje_id = uuid.uuid4()
        try:
            with transaction.atomic():
                mensaje = IntegracionMensaje.objects.create(
                    id=mensaje_id,
                    cliente_id=ctx.cliente.client_id,
                    operacion=operacion or OPERACION_DOCUMENTOS_CREAR,
                    llave_idempotencia=llave,
                    payload={payload_key: payload},
                    estado=EstadoIntegracionMensaje.PENDIENTE,
                    proximo_intento=ahora,
                )
                publicar_procesar_mensaje(
                    tenant_id=ctx.empresa.id,
                    mensaje_id=str(mensaje.id),
                )
        except IntegrityError:
            duplicado = IntegracionMensaje.objects.filter(
                cliente_id=ctx.cliente.client_id,
                llave_idempotencia=llave,
            ).first()
            if duplicado is None:
                raise
            return cls.serializar_mensaje(duplicado)
        return cls.serializar_mensaje(mensaje, creado=True)

    @classmethod
    def consultar_mensaje(
        cls,
        ctx: ContextoIntegracionAuth,
        mensaje_id: uuid.UUID,
    ) -> dict[str, Any]:
        bind_tenant_integracion(ctx.empresa)
        mensaje = IntegracionMensaje.objects.filter(
            id=mensaje_id,
            cliente_id=ctx.cliente.client_id,
        ).first()
        if mensaje is None:
            raise IntegracionValidacionError("Mensaje no encontrado")
        return cls.serializar_mensaje(mensaje)

    @classmethod
    def _validar_payload_entrada(  # pylint: disable=too-many-branches
        cls, entidad: str, payload: Any
    ) -> None:
        if not isinstance(payload, list):
            raise IntegracionValidacionError(
                "El cuerpo debe ser un array JSON de registros"
            )
        if not payload:
            raise IntegracionValidacionError("El array está vacío")
        if len(payload) > 100:
            raise IntegracionValidacionError("Máximo 100 registros por mensaje")

        obligatorios = obligatorios_entidad(entidad)
        errores: list[dict] = []
        for idx, item in enumerate(payload):
            if not isinstance(item, dict):
                raise IntegracionValidacionError(
                    "Cada registro debe ser un objeto JSON"
                )
            if entidad == ENTIDAD_TERCEROS:
                nit = item.get("nit") or item.get("identificacion")
                if nit is None or str(nit).strip() == "":
                    errores.append(
                        {
                            "indice": idx,
                            "campo": "nit",
                            "code": "obligatorio",
                            "message": "Falta nit o identificacion",
                        }
                    )
                errores.extend(_errores_validacion_terceros(idx, item))
                continue
            if entidad == ENTIDAD_PRODUCTOS:
                errores.extend(_errores_validacion_productos(idx, item))
                for campo in obligatorios:
                    val = item.get(campo)
                    if val is None or val == "":
                        errores.append(
                            {
                                "indice": idx,
                                "campo": campo,
                                "code": "obligatorio",
                                "message": f"Falta {campo}",
                            }
                        )
                continue
            if entidad == ENTIDAD_DOCUMENTOS:
                errores.extend(_errores_validacion_documentos(idx, item, obligatorios))
                continue
            if entidad == ENTIDAD_RECIBOS_CAJA:
                errores.extend(_errores_validacion_recibos_caja(idx, item))
                continue
            for campo in obligatorios:
                val = item.get(campo)
                if val is None or val == "":
                    errores.append(
                        {
                            "indice": idx,
                            "campo": campo,
                            "code": "obligatorio",
                            "message": f"Falta {campo}",
                        }
                    )
        if errores:
            raise IntegracionValidacionError(
                "Validación estructural fallida",
                errores_campo=errores,
            )

    @staticmethod
    def serializar_mensaje(
        mensaje: IntegracionMensaje,
        *,
        creado: bool = False,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "mensaje_id": str(mensaje.id),
            "estado": mensaje.estado,
            "operacion": mensaje.operacion,
            "llave_idempotencia": mensaje.llave_idempotencia,
            "recibido_en": mensaje.recibido_en.isoformat(),
        }
        if mensaje.error_codigo:
            data["error_codigo"] = mensaje.error_codigo
            data["error_detalle"] = mensaje.error_detalle
        if mensaje.estado == EstadoIntegracionMensaje.APLICADO:
            data["resultado"] = {
                "tipo": mensaje.resultado_tipo,
                "documento_id": mensaje.resultado_id,
                **(mensaje.resultado_extra or {}),
            }
        if creado:
            data["creado"] = True
        return data
