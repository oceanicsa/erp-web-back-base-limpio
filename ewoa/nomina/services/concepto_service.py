"""CRUD de conceptos de nómina en tenant (sistema solo lectura; custom empleado)."""

from __future__ import annotations
from django.utils.translation import gettext as _

from typing import TYPE_CHECKING, Any, Mapping

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.nomina.errors.errores_nomina import (
    NominaConceptoClaseError,
    NominaConceptoSistemaError,
    NominaDuplicateError,
    NominaInUseError,
    NominaNotFoundError,
    NominaPermissionError,
    NominaRequiredFieldError,
    NominaValidationError,
)
from ewoa.nomina.models import NominaConcepto, NominaConceptoCalculado

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

PERMISO_POR_ACCION = {
    "create": "nomina.add_nominaconcepto",
    "read": "nomina.view_nominaconcepto",
    "update": "nomina.change_nominaconcepto",
    "delete": "nomina.delete_nominaconcepto",
}


class ConceptoService:
    bulk_delete_method = "eliminar"

    @staticmethod
    def validar_permisos(user: "AbstractUser", accion: str) -> None:
        if not user.is_authenticated:
            raise NominaPermissionError()
        permiso = PERMISO_POR_ACCION.get(accion)
        if not permiso:
            raise NominaValidationError(f"La acción '{accion}' no es válida.")
        if not user.has_perm(permiso):
            raise NominaPermissionError()

    @staticmethod
    def _obtener(pk: int) -> NominaConcepto:
        try:
            return NominaConcepto.objects.get(pk=pk)
        except NominaConcepto.DoesNotExist:
            raise NominaNotFoundError(message="Concepto no encontrado")

    @classmethod
    @atomic_tenant
    def crear(cls, user: "AbstractUser", data: Mapping[str, Any]) -> NominaConcepto:
        cls.validar_permisos(user, "create")
        codigo = (data.get("codigo") or "").strip()
        if not codigo:
            raise NominaRequiredFieldError("codigo")
        clase = data.get("clase") or NominaConcepto.Clase.EMPLEADO
        if clase != NominaConcepto.Clase.EMPLEADO:
            raise NominaConceptoClaseError()
        if NominaConcepto.objects.filter(codigo=codigo).exists():
            raise NominaDuplicateError(
                field="codigo",
                message="Ya existe un concepto con ese código",
            )
        campos_modelo = {
            field.name
            for field in NominaConcepto._meta.fields
            if field.name not in {"id", "uuid", "created_at", "updated_at"}
        }
        payload = {
            clave: valor for clave, valor in data.items() if clave in campos_modelo
        }
        payload["codigo"] = codigo
        payload["clase"] = NominaConcepto.Clase.EMPLEADO
        payload["es_sistema"] = False
        payload["emite_d2"] = False
        return NominaConcepto.objects.create(**payload)

    @classmethod
    @atomic_tenant
    def actualizar(
        cls, user: "AbstractUser", pk: int, data: Mapping[str, Any]
    ) -> NominaConcepto:
        cls.validar_permisos(user, "update")
        concepto = cls._obtener(pk)
        if concepto.es_sistema:
            raise NominaConceptoSistemaError()
        if "clase" in data and data["clase"] != NominaConcepto.Clase.EMPLEADO:
            raise NominaConceptoClaseError()
        if "codigo" in data:
            codigo = str(data["codigo"]).strip()
            if (
                NominaConcepto.objects.filter(codigo=codigo)
                .exclude(pk=concepto.pk)
                .exists()
            ):
                raise NominaDuplicateError(
                    field="codigo",
                    message="Ya existe un concepto con ese código",
                )
            concepto.codigo = codigo
        for campo in (
            "nombre",
            "tipo",
            "tipo_valor",
            "salarial",
            "afecta_ibc",
            "afecta_cesantias",
            "afecta_prima",
            "afecta_vacaciones",
            "recargo_pct",
            "valor_fijo",
            "formula",
            "activo",
        ):
            if campo in data:
                setattr(concepto, campo, data[campo])
        concepto.clase = NominaConcepto.Clase.EMPLEADO
        concepto.es_sistema = False
        concepto.save()
        return concepto

    @classmethod
    @atomic_tenant
    def eliminar(cls, user: "AbstractUser", pk: int) -> None:
        cls.validar_permisos(user, "delete")
        concepto = cls._obtener(pk)
        if concepto.es_sistema:
            raise NominaConceptoSistemaError(
                _("No puede eliminar un concepto de sistema")
            )
        if NominaConceptoCalculado.objects.filter(concepto=concepto).exists():
            raise NominaInUseError(
                "El concepto está en uso en liquidaciones y no puede eliminarse"
            )
        concepto.delete()
