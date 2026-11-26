"""
Errores personalizados para certificado digital (habilitación DIAN).
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class CertificadoError(APIException):
    """Clase base para errores de certificado digital."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en operación de certificado"
    default_code = "certificado_error"


class CertificadoEmpresaRequiredError(CertificadoError):
    """Error cuando el usuario no tiene empresa asignada."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Usuario sin empresa asignada"
    default_code = "certificado_empresa_required"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El usuario no tiene una empresa asignada.",
                "errors": [
                    {
                        "code": "CERT_001",
                        "message": "El usuario no tiene una empresa asignada. Contacte al administrador.",
                        "solution": "Comunicarse con el administrador para que asigne una empresa al usuario.",
                        "field": "empresa",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class CertificadoNoPerteneceEmpresaError(CertificadoError):
    """Error cuando el NIT del certificado no coincide con el de la empresa."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El certificado no pertenece a esta empresa"
    default_code = "certificado_no_pertenece_empresa"

    def __init__(self, validacion_empresa=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El certificado no pertenece a esta empresa. "
                "El NIT del certificado no coincide con el NIT registrado.",
                "errors": [
                    {
                        "code": "CERT_002",
                        "message": "El NIT del certificado no coincide con el NIT de la empresa.",
                        "solution": "Verifique que el certificado corresponda a la empresa seleccionada.",
                        "field": "nit_certificado",
                    }
                ],
            }
            if validacion_empresa is not None:
                detail["validacion_empresa"] = validacion_empresa
        super().__init__(detail=detail, code=code)


class CertificadoCreateError(CertificadoError):
    """Error al guardar el certificado."""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Error al procesar el certificado"
    default_code = "certificado_create_error"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al procesar el certificado",
                "errors": [
                    {
                        "code": "CERT_003",
                        "message": mensaje or "Error al procesar el certificado.",
                        "solution": solucion
                        or "Verifique el archivo y la contraseña e intente nuevamente.",
                        "field": "archivo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class CertificadoSoftwareRequiredError(CertificadoError):
    """Faltan ID y PIN de software para configurar Faclatam."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Se requieren ID y PIN del software"
    default_code = "certificado_software_required"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": (
                    "No hay ID ni PIN de software configurados. "
                    "Indíquelos para registrar la empresa en Faclatam."
                ),
                "errors": [
                    {
                        "code": "CERT_004",
                        "message": (
                            "Faltan habilitacion_id_software y/o habilitacion_pin. "
                            "Envíelos en la solicitud o configúrelos antes."
                        ),
                        "solution": (
                            "Complete ID y PIN del software en el formulario "
                            "de carga del certificado."
                        ),
                        "field": "software_id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
