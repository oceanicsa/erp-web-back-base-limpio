"""
Servicios auxiliares para el manejo de códigos de barras de productos (usados por ProductoService)
"""

from typing import Any, Dict, List

from django.db import transaction

from ewoa.inventory.errors.errores_producto import (
    ProductoCreateError,
    ProductoUpdateError,
    ProductoValidationError,
)
from ewoa.inventory.models.productos import Producto, ProductoCodigoBarra


class ProductoCodigoBarraHelpers:
    """Servicio auxiliar para manejo de códigos de barras de productos"""

    @staticmethod
    def validate_codigos_barra(
        codigos_barra_data: List[str], exclude_producto_id: int = None
    ) -> None:
        """Validar códigos de barras si están presentes"""
        if not codigos_barra_data:
            return

        if not isinstance(codigos_barra_data, list):
            raise ProductoValidationError(
                mensaje="Los códigos de barras deben ser una lista",
                solucion="Proporcione un array de códigos de barras válido",
            )

        # Validar duplicados dentro del mismo request
        codigos_limpios = []
        for codigo_barra_str in codigos_barra_data:
            if isinstance(codigo_barra_str, str):
                codigo_limpio = str(codigo_barra_str).strip()
                if codigo_limpio:
                    codigos_limpios.append(codigo_limpio)

        if len(codigos_limpios) != len(set(codigos_limpios)):
            # Hay duplicados
            duplicados = [
                codigo
                for codigo in codigos_limpios
                if codigos_limpios.count(codigo) > 1
            ]
            codigo_duplicado = duplicados[0] if duplicados else ""
            raise ProductoValidationError(
                mensaje=f"El código de barras '{codigo_duplicado}' está duplicado",
                solucion="Proporcione códigos de barras únicos sin duplicados",
            )

        # Validar formato y limpiar códigos de barras
        codigos_limpios_validos = []
        for i, codigo_barra_str in enumerate(codigos_barra_data):
            if not isinstance(codigo_barra_str, str):
                raise ProductoValidationError(
                    mensaje=f"El código de barras en posición {i} debe ser un string",
                    solucion="Cada código de barras debe ser un string",
                )

            # Validar que codigo_barra no esté vacío
            codigo_barra_clean = str(codigo_barra_str).strip()
            if not codigo_barra_clean:
                raise ProductoValidationError(
                    mensaje=f"El código de barras en posición {i} no puede estar vacío",
                    solucion="Proporcione un código de barras válido no vacío",
                )

            # Validar longitud máxima
            if len(codigo_barra_clean) > 200:
                raise ProductoValidationError(
                    mensaje=f"El código de barras en posición {i} no puede tener más de 200 caracteres",
                    solucion="Proporcione un código de barras válido con máximo 200 caracteres",
                )

            codigos_limpios_validos.append(codigo_barra_clean)

        # Validar unicidad en una sola consulta (optimización)
        if codigos_limpios_validos:
            query = ProductoCodigoBarra.objects.filter(
                codigo_barra__in=codigos_limpios_validos
            )
            if exclude_producto_id:
                query = query.exclude(producto_id=exclude_producto_id)

            # Obtener códigos duplicados
            codigos_duplicados = list(query.values_list("codigo_barra", flat=True))

            if codigos_duplicados:
                codigo_duplicado = codigos_duplicados[0]
                raise ProductoValidationError(
                    mensaje=f"El código de barras '{codigo_duplicado}' ya existe en el sistema",
                    solucion="Proporcione un código de barras único",
                )

    @staticmethod
    def create_codigos_barra(producto: Producto, codigos_barra_data: List[str]) -> None:
        """Crear códigos de barras relacionados al producto"""
        if not codigos_barra_data:
            return

        try:
            for codigo_barra_str in codigos_barra_data:
                codigo_barra_clean = str(codigo_barra_str).strip()

                ProductoCodigoBarra.objects.create(
                    producto=producto,
                    codigo_barra=codigo_barra_clean,
                )
        except Exception as e:
            raise ProductoCreateError(
                mensaje=f"Error al crear códigos de barras: {str(e)}",
                solucion="Verificar los datos de códigos de barras e intente nuevamente",
            )

    @staticmethod
    def validate_codigos_barra_removidos(codigos_barra_data: List[int]) -> None:
        """Validar códigos de barras a remover (solo acepta IDs)"""
        if not codigos_barra_data:
            return

        if not isinstance(codigos_barra_data, list):
            raise ProductoValidationError(
                mensaje="Los códigos de barras removidos deben ser una lista",
                solucion="Proporcione un array de IDs de códigos de barras válido",
            )

        for i, codigo_barra_id in enumerate(codigos_barra_data):
            # Convertir a int si viene como string
            try:
                codigo_barra_id_int = int(codigo_barra_id)
            except (ValueError, TypeError):
                raise ProductoValidationError(
                    mensaje=f"El código de barras removido en posición {i} debe ser un ID (número)",
                    solucion="Proporcione un ID de código de barras válido",
                )

            if codigo_barra_id_int <= 0:
                raise ProductoValidationError(
                    mensaje=f"El ID de código de barras removido en posición {i} debe ser mayor a cero",
                    solucion="Proporcione un ID de código de barras válido",
                )

    @staticmethod
    def _get_codigo_barra_by_id(
        codigo_barra_id: int, producto: Producto
    ) -> ProductoCodigoBarra:
        """Obtener un código de barras existente por ID que pertenezca al producto"""
        try:
            codigo_barra = ProductoCodigoBarra.objects.get(
                id=codigo_barra_id, producto=producto
            )
            return codigo_barra
        except ProductoCodigoBarra.DoesNotExist:
            raise ProductoUpdateError(
                mensaje=f"No existe un código de barras con ID {codigo_barra_id} para este producto",
                solucion="Verifique que el ID del código de barras sea correcto y pertenezca al producto",
            )
        except Exception as e:
            raise ProductoUpdateError(
                mensaje=f"Error al obtener código de barras con ID {codigo_barra_id}: {str(e)}",
                solucion="Verifique el ID del código de barras e intente nuevamente",
            )

    @staticmethod
    @transaction.atomic
    def update_codigos_barra(
        producto: Producto,
        codigos_barra_adicionados: List[str] = None,
        codigos_barra_removidos: List[int] = None,
    ) -> None:
        """Actualizar códigos de barras de un producto (adicionados: strings, removidos: IDs)"""
        try:
            # Agregar nuevos códigos de barras
            if codigos_barra_adicionados:
                for codigo_barra_str in codigos_barra_adicionados:
                    codigo_barra_clean = str(codigo_barra_str).strip()
                    ProductoCodigoBarra.objects.create(
                        producto=producto,
                        codigo_barra=codigo_barra_clean,
                    )

            # Remover códigos de barras especificados (solo IDs)
            if codigos_barra_removidos:
                ProductoCodigoBarraHelpers.validate_codigos_barra_removidos(
                    codigos_barra_removidos
                )

                codigos_barra_a_remover = []
                for codigo_barra_id in codigos_barra_removidos:
                    # Convertir a int si viene como string
                    codigo_barra_id_int = int(codigo_barra_id)
                    codigo_barra_obj = (
                        ProductoCodigoBarraHelpers._get_codigo_barra_by_id(
                            codigo_barra_id_int, producto
                        )
                    )
                    codigos_barra_a_remover.append(codigo_barra_obj)

                # Eliminar los códigos de barras
                if codigos_barra_a_remover:
                    for codigo_barra_obj in codigos_barra_a_remover:
                        codigo_barra_obj.delete()
        except Exception as e:
            raise ProductoUpdateError(
                mensaje=f"Error al actualizar códigos de barras: {str(e)}",
                solucion="Verificar los datos de códigos de barras e intente nuevamente",
            )

    @staticmethod
    def get_codigos_barra(producto: Producto) -> List[Dict[str, Any]]:
        """Obtener códigos de barras del producto (usa prefetch si está disponible)."""
        prefetched = getattr(producto, "_prefetched_objects_cache", None)
        if prefetched is not None and "producto_codigo_barra" in prefetched:
            codigos_barra = sorted(
                list(producto.producto_codigo_barra.all()),
                key=lambda c: c.codigo_barra,
            )
        else:
            codigos_barra = list(
                ProductoCodigoBarra.objects.filter(producto=producto).order_by(
                    "codigo_barra"
                )
            )
        return [
            {
                "id": codigo_barra.id,
                "codigo_barra": codigo_barra.codigo_barra,
            }
            for codigo_barra in codigos_barra
        ]

    @staticmethod
    def prepare_response_with_codigos_barra(producto: Producto) -> Dict[str, Any]:
        """Preparar respuesta con códigos de barras"""
        codigos_barra = ProductoCodigoBarra.objects.filter(
            producto=producto
        ).values_list("codigo_barra", flat=True)
        return {"codigos_barra_adicionados": list(codigos_barra)}

    @staticmethod
    def get_codigo_barra_info(codigo_barra_str: str) -> Dict[str, Any]:
        """Obtener información de un código de barras por su valor"""
        codigo_barra_clean = str(codigo_barra_str).strip()

        try:
            codigo_barra_obj = ProductoCodigoBarra.objects.select_related(
                "producto"
            ).get(codigo_barra=codigo_barra_clean)
            return {
                "asociado": True,
                "id": codigo_barra_obj.id,
                "codigo_de_barra": codigo_barra_obj.codigo_barra,
                "producto": codigo_barra_obj.producto.id,
                "producto_desc": codigo_barra_obj.producto.descripcion,
            }
        except ProductoCodigoBarra.DoesNotExist:
            return {
                "asociado": False,
                "id": 0,
                "codigo_de_barra": codigo_barra_clean,
                "producto": None,
                "producto_desc": "",
            }
