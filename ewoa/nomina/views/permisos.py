from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaDescargaPermission,
    RequireModuloNominaPermission,
)
from ewoa.nomina.errors.errores_nomina import (
    NominaRequiredFieldError,
    NominaValidationError,
)
from ewoa.utils.permissions import get_dynamic_permissions


def permisos_liquidar():
    return [
        PlanActivoPermission(),
        RequireModuloNominaPermission(),
        get_dynamic_permissions(["nomina.liquidar"])(),
    ]


def permisos_descarga():
    return [
        PlanActivoPermission(),
        RequireModuloNominaDescargaPermission(),
        get_dynamic_permissions(["nomina.liquidar"])(),
    ]


def entero(valor, field: str, *, obligatorio: bool = False) -> int | None:
    if valor in (None, ""):
        if obligatorio:
            raise NominaRequiredFieldError(field)
        return None
    try:
        return int(valor)
    except (TypeError, ValueError) as exc:
        raise NominaValidationError(
            f"El campo {field} no es válido", field=field
        ) from exc
