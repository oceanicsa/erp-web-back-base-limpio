"""
Helpers para el manejo de etiquetas de productos con ManyToMany
"""

from typing import Any, Dict, List

from django.db import transaction

from ewoa.inventory.errors.errores_producto import (
    ProductoCreateError,
    ProductoUpdateError,
    ProductoValidationError,
)
from ewoa.inventory.models.productos import Producto, ProductoEtiqueta


class ProductoEtiquetaHelpers:
    """Helper para manejar etiquetas de productos con ManyToMany"""

    @staticmethod
    def validate_etiquetas(etiquetas_data: List[Any]) -> None:
        """Validar etiquetas si están presentes (acepta IDs, texto, o objetos con id/descripcion)"""
        if not etiquetas_data:
            return

        if not isinstance(etiquetas_data, list):
            raise ProductoValidationError(
                mensaje="Las etiquetas deben ser una lista",
                solucion="Proporcione un array de etiquetas válido",
            )

        for i, etiqueta in enumerate(etiquetas_data):
            # Validar que sea ID (entero), texto, o objeto con id/descripcion
            if isinstance(etiqueta, int):
                # Es un ID, validar que sea positivo
                if etiqueta <= 0:
                    raise ProductoValidationError(
                        mensaje=f"El ID de etiqueta en posición {i} debe ser mayor a cero",
                        solucion="Proporcione un ID de etiqueta válido",
                    )
            elif isinstance(etiqueta, str):
                # Es texto, validar que no esté vacío
                if not etiqueta or not etiqueta.strip():
                    raise ProductoValidationError(
                        mensaje=f"La etiqueta en posición {i} no puede estar vacía",
                        solucion="Proporcione una etiqueta válida no vacía",
                    )
            elif isinstance(etiqueta, dict):
                # Es un objeto, validar estructura
                if "id" not in etiqueta or "descripcion" not in etiqueta:
                    raise ProductoValidationError(
                        mensaje=f"La etiqueta en posición {i} debe tener 'id' y 'descripcion'",
                        solucion="Proporcione un objeto con id y descripcion válidos",
                    )
                if not etiqueta["descripcion"] or not etiqueta["descripcion"].strip():
                    raise ProductoValidationError(
                        mensaje=f"La descripción de etiqueta en posición {i} no puede estar vacía",
                        solucion="Proporcione una descripción válida",
                    )
            else:
                raise ProductoValidationError(
                    mensaje=f"La etiqueta en posición {i} debe ser un ID (número), texto, o objeto con id/descripcion",
                    solucion="Proporcione un ID de etiqueta existente, texto, o objeto con id/descripcion",
                )

    @staticmethod
    def validate_etiquetas_removidas(etiquetas_data: List[int]) -> None:
        """Validar etiquetas a remover (solo acepta IDs)"""
        if not etiquetas_data:
            return

        if not isinstance(etiquetas_data, list):
            raise ProductoValidationError(
                mensaje="Las etiquetas a remover deben ser una lista",
                solucion="Proporcione un array de IDs de etiquetas válido",
            )

        for i, etiqueta_id in enumerate(etiquetas_data):
            if not isinstance(etiqueta_id, int):
                raise ProductoValidationError(
                    mensaje=f"La etiqueta a remover en posición {i} debe ser un ID (número)",
                    solucion="Proporcione un ID de etiqueta existente",
                )

            if etiqueta_id <= 0:
                raise ProductoValidationError(
                    mensaje=f"El ID de etiqueta a remover en posición {i} debe ser mayor a cero",
                    solucion="Proporcione un ID de etiqueta válido",
                )

    @staticmethod
    def _get_etiqueta_by_id(etiqueta_id: int) -> ProductoEtiqueta:
        """Obtener una etiqueta existente por ID"""
        try:
            etiqueta = ProductoEtiqueta.objects.get(id=etiqueta_id)
            return etiqueta
        except ProductoEtiqueta.DoesNotExist:
            raise ProductoCreateError(
                mensaje=f"No existe una etiqueta con ID {etiqueta_id}",
                solucion="Verifique que el ID de la etiqueta sea correcto",
            )
        except Exception as e:
            raise ProductoCreateError(
                mensaje=f"Error al obtener etiqueta con ID {etiqueta_id}: {str(e)}",
                solucion="Verifique el ID de la etiqueta e intente nuevamente",
            )

    @staticmethod
    def _get_or_create_etiqueta(nombre_etiqueta: str) -> ProductoEtiqueta:
        """Obtener o crear una etiqueta por nombre (siempre en mayúsculas)"""
        etiqueta_limpia = nombre_etiqueta.strip().upper()

        try:
            etiqueta, created = ProductoEtiqueta.objects.get_or_create(
                etiqueta=etiqueta_limpia
            )
            return etiqueta
        except Exception as e:
            raise ProductoCreateError(
                mensaje=f"Error al crear/obtener etiqueta '{etiqueta_limpia}': {str(e)}",
                solucion="Verifique el nombre de la etiqueta e intente nuevamente",
            )

    @staticmethod
    @transaction.atomic
    def create_etiquetas(producto: Producto, etiquetas_data: List[Any]) -> None:
        """Crear/obtener etiquetas y asociarlas a un producto (acepta IDs, texto, o objetos con id/descripcion)"""
        if not etiquetas_data:
            return

        ProductoEtiquetaHelpers.validate_etiquetas(etiquetas_data)

        etiquetas_objetos = []
        for etiqueta_item in etiquetas_data:
            if isinstance(etiqueta_item, int):
                # Es un ID, obtener la etiqueta existente
                etiqueta_obj = ProductoEtiquetaHelpers._get_etiqueta_by_id(
                    etiqueta_item
                )
            elif isinstance(etiqueta_item, str):
                # Es texto, crear o obtener la etiqueta
                etiqueta_obj = ProductoEtiquetaHelpers._get_or_create_etiqueta(
                    etiqueta_item
                )
            elif isinstance(etiqueta_item, dict):
                # Es un objeto con id y descripcion
                etiqueta_id = etiqueta_item.get("id")
                etiqueta_descripcion = etiqueta_item.get("descripcion")

                # Si el ID es temporal (empieza con "temp_"), crear nueva etiqueta
                if isinstance(etiqueta_id, str) and etiqueta_id.startswith("temp_"):
                    etiqueta_obj = ProductoEtiquetaHelpers._get_or_create_etiqueta(
                        etiqueta_descripcion
                    )
                else:
                    # Es un ID numérico, obtener la etiqueta existente
                    try:
                        etiqueta_id_int = int(etiqueta_id)
                        etiqueta_obj = ProductoEtiquetaHelpers._get_etiqueta_by_id(
                            etiqueta_id_int
                        )
                    except (ValueError, TypeError):
                        # Si no se puede convertir a int, crear nueva etiqueta
                        etiqueta_obj = ProductoEtiquetaHelpers._get_or_create_etiqueta(
                            etiqueta_descripcion
                        )
            else:
                # Fallback: tratar como texto
                etiqueta_obj = ProductoEtiquetaHelpers._get_or_create_etiqueta(
                    str(etiqueta_item)
                )

            etiquetas_objetos.append(etiqueta_obj)

        # Asociar etiquetas al producto
        producto.etiquetas.add(*etiquetas_objetos)

    @staticmethod
    @transaction.atomic
    def update_etiquetas(
        producto: Producto,
        etiquetas_nuevas: List[Any] = None,
        etiquetas_removidas: List[int] = None,
    ) -> None:
        """Actualizar etiquetas de un producto (nuevas: IDs o texto, removidas: solo IDs)"""

        # Agregar nuevas etiquetas
        if etiquetas_nuevas:
            ProductoEtiquetaHelpers.create_etiquetas(producto, etiquetas_nuevas)

        # Remover etiquetas especificadas (solo IDs)
        if etiquetas_removidas:
            ProductoEtiquetaHelpers.validate_etiquetas_removidas(etiquetas_removidas)

            etiquetas_a_remover = []
            for etiqueta_id in etiquetas_removidas:
                # Solo IDs, obtener la etiqueta existente
                etiqueta_obj = ProductoEtiquetaHelpers._get_etiqueta_by_id(etiqueta_id)
                etiquetas_a_remover.append(etiqueta_obj)

            # Desasociar del producto
            if etiquetas_a_remover:
                producto.etiquetas.remove(*etiquetas_a_remover)

    @staticmethod
    def get_etiquetas_list(producto: Producto) -> List[str]:
        """Obtener lista de nombres de etiquetas de un producto"""
        return list(
            producto.etiquetas.values_list("etiqueta", flat=True).order_by("etiqueta")
        )

    @staticmethod
    def prepare_response_with_etiquetas(producto: Producto) -> Dict[str, Any]:
        """Preparar respuesta con etiquetas (solo nombres)"""
        etiquetas = ProductoEtiquetaHelpers.get_etiquetas_list(producto)
        return {"etiquetas": etiquetas}

    @staticmethod
    @transaction.atomic
    def delete_etiquetas(producto: Producto) -> None:
        """Eliminar todas las etiquetas de un producto (desasociar)"""
        producto.etiquetas.clear()

    @staticmethod
    def filter_by_etiquetas(queryset, etiquetas_filtro: List[str]):
        """Filtrar queryset por etiquetas (siempre en mayúsculas)"""
        if not etiquetas_filtro:
            return queryset

        # Convertir etiquetas de filtro a mayúsculas
        etiquetas_filtro_upper = [
            etiqueta.strip().upper() for etiqueta in etiquetas_filtro
        ]

        return queryset.filter(
            etiquetas__etiqueta__in=etiquetas_filtro_upper
        ).distinct()
