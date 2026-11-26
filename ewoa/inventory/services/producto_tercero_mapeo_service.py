"""Servicio de mapeo producto ↔ código de proveedor."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Optional

from django.db import IntegrityError

from ewoa.common.models.tercero import Tercero
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.models.producto_tercero_mapeo import ProductoTerceroMapeo
from ewoa.inventory.models.productos import Producto

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class ProductoTerceroMapeoError(Exception):
    """Error de negocio al guardar/consultar mapeos."""

    def __init__(self, mensaje: str, solucion: str = "", status_code: int = 400):
        self.detail = {"mensaje": mensaje, "solucion": solucion}
        self.status_code = status_code
        super().__init__(mensaje)


class ProductoTerceroMapeoService:
    @staticmethod
    def _serializar(mapeo: ProductoTerceroMapeo) -> Dict[str, Any]:
        producto = mapeo.producto
        return {
            "id": mapeo.id,
            "tercero_id": mapeo.tercero_id,
            "codigo_producto_proveedor": mapeo.codigo_producto_proveedor,
            "producto_id": mapeo.producto_id,
            "producto_codigo": producto.codigo if producto else None,
            "producto_descripcion": producto.descripcion if producto else None,
            "activo": mapeo.activo,
            "created_at": mapeo.created_at.isoformat() if mapeo.created_at else None,
            "updated_at": mapeo.updated_at.isoformat() if mapeo.updated_at else None,
        }

    @staticmethod
    def _respuesta_guardado(
        mapeo: ProductoTerceroMapeo, message: str
    ) -> Dict[str, Any]:
        return {
            "message": message,
            "data": ProductoTerceroMapeoService._serializar(mapeo),
        }

    @staticmethod
    def _normalizar_codigo(codigo_producto_proveedor: str) -> str:
        codigo = (codigo_producto_proveedor or "").strip()
        if not codigo:
            raise ProductoTerceroMapeoError(
                mensaje="El código del producto del proveedor es obligatorio.",
                solucion="Indique el código que aparece en el XML del proveedor.",
            )
        return codigo

    @staticmethod
    def _obtener_tercero_proveedor(tercero_id: int) -> Tercero:
        try:
            tercero = Tercero.objects.get(pk=tercero_id)
        except Tercero.DoesNotExist as exc:
            raise ProductoTerceroMapeoError(
                mensaje=f"No existe el tercero con id {tercero_id}.",
                solucion="Seleccione un proveedor válido.",
            ) from exc

        if not tercero.activo:
            raise ProductoTerceroMapeoError(
                mensaje=(
                    f"El tercero '{tercero.identificacion}' está inactivo "
                    "y no se puede mapear."
                ),
                solucion="Active el proveedor o elija otro tercero activo.",
            )
        if not tercero.es_proveedor:
            raise ProductoTerceroMapeoError(
                mensaje=(
                    f"El tercero '{tercero.identificacion}' no está marcado "
                    "como proveedor."
                ),
                solucion="Marque el tercero como proveedor antes de crear el mapeo.",
            )
        return tercero

    @staticmethod
    def _obtener_producto_activo(producto_id: int) -> Producto:
        try:
            producto = Producto.objects.get(pk=producto_id)
        except Producto.DoesNotExist as exc:
            raise ProductoTerceroMapeoError(
                mensaje=f"No existe el producto con id {producto_id}.",
                solucion="Seleccione un producto del ERP.",
            ) from exc

        if not producto.activo:
            raise ProductoTerceroMapeoError(
                mensaje=(
                    f"El producto '{producto.codigo}' está inactivo y no se puede mapear."
                ),
                solucion="Active el producto o elija otro producto activo.",
            )
        return producto

    @staticmethod
    def _manejar_integrity_error(exc: IntegrityError) -> None:
        cause = str(getattr(exc, "__cause__", "") or exc)
        if (
            "uq_inu_prod_tercero_mapeo_tercero_codigo" in cause
            or "unique" in cause.lower()
        ):
            raise ProductoTerceroMapeoError(
                mensaje="No se pudo guardar el mapeo (conflicto de unicidad).",
                solucion="Verifique que no exista otro mapeo con el mismo código.",
            ) from exc
        raise ProductoTerceroMapeoError(
            mensaje="No se pudo guardar el mapeo por restricción de base de datos.",
            solucion="Verifique tercero, producto y código e intente de nuevo.",
        ) from exc

    @staticmethod
    @atomic_tenant
    def crear_mapeo(
        user: "AbstractUser",
        *,
        tercero_id: int,
        codigo_producto_proveedor: str,
        producto_id: int,
        activo: bool = True,
    ) -> Dict[str, Any]:
        """Alta estricta vía API CRUD (no upsert)."""
        del user
        codigo = ProductoTerceroMapeoService._normalizar_codigo(
            codigo_producto_proveedor
        )
        tercero = ProductoTerceroMapeoService._obtener_tercero_proveedor(tercero_id)
        producto = ProductoTerceroMapeoService._obtener_producto_activo(producto_id)

        if ProductoTerceroMapeo.objects.filter(
            tercero=tercero, codigo_producto_proveedor=codigo
        ).exists():
            raise ProductoTerceroMapeoError(
                mensaje=(
                    f"Ya existe un mapeo para el proveedor y el código '{codigo}'."
                ),
                solucion="Use PUT para actualizar el mapeo existente o cambie el código.",
                status_code=409,
            )

        try:
            mapeo = ProductoTerceroMapeo.objects.create(
                tercero=tercero,
                codigo_producto_proveedor=codigo,
                producto=producto,
                activo=activo,
            )
        except IntegrityError as exc:
            ProductoTerceroMapeoService._manejar_integrity_error(exc)

        return ProductoTerceroMapeoService._respuesta_guardado(
            mapeo, "Mapeo creado correctamente"
        )

    @staticmethod
    @atomic_tenant
    def actualizar_mapeo(
        user: "AbstractUser",
        mapeo: ProductoTerceroMapeo,
        *,
        tercero_id: int,
        codigo_producto_proveedor: str,
        producto_id: int,
        activo: bool = True,
    ) -> Dict[str, Any]:
        """Actualiza la fila indicada por PK (PUT/PATCH)."""
        del user
        codigo = ProductoTerceroMapeoService._normalizar_codigo(
            codigo_producto_proveedor
        )
        tercero = ProductoTerceroMapeoService._obtener_tercero_proveedor(tercero_id)
        producto = ProductoTerceroMapeoService._obtener_producto_activo(producto_id)

        duplicado = (
            ProductoTerceroMapeo.objects.filter(
                tercero=tercero,
                codigo_producto_proveedor=codigo,
            )
            .exclude(pk=mapeo.pk)
            .exists()
        )
        if duplicado:
            raise ProductoTerceroMapeoError(
                mensaje=(
                    f"Ya existe otro mapeo para el proveedor y el código '{codigo}'."
                ),
                solucion="Use un código distinto o actualice el mapeo existente.",
                status_code=409,
            )

        mapeo.tercero = tercero
        mapeo.codigo_producto_proveedor = codigo
        mapeo.producto = producto
        mapeo.activo = activo
        try:
            mapeo.save(
                update_fields=[
                    "tercero",
                    "codigo_producto_proveedor",
                    "producto",
                    "activo",
                    "updated_at",
                ]
            )
        except IntegrityError as exc:
            ProductoTerceroMapeoService._manejar_integrity_error(exc)

        return ProductoTerceroMapeoService._respuesta_guardado(
            mapeo, "Mapeo actualizado correctamente"
        )

    @staticmethod
    @atomic_tenant
    def guardar_mapeo(
        user: "AbstractUser",
        *,
        tercero_id: int,
        codigo_producto_proveedor: str,
        producto_id: int,
        activo: bool = True,
    ) -> Dict[str, Any]:
        """
        Upsert por (tercero, código). Reservado al flujo XML / confirmación.

        No exige permiso de catálogo ``add_productoterceromapeo``: el usuario ya
        tiene permiso de crear/editar el documento de compra (``add_documento`` /
        flujo XML). El CRUD del ViewSet sí exige DjangoModelPermissions.

        No usar en PUT/PATCH del ViewSet.
        """
        del user  # autenticación validada en la vista/servicio XML llamador
        codigo = ProductoTerceroMapeoService._normalizar_codigo(
            codigo_producto_proveedor
        )
        tercero = ProductoTerceroMapeoService._obtener_tercero_proveedor(tercero_id)
        producto = ProductoTerceroMapeoService._obtener_producto_activo(producto_id)

        try:
            mapeo, _created = ProductoTerceroMapeo.objects.update_or_create(
                tercero=tercero,
                codigo_producto_proveedor=codigo,
                defaults={
                    "producto": producto,
                    "activo": activo,
                },
            )
        except IntegrityError as exc:
            ProductoTerceroMapeoService._manejar_integrity_error(exc)

        return ProductoTerceroMapeoService._respuesta_guardado(
            mapeo, "Mapeo guardado correctamente"
        )

    @staticmethod
    def obtener_por_tercero_codigo(
        tercero_id: int, codigo_producto_proveedor: str
    ) -> Optional[ProductoTerceroMapeo]:
        codigo = (codigo_producto_proveedor or "").strip()
        if not codigo:
            return None
        return (
            ProductoTerceroMapeo.objects.filter(
                tercero_id=tercero_id,
                codigo_producto_proveedor=codigo,
                activo=True,
            )
            .select_related("producto")
            .first()
        )

    @staticmethod
    def delete_all(request):
        """Eliminar todos los mapeos (mixin CustomModelViewSet)."""
        from ewoa.common.services.delete_all_service import DeleteAllService

        try:
            return DeleteAllService.delete_all_safe(
                model_class=ProductoTerceroMapeo,
                user=request.user,
                permission_name="inventory.delete_productoterceromapeo",
                model_name_plural="mapeos producto tercero",
                request=request,
            )
        except Exception as e:
            raise ProductoTerceroMapeoError(
                mensaje=str(e),
                solucion="Verifique permisos y reintente.",
                status_code=400,
            ) from e
