"""
Aplica lote de terceros (Entrada push) con el mismo flujo que TerceroViewSet.create.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction

from ewoa.common.errors.errores_tercero import TerceroError
from ewoa.common.models.tercero import Tercero
from ewoa.common.serializers.tercero import TerceroCreateSerializer
from ewoa.common.services.tercero_services import TerceroService
from ewoa.integraciones.constants import OPERACION_TERCEROS_CREAR
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.services.error_detalle_util import (
    mensaje_usuario_desde_excepcion,
)
from ewoa.integraciones.services.integracion_entrada_tercero_payload import (
    normalizar_payload_tercero_entrada,
)
from ewoa.integraciones.services.integracion_usuario_service import (
    obtener_usuario_para_integracion,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa


class IntegracionEntradaTerceroService:
    @classmethod
    def aplicar_mensaje(
        cls,
        *,
        cliente: IntegracionCliente,
        llave_idempotencia: str,
        terceros: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not terceros:
            raise IntegracionNegocioError("Payload sin terceros")

        db_alias = alias_bd_empresa(cliente.empresa_id)
        user = obtener_usuario_para_integracion(
            cliente,
            db_alias=db_alias,
            operacion=OPERACION_TERCEROS_CREAR,
        )
        creados: list[int] = []

        with transaction.atomic(using=db_alias):
            for raw in terceros:
                tid = cls._aplicar_uno(user=user, raw=raw, db_alias=db_alias)
                creados.append(tid)

        return {
            "tipo": "tercero",
            "recurso_id": creados[0],
            "terceros_procesados": creados,
        }

    @classmethod
    def _aplicar_uno(cls, *, user, raw: dict[str, Any], db_alias: str) -> int:
        payload = normalizar_payload_tercero_entrada(raw, db_alias=db_alias)
        nit = str(payload.get("nit") or "").strip()
        if not nit:
            raise IntegracionNegocioError("Falta nit / identificacion del tercero")

        existente = Tercero.objects.using(db_alias).filter(identificacion=nit).first()
        if existente:
            raise IntegracionNegocioError(
                f"Ya existe un tercero con identificación {nit} (id={existente.id})",
                code="INTEGRACION_TERCERO_DUPLICADO",
            )

        serializer = TerceroCreateSerializer(data=payload)
        try:
            result = TerceroService.create_tercero(user, serializer)
        except TerceroError as exc:
            raise IntegracionNegocioError(
                mensaje_usuario_desde_excepcion(exc),
                code="INTEGRACION_TERCERO",
            ) from exc

        data = result.get("data") or {}
        tercero_id = data.get("id")
        if not tercero_id:
            raise IntegracionNegocioError("No se pudo crear el tercero")
        return int(tercero_id)
