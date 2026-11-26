"""
Consulta del historial de envíos ERP Pyme.
"""

from __future__ import annotations

from typing import Any

from django.db.models import QuerySet

from ewoa.contabilidad.constants.erp_pyme_integracion import ESTADO_ENVIO_DISPLAY
from ewoa.contabilidad.errors.errores_erp_pyme_integracion import (
    ErpPymeEnvioNoEncontradoError,
    ErpPymeIntegracionPermissionError,
)
from ewoa.contabilidad.models.erp_pyme_envio import ErpPymeEnvio
from ewoa.contabilidad.services.erp_pyme_integracion_config_service import (
    ErpPymeIntegracionConfigService,
)

_DEFAULT_PAGE_SIZE = 15
_MAX_PAGE_SIZE = 100


class ErpPymeEnvioHistorialService:
    @staticmethod
    def _validar_permiso(user) -> None:
        if not ErpPymeIntegracionConfigService.usuario_puede_ver(user):
            raise ErpPymeIntegracionPermissionError(action="ver")

    @classmethod
    def _parse_page(cls, raw, *, default: int = 1) -> int:
        try:
            page = int(raw)
        except (TypeError, ValueError):
            return default
        return max(1, page)

    @classmethod
    def _parse_page_size(cls, raw, *, default: int = _DEFAULT_PAGE_SIZE) -> int:
        try:
            page_size = int(raw)
        except (TypeError, ValueError):
            return default
        return max(1, min(page_size, _MAX_PAGE_SIZE))

    @classmethod
    def listar(cls, user, query_params) -> dict[str, Any]:
        cls._validar_permiso(user)
        qs = cls._filtrar(query_params)
        total = qs.count()
        page = cls._parse_page(query_params.get("page"))
        page_size = cls._parse_page_size(query_params.get("page_size"))
        offset = (page - 1) * page_size
        data = [cls._serializar_envio(e) for e in qs[offset : offset + page_size]]
        return {
            "message": "Historial de envíos ERP Pyme",
            "data": data,
            "count": total,
        }

    @classmethod
    def obtener(cls, user, envio_id: int) -> dict[str, Any]:
        cls._validar_permiso(user)
        envio = ErpPymeEnvio.objects.filter(pk=envio_id).first()
        if envio is None:
            raise ErpPymeEnvioNoEncontradoError()
        return {
            "message": "Detalle envío ERP Pyme",
            "data": cls._serializar_envio(envio, detalle=True),
        }

    @classmethod
    def _filtrar(cls, query_params) -> QuerySet:
        qs = ErpPymeEnvio.objects.all().order_by("-fecha_envio", "-id")
        estado = query_params.get("estado")
        if estado not in (None, ""):
            try:
                qs = qs.filter(estado=int(estado))
            except (TypeError, ValueError):
                pass
        origen = (query_params.get("origen") or "").strip()
        if origen:
            qs = qs.filter(origen=origen)
        prefijo = (query_params.get("prefijo") or "").strip()
        if prefijo:
            qs = qs.filter(prefijo__icontains=prefijo)
        numero = (query_params.get("numero") or "").strip()
        if numero:
            qs = qs.filter(numero_documento__icontains=numero)
        return qs

    @classmethod
    def _serializar_envio(
        cls, envio: ErpPymeEnvio, *, detalle: bool = False
    ) -> dict[str, Any]:
        data = {
            "id": envio.id,
            "numero_documento": envio.numero_documento,
            "prefijo": envio.prefijo,
            "tipo_documento_codigo": envio.tipo_documento_codigo,
            "tipo_documento_descripcion": envio.tipo_documento_descripcion,
            "fecha_envio": envio.fecha_envio.isoformat() if envio.fecha_envio else None,
            "estado": envio.estado,
            "estado_display": ESTADO_ENVIO_DISPLAY.get(envio.estado, str(envio.estado)),
            "mensaje": envio.mensaje,
            "uuid_pasarela": envio.uuid_pasarela,
            "numero_documento_oceanic": envio.numero_documento_oceanic,
            "documento_id_oceanic": envio.documento_id_oceanic,
            "origen": envio.origen,
            "documento_id": envio.documento_id,
        }
        if detalle:
            data["respuesta_api"] = envio.respuesta_api
            data["payload_envio"] = envio.payload_envio
        return data
