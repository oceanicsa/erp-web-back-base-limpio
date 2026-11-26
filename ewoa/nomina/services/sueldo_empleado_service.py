"""Historial salarial y aumento masivo de contratos."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from django.db import transaction
from django.utils import timezone

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.nomina.errors.errores_nomina import (
    NominaNotFoundError,
    NominaPermissionError,
    NominaRequiredFieldError,
    NominaValidationError,
)
from ewoa.nomina.models import ContratoEmpleado, SueldoEmpleado

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

CENTAVOS = Decimal("0.01")

PERMISO_SUELDO = {
    "create": "nomina.add_sueldoempleado",
    "read": "nomina.view_sueldoempleado",
    "update": "nomina.change_sueldoempleado",
    "delete": "nomina.delete_sueldoempleado",
}


class SueldoEmpleadoService:
    bulk_delete_method = "eliminar"

    @staticmethod
    def validar_permisos(user: "AbstractUser", accion: str) -> None:
        if not user.is_authenticated:
            raise NominaPermissionError()
        permiso = PERMISO_SUELDO.get(accion)
        if not permiso:
            raise NominaValidationError(f"La acción '{accion}' no es válida.")
        if not user.has_perm(permiso):
            raise NominaPermissionError()

    @classmethod
    def crear(cls, user: "AbstractUser", data: Mapping[str, Any]) -> SueldoEmpleado:
        cls.validar_permisos(user, "create")
        payload = dict(data)
        contrato = payload.get("contrato")
        if not contrato:
            raise NominaRequiredFieldError("contrato")
        if not payload.get("fecha"):
            raise NominaRequiredFieldError("fecha")
        if payload.get("basico") is None:
            raise NominaRequiredFieldError("basico")
        with transaction.atomic():
            sueldo = SueldoEmpleado.objects.create(**payload)
            contrato_obj = sueldo.contrato
            contrato_obj.salario_basico = sueldo.basico
            contrato_obj.save(update_fields=["salario_basico", "updated_at"])
        return sueldo

    @classmethod
    def actualizar(
        cls,
        user: "AbstractUser",
        sueldo_id: int,
        data: Mapping[str, Any],
    ) -> SueldoEmpleado:
        cls.validar_permisos(user, "update")
        try:
            sueldo = SueldoEmpleado.objects.select_related("contrato").get(pk=sueldo_id)
        except SueldoEmpleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Sueldo no encontrado", field="sueldo"
            ) from exc
        payload = dict(data)
        for campo, valor in payload.items():
            setattr(sueldo, campo, valor)
        with transaction.atomic():
            sueldo.save()
            sueldo.contrato.salario_basico = sueldo.basico
            sueldo.contrato.save(update_fields=["salario_basico", "updated_at"])
        return sueldo

    @classmethod
    def eliminar(cls, user: "AbstractUser", sueldo_id: int) -> None:
        cls.validar_permisos(user, "delete")
        try:
            sueldo = SueldoEmpleado.objects.get(pk=sueldo_id)
        except SueldoEmpleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Sueldo no encontrado", field="sueldo"
            ) from exc
        sueldo.delete()


class AumentoMasivoService:
    @staticmethod
    def _nuevo_basico(
        actual: Decimal, porcentaje: Decimal | None, monto: Decimal | None
    ) -> Decimal:
        if porcentaje is not None:
            factor = Decimal("1") + (porcentaje / Decimal("100"))
            nuevo = (actual * factor).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
        else:
            nuevo = (actual + monto).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
        if nuevo <= 0:
            raise NominaValidationError(
                "El salario resultante debe ser mayor que cero",
                field="monto",
            )
        return nuevo

    @classmethod
    @atomic_tenant
    def aplicar(
        cls,
        user: "AbstractUser",
        *,
        contrato_ids: Sequence[int],
        porcentaje: Decimal | None = None,
        monto: Decimal | None = None,
        fecha: date | None = None,
    ) -> list[dict[str, Any]]:
        SueldoEmpleadoService.validar_permisos(user, "create")
        if not user.has_perm("nomina.change_contratoempleado"):
            raise NominaPermissionError()
        if not contrato_ids:
            raise NominaRequiredFieldError("contrato_ids")
        tiene_pct = porcentaje is not None
        tiene_monto = monto is not None
        if tiene_pct == tiene_monto:
            raise NominaValidationError(
                "Debe enviar porcentaje o monto, no ambos",
                field="porcentaje",
            )
        if tiene_pct and porcentaje <= 0:
            raise NominaValidationError(
                "El porcentaje debe ser mayor que cero", field="porcentaje"
            )
        fecha_aplica = fecha or timezone.localdate()
        ids = list(dict.fromkeys(int(cid) for cid in contrato_ids))
        resultados: list[dict[str, Any]] = []
        contratos = list(
            ContratoEmpleado.objects.select_for_update().filter(pk__in=ids)
        )
        encontrados = {c.pk for c in contratos}
        faltantes = [cid for cid in ids if cid not in encontrados]
        if faltantes:
            raise NominaNotFoundError(
                message=f"Contratos no encontrados: {faltantes}",
                field="contrato_ids",
            )
        for contrato in contratos:
            anterior = Decimal(contrato.salario_basico)
            nuevo = cls._nuevo_basico(anterior, porcentaje, monto)
            sueldo = SueldoEmpleado.objects.create(
                contrato=contrato,
                fecha=fecha_aplica,
                basico=nuevo,
            )
            contrato.salario_basico = nuevo
            contrato.save(update_fields=["salario_basico", "updated_at"])
            resultados.append(
                {
                    "contrato_id": contrato.pk,
                    "numero_contrato": contrato.numero_contrato,
                    "salario_anterior": str(anterior),
                    "salario_nuevo": str(nuevo),
                    "sueldo_id": sueldo.pk,
                }
            )
        return resultados
