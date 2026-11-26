"""
Tests — líneas de gasto en Factura de Compra (HU-02).
"""

# pylint: disable=redefined-outer-name,reimported

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoPagoChoices,
    ModoDetalleDocumentoChoices,
)
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.services.gasto_documento_services import GastoDocumentoService
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory

URL = "/api/inventario/gasto-documento/"

pytestmark = pytest.mark.django_db


@pytest.fixture
def factura_compra():
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(
        codigo="FCP",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        afecta_inventario=True,
        es_documento_electronico=False,
    )
    return DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2024, 6, 15),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        anulado=False,
    )


@pytest.fixture
def gasto_activo():
    cat = CategoriaGasto.objects.filter(codigo="ADM").first()
    if cat is None:
        cat = CategoriaGasto.objects.create(
            codigo="ADM", nombre="Administrativos", activo=True
        )
    g = Gasto.objects.filter(nombre="Arrendamiento").first()
    if g is None:
        g = Gasto.objects.create(
            codigo="G000102",
            nombre="Arrendamiento",
            categoria=cat,
            activo=True,
        )
    g.activo = True
    g.categoria = cat
    g.save(update_fields=["activo", "categoria"])
    return g


def test_calcular_totales_formulas():
    calc = GastoDocumentoService.calcular_totales(
        valor_base=Decimal("100000"),
        porcentaje_iva=Decimal("19"),
        porcentaje_consumo=Decimal("8"),
    )
    assert calc["valor_iva"] == Decimal("19000.000000")
    assert calc["valor_consumo"] == Decimal("8000.000000")
    assert calc["valor_total"] == Decimal("127000.000000")


def test_calcular_totales_icui_ibua():
    calc = GastoDocumentoService.calcular_totales(
        valor_base=Decimal("100000"),
        porcentaje_iva=Decimal("0"),
        porcentaje_consumo=Decimal("0"),
        porcentaje_icui=Decimal("10"),
        valor_ibua=Decimal("5000"),
    )
    assert calc["valor_icui"] == Decimal("10000.000000")
    assert calc["valor_ibua"] == Decimal("5000.000000")
    assert calc["valor_total"] == Decimal("115000.000000")


def test_crear_linea_actualiza_totales_y_modo(
    api_client, admin, factura_compra, gasto_activo
):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "100000",
            "porcentaje_iva": "19",
            "porcentaje_consumo": "0",
        },
        format="json",
    )
    assert resp.status_code == 201, resp.data
    data = resp.data["data"]
    assert data["valor_iva"] == "19000.000000"
    assert data["valor_total"] == "119000.000000"
    assert data["gasto_nombre"] == gasto_activo.nombre

    factura_compra.refresh_from_db()
    assert factura_compra.modo_detalle == ModoDetalleDocumentoChoices.GASTO
    assert factura_compra.tot_valor_iva == Decimal("19000.000000")
    assert factura_compra.tot_gran_total == Decimal("119000.000000")


def test_crear_linea_con_icui_ibua_actualiza_cabecera(
    api_client, admin, factura_compra, gasto_activo
):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "100000",
            "porcentaje_iva": "0",
            "porcentaje_consumo": "0",
            "porcentaje_icui": "10",
            "valor_ibua": "2500",
        },
        format="json",
    )
    assert resp.status_code == 201, resp.data
    data = resp.data["data"]
    assert data["valor_icui"] == "10000.000000"
    assert data["valor_ibua"] == "2500.000000"
    assert data["valor_total"] == "112500.000000"

    factura_compra.refresh_from_db()
    assert factura_compra.tot_valor_icui == Decimal("10000.000000")
    assert factura_compra.tot_valor_ibua == Decimal("2500.000000")
    assert factura_compra.tot_gran_total == Decimal("112500.000000")


def test_rn05_no_mezcla_con_productos(api_client, admin, factura_compra, gasto_activo):
    from ewoa.inventory.tests.factories import DocumentoItemFactory, ProductoFactory

    api_client.force_authenticate(admin)
    DocumentoItemFactory(documento=factura_compra, producto=ProductoFactory())

    resp = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "50000",
        },
        format="json",
    )
    assert resp.status_code == 400
    assert resp.data["errors"][0]["code"] == "GASDOC_007"


def test_gasto_inactivo_rechazado(api_client, admin, factura_compra, gasto_activo):
    api_client.force_authenticate(admin)
    gasto_activo.activo = False
    gasto_activo.save(update_fields=["activo"])
    resp = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "1000",
        },
        format="json",
    )
    assert resp.status_code == 400
    assert resp.data["errors"][0]["code"] == "GASDOC_006"


def test_listar_por_documento(api_client, admin, factura_compra, gasto_activo):
    api_client.force_authenticate(admin)
    api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "1000",
        },
        format="json",
    )
    resp = api_client.get(URL, {"documento_id": factura_compra.id})
    assert resp.status_code == 200
    assert len(resp.data["data"]) == 1


def test_eliminar_restaura_modo_producto(
    api_client, admin, factura_compra, gasto_activo
):
    api_client.force_authenticate(admin)
    created = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "2000",
            "porcentaje_iva": "19",
        },
        format="json",
    )
    lid = created.data["data"]["id"]
    deleted = api_client.delete(f"{URL}{lid}/")
    assert deleted.status_code == 200
    assert not GastoDocumento.objects.filter(id=lid).exists()
    factura_compra.refresh_from_db()
    assert factura_compra.modo_detalle == ModoDetalleDocumentoChoices.PRODUCTO
    assert factura_compra.tot_gran_total == Decimal("0.000000")


def test_rn08_solo_valor_base(api_client, admin, factura_compra, gasto_activo):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "50000",
        },
        format="json",
    )
    assert resp.status_code == 201, resp.data
    assert resp.data["data"]["valor_iva"] == "0.000000"
    assert resp.data["data"]["valor_consumo"] == "0.000000"
    assert resp.data["data"]["valor_total"] == "50000.000000"


def test_valor_base_cero_permitido(api_client, admin, factura_compra, gasto_activo):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "0",
        },
        format="json",
    )
    assert resp.status_code == 201, resp.data
    assert resp.data["data"]["valor_base"] == "0.000000"
    assert resp.data["data"]["valor_total"] == "0.000000"


def test_icui_negativo_rechazado(api_client, admin, factura_compra, gasto_activo):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "1000",
            "porcentaje_icui": "-1",
        },
        format="json",
    )
    assert resp.status_code == 400
    assert resp.data["errors"][0]["field"] == "porcentaje_icui"


def test_tarifa_iva_inexistente_rechazada(
    api_client, admin, factura_compra, gasto_activo
):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "1000",
            "impuesto_iva_id": 999_999_999,
        },
        format="json",
    )
    assert resp.status_code == 400
    assert resp.data["errors"][0]["field"] == "impuesto_iva_id"


def test_valor_base_negativo_rechazado(api_client, admin, factura_compra, gasto_activo):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        URL,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "-1",
        },
        format="json",
    )
    assert resp.status_code == 400
    assert resp.data["errors"][0]["field"] == "valor_base"
    assert resp.data["errors"][0]["code"] == "GASDOC_004"


def test_pagar_documento_solo_con_lineas_gasto(admin, factura_compra, gasto_activo):
    """
    HU-02: pagar FC con gastos sin DocumentoItem (ITEMINV_007).
    """
    from ewoa.inventory.models.documentos import EstadoPagoChoices
    from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
    from ewoa.inventory.services.documento_services import DocumentoService
    from ewoa.inventory.tests.factories import FormaDePagoFactory

    tipo = factura_compra.tipo_de_documento
    tipo.cab_req_forma_pago = CabReqFormaPagoChoices.SI_UNICO
    tipo.save(update_fields=["cab_req_forma_pago"])

    GastoDocumentoService.adicionar(
        admin,
        {
            "documento_id": factura_compra.id,
            "gasto_id": gasto_activo.id,
            "valor_base": "100000",
            "porcentaje_iva": "19",
            "porcentaje_consumo": "0",
        },
    )
    factura_compra.refresh_from_db()
    forma = FormaDePagoFactory(activo=True)
    data = {
        "pagos": [
            {
                "forma_pago": forma.id,
                "valor_pago": str(factura_compra.tot_gran_total),
            }
        ],
    }

    result = DocumentoService.pagar_documento(admin, factura_compra.id, data)

    assert result["message"] == "Documento pagado exitosamente"
    factura_compra.refresh_from_db()
    assert factura_compra.estado_pago == EstadoPagoChoices.PAGADO
