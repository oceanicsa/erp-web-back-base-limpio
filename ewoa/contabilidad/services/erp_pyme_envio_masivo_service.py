"""
Envío masivo de documentos de inventario a ERP Pyme (utilidad facturación).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db.models import Exists, OuterRef, QuerySet
from django.utils.translation import gettext as _

from ewoa.contabilidad.constants.erp_pyme_integracion import (
    ESTADOS_NO_REENVIO,
    ORIGEN_INVENTORY,
)
from ewoa.contabilidad.errors.errores_erp_pyme_integracion import (
    ErpPymeIntegracionDatosInvalidosError,
    ErpPymeIntegracionPermissionError,
)
from ewoa.contabilidad.models.erp_pyme_envio import ErpPymeEnvio
from ewoa.contabilidad.services.erp_pyme_envio_service import ErpPymeEnvioService
from ewoa.contabilidad.services.erp_pyme_integracion_config_service import (
    ErpPymeIntegracionConfigService,
)
from ewoa.inventory.models.documentos import Documento, EstadoEdicionChoices

_MAX_EJECUCION = 100


@dataclass(frozen=True)
class FiltrosErpPymeEnvioMasivo:
    fecha_desde: date
    fecha_hasta: date
    tipo_documento_ids: tuple[int, ...]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FiltrosErpPymeEnvioMasivo:
        ids_raw = data.get("tipo_documento_ids") or []
        ids: list[int] = []
        for raw in ids_raw:
            try:
                val = int(raw)
            except (TypeError, ValueError):
                continue
            if val > 0:
                ids.append(val)
        if not ids:
            raise ErpPymeIntegracionDatosInvalidosError(
                _("Seleccione al menos un tipo de documento."),
                field="tipo_documento_ids",
            )
        desde = data.get("fecha_desde")
        hasta = data.get("fecha_hasta")
        if not desde or not hasta:
            raise ErpPymeIntegracionDatosInvalidosError(
                _("Indique fecha desde y fecha hasta."),
                field="fecha_desde",
            )
        if hasta < desde:
            raise ErpPymeIntegracionDatosInvalidosError(
                _("La fecha hasta debe ser mayor o igual a fecha desde."),
                field="fecha_hasta",
            )
        return cls(
            fecha_desde=desde,
            fecha_hasta=hasta,
            tipo_documento_ids=tuple(dict.fromkeys(ids)),
        )


class ErpPymeEnvioMasivoService:
    @staticmethod
    def _validar_permiso(user: AbstractUser, *, escribir: bool) -> None:
        ok = (
            ErpPymeIntegracionConfigService.usuario_puede_modificar(user)
            if escribir
            else ErpPymeIntegracionConfigService.usuario_puede_ver(user)
        )
        if not ok:
            raise ErpPymeIntegracionPermissionError(
                action="modificar" if escribir else "ver"
            )

    @classmethod
    def _tipos_habilitados_ids(cls) -> set[int]:
        config = ErpPymeIntegracionConfigService.obtener_config_operativa()
        if config is None:
            return set()
        return set(
            config.tipos_documento_habilitados.values_list(
                "tipo_documento_id", flat=True
            )
        )

    @classmethod
    def _base_queryset(cls, filtros: FiltrosErpPymeEnvioMasivo) -> QuerySet:
        habilitados = cls._tipos_habilitados_ids()
        tipo_ids = [tid for tid in filtros.tipo_documento_ids if tid in habilitados]
        if not tipo_ids:
            return Documento.objects.none()

        envio_activo = ErpPymeEnvio.objects.filter(
            origen=ORIGEN_INVENTORY,
            documento_id=OuterRef("pk"),
            estado__in=ESTADOS_NO_REENVIO,
        )
        return (
            Documento.objects.filter(
                estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
                anulado=False,
                fecha__gte=filtros.fecha_desde,
                fecha__lte=filtros.fecha_hasta,
                tipo_de_documento_id__in=tipo_ids,
            )
            .exclude(Exists(envio_activo))
            .select_related("tipo_de_documento", "tercero")
            .order_by("fecha", "id")
        )

    @staticmethod
    def _fila_candidato(documento: Documento) -> dict[str, Any]:
        tercero = getattr(documento, "tercero", None)
        nombre_tercero = ""
        if tercero is not None:
            nombre_tercero = (getattr(tercero, "descripcion", None) or "").strip()
        tipo = documento.tipo_de_documento
        return {
            "documento_id": documento.id,
            "prefijo": documento.prefijo or "",
            "numero": str(documento.numero_documento),
            "fecha": documento.fecha.isoformat() if documento.fecha else None,
            "tipo_codigo": tipo.codigo if tipo else "",
            "tipo_descripcion": (tipo.descripcion if tipo else "") or "",
            "tercero": nombre_tercero,
        }

    @classmethod
    def resumen(
        cls, user: AbstractUser, filtros: FiltrosErpPymeEnvioMasivo
    ) -> dict[str, Any]:
        cls._validar_permiso(user, escribir=False)
        config = ErpPymeIntegracionConfigService.obtener_config_operativa()
        qs = cls._base_queryset(filtros)
        candidatos = qs.count()
        limite = min(candidatos, _MAX_EJECUCION)
        documentos = [cls._fila_candidato(doc) for doc in qs[:_MAX_EJECUCION]]
        return {
            "integracion_activa": config is not None,
            "candidatos": candidatos,
            "candidatos_a_procesar": limite,
            "limite_por_ejecucion": _MAX_EJECUCION,
            "documentos": documentos,
        }

    @staticmethod
    def _fila_error_envio(
        documento: Documento, resultado: dict[str, Any]
    ) -> dict[str, Any]:
        fila: dict[str, Any] = {
            "documento_id": documento.id,
            "prefijo": documento.prefijo,
            "numero": str(documento.numero_documento),
            "error": resultado.get("error") or resultado.get("motivo"),
        }
        solucion = (resultado.get("solucion") or "").strip()
        if solucion:
            fila["solucion"] = solucion
        return fila

    @classmethod
    def ejecutar(
        cls,
        user: AbstractUser,
        filtros: FiltrosErpPymeEnvioMasivo,
        *,
        documento_ids: tuple[int, ...] | None = None,
    ) -> dict[str, Any]:
        cls._validar_permiso(user, escribir=True)
        config = ErpPymeIntegracionConfigService.obtener_config_operativa()
        if config is None:
            raise ErpPymeIntegracionDatosInvalidosError(
                _("La integración ERP Pyme no está activa o falta configuración."),
            )

        qs = cls._base_queryset(filtros)
        if documento_ids:
            unicos = tuple(dict.fromkeys(documento_ids))
            if len(unicos) > _MAX_EJECUCION:
                raise ErpPymeIntegracionDatosInvalidosError(
                    _("Seleccione como máximo %(max)s documentos por ejecución.")
                    % {"max": _MAX_EJECUCION},
                    field="documento_ids",
                )
            qs = qs.filter(pk__in=unicos)
            if qs.count() != len(unicos):
                raise ErpPymeIntegracionDatosInvalidosError(
                    _("Uno o más documentos no son candidatos válidos."),
                    field="documento_ids",
                )
        documentos = list(qs[:_MAX_EJECUCION])
        enviados = 0
        omitidos = 0
        errores: list[dict[str, Any]] = []
        detalle: list[dict[str, Any]] = []

        for documento in documentos:
            resultado = ErpPymeEnvioService.enviar_documento_inventario_si_aplica(
                user, documento
            )
            enviado = bool(resultado.get("enviado"))
            if enviado:
                enviados += 1
            elif not resultado.get("aplica"):
                omitidos += 1
            else:
                errores.append(cls._fila_error_envio(documento, resultado))
            detalle.append(
                {
                    "documento_id": documento.id,
                    "prefijo": documento.prefijo or "",
                    "numero": str(documento.numero_documento),
                    "tipo_codigo": documento.tipo_de_documento.codigo,
                    "enviado": enviado,
                    "motivo": resultado.get("motivo"),
                }
            )

        return {
            "procesados": len(documentos),
            "enviados": enviados,
            "omitidos": omitidos,
            "errores": errores,
            "detalle": detalle,
            "limite_por_ejecucion": _MAX_EJECUCION,
        }
