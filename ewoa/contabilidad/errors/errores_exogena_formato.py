"""Errores API — formatos información exógena DIAN (tenant ERP)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ExogenaFormatoPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOFTO_001",
            message="No tiene permiso.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "para consultar formatos de información exógena."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ExogenaFormatoNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOFTO_003",
            message="Formato no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )
