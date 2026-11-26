"""
Detalle, reintento y cierre de la cola por revisar (IA inventario y CxC).
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.utils import timezone

from ewoa.contabilidad.errors.errores_contabilidad_metodo_ia import (
    ContabilidadIaPorRevisarNoEncontradoError,
    ContabilidadIaPorRevisarOrigenInvalidoError,
    ContabilidadIaRequiereMetodoIaError,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import ContabilidadMetodoIa
from ewoa.contabilidad.services.contabilidad_ia_auditoria_service import (
    ContabilidadIaAuditoriaService,
)
from ewoa.contabilidad.services.contabilidad_ia_mapeo_asiento import mapear_asiento_llm
from ewoa.contabilidad.services.contabilidad_ia_por_revisar_service import (
    ContabilidadIaPorRevisarService,
)
from ewoa.contabilidad.services.contabilidad_metodo_ia_service import (
    ContabilidadMetodoIaService,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_documento,
    etiqueta_recibo_cxc,
)
from ewoa.contabilidad.services.tipo_comprobante_service import (
    _obtener_vinculado_cxc,
    _obtener_vinculado_inventario,
)
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.inventory.models.documentos import Documento

_ORIGENES_VALIDOS = frozenset({"inventario", "cxc"})


class ContabilidadIaPorRevisarAccionesService:
    @staticmethod
    def _resolver_origen_query(origen: str | None) -> str:
        if origen is None or not str(origen).strip():
            return "inventario"
        valor = str(origen).strip().lower()
        if valor not in _ORIGENES_VALIDOS:
            raise ContabilidadIaPorRevisarOrigenInvalidoError(valor)
        return valor

    @classmethod
    def _fila_abierta(
        cls,
        documento_id: int,
        *,
        origen: str = "inventario",
    ) -> ContabilidadIaPorRevisar:
        origen_norm = cls._resolver_origen_query(origen)
        fila = ContabilidadIaPorRevisar.objects.filter(
            origen=origen_norm,
            documento_id=documento_id,
            resuelto=False,
        ).first()
        if fila is None:
            raise ContabilidadIaPorRevisarNoEncontradoError(documento_id, origen_norm)
        return fila

    @classmethod
    def detalle(
        cls,
        user: AbstractUser,
        documento_id: int,
        *,
        origen: str = "inventario",
    ) -> dict[str, Any]:
        ContabilidadMetodoIaService._assert_perm(  # pylint: disable=protected-access
            user, "consultar"
        )
        origen_norm = cls._resolver_origen_query(origen)
        fila = cls._fila_abierta(documento_id, origen=origen_norm)
        cfg = ContabilidadMetodoIa.obtener_o_crear()
        auditoria = ContabilidadIaAuditoriaService.ultima_por_documento(
            documento_id,
            origen=origen_norm,
        )
        asiento: dict[str, Any] = {
            "estado": fila.estado,
            "confianza_global": None,
            "pregunta_al_contador": fila.pregunta_al_contador,
            "alertas": [],
            "prompt_version": None,
            "modelo": None,
            "lineas": [],
        }
        if auditoria is not None:
            asiento = mapear_asiento_llm(
                auditoria.respuesta_json or {},
                cfg.umbral,
            )
            asiento["pregunta_al_contador"] = fila.pregunta_al_contador or asiento.get(
                "pregunta_al_contador"
            )
            asiento["estado"] = fila.estado
        return {
            "cola": ContabilidadIaPorRevisarService.serializar_fila(fila),
            "asiento": asiento,
            "auditoria": (
                ContabilidadIaAuditoriaService.serializar(auditoria)
                if auditoria
                else None
            ),
        }

    @classmethod
    def reintentar(
        cls,
        user: AbstractUser,
        documento_id: int,
        *,
        origen: str = "inventario",
    ) -> dict[str, Any]:
        ContabilidadMetodoIaService._assert_perm(  # pylint: disable=protected-access
            user, "modificar"
        )
        if not ContabilidadMetodoIaService.usar_ia():
            raise ContabilidadIaRequiereMetodoIaError()
        origen_norm = cls._resolver_origen_query(origen)
        cls._fila_abierta(documento_id, origen=origen_norm)

        if origen_norm == "cxc":
            return cls._reintentar_cxc(user, documento_id, origen_norm)
        return cls._reintentar_inventario(user, documento_id, origen_norm)

    @classmethod
    def _reintentar_inventario(
        cls,
        _user: AbstractUser,
        documento_id: int,
        origen_norm: str,
    ) -> dict[str, Any]:
        documento = (
            Documento.objects.select_related("tipo_de_documento")
            .filter(pk=documento_id)
            .first()
        )
        if documento is None:
            raise ContabilidadIaPorRevisarNoEncontradoError(documento_id, origen_norm)

        tipo_comprobante = _obtener_vinculado_inventario(documento.tipo_de_documento)
        if tipo_comprobante is None or not tipo_comprobante.activo:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_024",
                (
                    f"Para {etiqueta_documento(documento)} no hay tipo de "
                    "comprobante contable vinculado o está inactivo."
                ),
            )

        from ewoa.contabilidad.services.contabilidad_ia_contabilizar_inventario_service import (  # noqa: E501
            ContabilidadIaContabilizarInventarioService,
        )

        resultado = ContabilidadIaContabilizarInventarioService.contabilizar(
            documento,
            None,
            tipo_comprobante=tipo_comprobante,
        )
        if resultado.get("procesado"):
            cls._marcar_resuelto_interno(documento_id, origen=origen_norm)
        return resultado

    @classmethod
    def _reintentar_cxc(
        cls,
        _user: AbstractUser,
        documento_id: int,
        origen_norm: str,
    ) -> dict[str, Any]:
        recibo = (
            ReciboCaja.objects.select_related(
                "bodega",
                "bodega__centro_costo",
                "tercero",
                "usuario",
            )
            .filter(pk=documento_id)
            .first()
        )
        if recibo is None:
            raise ContabilidadIaPorRevisarNoEncontradoError(documento_id, origen_norm)

        tipo_comprobante = _obtener_vinculado_cxc()
        if tipo_comprobante is None or not tipo_comprobante.activo:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_043",
                (
                    f"Para {etiqueta_recibo_cxc(recibo)} no hay tipo de "
                    "comprobante activo para recibos CxC."
                ),
            )

        from ewoa.contabilidad.services.contabilidad_ia_contabilizar_cxc_service import (  # noqa: E501
            ContabilidadIaContabilizarCxcService,
        )

        resultado = ContabilidadIaContabilizarCxcService.contabilizar(
            recibo,
            None,
            tipo_comprobante=tipo_comprobante,
        )
        if resultado.get("procesado"):
            cls._marcar_resuelto_interno(documento_id, origen=origen_norm)
        return resultado

    @classmethod
    def marcar_resuelto(
        cls,
        user: AbstractUser,
        documento_id: int,
        *,
        origen: str = "inventario",
    ) -> dict[str, Any]:
        ContabilidadMetodoIaService._assert_perm(  # pylint: disable=protected-access
            user, "modificar"
        )
        origen_norm = cls._resolver_origen_query(origen)
        cls._marcar_resuelto_interno(documento_id, origen=origen_norm)
        return {
            "resuelto": True,
            "documento_id": documento_id,
            "origen": origen_norm,
        }

    @staticmethod
    def _marcar_resuelto_interno(documento_id: int, *, origen: str) -> None:
        ContabilidadIaPorRevisar.objects.filter(
            origen=origen,
            documento_id=documento_id,
            resuelto=False,
        ).update(resuelto=True, updated_at=timezone.now())
