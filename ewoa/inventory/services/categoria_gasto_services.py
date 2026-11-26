"""Servicios — categoría de gasto (HU-01 / RN-02)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from django.db import IntegrityError

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.errors.errores_gasto import (
    CategoriaGastoAlreadyExistsError,
    CategoriaGastoInUseError,
    CategoriaGastoNotFoundError,
    CategoriaGastoPermissionError,
    CategoriaGastoRequiredFieldError,
)
from ewoa.inventory.models.gasto import CategoriaGasto
from ewoa.inventory.serializers.gasto import CategoriaGastoSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

_PERM = {
    "create": "inventory.add_categoriagasto",
    "read": "inventory.view_categoriagasto",
    "update": "inventory.change_categoriagasto",
    "delete": "inventory.delete_categoriagasto",
}


def _siguiente_codigo_categoria() -> str:
    """Genera C000001, C000002… a partir del máximo numérico C\\d+ (con bloqueo)."""
    max_n = 0
    qs = CategoriaGasto.objects.select_for_update().filter(codigo__regex=r"^C\d+$")
    for codigo in qs.values_list("codigo", flat=True).iterator():
        m = re.match(r"^C(\d+)$", codigo or "")
        if m:
            max_n = max(max_n, int(m.group(1)))
    return f"C{max_n + 1:06d}"


class CategoriaGastoService:
    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        if not user.is_authenticated:
            raise CategoriaGastoPermissionError()
        perm = _PERM.get(action)
        if not perm:
            raise AccionInvalidaError(action)
        if not user.has_perm(perm):
            raise CategoriaGastoPermissionError(action)

    @classmethod
    def _parse(cls, data: dict[str, Any], *, exclude_id: int | None = None) -> dict:
        nombre = (data.get("nombre") or "").strip()
        if not nombre:
            raise CategoriaGastoRequiredFieldError("nombre")

        codigo_raw = data.get("codigo")
        codigo = str(codigo_raw).strip().upper() if codigo_raw not in (None, "") else ""
        if not codigo:
            codigo = _siguiente_codigo_categoria()

        qs_cod = CategoriaGasto.objects.filter(codigo__iexact=codigo)
        qs_nom = CategoriaGasto.objects.filter(nombre__iexact=nombre)
        if exclude_id:
            qs_cod = qs_cod.exclude(id=exclude_id)
            qs_nom = qs_nom.exclude(id=exclude_id)
        if qs_cod.exists():
            raise CategoriaGastoAlreadyExistsError("codigo")
        if qs_nom.exists():
            raise CategoriaGastoAlreadyExistsError("nombre")

        activo = data.get("activo", True)
        if isinstance(activo, str):
            activo = activo.lower() in ("1", "true", "si", "sí", "yes")

        return {"codigo": codigo, "nombre": nombre, "activo": bool(activo)}

    @classmethod
    @atomic_tenant
    def create(cls, user: "AbstractUser", data: dict) -> dict:
        cls.validate_permissions(user, "create")
        campos = cls._parse(data)
        try:
            registro = CategoriaGasto.objects.create(**campos)
        except IntegrityError:
            if not data.get("codigo"):
                campos["codigo"] = _siguiente_codigo_categoria()
                registro = CategoriaGasto.objects.create(**campos)
            else:
                raise CategoriaGastoAlreadyExistsError("codigo") from None
        return {
            "message": "Categoría de gasto creada exitosamente",
            "data": CategoriaGastoSerializer(registro).data,
        }

    @classmethod
    @atomic_tenant
    def update(cls, user: "AbstractUser", pk: int, data: dict) -> dict:
        cls.validate_permissions(user, "update")
        try:
            registro = CategoriaGasto.objects.get(pk=pk)
        except CategoriaGasto.DoesNotExist as exc:
            raise CategoriaGastoNotFoundError() from exc
        campos = cls._parse(data, exclude_id=pk)
        for k, v in campos.items():
            setattr(registro, k, v)
        registro.save()
        return {
            "message": "Categoría de gasto modificada exitosamente",
            "data": CategoriaGastoSerializer(registro).data,
        }

    @classmethod
    @atomic_tenant
    def delete(cls, user: "AbstractUser", pk: int) -> dict:
        cls.validate_permissions(user, "delete")
        try:
            registro = CategoriaGasto.objects.get(pk=pk)
        except CategoriaGasto.DoesNotExist as exc:
            raise CategoriaGastoNotFoundError() from exc
        if registro.gastos.exists():
            raise CategoriaGastoInUseError()
        registro.delete()
        return {"message": "Categoría de gasto eliminada exitosamente"}

    @classmethod
    def get_by_id(cls, user: "AbstractUser", pk: int) -> dict:
        cls.validate_permissions(user, "read")
        try:
            registro = CategoriaGasto.objects.get(pk=pk)
        except CategoriaGasto.DoesNotExist as exc:
            raise CategoriaGastoNotFoundError() from exc
        return {"data": CategoriaGastoSerializer(registro).data}

    @staticmethod
    def delete_all(request):
        CategoriaGastoService.validate_permissions(request.user, "delete")
        return DeleteAllService.delete_all_safe(
            model_class=CategoriaGasto,
            user=request.user,
            permission_name="inventory.delete_categoriagasto",
            model_name_plural="categorías de gasto",
            request=request,
        )
