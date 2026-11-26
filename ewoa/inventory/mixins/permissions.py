"""
Mixins para manejo de permisos en el módulo de inventario
"""

from rest_framework.permissions import BasePermission, IsAuthenticated


class ProductoEtiquetaPermissionMixin:
    """
    Mixin para manejar permisos específicos de ProductoEtiqueta
    """

    def get_permissions(self):
        """
        Retorna permisos dinámicos según la acción
        """
        from rest_framework.permissions import AllowAny, IsAuthenticated

        # Para operaciones de lectura, permitir acceso libre
        if self.action in ["list", "retrieve", "search_display_name", "buscar"]:
            return [AllowAny()]

        # Para operaciones de escritura, requerir autenticación
        if self.action in ["create", "update", "destroy"]:
            return [IsAuthenticated()]

        # Por defecto, permitir acceso libre
        return [AllowAny()]

    def get_permission_required(self):
        """
        Retorna el permiso requerido para la acción actual
        """
        permission_map = {
            "create": "inventory.add_productoetiqueta",
            "read": "inventory.view_productoetiqueta",
            "update": "inventory.change_productoetiqueta",
            "delete": "inventory.delete_productoetiqueta",
        }

        action = getattr(self, "action", None)
        return permission_map.get(action)
