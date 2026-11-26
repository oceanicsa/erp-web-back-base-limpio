"""Errores API — cuentas con base."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class CuentaBasePermissionError(ContabilidadError):
    def __init__(self, action: str = "adicionar") -> None:
        super().__init__(
            code="CTABASE_001",
            message="No tiene permiso.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "en Cuentas con base."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class CuentaBaseExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CTABASE_002",
            message="Cuenta con base existente.",
            solution=("Ya existe un registro para esta cuenta contable."),
            field="cuenta_contable",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CuentaBaseNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CTABASE_003",
            message="Cuenta con base no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class CuentaBaseDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "cuenta_contable": "cuenta contable",
            "tipo": "tipo",
            "fecha": "fecha",
            "base": "base",
            "porcentaje": "porcentaje",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="CTABASE_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CuentaBaseEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CTABASE_005",
            message="Cuenta con base en uso.",
            solution=("Verifique los movimientos asociados e intente nuevamente."),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CuentaBaseDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "tipo") -> None:
        super().__init__(
            code="CTABASE_006",
            message=message,
            solution="Corrija los datos y vuelva a intentar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
