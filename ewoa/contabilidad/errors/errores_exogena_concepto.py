"""Errores API — conceptos información exógena DIAN (tenant ERP)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ExogenaConceptoPermissionError(ContabilidadError):
    def __init__(self, action: str = "modificar") -> None:
        super().__init__(
            code="EXOCON_001",
            message="No tiene permiso.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "en Conceptos de información exógena."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ExogenaConceptoNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOCON_003",
            message="Concepto no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="concepto",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ExogenaConceptoInactivoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOCON_007",
            message="El concepto está inactivo.",
            solution="Active el concepto de información exógena e intente nuevamente.",
            field="concepto",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
