"""Sincronización de catálogo ERP → WooCommerce."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from ewoa.inventory.models.grupo import EcommerceMostrarChoices, Grupo
from ewoa.inventory.models.productos import Producto
from ewoa.woocommerce.models.sync_log import WooCommerceSyncOperacion
from ewoa.woocommerce.services.connection_service import ConnectionService
from ewoa.woocommerce.services.product_filter_service import ProductFilterService
from ewoa.woocommerce.services.product_mapper_service import ProductMapperService
from ewoa.woocommerce.services.stock_resolver_service import StockResolverService
from ewoa.woocommerce.services.sync_log_service import SyncLogService
from ewoa.woocommerce.services.wc_client import WooCommerceClient
from ewoa.woocommerce.services.wc_config_service import WooCommerceConfigService


class ProductSyncService:
    """Puerto de ``ProcesoProductos`` (oceanicipc)."""

    def __init__(self, client: Optional[WooCommerceClient] = None) -> None:
        self.client = client or WooCommerceClient()
        self.batch_limit = WooCommerceConfigService.batch_limit()
        self.respuesta: Dict[str, Any] = self._empty_response()

    @staticmethod
    def _empty_response() -> Dict[str, Any]:
        return {
            "productos_creados": 0,
            "sku_productos_creados": [],
            "productos_actualizados": 0,
            "sku_productos_actualizados": [],
            "productos_no_actualizados": 0,
            "sku_productos_no_actualizados": [],
            "categorias_creadas": 0,
            "productos_con_error": [],
        }

    def sincronizar(
        self,
        filtros: Optional[Dict[str, Any]] = None,
        *,
        usuario_username: Optional[str] = None,
    ) -> Dict[str, Any]:
        conn = ConnectionService.ensure_can_sync(productos=True)
        try:
            with SyncLogService.track(
                WooCommerceSyncOperacion.PRODUCTOS,
                parametros={"filtros": filtros or {}},
                usuario_username=usuario_username,
            ) as log:
                self.respuesta = self._empty_response()
                productos = list(ProductFilterService(filtros).get_queryset())
                stocks = StockResolverService.resolve_for_productos(productos)
                mapper = ProductMapperService(stocks)

                self._sync_categorias()
                crear, actualizar = self._clasificar(productos, mapper)
                self._batch_create(mapper, crear)
                self._batch_update(mapper, actualizar)
                self._sincronizar_fotos(
                    usuario_username=usuario_username,
                )

                log.respuesta = self.respuesta
                ConnectionService.mark_sync_finished(conn, self.respuesta, ok=True)
                return self.respuesta
        except Exception as exc:
            ConnectionService.mark_sync_finished(
                conn,
                {"message": str(exc)},
                ok=False,
            )
            raise

    def _sync_categorias(self) -> None:
        if not WooCommerceConfigService.registrar_categorias_grupos():
            return

        pendientes = list(Grupo.objects.filter(activo=True, ecommerce_id__isnull=True))
        if not pendientes:
            return

        batches = self._chunk(
            [{"name": g.descripcion, "display": "default"} for g in pendientes],
            self.batch_limit,
        )
        for batch in batches:
            data = self.client.batch_categories_create(batch)
            created = data.get("create") or []
            if created and created[0].get("error", {}).get("code") == "term_exists":
                self._vincular_categorias_existentes()
                return
            self._persistir_categoria_ids(created)
            self.respuesta["categorias_creadas"] += len(
                [c for c in created if "error" not in c]
            )

    def _vincular_categorias_existentes(self) -> None:
        for cat in self.client.list_categories():
            try:
                grupo = Grupo.objects.get(descripcion=cat["name"])
                grupo.ecommerce_id = int(cat["id"])
                grupo.save(update_fields=["ecommerce_id", "updated_at"])
            except Grupo.DoesNotExist:
                continue

    def _persistir_categoria_ids(self, created: List[dict]) -> None:
        for item in created:
            if item.get("error"):
                continue
            try:
                grupo = Grupo.objects.get(descripcion=item["name"])
                grupo.ecommerce_id = int(item["id"])
                grupo.save(update_fields=["ecommerce_id", "updated_at"])
            except Grupo.DoesNotExist:
                continue

    def _clasificar(
        self,
        productos: List[Producto],
        mapper: ProductMapperService,
    ) -> Tuple[List[Producto], List[Tuple[Producto, int]]]:
        skus_wc, data_wc = self.client.get_all_products_skus()
        crear: List[Producto] = []
        actualizar: List[Tuple[Producto, int]] = []

        for producto in productos:
            if producto.codigo not in skus_wc:
                if producto.ecommerce_mostrar == EcommerceMostrarChoices.PUBLICAR:
                    crear.append(producto)
                else:
                    self.respuesta["productos_no_actualizados"] += 1
                    self.respuesta["sku_productos_no_actualizados"].append(
                        producto.codigo
                    )
            else:
                idx = skus_wc.index(producto.codigo)
                wc_item = data_wc[idx]
                wc_id = int(wc_item["id"])
                if producto.ecommerce_mostrar == EcommerceMostrarChoices.PUBLICAR:
                    actualizar.append((producto, wc_id))
                elif producto.ecommerce_mostrar == EcommerceMostrarChoices.BORRADOR:
                    if wc_item.get("status") != "draft":
                        actualizar.append((producto, wc_id))
                else:
                    self.respuesta["productos_no_actualizados"] += 1

        return crear, actualizar

    def _batch_create(
        self, mapper: ProductMapperService, productos: List[Producto]
    ) -> None:
        payloads = [mapper.to_woocommerce(p) for p in productos]
        for batch in self._chunk(payloads, self.batch_limit):
            result = self.client.batch_products(create=batch)
            for i, item in enumerate(result.get("create") or []):
                sku = batch[i]["sku"]
                if item.get("error"):
                    self.respuesta["productos_con_error"].append(sku)
                else:
                    self.respuesta["productos_creados"] += 1
                    self.respuesta["sku_productos_creados"].append(sku)

    def _batch_update(
        self,
        mapper: ProductMapperService,
        items: List[Tuple[Producto, int]],
    ) -> None:
        payloads = []
        for producto, wc_id in items:
            data = mapper.to_woocommerce(producto)
            data["id"] = wc_id
            payloads.append(data)

        for batch in self._chunk(payloads, self.batch_limit):
            self.client.batch_products(update=batch)
            self.respuesta["productos_actualizados"] += len(batch)
            self.respuesta["sku_productos_actualizados"].extend(p["sku"] for p in batch)

    def _sincronizar_fotos(self, *, usuario_username: Optional[str] = None) -> None:
        skus_ok = list(self.respuesta.get("sku_productos_creados") or []) + list(
            self.respuesta.get("sku_productos_actualizados") or []
        )
        if not skus_ok:
            return

        from ewoa.woocommerce.services.image_sync_service import ImageSyncService

        try:
            self.respuesta["fotos"] = ImageSyncService(client=self.client).sincronizar(
                skus_ok,
                usuario_username=usuario_username,
            )
        except Exception as exc:
            self.respuesta["fotos"] = {
                "fotos_subidas": [],
                "productos_con_error": skus_ok,
                "error": str(exc),
            }

    @staticmethod
    def _chunk(items: List, size: int) -> List[List]:
        if not items:
            return []
        return [items[i : i + size] for i in range(0, len(items), size)]
