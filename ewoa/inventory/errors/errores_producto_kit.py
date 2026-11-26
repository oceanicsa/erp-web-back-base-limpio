"""
Errores específicos para KitComponente
"""

from rest_framework import status


class KitComponenteError(Exception):
    """Error base para KitComponente"""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Error interno del servidor"
    default_code = "kit_error"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = self.default_detail
        if code is None:
            code = self.default_code

        # Si detail ya es un diccionario (viene de una subclase), usarlo directamente
        if isinstance(detail, dict):
            errors = detail.get("errors")
            if isinstance(errors, dict):
                normalized = []
                for field, entries in errors.items():
                    if not isinstance(entries, list):
                        entries = [entries]
                    for entry in entries:
                        normalized.append(
                            {
                                "code": entry.get("code", code),
                                "message": entry.get("message", detail),
                                "solution": entry.get(
                                    "solution", "Contacte al administrador del sistema"
                                ),
                                "field": field,
                            }
                        )
                detail["errors"] = normalized
            elif isinstance(errors, list):
                for entry in errors:
                    if isinstance(entry, dict):
                        entry.setdefault("code", code)
                        entry.setdefault(
                            "solution", "Contacte al administrador del sistema"
                        )
                        entry.setdefault("field", "general")
            self.detail = detail
        else:
            self.detail = {
                "message": detail,
                "errors": [
                    {
                        "code": code,
                        "message": detail,
                        "solution": "Contacte al administrador del sistema",
                        "field": "general",
                    }
                ],
            }
        super().__init__(detail)


class KitComponentePermissionError(KitComponenteError):
    """Error de permisos para KitComponente"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para realizar esta acción"
    default_code = "kit_permission"

    def __init__(self, action=None, detail=None, code=None):
        if detail is None:
            detail = f"No tiene permiso para {action} kits"
        if code is None:
            code = "KIT_001"

        self.detail = {
            "message": "No tiene permiso",
            "errors": [
                {
                    "code": code,
                    "message": detail,
                    "solution": "Comunicarse con el administrador y solicitar permiso para gestionar kits",
                    "field": "permiso",
                }
            ],
        }
        super().__init__(detail=detail, code=code)


class KitComponenteValidationError(KitComponenteError):
    """Error de validación para KitComponente"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos no válidos"
    default_code = "kit_validation"

    def __init__(
        self, campo=None, dato=None, mensaje=None, solucion=None, detail=None, code=None
    ):
        if detail is None:
            if mensaje:
                detail = mensaje
            elif campo and dato:
                detail = f"Dato no válido: {dato}"
            else:
                detail = "Datos no válidos"

        if code is None:
            code = "KIT_006"

        self.detail = {
            "message": "Datos no válidos",
            "errors": [
                {
                    "code": code,
                    "message": detail,
                    "solution": solucion or "Verificar los datos e intente nuevamente",
                    "field": campo or "campo",
                }
            ],
        }
        super().__init__(detail=detail, code=code)


class KitComponenteAlreadyExistsError(KitComponenteError):
    """Error cuando el kit ya existe"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Kit ya existente"
    default_code = "kit_already_exists"

    def __init__(self, kit_id=None, detail=None, code=None):
        if detail is None:
            detail = f"Ya existe el kit {kit_id}"
        if code is None:
            code = "KIT_002"

        self.detail = {
            "message": "Kit ya existente",
            "errors": [
                {
                    "code": code,
                    "message": detail,
                    "solution": f"Buscar el kit {kit_id}",
                    "field": "kit",
                }
            ],
        }
        super().__init__(detail=detail, code=code)


class KitComponenteNotFoundError(KitComponenteError):
    """Error cuando el kit no existe"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Kit no encontrado"
    default_code = "kit_not_found"

    def __init__(self, kit_id=None, detail=None, code=None):
        if detail is None:
            detail = f"No existe el kit {kit_id}"
        if code is None:
            code = "KIT_003"

        self.detail = {
            "message": "Kit no encontrado",
            "errors": [
                {
                    "code": code,
                    "message": detail,
                    "solution": "Verificar que el kit no se haya eliminado. Recargar datos.",
                    "field": "kit",
                }
            ],
        }
        super().__init__(detail=detail, code=code)


class KitComponenteRequiredFieldError(KitComponenteError):
    """Error cuando faltan campos requeridos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "kit_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            detail = f"Dato es requerido: {campo}"
        if code is None:
            code = "KIT_004"

        self.detail = {
            "message": "Falta(n) dato(s) requerido(s)",
            "errors": [
                {
                    "code": code,
                    "message": detail,
                    "solution": "Registre valor para los datos requeridos",
                    "field": campo,
                }
            ],
        }
        super().__init__(detail=detail, code=code)


class KitComponenteForeignKeyError(KitComponenteError):
    """Error cuando una clave foránea no existe"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Referencia no válida"
    default_code = "kit_foreign_key"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            detail = f"Referencia no válida: {campo}"
        if code is None:
            code = "KIT_005"

        self.detail = {
            "message": "Referencia no válida",
            "errors": [
                {
                    "code": code,
                    "message": detail,
                    "solution": "Verificar que la referencia exista y esté activa",
                    "field": campo,
                }
            ],
        }
        super().__init__(detail=detail, code=code)


class KitComponenteInUseError(KitComponenteError):
    """Error cuando el kit está siendo usado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Componente está siendo usado, no se permite eliminar"
    default_code = "kit_in_use"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            mensaje_final = mensaje or "Esta siendo usado"
            solucion_final = solucion or "Eliminar los componentes para poder"

            detail = {
                "message": "Componente está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "KIT_005",
                        "message": mensaje_final,
                        "solution": solucion_final,
                        "field": "kit",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class KitComponenteCreateError(KitComponenteError):
    """Error al crear KitComponente"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear kit"
    default_code = "kit_create"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            mensaje_final = mensaje or "Error al crear kit"
            solucion_final = solucion or "Verificar los datos e intente nuevamente"

            detail = {
                "message": mensaje_final,
                "errors": [
                    {
                        "code": "KIT_007",
                        "message": mensaje_final,
                        "solution": solucion_final,
                        "field": "kit",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class KitComponenteUpdateError(KitComponenteError):
    """Error al actualizar KitComponente"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al actualizar kit"
    default_code = "kit_update"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            mensaje_final = mensaje or "Error al actualizar kit"
            solucion_final = solucion or "Verificar los datos e intente nuevamente"

            detail = {
                "message": mensaje_final,
                "errors": [
                    {
                        "code": "KIT_008",
                        "message": mensaje_final,
                        "solution": solucion_final,
                        "field": "kit",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class KitComponenteDeleteError(KitComponenteError):
    """Error al eliminar KitComponente"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar kit"
    default_code = "kit_delete"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            mensaje_final = mensaje or "Error al eliminar kit"
            solucion_final = (
                solucion or "Verificar que el kit no esté en uso e intente nuevamente"
            )

            detail = {
                "message": mensaje_final,
                "errors": [
                    {
                        "code": "KIT_009",
                        "message": mensaje_final,
                        "solution": solucion_final,
                        "field": "kit",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
