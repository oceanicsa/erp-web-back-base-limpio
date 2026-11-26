"""Errores API — catálogo de gastos y categorías (HU-01).

Códigos:
- GAS_001…GAS_008 (gasto)
- CATGAS_001…CATGAS_008 (categoría)
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class GastoCatalogoError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "GAS_000"

    def __init__(
        self,
        *,
        code: str,
        message: str,
        solution: str,
        field: str | None = None,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ):
        self.status_code = status_code
        super().__init__(
            detail={
                "message": message,
                "errors": [
                    {
                        "code": code,
                        "message": message,
                        "solution": solution,
                        "field": field,
                    }
                ],
            },
            code=code,
        )


# ----- Gasto -----


class GastoPermissionError(GastoCatalogoError):
    def __init__(self, action: str = "consultar") -> None:
        super().__init__(
            code="GAS_001",
            message=f"No tiene permiso para {action} gastos.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class GastoNotFoundError(GastoCatalogoError):
    def __init__(self) -> None:
        super().__init__(
            code="GAS_002",
            message="El gasto no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class GastoRequiredFieldError(GastoCatalogoError):
    def __init__(self, field: str) -> None:
        labels = {"codigo": "código", "nombre": "nombre"}
        label = labels.get(field, field)
        super().__init__(
            code="GAS_003",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
        )


class GastoAlreadyExistsError(GastoCatalogoError):
    def __init__(self, field: str = "nombre") -> None:
        if field == "codigo":
            msg = "Ya existe un gasto con este código."
        else:
            msg = "Ya existe un gasto con este nombre."
            field = "nombre"
        super().__init__(
            code="GAS_004",
            message=msg,
            solution="Use un valor distinto o edite el registro existente.",
            field=field,
        )


class GastoInUseError(GastoCatalogoError):
    def __init__(self) -> None:
        super().__init__(
            code="GAS_005",
            message="El gasto tiene movimientos asociados y no se puede eliminar.",
            solution="Inactive el gasto en lugar de eliminarlo.",
            field="id",
        )


class GastoCategoriaInvalidaError(GastoCatalogoError):
    def __init__(self) -> None:
        super().__init__(
            code="GAS_006",
            message="La categoría de gasto no existe o está inactiva.",
            solution="Seleccione una categoría activa del catálogo.",
            field="categoria_id",
        )


class GastoDatosInvalidosError(GastoCatalogoError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="GAS_007",
            message=message,
            solution="Revise los valores ingresados e intente nuevamente.",
            field=field,
        )


# ----- Categoría -----


class CategoriaGastoPermissionError(GastoCatalogoError):
    def __init__(self, action: str = "consultar") -> None:
        super().__init__(
            code="CATGAS_001",
            message=f"No tiene permiso para {action} categorías de gasto.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class CategoriaGastoNotFoundError(GastoCatalogoError):
    def __init__(self) -> None:
        super().__init__(
            code="CATGAS_002",
            message="La categoría de gasto no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class CategoriaGastoRequiredFieldError(GastoCatalogoError):
    def __init__(self, field: str) -> None:
        labels = {"codigo": "código", "nombre": "nombre"}
        label = labels.get(field, field)
        super().__init__(
            code="CATGAS_003",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
        )


class CategoriaGastoAlreadyExistsError(GastoCatalogoError):
    def __init__(self, field: str = "nombre") -> None:
        if field == "codigo":
            msg = "Ya existe una categoría con este código."
        else:
            msg = "Ya existe una categoría con este nombre."
            field = "nombre"
        super().__init__(
            code="CATGAS_004",
            message=msg,
            solution="Use un valor distinto o edite el registro existente.",
            field=field,
        )


class CategoriaGastoInUseError(GastoCatalogoError):
    def __init__(self) -> None:
        super().__init__(
            code="CATGAS_005",
            message="La categoría tiene gastos asociados y no se puede eliminar.",
            solution="Inactive la categoría o reasigne los gastos antes de eliminar.",
            field="id",
        )
