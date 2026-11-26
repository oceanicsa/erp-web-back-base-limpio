"""
Errores personalizados para control diario POS (apertura de día).
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class PosControlDiarioError(APIException):
    """
    Clase base para errores de control diario POS.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en control diario POS"
    default_code = "CONDIA_000"


class PosControlDiarioPermissionError(PosControlDiarioError):
    """
    Sin permiso para consultar, aperturar o re-aperturar día (CONDIA_001).
    """

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso"
    default_code = "CONDIA_001"

    def __init__(  # pylint: disable=too-many-arguments
        self,
        detail=None,
        code=None,
        *,
        es_apertura: bool = True,
        es_reapertura: bool = False,
        es_cierre: bool = False,
    ):
        if detail is None:
            code_id = "CONDIA_001"
            if es_cierre:
                msg_top = "No tiene permiso para cerrar día"
                message = "No tiene permiso"
                solution = (
                    "Comunicarse con el administrador y solicitar permiso "
                    "para cerrar día"
                )
            elif es_reapertura:
                msg_top = "No tiene permiso para re-aperturar día"
                message = "No tiene permiso"
                solution = (
                    "Comunicarse con el administrador y solicitar permiso "
                    "para re-aperturar día"
                )
            elif es_apertura:
                msg_top = "No tiene permiso para aperturar día"
                message = "No tiene permiso"
                solution = (
                    "Comunicarse con el administrador y solicitar permiso "
                    "para aperturar día"
                )
            else:
                msg_top = "No tiene permiso para consultar control diario"
                message = "No tiene permiso para consultar control diario"
                solution = (
                    "Comunicarse con el administrador y solicitar permiso de consulta"
                )
            detail = {
                "message": msg_top,
                "errors": [
                    {
                        "code": code_id,
                        "message": message,
                        "solution": solution,
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosControlDiarioDiaExistenteError(PosControlDiarioError):
    """
    Ya existe registro para la fecha y bodega.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Día existente"
    default_code = "CONDIA_002"

    def __init__(self, detail=None, code=None, *, dia_ya_aperturado: bool = False):
        if detail is None:
            if dia_ya_aperturado:
                msg = "El día ya se encuentra aperturado para esta caja"
                solution = "Cierre el día actual antes de intentar otra operación"
            else:
                msg = (
                    "Ya existe un registro de control para la fecha y bodega indicadas"
                )
                solution = "Verifique la fecha o consulte el estado del día"
            detail = {
                "message": "Día existente",
                "errors": [
                    {
                        "code": "CONDIA_002",
                        "message": msg,
                        "solution": solution,
                        "field": "fecha",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosControlDiarioDiaNoExisteInformeError(PosControlDiarioError):
    """
    No hay registro de control diario para la fecha y bodega (CONDIA_003).
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Día no existe"
    default_code = "CONDIA_003"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Día no existe",
                "errors": [
                    {
                        "code": "CONDIA_003",
                        "message": (
                            "No existe un día operativo registrado para la "
                            "fecha y caja indicadas"
                        ),
                        "solution": (
                            "Verifique la fecha y la bodega, o registre la "
                            "apertura del día"
                        ),
                        "field": "fecha",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosControlDiarioDatosError(PosControlDiarioError):
    """
    Datos inválidos o reglas de validación (CONDIA_006).
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos no válidos"
    default_code = "CONDIA_006"

    def __init__(  # pylint: disable=too-many-arguments
        self,
        mensaje: str,
        campo: str = "fecha",
        solucion: str | None = None,
        *,
        titulo: str | None = None,
        detail=None,
        code=None,
    ):
        if detail is None:
            detail = {
                "message": titulo or "No se pudo completar la solicitud",
                "errors": [
                    {
                        "code": "CONDIA_006",
                        "message": mensaje,
                        "solution": solucion
                        or "Revise los datos e inténtelo de nuevo.",
                        "field": campo,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosControlDiarioDiaCerradoError(PosControlDiarioError):
    """
    El día no está aperturado o ya fue cerrado (CONDIA_007).
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Día cerrado"
    default_code = "CONDIA_007"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Día cerrado",
                "errors": [
                    {
                        "code": "CONDIA_007",
                        "message": (
                            "El día ya está cerrado o no hay apertura "
                            "registrada para esta fecha y caja"
                        ),
                        "solution": (
                            "Verifique la fecha o abra el día antes de "
                            "intentar cerrar"
                        ),
                        "field": "fecha",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosControlDiarioCierreBloqueadoError(PosControlDiarioError):
    """Cierre bloqueado (p.

    ej. DOCINV_011).     DOCINV_051 va en avisos (informativos).
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "No se permite cerrar día"
    default_code = "CONDIA_CIERRE_BLOQUEADO"

    def __init__(
        self,
        errores: list[dict],
        detail=None,
        code=None,
        avisos: list[dict] | None = None,
    ):
        if detail is None:
            detail = {
                "message": "No se permite cerrar día.",
                "errors": errores,
                "avisos": avisos or [],
            }
        super().__init__(detail=detail, code=code)
        self.detail = detail


class PosControlDiarioDiaPrevioAperturadoError(PosControlDiarioError):
    """
    Existe un día previo aún aperturado.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Día aperturado"
    default_code = "CONDIA_008"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Día aperturado",
                "errors": [
                    {
                        "code": "CONDIA_008",
                        "message": (
                            "Existe un día anterior aún aperturado; "
                            "debe cerrarlo antes"
                        ),
                        "solution": (
                            "Cierre el día operativo previo e intente " "nuevamente"
                        ),
                        "field": "fecha",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosControlDiarioReaperturaYaAperturadoError(PosControlDiarioError):
    """
    Re-apertura: el día indicado ya está aperturado (CONDIA_008).
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Día aperturado"
    default_code = "CONDIA_008"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Día aperturado",
                "errors": [
                    {
                        "code": "CONDIA_008",
                        "message": (
                            "El día seleccionado ya está aperturado. "
                            "No se puede re-aperturar"
                        ),
                        "solution": (
                            "Seleccione un día cerrado o verifique el "
                            "último día operativo"
                        ),
                        "field": "fecha",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
