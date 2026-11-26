"""
Facturación electrónica — líneas de gasto con ICUI e IBUA (bloque DIAN).
"""

# pylint: disable=redefined-outer-name,protected-access

from decimal import Decimal

import pytest

from ewoa.inventory.constants.documento_electronico_constants import DocumentoInfo
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_electronico import (
    DocumentoElectronicoSinItemsError,
)
from ewoa.inventory.models.documentos import (
    EstadoPagoChoices,
    ModoDetalleDocumentoChoices,
)
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_electronico_services import (
    DocumentoElectronicoService,
)
from ewoa.inventory.tests.factories import (
    DocumentoElectronicoFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def ds_gasto_modo():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        es_documento_electronico=True,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    return DocumentoFactory(
        tipo_de_documento=tipo,
        modo_detalle=ModoDetalleDocumentoChoices.GASTO,
        estado_pago=EstadoPagoChoices.PAGADO,
        anulado=False,
        tot_valor_iva=Decimal("0"),
        tot_valor_inc=Decimal("0"),
        tot_valor_icui=Decimal("10000"),
        tot_valor_ibua=Decimal("2500"),
        tot_gran_total=Decimal("112500"),
    )


def _crear_linea_gasto_icui_ibua(documento):
    cat, _ = CategoriaGasto.objects.get_or_create(
        codigo="ADM-FE-G",
        defaults={"nombre": "Admin FE gasto", "activo": True},
    )
    gasto = Gasto.objects.create(
        codigo="G-FE-01",
        nombre="Servicio con ICUI e IBUA",
        categoria=cat,
        activo=True,
    )
    return GastoDocumento.objects.create(
        documento=documento,
        gasto=gasto,
        valor_base=Decimal("100000"),
        porcentaje_iva=Decimal("0"),
        valor_iva=Decimal("0"),
        porcentaje_consumo=Decimal("0"),
        valor_consumo=Decimal("0"),
        porcentaje_icui=Decimal("10"),
        valor_icui=Decimal("10000"),
        valor_ibua=Decimal("2500"),
        valor_total=Decimal("112500"),
    )


def test_validar_envio_acepta_ds_solo_con_lineas_gasto(ds_gasto_modo):
    _crear_linea_gasto_icui_ibua(ds_gasto_modo)
    DocumentoElectronicoFactory(documento=ds_gasto_modo)
    items_qs = ds_gasto_modo.documentos_items
    DocumentoElectronicoService._validar_condiciones_basicas_envio(  # noqa: SLF001
        ds_gasto_modo, items_qs
    )


def test_validar_envio_gasto_sin_lineas_falla(ds_gasto_modo):
    DocumentoElectronicoFactory(documento=ds_gasto_modo)
    with pytest.raises(DocumentoElectronicoSinItemsError):
        DocumentoElectronicoService._validar_condiciones_basicas_envio(  # noqa: SLF001
            ds_gasto_modo,
            ds_gasto_modo.documentos_items,
        )


def test_linea_gasto_incluye_icui_ibua_en_tax_totals(ds_gasto_modo):
    _crear_linea_gasto_icui_ibua(ds_gasto_modo)
    de = DocumentoElectronicoFactory(documento=ds_gasto_modo)
    service = DocumentoElectronicoService(ds_gasto_modo, de)

    items = service._items_para_facturacion_electronica()
    assert len(items) == 1
    impuestos = service._cargar_impuestos_items(items[0])
    tax_ids = {t["tax_id"] for t in impuestos}
    assert DocumentoInfo.ICUI_ID_FACLATAM in tax_ids
    assert DocumentoInfo.IBUA_ID_FACLATAM in tax_ids
    icui = next(t for t in impuestos if t["tax_id"] == DocumentoInfo.ICUI_ID_FACLATAM)
    ibua = next(t for t in impuestos if t["tax_id"] == DocumentoInfo.IBUA_ID_FACLATAM)
    assert icui["tax_amount"] == 10000.0
    assert icui["percent"] == 10.0
    assert ibua["tax_amount"] == 2500.0


def test_impuestos_totales_documento_gasto_icui_ibua(ds_gasto_modo, monkeypatch):
    _crear_linea_gasto_icui_ibua(ds_gasto_modo)
    de = DocumentoElectronicoFactory(documento=ds_gasto_modo)
    service = DocumentoElectronicoService(ds_gasto_modo, de)
    monkeypatch.setattr(service, "_ajustar_valor_impuesto_item", lambda: None)

    tax_totals, _ret = service._cargar_impuestos_totales()
    by_id = {}
    for row in tax_totals:
        by_id.setdefault(row["tax_id"], []).append(row)

    assert DocumentoInfo.ICUI_ID_FACLATAM in by_id
    assert (
        sum(r["tax_amount"] for r in by_id[DocumentoInfo.ICUI_ID_FACLATAM]) == 10000.0
    )
    assert DocumentoInfo.IBUA_ID_FACLATAM in by_id
    assert sum(r["tax_amount"] for r in by_id[DocumentoInfo.IBUA_ID_FACLATAM]) == 2500.0


def test_cargar_lineas_gasto_genera_invoice_line(ds_gasto_modo, monkeypatch):
    _crear_linea_gasto_icui_ibua(ds_gasto_modo)
    de = DocumentoElectronicoFactory(documento=ds_gasto_modo)
    service = DocumentoElectronicoService(ds_gasto_modo, de)
    monkeypatch.setattr(service, "_ajustar_valor_impuesto_item", lambda: None)

    lineas = service._cargar_lineas_de_detalle()
    assert len(lineas) == 1
    assert lineas[0]["line_extension_amount"] == 100000.0
    assert lineas[0]["code"] == "G-FE-01"
    assert "Servicio" in lineas[0]["description"]
    assert len(lineas[0]["tax_totals"]) >= 2
