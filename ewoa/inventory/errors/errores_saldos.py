"""
Errores personalizados para el modelo Saldos de Productos.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class SaldoProductoError(APIException):
    """Clase base para errores de SaldoProducto"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en saldo producto"
    default_code = "saldo_producto_error"


class SaldoProductoPermissionError(SaldoProductoError):
    """Error cuando el usuario no tiene permisos"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para acceder a saldos de productos"
    default_code = "saldo_producto_permission_error"

    def __init__(self, action="read", detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para acceder a saldos de productos",
                "errors": [
                    {
                        "code": "SALPROINV_001",
                        "message": "No tiene permiso para acceder a saldos de productos.",
                        "solution": "Comunicarse con el administrador y solicitar permiso para acceder a saldos de productos.",
                        "field": "saldo_producto",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class SaldoProductoLogError(APIException):
    """Clase base para errores de SaldoProductoLog"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en saldo producto log"
    default_code = "saldo_producto_log_error"


class SaldoProductoLogPermissionError(SaldoProductoLogError):
    """Error cuando el usuario no tiene permisos"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para acceder a saldos de productos log"
    default_code = "saldo_producto_log_permission_error"

    def __init__(self, action="read", detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para acceder a saldos de productos log",
                "errors": [
                    {
                        "code": "SALPROLOGINV_001",
                        "message": "No tiene permiso para acceder a saldos de productos log.",
                        "solution": "Comunicarse con el administrador y solicitar permiso para acceder a saldos de productos log.",
                        "field": "saldo_producto_log",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class TmpSaldosVerificacionError(APIException):
    """Clase base para errores de TmpSaldosVerificacion"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en verificación de saldos"
    default_code = "tmp_saldos_verificacion_error"


class TmpSaldosVerificacionPermissionError(TmpSaldosVerificacionError):
    """Error cuando el usuario no tiene permisos"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para acceder a tmp saldos verificación"
    default_code = "tmp_saldos_verificacion_permission_error"

    def __init__(self, action="read", detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para ejecutar la verificación de saldos",
                "errors": [
                    {
                        "code": "VERIFSAL_001",
                        "message": "No tiene permiso para ejecutar la verificación de saldos.",
                        "solution": "Comunicarse con el administrador y solicitar el permiso 'inventory.add_tmpsaldosverificacion'.",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosAnioInvalidoError(TmpSaldosVerificacionError):
    """Error cuando el año es inválido"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Año inválido"
    default_code = "verificacion_saldos_anio_invalido"

    def __init__(self, anio=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El año proporcionado es inválido",
                "errors": [
                    {
                        "code": "VERIFSAL_002",
                        "message": f"El año '{anio if anio is not None else '(vacío)'}' no es válido. Debe ser un número entre 1900 y 3000.",
                        "solution": "Proporcione un año válido entre 1900 y 3000.",
                        "field": "año",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosMesInvalidoError(TmpSaldosVerificacionError):
    """Error cuando el mes es inválido"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Mes inválido"
    default_code = "verificacion_saldos_mes_invalido"

    def __init__(self, mes=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El mes proporcionado es inválido",
                "errors": [
                    {
                        "code": "VERIFSAL_003",
                        "message": f"El mes '{mes if mes is not None else '(vacío)'}' no es válido. Debe ser un número entre 1 y 12.",
                        "solution": "Proporcione un mes válido entre 1 y 12.",
                        "field": "mes",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosBodegasInvalidasError(TmpSaldosVerificacionError):
    """Error cuando las bodegas son inválidas"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Bodegas inválidas"
    default_code = "verificacion_saldos_bodegas_invalidas"

    def __init__(self, bodegas=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Las bodegas proporcionadas son inválidas",
                "errors": [
                    {
                        "code": "VERIFSAL_004",
                        "message": "El campo 'bodegas' es requerido y debe ser una lista no vacía con valores numéricos válidos.",
                        "solution": "Proporcione una lista de IDs de bodegas válidos (números enteros mayores que 0).",
                        "field": "bodegas",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosProductoInvalidoError(TmpSaldosVerificacionError):
    """Error cuando el producto es inválido"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Producto inválido"
    default_code = "verificacion_saldos_producto_invalido"

    def __init__(self, producto=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El producto proporcionado es inválido",
                "errors": [
                    {
                        "code": "VERIFSAL_005",
                        "message": f"El producto '{producto if producto is not None else '(vacío)'}' no es válido. Debe ser un número entero mayor que 0.",
                        "solution": "Si proporciona un producto, debe ser un número entero mayor que 0.",
                        "field": "producto",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosIdentificadorInvalidoError(TmpSaldosVerificacionError):
    """Error cuando el identificador es inválido"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Identificador inválido"
    default_code = "verificacion_saldos_identificador_invalido"

    def __init__(self, identificador=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El identificador proporcionado es inválido",
                "errors": [
                    {
                        "code": "VERIFSAL_006",
                        "message": f"El identificador '{identificador if identificador else '(vacío)'}' no es válido. Debe tener formato YYYYMMDDHHMMSS (14 caracteres).",
                        "solution": "Proporcione un identificador válido con formato YYYYMMDDHHMMSS (ejemplo: 20251119143000).",
                        "field": "identificador",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosPeriodoNoExisteError(TmpSaldosVerificacionError):
    """Error cuando el período no existe"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Período no existe"
    default_code = "verificacion_saldos_periodo_no_existe"

    def __init__(self, anio=None, mes=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El período especificado no existe",
                "errors": [
                    {
                        "code": "VERIFSAL_007",
                        "message": f"No existe un período con año {anio} y mes {mes}.",
                        "solution": "Verifique que el período exista en el sistema antes de ejecutar la verificación.",
                        "field": "período",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosPeriodoCerradoError(TmpSaldosVerificacionError):
    """Error cuando el período está cerrado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Período cerrado"
    default_code = "verificacion_saldos_periodo_cerrado"

    def __init__(self, anio=None, mes=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El período especificado está cerrado",
                "errors": [
                    {
                        "code": "VERIFSAL_008",
                        "message": f"El período {anio}-{mes} está cerrado. Solo se pueden verificar saldos en períodos abiertos.",
                        "solution": "Abra el período antes de ejecutar la verificación de saldos.",
                        "field": "período",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosPeriodoPosteriorCerradoError(TmpSaldosVerificacionError):
    """Error cuando existe un período posterior cerrado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Período posterior cerrado"
    default_code = "verificacion_saldos_periodo_posterior_cerrado"

    def __init__(self, anio_posterior=None, mes_posterior=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Existe un período posterior cerrado",
                "errors": [
                    {
                        "code": "VERIFSAL_009",
                        "message": f"El período posterior {anio_posterior}-{mes_posterior} está cerrado. Todos los períodos posteriores deben estar abiertos porque actualizar saldos puede afectarlos.",
                        "solution": "Abra todos los períodos posteriores antes de ejecutar la verificación de saldos.",
                        "field": "período",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosErrorSQLError(TmpSaldosVerificacionError):
    """Error al ejecutar la función SQL"""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Error al ejecutar función SQL"
    default_code = "verificacion_saldos_error_sql"

    def __init__(self, mensaje=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al ejecutar la función SQL de verificación de saldos",
                "errors": [
                    {
                        "code": "VERIFSAL_010",
                        "message": f"Error de base de datos al ejecutar fn_verificar_organizar_saldos: {mensaje if mensaje else 'Error desconocido'}",
                        "solution": "Verifique la conexión a la base de datos y los datos proporcionados. Si el problema persiste, contacte al administrador del sistema.",
                        "field": "base_datos",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class VerificacionSaldosErrorInesperadoError(TmpSaldosVerificacionError):
    """Error inesperado en el proceso de verificación"""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Error inesperado"
    default_code = "verificacion_saldos_error_inesperado"

    def __init__(self, mensaje=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error inesperado al verificar saldos",
                "errors": [
                    {
                        "code": "VERIFSAL_999",
                        "message": f"Error inesperado: {mensaje if mensaje else 'Error desconocido'}",
                        "solution": "Si el problema persiste, contacte al administrador del sistema con los detalles del error.",
                        "field": "sistema",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
