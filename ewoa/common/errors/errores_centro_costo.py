"""Errores personalizados para CentroDeCosto."""

from rest_framework import status


class CentroCostoError(Exception):
    """Clase base para errores de centro de costo."""

    def __init__(
        self,
        message="Error en centro de costo",
        detail=None,
        status_code=status.HTTP_400_BAD_REQUEST,
        code="CENCOS_000",
    ):
        self.message = message
        self.detail = detail or {
            "message": message,
            "errors": [
                {
                    "code": code,
                    "message": message,
                    "solution": "Verifique los datos e intente nuevamente",
                    "field": "general",
                }
            ],
        }
        self.status_code = status_code
        self.default_code = code
        super().__init__(self.message)


class CentroCostoPermissionError(CentroCostoError):
    """Error de permisos para centro de costo."""

    def __init__(self, message="No tiene acceso a centros de costo"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CENCOS_001",
                    "message": "No tiene permiso para acceder centros de costo",
                    "solution": "Comunicarse con el administrador y solicitar acceso a centros de costo",
                    "field": "permiso",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_403_FORBIDDEN,
            code="CENCOS_001",
        )


class CentroCostoDuplicateError(CentroCostoError):
    """Error de centro de costo duplicado."""

    def __init__(self, field="descripcion", message="Centro de costo ya existente"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CENCOS_002",
                    "message": "Ya existe centro de costo",
                    "solution": "Verificar descripción del centro de costo",
                    "field": field,
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CENCOS_002",
        )


class CentroCostoRequiredFieldError(CentroCostoError):
    """Error de campo requerido para centro de costo."""

    def __init__(self, field_name: str):
        message = "Falta(n) dato(s) requerido(s)"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CENCOS_004",
                    "message": "Se debe proporcionar un valor.",
                    "solution": f"Proporcione un valor válido para el campo {field_name}",
                    "field": field_name,
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CENCOS_004",
        )


class CentroCostoCreateError(CentroCostoError):
    """Error al crear centro de costo."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al crear centro de costos"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CENCOS_005",
                    "message": mensaje or "Error interno al crear centro de costo",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "centro_costo",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CENCOS_005",
        )


class CentroCostoUpdateError(CentroCostoError):
    """Error al modificar centro de costo."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al modificar centro de costo"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CENCOS_007",
                    "message": mensaje or "Error interno al modificar centro de costo",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "centro_costo",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CENCOS_007",
        )


class CentroCostoValidationError(CentroCostoError):
    """Error de validación para centro de costo."""

    def __init__(self, errors_dict):
        message = "Error de validación en centro de costo"
        normalized = []
        for field, entries in errors_dict.items():
            if not isinstance(entries, list):
                entries = [entries]
            for entry in entries:
                normalized.append(
                    {
                        "code": entry.get("code", "CENCOS_006"),
                        "message": entry.get(
                            "message", "Error de validación en centro de costo"
                        ),
                        "solution": entry.get(
                            "solution", "Verifique los datos e intente nuevamente"
                        ),
                        "field": field,
                    }
                )
        detail = {"message": message, "errors": normalized}
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CENCOS_006",
        )


class CentroCostoInUseError(CentroCostoError):
    """Error de centro de costo en uso."""

    def __init__(
        self, message="Centro de costo está siendo usado, no se permite eliminar"
    ):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CENCOS_005",
                    "message": "Centro de costo está siendo usado",
                    "solution": "Consultar los terceros, bodegas y documentos. No pueden estar asociados a terceros, bodegas o documentos para eliminarlos",
                    "field": "centro_costo",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CENCOS_005",
        )


class CentroCostoDeleteError(CentroCostoError):
    """Error al eliminar centro de costo."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al eliminar centro de costo"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CENCOS_008",
                    "message": mensaje or "Error interno al eliminar centro de costo",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "centro_costo",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="CENCOS_008",
        )


class CentroCostoNotFoundError(CentroCostoError):
    """Error de centro de costo no encontrado."""

    def __init__(self, message="No se halló centro de costo"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "CENCOS_003",
                    "message": "No existe centro de costo",
                    "solution": "Verificar centro de costo no se haya eliminado. Recargar datos.",
                    "field": "centro_costo",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_404_NOT_FOUND,
            code="CENCOS_003",
        )
