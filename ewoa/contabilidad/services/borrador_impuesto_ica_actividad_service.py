"""
Servicio — actividades ICA dinámicas en el borrador de impuestos.

Permite agregar, editar y eliminar filas de actividad (B1–C3 por municipio).
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from ewoa.contabilidad.errors.errores_borrador_impuesto import (
    BorradorImpuestoDatoRequeridoError,
    BorradorImpuestoDatosInvalidosError,
    BorradorImpuestoIcaActividadNoEncontradaError,
)
from ewoa.contabilidad.models.borrador_impuesto import (
    BorradorImpuestoDeclaracion,
    BorradorImpuestoIcaActividad,
)
from ewoa.contabilidad.services.borrador_impuesto_constants import (
    TipoImpuestoBorradorChoices,
)
from ewoa.contabilidad.services.borrador_impuesto_permissions import (
    validar_permiso_preview,
)


def _preview_service():
    from ewoa.contabilidad.services.borrador_impuesto_preview_service import (
        BorradorImpuestoPreviewService,
    )

    return BorradorImpuestoPreviewService


class BorradorImpuestoIcaActividadService:
    """CRUD de actividades ICA asociadas a una declaración/período."""

    @staticmethod
    def _validar_declaracion_ica(declaracion: BorradorImpuestoDeclaracion) -> None:
        if declaracion.tipo_impuesto != TipoImpuestoBorradorChoices.ICA:
            raise BorradorImpuestoDatosInvalidosError(
                "La declaración no corresponde a ICA.",
                field="tipo_impuesto",
            )

    @classmethod
    def asegurar_actividad_inicial(
        cls,
        declaracion: BorradorImpuestoDeclaracion,
    ) -> BorradorImpuestoIcaActividad:
        """Crea «Actividad 1» si el borrador ICA no tiene filas."""
        existente = declaracion.ica_actividades.order_by("orden", "id").first()
        if existente:
            return existente
        return BorradorImpuestoIcaActividad.objects.create(
            declaracion=declaracion,
            orden=1,
            municipio="Por definir",
            descripcion="Actividad 1",
        )

    @classmethod
    @transaction.atomic
    def crear_actividad(
        cls,
        user: AbstractUser,
        *,
        tipo_impuesto: int,
        anio: int,
        mes: int,
        municipio: str,
        codigo_actividad: str = "",
        descripcion: str = "",
    ) -> dict[str, Any]:
        """Agrega una fila de actividad al borrador ICA del período."""
        validar_permiso_preview(user)
        if not str(municipio or "").strip():
            raise BorradorImpuestoDatoRequeridoError(field="municipio")

        from ewoa.contabilidad.services.borrador_impuesto_preview_service import (
            _parse_tipo_impuesto,
            _validar_periodo,
        )

        tipo = _parse_tipo_impuesto(tipo_impuesto)
        if tipo != TipoImpuestoBorradorChoices.ICA:
            raise BorradorImpuestoDatosInvalidosError(
                "Solo se pueden crear actividades para ICA.",
                field="tipo_impuesto",
            )
        anio_i, mes_i = _validar_periodo(anio, mes)

        declaracion = _preview_service()._obtener_declaracion(
            tipo_impuesto=tipo,
            anio=anio_i,
            mes=mes_i,
        )
        cls._validar_declaracion_ica(declaracion)

        ultimo = declaracion.ica_actividades.order_by("-orden").first()
        orden = (ultimo.orden + 1) if ultimo else 1
        actividad = BorradorImpuestoIcaActividad.objects.create(
            declaracion=declaracion,
            orden=orden,
            municipio=municipio.strip(),
            codigo_actividad=(codigo_actividad or "").strip(),
            descripcion=(descripcion or "").strip() or f"Actividad {orden}",
        )
        payload = _preview_service()._payload_preview(declaracion)
        payload["actividad"] = cls._serializar_actividad(actividad)
        payload["message"] = "Actividad ICA creada exitosamente"
        return payload

    @classmethod
    @transaction.atomic
    def actualizar_actividad(
        cls,
        user: AbstractUser,
        *,
        actividad_id: int,
        municipio: str | None = None,
        codigo_actividad: str | None = None,
        descripcion: str | None = None,
        orden: int | None = None,
    ) -> dict[str, Any]:
        """Actualiza metadatos de una actividad ICA."""
        validar_permiso_preview(user)
        try:
            actividad = BorradorImpuestoIcaActividad.objects.select_related(
                "declaracion"
            ).get(pk=actividad_id)
        except BorradorImpuestoIcaActividad.DoesNotExist as exc:
            raise BorradorImpuestoIcaActividadNoEncontradaError() from exc

        cls._validar_declaracion_ica(actividad.declaracion)
        campos = []
        if municipio is not None:
            if not str(municipio).strip():
                raise BorradorImpuestoDatoRequeridoError(field="municipio")
            actividad.municipio = municipio.strip()
            campos.append("municipio")
        if codigo_actividad is not None:
            actividad.codigo_actividad = codigo_actividad.strip()
            campos.append("codigo_actividad")
        if descripcion is not None:
            actividad.descripcion = descripcion.strip()
            campos.append("descripcion")
        if orden is not None:
            actividad.orden = int(orden)
            campos.append("orden")
        if campos:
            campos.append("updated_at")
            actividad.save(update_fields=campos)

        payload = _preview_service()._payload_preview(actividad.declaracion)
        payload["actividad"] = cls._serializar_actividad(actividad)
        payload["message"] = "Actividad ICA actualizada exitosamente"
        return payload

    @classmethod
    @transaction.atomic
    def eliminar_actividad(
        cls,
        user: AbstractUser,
        *,
        actividad_id: int,
    ) -> dict[str, Any]:
        """Elimina una actividad y sus valores (cascade). Debe quedar al menos una."""
        validar_permiso_preview(user)
        try:
            actividad = BorradorImpuestoIcaActividad.objects.select_related(
                "declaracion"
            ).get(pk=actividad_id)
        except BorradorImpuestoIcaActividad.DoesNotExist as exc:
            raise BorradorImpuestoIcaActividadNoEncontradaError() from exc

        declaracion = actividad.declaracion
        cls._validar_declaracion_ica(declaracion)
        if declaracion.ica_actividades.count() <= 1:
            raise BorradorImpuestoDatosInvalidosError(
                "Debe conservar al menos una actividad ICA.",
                field="actividad_id",
            )
        actividad.delete()

        payload = _preview_service()._payload_preview(declaracion)
        payload["message"] = "Actividad ICA eliminada exitosamente"
        return payload

    @staticmethod
    def _serializar_actividad(
        actividad: BorradorImpuestoIcaActividad,
    ) -> dict[str, Any]:
        return {
            "id": actividad.id,
            "orden": actividad.orden,
            "municipio": actividad.municipio,
            "codigo_actividad": actividad.codigo_actividad or None,
            "descripcion": actividad.descripcion or None,
        }
