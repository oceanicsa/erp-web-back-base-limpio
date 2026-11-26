"""Errores personalizados para Faclatam"""

from rest_framework import status


class FaclatamError(Exception):
    """Clase base para errores de Faclatam"""

    def __init__(
        self,
        message="Error en Faclatam",
        detail=None,
        status_code=status.HTTP_400_BAD_REQUEST,
        code="FAC_000",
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


class FaclatamPeticionNotFoundError(FaclatamError):
    """Error de petición no encontrada"""

    def __init__(self, message="No se halló petición"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "FAC_001",
                    "message": "No existe petición",
                    "solution": "Verificar que la petición no se haya eliminado. Recargar datos.",
                    "field": "peticion",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_404_NOT_FOUND,
            code="FAC_001",
        )


class FaclatamDocumentoNotFoundError(FaclatamError):
    """Error de documento no encontrado"""

    def __init__(self, message="No se halló documento"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "FAC_002",
                    "message": "No existe documento",
                    "solution": "Verificar que el documento existe en el sistema",
                    "field": "documento",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_404_NOT_FOUND,
            code="FAC_002",
        )


class FaclatamValidationError(FaclatamError):
    """Error de validación"""

    def __init__(self, campo=None, mensaje=None, detail=None):
        message = "Error de validación en los datos"
        if detail is None:
            campo_nombre = campo if campo else "general"
            detail = {
                "message": message,
                "errors": [
                    {
                        "code": "FAC_003",
                        "message": mensaje or "Error de validación en los datos",
                        "solution": f"Verifique el campo {campo_nombre} e intente nuevamente",
                        "field": campo_nombre,
                    }
                ],
            }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="FAC_003",
        )


class FaclatamEmpresaRequiredError(FaclatamError):
    """Error cuando el usuario no tiene empresa asignada (operador tecnológico)."""

    def __init__(self, message="Usuario sin empresa asignada"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "FAC_005",
                    "message": message,
                    "solution": "Comunicarse con el administrador para que asigne una empresa al usuario.",
                    "field": "empresa",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="FAC_005",
        )


class FaclatamResolucionPruebasTimeoutError(FaclatamError):
    """Error cuando se agota el tiempo de espera al registrar resolución de pruebas."""

    def __init__(
        self,
        message="Tiempo de espera agotado. La solicitud está en proceso.",
        peticion_id=None,
        estado=None,
    ):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "FAC_006",
                    "message": message,
                    "solution": "Consulte más tarde el estado de la petición o reintente.",
                    "field": "general",
                }
            ],
        }
        if peticion_id is not None:
            detail["data"] = {"peticion_id": peticion_id, "estado": estado}
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_408_REQUEST_TIMEOUT,
            code="FAC_006",
        )
