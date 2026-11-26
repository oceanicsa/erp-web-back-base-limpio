"""
Mixins para el módulo de inventario
"""

from .permissions import ProductoEtiquetaPermissionMixin
from .search import SearchMixin

__all__ = ["ProductoEtiquetaPermissionMixin", "SearchMixin"]
