"""Errores API — parametrización contabilización automática."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "consultar": "consultar la contabilización automática",
    "adicionar": "crear la contabilización automática",
    "modificar": "modificar la contabilización automática",
    "eliminar": "eliminar la contabilización automática",
}


class ContabilizacionAutomaticaPermissionError(ContabilidadError):
    def __init__(self, action: str = "consultar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="CTA_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Solicite al administrador el permiso de Contabilidad → "
                "Utilidades → Contabilización automática."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ContabilizacionAutomaticaDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        super().__init__(
            code="CTA_002",
            message=f"El campo {field} es obligatorio.",
            solution="Complete los datos obligatorios y vuelva a guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ContabilizacionAutomaticaDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "concepto") -> None:
        super().__init__(
            code="CTA_003",
            message=message,
            solution="Corrija los datos e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ContabilizacionAutomaticaExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CTA_004",
            message="Ya existe una contabilización automática activa para ese concepto.",
            solution="Modifique el registro existente o use otro concepto.",
            field="concepto",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ContabilizacionAutomaticaNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CTA_005",
            message="No se encontró la contabilización automática.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )
