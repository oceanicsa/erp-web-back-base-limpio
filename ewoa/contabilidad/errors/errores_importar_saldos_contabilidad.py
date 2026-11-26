"""
Errores al importar saldos de cuentas contables.
"""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ImportarSaldosContabilidadError(ContabilidadError):
    def __init__(  # pylint: disable=too-many-arguments
        self,
        *,
        code: str,
        message: str,
        solution: str,
        field: str = "archivo",
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        super().__init__(
            code=code,
            message=message,
            solution=solution,
            field=field,
            status_code=status_code,
        )
