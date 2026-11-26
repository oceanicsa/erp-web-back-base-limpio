from rest_framework import status
from rest_framework.exceptions import APIException


class TipoDocumentoConsecutivoPermissionError(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = {
        "message": "No tiene acceso a tipo documento consecutivo",
        "errors": [
            {
                "code": "TIPDINVCON_001",
                "message": "No tiene permiso para acceder tipo documento consecutivo",
                "solution": "Comunicarse con el administrador y solicitar acceso a tipo documento consecutivo",
                "field": "permiso",
            }
        ],
    }


class TipoDocumentoConsecutivoAlreadyExistsError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = {
        "message": "Tipo documento consecutivo ya existente",
        "errors": [
            {
                "code": "TIPDINVCON_002",
                "message": "Ya existe consecutivo para este tipo de documento y bodega",
                "solution": "Verificar combinación de tipo documento y bodega",
                "field": "tipo_documento_bodega",
            }
        ],
    }


class TipoDocumentoConsecutivoNotFoundError(APIException):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = {
        "message": "No se halló tipo documento consecutivo",
        "errors": [
            {
                "code": "TIPDINVCON_003",
                "message": "No existe tipo documento consecutivo",
                "solution": "Verificar tipo documento consecutivo no se haya eliminado. Recargar datos.",
                "field": "tipo_documento_consecutivo",
            }
        ],
    }


class TipoDocumentoConsecutivoRequiredFieldError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, campo):
        self.default_detail = {
            "message": "Falta(n) dato(s) requerido(s)",
            "errors": [
                {
                    "code": "TIPDINVCON_004",
                    "message": "Se debe proporcionar un valor.",
                    "solution": f"Proporcione un valor válido para el campo {campo}",
                    "field": campo,
                }
            ],
        }
        super().__init__()


class TipoDocumentoConsecutivoInUseError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = {
        "message": "Tipo documento consecutivo está siendo usado, no se permite eliminar",
        "errors": [
            {
                "code": "TIPDINVCON_005",
                "message": "Tipo documento consecutivo está siendo usado",
                "solution": "Consultar los documentos de inventario del tipo documento consecutivo. No pueden estar asociados al registro para eliminarlo",
                "field": "uso",
            }
        ],
    }


class TipoDocumentoConsecutivoValidationError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(
        self,
        mensaje="Datos no válidos",
        solucion="Verificar datos enviados",
        campo="consecutivo",
    ):
        self.default_detail = {
            "message": "Datos no válidos",
            "errors": [
                {
                    "code": "TIPDINVCON_006",
                    "message": mensaje,
                    "solution": solucion,
                    "field": campo,
                }
            ],
        }
        super().__init__()


class TipoDocumentoConsecutivoCreateError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(
        self,
        mensaje="Error al crear tipo documento consecutivo",
        solucion="Verificar datos e intente nuevamente",
    ):
        self.default_detail = {
            "message": "Error al crear tipo documento consecutivo",
            "errors": [
                {
                    "code": "TIPDINVCON_007",
                    "message": mensaje,
                    "solution": solucion,
                    "field": "creacion",
                }
            ],
        }
        super().__init__()


class TipoDocumentoConsecutivoUpdateError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(
        self,
        mensaje="Error al modificar tipo documento consecutivo",
        solucion="Verificar datos e intente nuevamente",
    ):
        self.default_detail = {
            "message": "Error al modificar tipo documento consecutivo",
            "errors": [
                {
                    "code": "TIPDINVCON_008",
                    "message": mensaje,
                    "solution": solucion,
                    "field": "modificacion",
                }
            ],
        }
        super().__init__()


class TipoDocumentoConsecutivoDeleteError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(
        self,
        mensaje="Error al eliminar tipo documento consecutivo",
        solucion="Verificar datos e intente nuevamente",
    ):
        self.default_detail = {
            "message": "Error al eliminar tipo documento consecutivo",
            "errors": [
                {
                    "code": "TIPDINVCON_009",
                    "message": mensaje,
                    "solution": solucion,
                    "field": "eliminacion",
                }
            ],
        }
        super().__init__()
