"""Errores API — tipos de documento contabilidad."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class TipoComprobantePermissionError(ContabilidadError):
    def __init__(self, action: str = "adicionar") -> None:
        super().__init__(
            code="TIPCOMP_001",
            message=f"No tiene permiso para {action} tipos de documento contabilidad.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "en Tipos de Documento Contabilidad."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class TipoComprobanteExistenteError(ContabilidadError):
    def __init__(self, field: str = "codigo") -> None:
        super().__init__(
            code="TIPCOMP_002",
            message="Tipo de documento contabilidad existente.",
            solution="Use un código o descripción que no exista.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoComprobanteNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TIPCOMP_003",
            message="Tipo de documento contabilidad no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class TipoComprobanteDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str = "descripcion") -> None:
        labels = {
            "descripcion": "descripción",
            "codigo": "código",
            "activo": "activo",
            "clase": "clase de documento",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="TIPCOMP_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoComprobanteEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TIPCOMP_005",
            message="Tipo de documento contabilidad en uso.",
            solution=("Verifique los movimientos asociados e intente nuevamente."),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoComprobanteDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "codigo") -> None:
        super().__init__(
            code="TIPCOMP_006",
            message=message,
            solution="Corrija los datos y vuelva a intentar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoComprobanteInactivoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TIPCOMP_007",
            message="El tipo de documento contabilidad está inactivo y no se puede modificar.",
            solution="Active el tipo de documento contabilidad antes de intentar modificarlo.",
            field="activo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
