"""
Errores personalizados para el modelo KDS Sección.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class KdsSeccionError(APIException):
    """Clase base para errores de KDS Sección."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en sección KDS"
    default_code = "kds_seccion_error"


class KdsSeccionPermissionError(KdsSeccionError):
    """Error de permisos para sección KDS."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a secciones KDS"
    default_code = "kds_seccion_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene acceso a secciones KDS",
                "errors": [
                    {
                        "code": "KDSSEC_001",
                        "message": "No tiene permiso para acceder a secciones KDS",
                        "solution": "Comunicarse con el administrador y solicitar acceso a secciones KDS",
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class KdsSeccionRequiredFieldError(KdsSeccionError):
    """Error cuando faltan campos requeridos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "kds_seccion_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            field_name = campo or "descripcion"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "KDSSEC_004",
                        "message": "Se debe proporcionar un valor.",
                        "solution": (
                            f"Proporcione un valor válido para el campo {field_name}"
                            if campo
                            else "Proporcione un valor válido para el campo descripcion"
                        ),
                        "field": field_name,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class KdsSeccionNotFoundError(KdsSeccionError):
    """Error cuando la sección no se encuentra."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló sección KDS"
    default_code = "kds_seccion_not_found"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló sección KDS",
                "errors": [
                    {
                        "code": "KDSSEC_003",
                        "message": "No existe sección KDS",
                        "solution": "Verificar que la sección no se haya eliminado. Recargar datos.",
                        "field": "id",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class GrupoSeccionAsociadoError(KdsSeccionError):
    """Error cuando el grupo ya está asociado a otra sección."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Grupo ya asociado a otra sección"
    default_code = "grupo_seccion_asociado"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Grupo ya asociado a otra sección",
                "errors": [
                    {
                        "code": "GRUSEC_002",
                        "message": "El grupo ya está asociado a otra sección KDS",
                        "solution": "Remover el grupo de la sección actual antes de asociarlo a otra",
                        "field": "grupos_adicionados",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class KdsSinTurnoOperativoAbiertoError(KdsSeccionError):
    """No hay día POS aperturado o la bodega del turno no tiene prefijo para filtrar documentos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "No hay turno POS aperturado para el KDS"
    default_code = "kds_sin_turno_abierto"

    def __init__(self, *, sin_prefijo_bodega: bool = False, detail=None, code=None):
        if detail is None:
            if sin_prefijo_bodega:
                detail = {
                    "message": "Turno aperturado sin prefijo de bodega.",
                    "errors": [
                        {
                            "code": "KDSSEC_008",
                            "message": (
                                "Existe control diario aperturado pero la bodega "
                                "no tiene prefijo configurado."
                            ),
                            "solution": (
                                "Configure el prefijo de la bodega asociada al turno "
                                "POS abierto."
                            ),
                            "field": "bodega.prefijo",
                        }
                    ],
                }
            else:
                detail = {
                    "message": "No hay turno POS aperturado.",
                    "errors": [
                        {
                            "code": "KDSSEC_007",
                            "message": (
                                "No existe un control diario POS con el día aperturado."
                            ),
                            "solution": (
                                "Aperturar el día POS antes de consultar pedidos en el KDS."
                            ),
                            "field": "pos_control_diario",
                        }
                    ],
                }
        super().__init__(detail=detail, code=code)


class KdsSeccionGruposRemovidosError(KdsSeccionError):
    """Error cuando se intenta adicionar con grupos removidos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "No se permite grupos removidos al adicionar"
    default_code = "kds_seccion_grupos_removidos"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se permite grupos removidos al adicionar",
                "errors": [
                    {
                        "code": "KDSSEC_006",
                        "message": "Al adicionar una sección no se debe enviar grupos removidos",
                        "solution": "Eliminar el campo grupos_removidos del request",
                        "field": "grupos_removidos",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
