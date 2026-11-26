"""
Pruebas para GET /api/pos/grupos-productos (catálogo POS).
"""

from decimal import Decimal
from unittest.mock import patch

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.services.producto_saldo_listado_service import (
    ProductoSaldoListadoService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    GrupoFactory,
    ProductoCodigoBarraFactory,
    ProductoFactory,
    ProductoPrecioFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.services.grupos_productos_services import GruposProductosService
from ewoa.users.tests.factories import UserFactory


def _producto_sin_grupo(**kwargs):
    """
    Producto sin grupo/subgrupo (no crea Grupo/Subgrupo huérfanos en BD).
    """
    producto = ProductoFactory.build(**kwargs)
    producto.grupo = None
    producto.subgrupo = None
    producto.save()
    return producto


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestGruposProductosService:
    def test_incluye_productos_sin_grupo_en_productos_sin_grupo(self):
        user = UserFactory()
        grupo = GrupoFactory(activo=True, descripcion="Bebidas")
        ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=True,
            descripcion="Con grupo",
        )
        sin_grupo = _producto_sin_grupo(
            activo=True,
            usar_en_facturacion=True,
            descripcion="Sin grupo",
        )
        _producto_sin_grupo(
            activo=False,
            usar_en_facturacion=True,
            descripcion="Inactivo sin grupo",
        )

        result = GruposProductosService.get_grupos_con_productos(user)

        ids_sin_grupo = {p["id"] for p in result["productos_sin_grupo"]}
        assert sin_grupo.id in ids_sin_grupo
        assert result["grupos"][0]["productos"][0]["id"] != sin_grupo.id

    def test_sin_grupos_activos_aun_devuelve_productos_sin_grupo(self):
        user = UserFactory()
        p = _producto_sin_grupo(
            activo=True,
            usar_en_facturacion=True,
        )

        result = GruposProductosService.get_grupos_con_productos(user)

        assert {x["id"] for x in result["productos_sin_grupo"]} == {p.id}
        ids_en_grupos = {
            prod["id"] for grupo in result["grupos"] for prod in grupo["productos"]
        }
        assert p.id not in ids_en_grupos

    def test_tipo_compra_usa_costo_ultimo_en_precio(self):
        user = UserFactory()
        grupo = GrupoFactory(activo=True, descripcion="Insumos")
        producto = ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=True,
            costo_ultimo=Decimal("125.5000"),
        )
        ProductoPrecioFactory(producto=producto, numero_precio=1, precio=Decimal("999"))
        tipo_compra = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            activo=True,
        )

        result = GruposProductosService.get_grupos_con_productos(
            user,
            tipo_documento_id=tipo_compra.id,
        )

        payload = result["grupos"][0]["productos"][0]
        assert payload["id"] == producto.id
        assert payload["precio"] == 125.5
        assert payload["costo_ultimo"] == 125.5

    def test_movimiento_incluye_producto_sin_usar_en_facturacion(self):
        user = UserFactory()
        grupo = GrupoFactory(activo=True, descripcion="Ropa")
        visible = ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=False,
            descripcion="Camisa prueba catálogo",
        )
        ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=True,
            descripcion="Otro con flag",
        )
        tipo_mov = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
            activo=True,
        )

        result = GruposProductosService.get_grupos_con_productos(
            user,
            tipo_documento_id=tipo_mov.id,
        )

        ids = {p["id"] for p in result["grupos"][0]["productos"]}
        assert visible.id in ids

    def test_factura_venta_excluye_producto_sin_usar_en_facturacion(self):
        user = UserFactory()
        grupo = GrupoFactory(activo=True, descripcion="Ropa FV")
        oculto = ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=False,
            descripcion="Oculto en FV catálogo",
        )
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            activo=True,
        )

        result = GruposProductosService.get_grupos_con_productos(
            user,
            tipo_documento_id=tipo_fv.id,
        )

        ids = {p["id"] for p in result["grupos"][0]["productos"]}
        assert oculto.id not in ids

    def test_tipo_venta_sigue_usando_precio_lista(self):
        user = UserFactory()
        grupo = GrupoFactory(activo=True, descripcion="Retail")
        producto = ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=True,
            costo_ultimo=Decimal("50"),
        )
        ProductoPrecioFactory(producto=producto, numero_precio=1, precio=Decimal("199"))
        tipo_venta = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            activo=True,
        )

        result = GruposProductosService.get_grupos_con_productos(
            user,
            tipo_documento_id=tipo_venta.id,
        )

        payload = result["grupos"][0]["productos"][0]
        assert payload["id"] == producto.id
        assert payload["precio"] == 199.0
        assert payload["costo_ultimo"] == 50.0

    def test_factura_compra_con_pedir_precios_compras_devuelve_cero(self):
        from ewoa.core.models.configuracion_general import ConfiguracionGeneral

        user = UserFactory()
        grupo = GrupoFactory(activo=True, descripcion="Compras")
        producto = ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=True,
            costo_ultimo=Decimal("125.5000"),
        )
        ProductoPrecioFactory(producto=producto, numero_precio=1, precio=Decimal("999"))
        tipo_compra = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            activo=True,
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="pedir_precios_compras",
            defaults={"valor_booleano": True},
        )

        result = GruposProductosService.get_grupos_con_productos(
            user,
            tipo_documento_id=tipo_compra.id,
        )

        payload = result["grupos"][0]["productos"][0]
        assert payload["id"] == producto.id
        assert payload["precio"] == 0.0
        assert payload["costo_ultimo"] == 125.5

    def test_incluye_saldo_bodega_cuando_se_envia_bodega_id(self):
        user = UserFactory()
        bodega = BodegaFactory(activo=True, maneja_existencias=True)
        grupo = GrupoFactory(activo=True, descripcion="Stock")
        producto_con_existencia = ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=True,
            maneja_existencias=True,
        )
        producto_sin_existencia = ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=True,
            maneja_existencias=False,
        )

        with patch.object(
            ProductoSaldoListadoService,
            "_calcular_saldo",
            side_effect=lambda pid, _bid: (
                12.0 if pid == producto_con_existencia.id else 0.0
            ),
        ):
            result = GruposProductosService.get_grupos_con_productos(
                user,
                bodega_id=bodega.id,
            )

        payloads = {item["id"]: item for item in result["grupos"][0]["productos"]}
        assert payloads[producto_con_existencia.id]["maneja_existencias"] is True
        assert payloads[producto_con_existencia.id]["saldo_bodega"] == 12.0
        assert payloads[producto_sin_existencia.id]["maneja_existencias"] is False
        assert payloads[producto_sin_existencia.id]["saldo_bodega"] is None

    def test_sin_bodega_id_saldo_bodega_es_none(self):
        user = UserFactory()
        grupo = GrupoFactory(activo=True, descripcion="Sin bodega")
        ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=True,
            maneja_existencias=True,
        )

        result = GruposProductosService.get_grupos_con_productos(user)

        payload = result["grupos"][0]["productos"][0]
        assert payload["saldo_bodega"] is None

    def test_buscar_catalogo_por_codigo_barra_fuera_de_limite_grupo(self):
        user = UserFactory()
        grupo = GrupoFactory(activo=True, descripcion="Grande")
        for i in range(25):
            ProductoFactory(
                grupo=grupo,
                activo=True,
                usar_en_facturacion=True,
                descripcion=f"Relleno catálogo {i}",
            )
        objetivo = ProductoFactory(
            grupo=grupo,
            activo=True,
            usar_en_facturacion=True,
            descripcion="Zzz producto con barras al final",
        )
        ProductoCodigoBarraFactory(
            producto=objetivo,
            codigo_barra="336999888777",
        )

        listado = GruposProductosService.get_grupos_con_productos(
            user,
            limite_por_grupo=20,
        )
        ids_limite = {p["id"] for p in listado["grupos"][0]["productos"]}
        assert objetivo.id not in ids_limite

        busqueda = GruposProductosService.buscar_productos_catalogo(
            user,
            search="336999",
        )
        ids_busqueda = {p["id"] for p in busqueda["productos"]}
        assert objetivo.id in ids_busqueda
