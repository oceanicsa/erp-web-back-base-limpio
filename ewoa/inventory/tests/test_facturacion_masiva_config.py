"""
Tests — configuración facturación masiva.
"""

# pylint: disable=redefined-outer-name

from decimal import Decimal

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.facturacion_masiva_keys import (
    CONFIG_USAR_FACTURACION_MASIVA,
)
from ewoa.inventory.errors.errores_facturacion_masiva import (
    FacturacionMasivaNotFoundError,
    FacturacionMasivaPermissionError,
)
from ewoa.inventory.models.facturacion_masiva import (
    FacturacionMasivaTerceroConfig,
    FacturacionMasivaTerceroProducto,
)
from ewoa.inventory.services.facturacion_masiva_config_service import (
    FacturacionMasivaConfigService,
)
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.tests.factories import (
    DianTarifaIvaFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def usuario_gestion(user):
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType

    ct = ContentType.objects.get_for_model(FacturacionMasivaTerceroConfig)
    perm = Permission.objects.get(
        content_type=ct, codename="gestionar_facturacion_masiva"
    )
    user.user_permissions.add(perm)
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_USAR_FACTURACION_MASIVA,
        defaults={"valor_booleano": True},
    )
    return user


def test_guardar_parametros(usuario_gestion):
    tipo = TipoDocumentoFactory()
    data = FacturacionMasivaConfigService.guardar_parametros(
        usuario_gestion,
        {
            "tipo_documento_id": tipo.id,
            "prefijo": "01",
            "observacion_predeterminada": "Obs prueba",
        },
    )
    assert data["tipo_documento_id"] == tipo.id
    assert data["prefijo"] == "01"
    assert data["observacion_predeterminada"] == "Obs prueba"


def test_sin_permiso_gestion(user):
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_USAR_FACTURACION_MASIVA,
        defaults={"valor_booleano": True},
    )
    with pytest.raises(FacturacionMasivaPermissionError):
        FacturacionMasivaConfigService.obtener_parametros(user)


def test_guardar_y_listar_tercero(usuario_gestion):
    tercero = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True)
    item = FacturacionMasivaConfigService.guardar_tercero_config(
        usuario_gestion,
        tercero_id=tercero.id,
        activo=True,
        productos=[
            {
                "producto_id": producto.id,
                "cantidad": "2",
                "precio_unitario": "1000",
            }
        ],
    )
    assert item["tercero_id"] == tercero.id
    assert len(item["productos"]) == 1
    linea = FacturacionMasivaTerceroProducto.objects.get(
        config_id=item["id"], producto_id=producto.id
    )
    assert linea.observacion == ""
    lista = FacturacionMasivaConfigService.listar_terceros_config(usuario_gestion)
    assert any(row["id"] == item["id"] for row in lista)


def test_valor_estimado_incluye_iva(usuario_gestion):
    tipo = TipoDocumentoFactory(activo=True)
    FacturacionMasivaConfigService.guardar_parametros(
        usuario_gestion,
        {"tipo_documento_id": tipo.id},
    )
    iva = DianTarifaIvaFactory(porcentaje=Decimal("19"), activo=True)
    producto = ProductoFactory(
        activo=True,
        tarifa_iva=iva,
        maneja_existencias=False,
    )
    tercero = TerceroFactory(activo=True)
    item = FacturacionMasivaConfigService.guardar_tercero_config(
        usuario_gestion,
        tercero_id=tercero.id,
        productos=[
            {
                "producto_id": producto.id,
                "cantidad": "1",
                "precio_unitario": "10000",
            }
        ],
    )
    neto = Decimal("10000")
    total = Decimal(item["valor_estimado"])
    assert total > neto
    resumen = item["productos"][0].get("impuestos_resumen") or ""
    assert "IVA" in resumen
    tooltip = item["productos"][0].get("impuestos_tooltip") or {}
    assert Decimal(tooltip.get("total_iva") or 0) > 0
    assert Decimal(tooltip.get("base_iva") or 0) > 0


def test_copiar_configuracion(usuario_gestion):
    origen = TerceroFactory(activo=True)
    destino = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True)
    cfg = FacturacionMasivaConfigService.guardar_tercero_config(
        usuario_gestion,
        tercero_id=origen.id,
        productos=[{"producto_id": producto.id}],
    )
    copia = FacturacionMasivaConfigService.copiar_config(
        usuario_gestion,
        origen_config_id=cfg["id"],
        destino_tercero_id=destino.id,
    )
    assert copia["tercero_id"] == destino.id
    assert len(copia["productos"]) == 1


def test_eliminar_masivo(usuario_gestion):
    tercero = TerceroFactory(activo=True)
    cfg = FacturacionMasivaConfigService.guardar_tercero_config(
        usuario_gestion,
        tercero_id=tercero.id,
        productos=[],
    )
    res = FacturacionMasivaConfigService.eliminar_masivo(usuario_gestion, [cfg["id"]])
    assert res["eliminados"] >= 1
    with pytest.raises(FacturacionMasivaNotFoundError):
        FacturacionMasivaConfigService.copiar_config(
            usuario_gestion,
            origen_config_id=cfg["id"],
            destino_tercero_id=tercero.id,
        )


def test_agregar_producto_masivo(usuario_gestion):
    t1 = TerceroFactory(activo=True)
    t2 = TerceroFactory(activo=True)
    p1 = ProductoFactory(activo=True)
    p2 = ProductoFactory(activo=True)
    c1 = FacturacionMasivaConfigService.guardar_tercero_config(
        usuario_gestion, tercero_id=t1.id, productos=[{"producto_id": p1.id}]
    )
    c2 = FacturacionMasivaConfigService.guardar_tercero_config(
        usuario_gestion, tercero_id=t2.id, productos=[{"producto_id": p1.id}]
    )
    res = FacturacionMasivaConfigService.agregar_producto_masivo(
        usuario_gestion,
        config_ids=[c1["id"], c2["id"]],
        producto_id=p2.id,
        cantidad=Decimal("1"),
    )
    assert res["agregados"] == 2
    assert FacturacionMasivaTerceroProducto.objects.filter(producto=p2).count() == 2


def test_guardar_linea_descuento_y_observacion(usuario_gestion):
    tipo = TipoDocumentoFactory(
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.SI_OPCIONAL,
        det_req_observacion=CabReqTipoDocumentoChoices.SI_OPCIONAL,
    )
    FacturacionMasivaConfigService.guardar_parametros(
        usuario_gestion,
        {"tipo_documento_id": tipo.id},
    )
    tercero = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True)
    item = FacturacionMasivaConfigService.guardar_tercero_config(
        usuario_gestion,
        tercero_id=tercero.id,
        productos=[
            {
                "producto_id": producto.id,
                "cantidad": "1",
                "precio_unitario": "1000",
                "descuento_porcentaje": "10",
                "observacion": "Nota línea",
            }
        ],
    )
    linea = item["productos"][0]
    assert linea["descuento_porcentaje"] == "10"
    assert linea["observacion"] == "Nota línea"


def test_actualizar_activo_masivo(usuario_gestion):
    tercero = TerceroFactory(activo=True)
    cfg = FacturacionMasivaConfigService.guardar_tercero_config(
        usuario_gestion, tercero_id=tercero.id, activo=True, productos=[]
    )
    FacturacionMasivaConfigService.actualizar_activo_masivo(
        usuario_gestion, config_ids=[cfg["id"]], activo=False
    )
    obj = FacturacionMasivaTerceroConfig.objects.get(pk=cfg["id"])
    assert obj.activo is False
