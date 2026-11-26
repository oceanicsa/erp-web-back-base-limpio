"""
Errores tipados al llamar erp-web-admin-back.
"""


class AdminApiConfigurationError(Exception):
    """
    Falta ADMIN_API_BASE_URL o ADMIN_SERVICE_TOKEN.
    """


class AdminApiInvalidJsonError(Exception):
    """
    Respuesta HTTP exitosa pero cuerpo no JSON válido.
    """
