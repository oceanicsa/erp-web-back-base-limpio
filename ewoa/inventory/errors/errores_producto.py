"""
Errores personalizados para el módulo de productos
"""

import re

from rest_framework import status
from rest_framework.exceptions import APIException


class ProductoError(APIException):
    """Clase base para errores de productos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en producto"
    default_code = "producto_error"
    error_code = "PRO_000"

    def __init__(self, detail=None, code=None, campo=None, mensaje=None, solucion=None):
        if detail is None:
            detail = self._build_detail(campo, mensaje, solucion)
        super().__init__(detail=detail, code=code)

    def _build_detail(
        self, campo: str = None, mensaje: str = None, solucion: str = None
    ) -> dict:
        """Método común para construir detalles de error"""
        campo_final = campo or "campo"
        mensaje_final = mensaje or self.default_detail
        solucion_final = solucion or "Verificar los datos proporcionados"

        return {
            "message": self.default_detail,
            "errors": [
                {
                    "code": self.error_code,
                    "message": mensaje_final,
                    "solution": solucion_final,
                    "field": campo_final,
                }
            ],
        }


class ProductoPermissionError(ProductoError):
    """Error de permisos para productos"""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene acceso a productos"
    default_code = "producto_permission"
    error_code = "PRO_001"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        mensaje_final = mensaje or "No tiene permiso para acceder productos"
        solucion_final = (
            solucion
            or "Comunicarse con el administrador y solicitar acceso a productos"
        )
        super().__init__(
            detail=detail,
            code=code,
            campo="permiso",
            mensaje=mensaje_final,
            solucion=solucion_final,
        )


class ProductoAlreadyExistsError(ProductoError):
    """Error cuando el producto ya existe"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Producto ya existente"
    default_code = "producto_already_exists"
    error_code = "PRO_002"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        campo_final = campo or "codigo"
        mensaje_final = mensaje or "Ya existe producto"
        solucion_final = solucion or "Verificar"
        super().__init__(
            detail=detail,
            code=code,
            campo=campo_final,
            mensaje=mensaje_final,
            solucion=solucion_final,
        )


class ProductoNotFoundError(ProductoError):
    """Error cuando el producto no existe"""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Producto no encontrado"
    default_code = "producto_not_found"
    error_code = "PRO_003"

    def __init__(
        self, producto_id=None, mensaje=None, solucion=None, detail=None, code=None
    ):
        mensaje_final = mensaje or (
            f"Producto con ID {producto_id} no existe"
            if producto_id
            else "Producto no encontrado"
        )
        solucion_final = (
            solucion
            or "Verificar que el producto no se haya eliminado. Recargar datos."
        )
        super().__init__(
            detail=detail,
            code=code,
            campo="recurso",
            mensaje=mensaje_final,
            solucion=solucion_final,
        )


class ProductoRequiredFieldError(ProductoError):
    """Error cuando faltan campos requeridos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "producto_required_field"
    error_code = "PRO_004"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        campo_final = campo or "campo"
        mensaje_final = mensaje or "Se debe proporcionar un valor."
        solucion_final = (
            solucion or f"Proporcione un valor válido para el campo {campo_final}"
        )
        super().__init__(
            detail=detail,
            code=code,
            campo=campo_final,
            mensaje=mensaje_final,
            solucion=solucion_final,
        )


class ProductoValidationError(ProductoError):
    """Error de validación de datos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos no válidos"
    default_code = "producto_validation"
    error_code = "PRO_005"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        campo_final = campo or "campo"
        mensaje_final = mensaje or "Datos no válidos"
        solucion_final = solucion or "Verificar los datos proporcionados"
        super().__init__(
            detail=detail,
            code=code,
            campo=campo_final,
            mensaje=mensaje_final,
            solucion=solucion_final,
        )


class ProductoForeignKeyError(ProductoError):
    """Error cuando una llave foránea no existe"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Referencia no válida"
    default_code = "producto_foreign_key"
    error_code = "PRO_006"

    def __init__(self, campo=None, mensaje=None, solucion=None, detail=None, code=None):
        campo_final = campo or "campo"
        mensaje_final = mensaje or "Referencia no válida"
        solucion_final = solucion or f"Verificar que el {campo_final} existe"
        super().__init__(
            detail=detail,
            code=code,
            campo=campo_final,
            mensaje=mensaje_final,
            solucion=solucion_final,
        )


class ProductoCreateError(ProductoError):
    """Error al crear producto"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear producto"
    default_code = "producto_create"
    error_code = "PRO_007"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        mensaje_final = mensaje or "Error al crear producto"
        solucion_final = solucion or "Verifique los datos e intente nuevamente"
        super().__init__(
            detail=detail,
            code=code,
            campo="creacion",
            mensaje=mensaje_final,
            solucion=solucion_final,
        )


class ProductoUpdateError(ProductoError):
    """Error al actualizar producto"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al actualizar producto"
    default_code = "producto_update"
    error_code = "PRO_008"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        mensaje_final = mensaje or "Error al modificar producto"
        solucion_final = solucion or "Verifique los datos e intente nuevamente"
        super().__init__(
            detail=detail,
            code=code,
            campo="campo/dato/elemento",
            mensaje=mensaje_final,
            solucion=solucion_final,
        )


class ProductoDeleteError(ProductoError):
    """Error al eliminar producto"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al eliminar producto"
    default_code = "producto_delete"
    error_code = "PRO_009"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            mensaje_final = mensaje or "Error interno al eliminar el producto"
            solucion_final = (
                solucion
                if solucion is not None
                else "Verifique que el producto no esté en uso e intente nuevamente"
            )
            error_detail = {
                "code": "PRO_009",
                "message": mensaje_final,
                "solution": solucion_final,
                "field": "producto",
            }
            detail = {
                "message": "Error al eliminar producto",
                "errors": [error_detail],
            }
        super().__init__(detail=detail, code=code)


class ProductoInUseError(ProductoError):
    """Error cuando el producto está siendo usado"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Producto está siendo usado"
    default_code = "producto_in_use"
    error_code = "PRO_012"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        mensaje_final = mensaje or "Producto está siendo usado"
        solucion_final = (
            solucion
            or "Consultar los documentos. No pueden estar asociados a documentos para eliminarlos"
        )
        detail_override = detail or {
            "message": "Producto está siendo usado, no se permite eliminar",
            "errors": [
                {
                    "code": self.error_code,
                    "message": mensaje_final,
                    "solution": solucion_final,
                    "field": "producto",
                }
            ],
        }
        super().__init__(detail=detail_override, code=code)


class ProductoPrecioValidationError(ProductoError):
    """Error de validación específico para precios de productos"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación de precios"
    default_code = "producto_precio_validation"
    error_code = "PRO_010"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        mensaje_final = mensaje or "Error en los datos de precios"
        solucion_final = (
            solucion or "Verifique los datos de precios e intente nuevamente"
        )
        detail_override = detail or {
            "message": mensaje_final or "Error de validación de precios",
            "errors": [
                {
                    "code": self.error_code,
                    "message": mensaje_final,
                    "solution": solucion_final,
                    "field": "precios",
                }
            ],
        }
        super().__init__(detail=detail_override, code=code)


class ProductoSerializerValidationError(ProductoError):
    """Error de validación específico para errores del serializer"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación de datos"
    default_code = "producto_serializer_validation"

    def __init__(
        self,
        serializer_errors=None,
        mensaje=None,
        solucion=None,
        detail=None,
        code=None,
    ):
        if detail is None:
            # Procesar errores del serializer para hacerlos más amigables
            errors_list = []

            if serializer_errors:
                for field, field_errors in serializer_errors.items():
                    # Mapear nombres de campos técnicos a nombres amigables
                    field_mapping = {
                        "codigo": "Código",
                        "descripcion": "Descripción",
                        "unidad_medida": "Unidad de Medida",
                        "grupo": "Grupo",
                        "subgrupo": "Subgrupo",
                        "tipo_inventario": "Tipo de contabilización",
                        "tarifa_iva": "Tarifa de IVA",
                        "tarifa_inc": "Tarifa de INC",
                        "tarifa_ibua": "Tarifa de IBUA",
                        "activo": "Activo",
                        "maneja_existencias": "Maneja Existencias",
                        "usar_en_facturacion": "Usar en Facturación",
                        "referencia": "Referencia",
                        "fecha_creacion": "Fecha de Creación",
                        "costo_ultimo": "Costo Último",
                        "contenido_mililitros": "Contenido en Mililitros",
                        "icui_aplica": "ICUI Aplica",
                        "aiu_componente": "AIU Componente",
                        "aiu_suma": "AIU Suma",
                        "es_kit": "Es Kit",
                        "foto": "Foto",
                    }

                    field_name = field_mapping.get(field, field.title())

                    # Procesar cada error del campo
                    for error in field_errors:
                        error_message = str(error)

                        # Convertir mensajes técnicos a mensajes amigables
                        if "slug" in error_message.lower():
                            if "invalid" in error_message.lower():
                                friendly_message = f"El campo {field_name} contiene caracteres no válidos. Solo se permiten letras, números, guiones y guiones bajos."
                                solution = f"Modifique el campo {field_name} para que contenga solo letras, números, guiones (-) y guiones bajos (_)."
                            else:
                                friendly_message = (
                                    f"El campo {field_name} no tiene un formato válido."
                                )
                                solution = (
                                    f"Verifique el formato del campo {field_name}."
                                )
                        elif "required" in error_message.lower():
                            friendly_message = f"El campo {field_name} es obligatorio."
                            solution = (
                                f"Proporcione un valor para el campo {field_name}."
                            )
                        elif "unique" in error_message.lower():
                            friendly_message = f"Ya existe un producto con este valor en el campo {field_name}."
                            solution = f"Utilice un valor diferente para el campo {field_name}."
                        elif (
                            "max_length" in error_message.lower()
                            or "no tenga más" in error_message.lower()
                            or "caracteres" in error_message.lower()
                        ):
                            # Mensaje especial para el campo foto con conversión a MB
                            if field == "foto":
                                # Extraer el número de caracteres del mensaje
                                # Buscar patrones: "3145728 caracteres", "no tenga más de 3145728", etc.
                                max_chars_match = re.search(r"(\d{6,})", error_message)
                                if max_chars_match:
                                    max_chars = int(max_chars_match.group(1))
                                    # Convertir caracteres base64 a MB
                                    # 1 MB = 1,048,576 bytes, pero base64 es texto (1 carácter = 1 byte aprox)
                                    max_size_mb = max_chars / (1024 * 1024)
                                    friendly_message = (
                                        f"Error en el campo {field_name}: "
                                        f"Asegúrese de que la imagen no tenga más de {max_size_mb:.0f}MB de tamaño."
                                    )
                                else:
                                    # Si no se puede extraer, usar mensaje genérico pero específico para imagen
                                    friendly_message = f"Error en el campo {field_name}: La imagen es demasiado grande."
                                solution = f"Verifique el campo {field_name}."
                            else:
                                friendly_message = (
                                    f"El campo {field_name} es demasiado largo."
                                )
                                solution = (
                                    f"Reduzca la longitud del campo {field_name}."
                                )
                        elif "min_length" in error_message.lower():
                            friendly_message = (
                                f"El campo {field_name} es demasiado corto."
                            )
                            solution = f"Aumente la longitud del campo {field_name}."
                        elif "invalid" in error_message.lower():
                            friendly_message = (
                                f"El campo {field_name} tiene un formato inválido."
                            )
                            solution = f"Verifique el formato del campo {field_name}."
                        else:
                            friendly_message = (
                                f"Error en el campo {field_name}: {error_message}"
                            )
                            solution = f"Verifique el campo {field_name}."

                        errors_list.append(
                            {
                                "code": "PRO_011",
                                "message": friendly_message,
                                "solution": solution,
                                "field": field,
                            }
                        )

            detail = {
                "message": mensaje or "Error de validación en producto",
                "errors": errors_list
                or [
                    {
                        "code": "PRO_011",
                        "message": "Error de validación en producto",
                        "solution": "Verifique los datos proporcionados",
                        "field": "producto",
                    }
                ],
            }

        super().__init__(detail=detail, code=code)
