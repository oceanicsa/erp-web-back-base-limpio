"""Tests helpers facturación electrónica (paso 4)."""

import pytest

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.parametrizacion_facturacion_electronica_helpers import (
    CLASES_DOCUMENTO_FACTURACION_ELECTRONICA,
    CONFIG_FE_DESCRIPCION_SNAPSHOT_PREFIX,
    deshabilitar_tipos_documento_electronico,
    listar_tipos_documento_facturacion_electronica,
    quitar_marca_electronica,
    restaurar_tipos_documento_electronico,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import TipoDocumentoFactory

pytestmark = pytest.mark.django_db
DB = "default"


@pytest.mark.parametrize(
    "entrada,salida",
    [
        ("Factura de Venta Electrónica", "Factura de Venta"),
        ("Nota Crédito FV Electrónica", "Nota Crédito FV"),
        ("Factura de Compra Proveedor", "Factura de Compra Proveedor"),
        ("Documento Electrónico", "Documento"),
        ("", ""),
        ("Factura electrónica venta", "Factura venta"),
    ],
)
def test_quitar_marca_electronica(entrada, salida):
    assert quitar_marca_electronica(entrada) == salida


def test_clases_documento_fe_incluyen_fv_fc_nc():
    assert set(CLASES_DOCUMENTO_FACTURACION_ELECTRONICA) == {1, 2, 4}


class TestDeshabilitarTiposDocumentoElectronico:
    def test_deshabilita_fv_fc_nc_y_guarda_snapshot(self):
        fv = TipoDocumentoFactory(
            codigo="FEP-FE1",
            descripcion="Factura de Venta Electrónica",
            naturaleza="S",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_documento_electronico=True,
        )
        fc = TipoDocumentoFactory(
            codigo="FCP-FE1",
            descripcion="Factura de Compra Electrónica",
            naturaleza="E",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            es_documento_electronico=True,
        )
        nc = TipoDocumentoFactory(
            codigo="NCV-FE1",
            descripcion="Nota Crédito FV Electrónica",
            naturaleza="E",
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            es_documento_electronico=True,
        )
        otro = TipoDocumentoFactory(
            codigo="CO-FE1",
            descripcion="Cotización Electrónica",
            naturaleza="S",
            clase_documento=TipoDocumentoConstants.CLASE_COTIZACION_VENTA,
            es_documento_electronico=True,
        )

        actualizados = deshabilitar_tipos_documento_electronico(DB)
        ids_actualizados = {item["id"] for item in actualizados}
        assert {fv.id, fc.id, nc.id} <= ids_actualizados
        assert otro.id not in ids_actualizados

        fv.refresh_from_db()
        fc.refresh_from_db()
        nc.refresh_from_db()
        otro.refresh_from_db()
        assert fv.es_documento_electronico is False
        assert fv.descripcion == "Factura de Venta"
        assert fc.descripcion == "Factura de Compra"
        assert nc.descripcion == "Nota Crédito FV"
        assert otro.es_documento_electronico is True
        assert otro.descripcion == "Cotización Electrónica"

        cfg = ConfiguracionGeneral.objects.filter(
            configuracion=f"{CONFIG_FE_DESCRIPCION_SNAPSHOT_PREFIX}{fv.id}"
        ).first()
        assert cfg is not None
        assert cfg.valor_texto == "Factura de Venta Electrónica"

    def test_deshabilitar_segunda_vez_es_idempotente(self):
        tipo = TipoDocumentoFactory(
            codigo="FEP-IDEM",
            descripcion="Factura de Venta Electrónica",
            naturaleza="S",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_documento_electronico=True,
        )
        deshabilitar_tipos_documento_electronico(DB)
        deshabilitar_tipos_documento_electronico(DB)
        tipo.refresh_from_db()
        assert tipo.descripcion == "Factura de Venta"
        assert tipo.es_documento_electronico is False


class TestRestaurarTiposDocumentoElectronico:
    def test_restaura_desde_snapshot(self):
        tipo = TipoDocumentoFactory(
            codigo="FEP-REST",
            descripcion="Factura de Venta Electrónica",
            naturaleza="S",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_documento_electronico=True,
        )
        deshabilitar_tipos_documento_electronico(DB)
        restaurar_tipos_documento_electronico(DB)
        tipo.refresh_from_db()
        assert tipo.es_documento_electronico is True
        assert tipo.descripcion == "Factura de Venta Electrónica"


class TestListarTiposDocumentoFacturacionElectronica:
    def test_lista_solo_clases_fv_fc_nc(self):
        TipoDocumentoFactory(
            codigo="FEP-LIST",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_documento_electronico=True,
        )
        TipoDocumentoFactory(
            codigo="CO-LIST",
            clase_documento=TipoDocumentoConstants.CLASE_COTIZACION_VENTA,
            es_documento_electronico=True,
        )
        items = listar_tipos_documento_facturacion_electronica(DB)
        codigos = {item["codigo"] for item in items}
        assert "FEP-LIST" in codigos
        assert "CO-LIST" not in codigos
