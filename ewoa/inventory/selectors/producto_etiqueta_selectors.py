"""
Selectors para ProductoEtiqueta - Consultas optimizadas de solo lectura
"""

from typing import TYPE_CHECKING, Dict, List, Optional

from ewoa.inventory.models.productos import ProductoEtiqueta

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class ProductoEtiquetaSelector:
    """Selector para consultas optimizadas de ProductoEtiqueta"""

    @staticmethod
    def get_etiquetas_list_optimized(
        search: Optional[str] = None,
    ) -> List[Dict[str, any]]:
        """
        Obtener lista de etiquetas optimizada para consultas de solo lectura

        Args:
            search: Término de búsqueda opcional

        Returns:
            Lista de diccionarios con id y etiqueta
        """
        # Optimización: usar values() para obtener solo los campos necesarios
        queryset = ProductoEtiqueta.objects.values("id", "etiqueta").order_by(
            "etiqueta"
        )

        if search:
            queryset = queryset.filter(etiqueta__icontains=search)

        # Optimización: convertir QuerySet a lista directamente
        return list(queryset)

    @staticmethod
    def get_etiqueta_by_id_optimized(etiqueta_id: int) -> Optional[Dict[str, any]]:
        """
        Obtener etiqueta por ID optimizada

        Args:
            etiqueta_id: ID de la etiqueta

        Returns:
            Diccionario con id y etiqueta o None si no existe
        """
        try:
            return ProductoEtiqueta.objects.values("id", "etiqueta").get(id=etiqueta_id)
        except ProductoEtiqueta.DoesNotExist:
            return None

    @staticmethod
    def get_etiquetas_count(search: Optional[str] = None) -> int:
        """
        Obtener conteo de etiquetas optimizado

        Args:
            search: Término de búsqueda opcional

        Returns:
            Número de etiquetas
        """
        queryset = ProductoEtiqueta.objects.all()

        if search:
            queryset = queryset.filter(etiqueta__icontains=search)

        return queryset.count()

    @staticmethod
    def exists_etiqueta_by_name(
        etiqueta: str, exclude_id: Optional[int] = None
    ) -> bool:
        """
        Verificar si existe etiqueta por nombre optimizada

        Args:
            etiqueta: Nombre de la etiqueta
            exclude_id: ID a excluir de la verificación

        Returns:
            True si existe, False en caso contrario
        """
        queryset = ProductoEtiqueta.objects.filter(etiqueta__iexact=etiqueta)

        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        return queryset.exists()

    @staticmethod
    def get_etiquetas_for_display(search: Optional[str] = None) -> List[Dict[str, any]]:
        """
        Obtener etiquetas optimizadas para display (value, display_name)

        Args:
            search: Término de búsqueda opcional

        Returns:
            Lista de diccionarios con value y display_name
        """
        queryset = ProductoEtiqueta.objects.values("id", "etiqueta").order_by(
            "etiqueta"
        )

        if search:
            queryset = queryset.filter(etiqueta__icontains=search)

        # Optimización: usar annotate para agregar campos calculados
        return [
            {"value": item["id"], "display_name": item["etiqueta"]} for item in queryset
        ]
