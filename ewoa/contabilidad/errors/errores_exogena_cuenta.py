"""Errores API — cuentas concepto información exógena DIAN (tenant ERP)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_CAMPO_ETIQUETA = {
    "concepto": "concepto",
    "cuenta_contable": "cuenta contable",
    "modo_calculo_valor": "modo de cálculo del valor",
    "columna_destino": "columna destino",
}


class ExogenaCuentaPermissionError(ContabilidadError):
    def __init__(self, action: str = "adicionar") -> None:
        super().__init__(
            code="EXOCUE_001",
            message="No tiene permiso.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "en Cuentas de concepto de información exógena."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ExogenaCuentaExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOCUE_002",
            message="Cuenta concepto existente.",
            solution="Verifique el concepto y la cuenta contable e intente nuevamente.",
            field="cuenta_contable",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ExogenaCuentaNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOCUE_003",
            message="Cuenta concepto no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ExogenaCuentaDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str = "concepto") -> None:
        label = _CAMPO_ETIQUETA.get(field, field.replace("_", " "))
        super().__init__(
            code="EXOCUE_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ExogenaCuentaColumnaDestinoInvalidaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOCUE_005",
            message="Columna destino no válida para el formato.",
            solution=(
                "Seleccione un identificador de columna destino definido "
                "para este formato en el catálogo exógena."
            ),
            field="columna_destino",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
