"""Errores API — verificación de saldos contables."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_CAMPO_ETIQUETA = {
    "anio": "año",
    "mes": "mes",
    "corregir_saldos": "corregir saldos",
    "identificador": "identificador",
    "cuenta_contable": "cuenta contable",
}


class SaldoContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "verificar") -> None:
        super().__init__(
            code="SALCON_001",
            message=f"No tiene permiso para {action} saldos contables.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "en Verificar Saldos Contables."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class SaldoContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str = "anio") -> None:
        label = _CAMPO_ETIQUETA.get(field, field.replace("_", " "))
        super().__init__(
            code="SALCON_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para verificar saldos contables.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class SaldoContableVerificacionErrorInesperadoError(ContabilidadError):
    def __init__(self, mensaje: str) -> None:
        super().__init__(
            code="SALCON_999",
            message=mensaje,
            solution="Contacte al administrador del sistema.",
            field=None,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
