"""
Errores específicos para Datos Predeterminados de Productos
"""

from rest_framework import status


class DatosPredeterminadosError(Exception):
    """Error base para datos predeterminados de productos"""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Error interno del servidor"
    default_code = "datos_predeterminados_error"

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


class DatosPredeterminadosPermissionError(DatosPredeterminadosError):
    """Error de permisos para datos predeterminados"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a datos predeterminados de productos"
    default_code = "datos_predeterminados_permission"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = "No tiene permiso para acceder datos predeterminados productos"
        if code is None:
            code = "PRODATPRE_001"

        self.detail = {
            "message": "No tiene acceso a datos predeterminados de productos",
            "errors": [
                {
                    "code": code,
                    "message": detail,
                    "solution": "Comunicarse con el administrador y solicitar acceso a datos predeterminados",
                    "field": "permiso",
                }
            ],
        }
        super().__init__(detail=detail, code=code)


class DatosPredeterminadosValidationError(DatosPredeterminadosError):
    """Error de validación para datos predeterminados"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al modificar Datos predeterminados"
    default_code = "datos_predeterminados_validation"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            mensaje_final = mensaje or "Error en los datos predeterminados"
            solucion_final = solucion or "Verificar los datos e intente nuevamente"

            detail = {
                "message": "Error al modificar Datos predeterminados",
                "errors": [
                    {
                        "code": code or "PRODATPRE_002",
                        "message": mensaje_final,
                        "solution": solucion_final,
                        "field": campo or "campo",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DatosPredeterminadosNotFoundError(DatosPredeterminadosError):
    """Error cuando no se encuentra un tipo de inventario"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Tipo de inventario no encontrado"
    default_code = "datos_predeterminados_not_found"

    def __init__(self, tipo_inventario_id=None, detail=None, code=None):
        if detail is None:
            detail = f"Tipo de inventario con ID {tipo_inventario_id} no encontrado"
        if code is None:
            code = "PRODATPRE_003"

        self.detail = {
            "message": "Tipo de inventario no encontrado",
            "errors": [
                {
                    "code": code,
                    "message": detail,
                    "solution": "Verificar que el tipo de inventario exista y esté activo",
                    "field": "tipo_inventario",
                }
            ],
        }
        super().__init__(detail=detail, code=code)
