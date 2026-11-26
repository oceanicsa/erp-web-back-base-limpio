"""Errores personalizados para Bodega."""

from rest_framework import status


class BodegaError(Exception):
    """Clase base para errores de bodega."""

    def __init__(
        self,
        message="Error en bodega",
        detail=None,
        status_code=status.HTTP_400_BAD_REQUEST,
        code="BOD_000",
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


class BodegaPermissionError(BodegaError):
    """Error de permisos para bodega."""

    def __init__(self, message="No tiene acceso a bodegas"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_001",
                    "message": "No tiene permiso para acceder a bodegas",
                    "solution": "Comunicarse con el administrador y solicitar acceso a bodegas",
                    "field": "permiso",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_403_FORBIDDEN,
            code="BOD_001",
        )


class BodegaDuplicateError(BodegaError):
    """Error de bodega duplicada."""

    def __init__(
        self,
        field="descripcion",
        message="Bodega ya existente",
        description=None,
        prefijo=None,
    ):
        solution = None
        if description:
            solution = f"Ya existe Bodega con esta descripción: {description}"

        if prefijo:
            solution = f"Ya existe Bodega con este prefijo: {prefijo}"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_002",
                    "message": message or "Ya existe Bodega",
                    "solution": solution,
                    "field": field,
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BOD_002",
        )


class BodegaRequiredFieldError(BodegaError):
    """Error de campo requerido para bodega."""

    def __init__(self, field_name: str):
        message = "Falta(n) dato(s) requerido(s)"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_004",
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
            code="BOD_004",
        )


class BodegaCreateError(BodegaError):
    """Error al crear bodega."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al crear bodega"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_005",
                    "message": mensaje or "Error interno al crear bodega",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "bodega",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BOD_005",
        )


class BodegaUpdateError(BodegaError):
    """Error al modificar bodega."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al modificar bodega"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_006",
                    "message": mensaje or "Error interno al modificar bodega",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "bodega",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BOD_006",
        )


class BodegaValidationError(BodegaError):
    """Error de validación para bodega."""

    def __init__(self, errors_dict):
        message = "Error de validación en bodega"
        normalized_errors = []
        for field, errors in errors_dict.items():
            for error in errors:
                normalized_errors.append(
                    {
                        "code": error.get("code", "BOD_007"),
                        "message": error.get(
                            "message", "Error de validación en bodega"
                        ),
                        "solution": error.get(
                            "solution", "Verifique los datos e intente nuevamente"
                        ),
                        "field": field,
                    }
                )
        detail = {
            "message": message,
            "errors": normalized_errors
            or [
                {
                    "code": "BOD_007",
                    "message": "Error de validación en bodega",
                    "solution": "Verifique los datos e intente nuevamente",
                    "field": "bodega",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BOD_007",
        )


class BodegaInUseError(BodegaError):
    """Error de bodega en uso."""

    def __init__(self, message="Bodega está siendo usada, no se permite eliminar"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_005",
                    "message": "Bodega está siendo usada",
                    "solution": "Consultar los documentos, saldos y productos. No pueden estar asociados a documentos, saldos o productos para eliminarlos",
                    "field": "bodega",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BOD_005",
        )


class BodegaDeleteError(BodegaError):
    """Error al eliminar bodega."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al eliminar Bodega"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_009",
                    "message": mensaje or "Error interno al eliminar bodega",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "bodega",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BOD_009",
        )


class BodegaNotFoundError(BodegaError):
    """Error de bodega no encontrada."""

    def __init__(self, message="No se halló bodega"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_003",
                    "message": "No existe bodega",
                    "solution": "Verificar que la bodega no se haya eliminado. Recargar datos.",
                    "field": "bodega",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_404_NOT_FOUND,
            code="BOD_003",
        )


class BodegaCentroCostoNotFoundError(BodegaError):
    """Error de centro de costo no encontrado para bodega."""

    def __init__(self, message="Centro de costo no existe"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_010",
                    "message": "El centro de costo especificado no existe",
                    "solution": "Verificar que el centro de costo existe en el sistema",
                    "field": "centro_costo",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BOD_010",
        )


class BodegaCiudadNotFoundError(BodegaError):
    """Error de ciudad no encontrada para bodega."""

    def __init__(self, message="Ciudad no existe"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "BOD_011",
                    "message": "La ciudad especificada no existe",
                    "solution": "Verificar que la ciudad existe en el sistema",
                    "field": "ciudad",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BOD_011",
        )
