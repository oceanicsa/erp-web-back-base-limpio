"""
Errores API — líneas de activo fijo en Factura de Compra (HU-AF-03).

Códigos AFDOC_001 … AFDOC_008.
"""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ActivoFijoDocumentoPermissionError(ContabilidadError):
    def __init__(self, action: str = "consultar") -> None:
        super().__init__(
            code="AFDOC_001",
            message=f"No tiene permiso para {action} líneas de activo fijo.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ActivoFijoDocumentoNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="AFDOC_002",
            message="Línea de activo fijo no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ActivoFijoDocumentoDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "documento_id": "documento",
            "documento": "documento",
            "activo_fijo_id": "activo fijo",
            "activo_fijo": "activo fijo",
            "bodega_id": "bodega",
            "bodega": "bodega",
            "cantidad": "cantidad",
            "valor_unitario": "valor unitario",
            "porcentaje_iva": "porcentaje IVA",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="AFDOC_003",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ActivoFijoDocumentoDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="AFDOC_004",
            message=message,
            solution="Revise los valores ingresados e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ActivoFijoDocumentoDocumentoNoEditableError(ContabilidadError):
    def __init__(
        self, message: str = "El documento no está en estado editable"
    ) -> None:
        super().__init__(
            code="AFDOC_005",
            message=message,
            solution="Abra el documento en edición o verifique el período.",
            field="documento_id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ActivoFijoInactivoOEliminadoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="AFDOC_006",
            message="El activo fijo no está activo o no existe.",
            solution="Seleccione un activo fijo activo del maestro.",
            field="activo_fijo_id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ActivoFijoDocumentoYaCompradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="AFDOC_007",
            message="Este activo fijo ya tiene una compra registrada.",
            solution="Seleccione otro activo fijo o edite la línea de compra existente.",
            field="activo_fijo_id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ActivoFijoDocumentoDescuentosExcluyentesError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="AFDOC_008",
            message="No se pueden usar descuento porcentaje y descuento valor al mismo tiempo.",
            solution="Indique solo uno de los dos descuentos.",
            field="descuento",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
