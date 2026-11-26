"""Errores API — consecutivos tipo de comprobante."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class TipoComprobanteConsecutivoPermissionError(ContabilidadError):
    def __init__(self, action: str = "adicionar") -> None:
        super().__init__(
            code="TPCPCON_001",
            message=f"No tiene permiso para {action} consecutivos.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "en Consecutivos de Tipos de Comprobante."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class TipoComprobanteConsecutivoExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TPCPCON_002",
            message=("Tipo de comprobante y bodega ya registra consecutivo."),
            solution=(
                "Use otra combinación de tipo de comprobante y bodega, "
                "o modifique el consecutivo existente."
            ),
            field="tipo_comprobante",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoComprobanteConsecutivoNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TPCPCON_003",
            message="Consecutivo no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class TipoComprobanteConsecutivoDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "tipo_comprobante": "tipo de comprobante",
            "bodega": "bodega",
            "consecutivo": "consecutivo",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="TPCPCON_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoComprobanteConsecutivoDatosInvalidosError(ContabilidadError):
    def __init__(
        self,
        message: str = (
            "El consecutivo debe ser un valor numérico entero mayor o igual a 0."
        ),
    ) -> None:
        super().__init__(
            code="TPCPCON_006",
            message=message,
            solution="Ingrese un consecutivo válido sin decimales.",
            field="consecutivo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
