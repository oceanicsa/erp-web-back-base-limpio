"""
Aplica recibos de caja CxC (Entrada push) vía ReciboCxcService.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.db.models import Q

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxc.services.recibo_cxc_service import ReciboCxcService
from ewoa.integraciones.constants import OPERACION_RECIBOS_CAJA_CREAR
from ewoa.integraciones.errors.errores_integracion import (
    IntegracionNegocioError,
    IntegracionPermisoError,
)
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.services.error_detalle_util import (
    mensaje_usuario_desde_excepcion,
)
from ewoa.integraciones.services.integracion_entrada_recibo_payload import (
    normalizar_payload_recibo_entrada,
)
from ewoa.integraciones.services.integracion_usuario_service import (
    obtener_usuario_para_integracion,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa

_REF_PREFIX = "INTEG:"


class IntegracionEntradaReciboService:
    @classmethod
    def aplicar_mensaje(
        cls,
        *,
        cliente: IntegracionCliente,
        llave_idempotencia: str,
        recibos: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not recibos:
            raise IntegracionNegocioError("Payload sin recibos")

        db_alias = alias_bd_empresa(cliente.empresa_id)
        user = obtener_usuario_para_integracion(
            cliente,
            db_alias=db_alias,
            operacion=OPERACION_RECIBOS_CAJA_CREAR,
        )
        creados: list[int] = []

        with transaction.atomic(using=db_alias):
            for idx, raw in enumerate(recibos):
                rid = cls._aplicar_uno(
                    user=user,
                    raw=raw,
                    db_alias=db_alias,
                    cliente_id=cliente.client_id,
                    llave_idempotencia=llave_idempotencia,
                    indice=idx,
                )
                creados.append(rid)

        return {
            "tipo": "recibo_caja",
            "recurso_id": creados[0],
            "recibos_procesados": creados,
            "llave_idempotencia": llave_idempotencia,
        }

    @classmethod
    def _ref_integracion(
        cls, *, cliente_id: str, llave_idempotencia: str, indice: int
    ) -> str:
        return f"{_REF_PREFIX}{cliente_id}:{llave_idempotencia}:{indice}"

    @classmethod
    def _q_descripcion_idempotencia_recibo(cls, ref: str) -> Q:
        """
        Coincide con ref exacto o ref|texto usuario; evita :1 ⊆ :10 con startswith.
        """
        marcador = f"{ref}|"
        return Q(descripcion=ref) | Q(descripcion__startswith=marcador)

    @classmethod
    def _aplicar_uno(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        *,
        user,
        raw: dict[str, Any],
        db_alias: str,
        cliente_id: str,
        llave_idempotencia: str,
        indice: int,
    ) -> int:
        payload_base = normalizar_payload_recibo_entrada(raw, db_alias=db_alias)
        if not payload_base.get("tipo_documento"):
            raise IntegracionNegocioError("Falta tipo_documento del recibo")
        if not payload_base.get("fecha"):
            raise IntegracionNegocioError("Falta fecha del recibo")
        if payload_base.get("tercero") is None:
            raise IntegracionNegocioError("Falta tercero del recibo")

        ref = cls._ref_integracion(
            cliente_id=cliente_id,
            llave_idempotencia=llave_idempotencia,
            indice=indice,
        )
        existente = (
            ReciboCaja.objects.using(db_alias)
            .filter(cls._q_descripcion_idempotencia_recibo(ref), anulado=False)
            .order_by("-id")
            .first()
        )
        if existente is not None:
            # Misma llave de idempotencia + índice: reintento sin duplicar recibo.
            return int(existente.id)

        payload = dict(payload_base)
        desc_usuario = str(payload.get("descripcion") or "").strip()
        payload["descripcion"] = (f"{ref}|{desc_usuario}" if desc_usuario else ref)[
            :255
        ]

        try:
            out = ReciboCxcService().create_recibo(user, payload)
        except CxcCatalogoError as exc:
            if getattr(exc, "code", None) == "CXCREC_001":
                raise IntegracionPermisoError(
                    mensaje_usuario_desde_excepcion(exc),
                    code="INTEGRACION_PERMISO_USUARIO",
                    permisos_erp_requeridos=["cxc.add_recibocaja"],
                    usuario_integracion_id=getattr(user, "pk", None),
                ) from exc
            raise IntegracionNegocioError(
                mensaje_usuario_desde_excepcion(exc),
                code="INTEGRACION_RECIBO_CAJA",
            ) from exc

        rid = out.get("data", {}).get("id")
        if not rid:
            raise IntegracionNegocioError(
                f"No se pudo crear el recibo (índice {indice})"
            )
        return int(rid)
