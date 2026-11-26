"""Errores personalizados para Tipo de Identificación."""

from rest_framework import status

# Etiquetas legibles para `solution` (el `field` sigue siendo el nombre técnico del API).
_CAMPO_ETIQUETA_TIPO_IDENTIFICACION = {
    "codigo_dian": "codigo Dian",
    "descripcion": "descripción",
    "requiere_nombre_completo": "requiere nombre completo",
    "reportar_direccion": "reportar dirección",
    "faclatam_id": "ID Faclatam",
}


def _etiqueta_campo_tipo_identificacion(field_name: str) -> str:
    clave = field_name.split(".")[-1]
    if clave in _CAMPO_ETIQUETA_TIPO_IDENTIFICACION:
        return _CAMPO_ETIQUETA_TIPO_IDENTIFICACION[clave]
    try:
        from ewoa.common.models.tercero import TipoDeIdentificacion

        return str(TipoDeIdentificacion._meta.get_field(clave).verbose_name)
    except Exception:
        return clave.replace("_", " ")


def _mensaje_desde_entrada_validacion(entry) -> str:
    if isinstance(entry, dict):
        return str(entry.get("message") or entry.get("string") or entry)
    if hasattr(entry, "string"):
        return str(entry)
    return str(entry)


def _codigo_desde_entrada_validacion(entry, default: str = "TIPITR_007") -> str:
    if isinstance(entry, dict):
        return str(entry.get("code") or default)
    if hasattr(entry, "code") and entry.code:
        return str(entry.code)
    return default


def _solution_para_campo_validacion(field_name: str) -> str:
    if field_name == "non_field_errors":
        return "Verifique los datos ingresados"
    return (
        f"Proporcione un valor válido para el campo "
        f"{_etiqueta_campo_tipo_identificacion(field_name)}"
    )


def _normalizar_errores_serializer_drf(errors_dict) -> list:
    """Convierte serializer.errors (ErrorDetail, str, dict) al formato del API."""
    normalized = []
    for field, entries in errors_dict.items():
        if isinstance(entries, dict):
            for subfield, subentries in entries.items():
                nombre = f"{field}.{subfield}" if subfield else field
                if not isinstance(subentries, list):
                    subentries = [subentries]
                for entry in subentries:
                    normalized.append(
                        {
                            "code": _codigo_desde_entrada_validacion(entry),
                            "message": _mensaje_desde_entrada_validacion(entry),
                            "solution": _solution_para_campo_validacion(nombre),
                            "field": nombre,
                        }
                    )
            continue
        if not isinstance(entries, list):
            entries = [entries]
        for entry in entries:
            normalized.append(
                {
                    "code": _codigo_desde_entrada_validacion(entry),
                    "message": _mensaje_desde_entrada_validacion(entry),
                    "solution": _solution_para_campo_validacion(field),
                    "field": field,
                }
            )
    return normalized


class TipoIdentificacionError(Exception):
    """Clase base para errores de tipo de identificación."""

    def __init__(
        self,
        message="Error en tipo de identificación",
        detail=None,
        status_code=status.HTTP_400_BAD_REQUEST,
        code="TIPITR_000",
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


class TipoIdentificacionPermissionError(TipoIdentificacionError):
    """Error de permisos para tipo de identificación."""

    def __init__(self, message="No tiene acceso a tipos de identificación"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "TIPITR_001",
                    "message": "No tiene permiso para acceder tipos de identificación",
                    "solution": "Comunicarse con el administrador y solicitar acceso a tipos de identificación",
                    "field": "permiso",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_403_FORBIDDEN,
            code="TIPITR_001",
        )


class TipoIdentificacionDuplicateError(TipoIdentificacionError):
    """Error de tipo de identificación duplicado."""

    def __init__(
        self, field="descripcion", message="Tipo de identificación ya existente"
    ):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "TIPITR_002",
                    "message": "Ya existe tipo de identificación",
                    "solution": "Verificar",
                    "field": field,
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TIPITR_002",
        )


class TipoIdentificacionRequiredFieldError(TipoIdentificacionError):
    """Error de campo requerido para tipo de identificación."""

    def __init__(self, field_name: str):
        message = "Falta(n) dato(s) requerido(s)"
        etiqueta_campo = _etiqueta_campo_tipo_identificacion(field_name)
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "TIPITR_004",
                    "message": "Se debe proporcionar un valor.",
                    "solution": (
                        f"Proporcione un valor válido para el campo {etiqueta_campo}"
                    ),
                    "field": field_name,
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TIPITR_004",
        )


class TipoIdentificacionCreateError(TipoIdentificacionError):
    """Error al crear tipo de identificación."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al crear tipos de identificación"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "TIPITR_005",
                    "message": mensaje
                    or "Error interno al crear tipo de identificación",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "tipo_identificacion",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TIPITR_005",
        )


class TipoIdentificacionUpdateError(TipoIdentificacionError):
    """Error al modificar tipo de identificación."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al modificar tipo de identificación"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "TIPITR_006",
                    "message": mensaje
                    or "Error interno al modificar tipo de identificación",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "tipo_identificacion",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TIPITR_006",
        )


class TipoIdentificacionValidationError(TipoIdentificacionError):
    """Error de validación para tipo de identificación."""

    def __init__(self, errors_dict):
        message = "Error de validación en tipo de identificación"
        normalized = _normalizar_errores_serializer_drf(errors_dict)
        if not normalized:
            normalized = [
                {
                    "code": "TIPITR_007",
                    "message": message,
                    "solution": "Verifique los datos ingresados",
                    "field": "tipo_identificacion",
                }
            ]
        detail = {"message": message, "errors": normalized}
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TIPITR_007",
        )


class TipoIdentificacionInUseError(TipoIdentificacionError):
    """Error de tipo de identificación en uso."""

    def __init__(
        self,
        message="Tipo de identificación tributaria está siendo usada, no se permite eliminar",
    ):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "TIPITR_005",
                    "message": "Tipo de identificación tributaria está siendo usada",
                    "solution": "Consultar los terceros. No pueden estar asociados a terceros para eliminarlos",
                    "field": "tipo_identificacion",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TIPITR_005",
        )


class TipoIdentificacionDeleteError(TipoIdentificacionError):
    """Error al eliminar tipo de identificación."""

    def __init__(self, mensaje: str = None, solucion: str = None):
        message = "Error al eliminar tipo de identificación"
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "TIPITR_009",
                    "message": mensaje
                    or "Error interno al eliminar tipo de identificación",
                    "solution": solucion or "Verifique los datos e intente nuevamente",
                    "field": "tipo_identificacion",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TIPITR_009",
        )


class TipoIdentificacionNotFoundError(TipoIdentificacionError):
    """Error de tipo de identificación no encontrado."""

    def __init__(self, message="No se halló tipo de identificación"):
        detail = {
            "message": message,
            "errors": [
                {
                    "code": "TIPITR_003",
                    "message": "No existe tipo de identificación",
                    "solution": "Verificar que el tipo de identificación no se haya eliminado. Recargar datos.",
                    "field": "tipo_identificacion",
                }
            ],
        }
        super().__init__(
            message=message,
            detail=detail,
            status_code=status.HTTP_404_NOT_FOUND,
            code="TIPITR_003",
        )
