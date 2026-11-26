"""Registro de entregas de dotación. No toca la nómina ni la PILA."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.utils.translation import gettext as _

from ewoa.nomina.errors.errores_nomina import (
    NominaNotFoundError,
    NominaRequiredFieldError,
    NominaValidationError,
)
from ewoa.nomina.models import DotacionEntrega, Empleado


class DotacionService:
    @staticmethod
    def listar(empleado_id: int | None = None):
        qs = DotacionEntrega.objects.filter(activo=True).select_related("empleado")
        if empleado_id is not None:
            qs = qs.filter(empleado_id=empleado_id)
        return qs.order_by("-fecha", "-id")

    @staticmethod
    def crear(
        *, empleado_id: int, fecha: date, descripcion: str, valor: Decimal
    ) -> DotacionEntrega:
        if not Empleado.objects.filter(pk=empleado_id).exists():
            raise NominaNotFoundError(
                message="Empleado no encontrado", field="empleado"
            )
        texto = (descripcion or "").strip()
        if not texto:
            raise NominaRequiredFieldError("descripcion")
        if fecha is None:
            raise NominaRequiredFieldError("fecha")
        if valor is None or Decimal(valor) <= 0:
            raise NominaValidationError(
                "El valor debe ser mayor que cero.", field="valor"
            )
        _rechazar_duplicado(empleado_id=empleado_id, fecha=fecha, descripcion=texto)
        return DotacionEntrega.objects.create(
            empleado_id=empleado_id,
            fecha=fecha,
            descripcion=texto,
            valor=valor,
            activo=True,
        )

    @staticmethod
    def actualizar(entrega_id: int, data: dict) -> DotacionEntrega:
        entrega = DotacionEntrega.objects.filter(pk=entrega_id, activo=True).first()
        if entrega is None:
            raise NominaNotFoundError(
                message="Entrega de dotación no encontrada",
                field="id",
            )
        campos: list[str] = []
        if "empleado" in data:
            empleado_id = data["empleado"]
            if not Empleado.objects.filter(pk=empleado_id).exists():
                raise NominaNotFoundError(
                    message="Empleado no encontrado", field="empleado"
                )
            entrega.empleado_id = empleado_id
            campos.append("empleado")
        if "fecha" in data:
            if data["fecha"] is None:
                raise NominaRequiredFieldError("fecha")
            entrega.fecha = data["fecha"]
            campos.append("fecha")
        if "descripcion" in data:
            texto = (data["descripcion"] or "").strip()
            if not texto:
                raise NominaRequiredFieldError("descripcion")
            entrega.descripcion = texto
            campos.append("descripcion")
        if "valor" in data:
            valor = data["valor"]
            if valor is None or Decimal(valor) <= 0:
                raise NominaValidationError(
                    "El valor debe ser mayor que cero.", field="valor"
                )
            entrega.valor = valor
            campos.append("valor")
        if campos:
            _rechazar_duplicado(
                empleado_id=entrega.empleado_id,
                fecha=entrega.fecha,
                descripcion=entrega.descripcion,
                excluir_id=entrega.pk,
            )
            entrega.save(update_fields=[*campos, "updated_at"])
        return entrega

    @staticmethod
    def desactivar(entrega_id: int) -> None:
        entrega = DotacionEntrega.objects.filter(pk=entrega_id).first()
        if entrega is None:
            raise NominaNotFoundError(
                message="Entrega de dotación no encontrada",
                field="id",
            )
        entrega.activo = False
        entrega.save(update_fields=["activo", "updated_at"])


def _rechazar_duplicado(
    *,
    empleado_id: int,
    fecha: date,
    descripcion: str,
    excluir_id: int | None = None,
) -> None:
    texto = descripcion.strip().casefold()
    qs = DotacionEntrega.objects.filter(
        empleado_id=empleado_id,
        fecha=fecha,
        activo=True,
    )
    if excluir_id is not None:
        qs = qs.exclude(pk=excluir_id)
    for entrega in qs:
        if entrega.descripcion.strip().casefold() != texto:
            continue
        raise NominaValidationError(
            _(
                "Ya existe una entrega de «%(descripcion)s» "
                "para este empleado el %(fecha)s."
            )
            % {
                "descripcion": descripcion.strip(),
                "fecha": fecha.strftime("%d/%m/%Y"),
            },
            field="descripcion",
            solution=_(
                "Cambie la fecha o la descripción, " "o desactive la entrega anterior."
            ),
        )
