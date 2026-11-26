"""Tests — líneas de activo fijo en Factura de Compra (HU-AF-03)."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_activo_fijo_documento import (
    ActivoFijoDocumentoDescuentosExcluyentesError,
)
from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.services.activo_fijo_documento_service import (
    ActivoFijoDocumentoService,
)
from ewoa.contabilidad.services.activo_fijo_service import ActivoFijoService
from ewoa.contabilidad.tests.factories import ReglaDepreciacionActivoFijoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, EstadoPagoChoices, SaldoProducto
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)

URL = "/api/contabilidad/activo-fijo-documento/"


@pytest.fixture
def tipo_activo():
    return ReglaDepreciacionActivoFijoFactory(
        codigo="OFIC",
        descripcion="Equipo de oficina",
        vida_util_meses=120,
        coeficiente_anual="10.000000",
        activo=True,
    )


@pytest.fixture
def activo_fijo(admin, tipo_activo):
    return ActivoFijo.objects.create(
        codigo="AF000001",
        descripcion="Escritorio ejecutivo",
        regla_depreciacion=tipo_activo,
        vida_util=120,
        activo=True,
        created_by=admin,
        updated_by=admin,
    )


@pytest.fixture
def activo_inactivo(admin, tipo_activo):
    return ActivoFijo.objects.create(
        codigo="AF000002",
        descripcion="Silla en desuso",
        regla_depreciacion=tipo_activo,
        vida_util=60,
        activo=False,
        created_by=admin,
        updated_by=admin,
    )


@pytest.fixture
def bodega():
    return BodegaFactory(maneja_existencias=True)


@pytest.fixture
def factura_compra():
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(
        codigo=f"AF{uuid.uuid4().hex[:6].upper()}",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        afecta_inventario=True,
        cab_req_flete=CabReqTipoDocumentoChoices.NO,
    )
    return DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2024, 6, 15),
        estado_edicion=0,
        anulado=False,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
    )


def _payload(documento, activo, bodega, **overrides):
    data = {
        "documento_id": documento.id,
        "activo_fijo_id": activo.id,
        "bodega_id": bodega.id,
        "cantidad": "1",
        "valor_unitario": "100000",
        "porcentaje_iva": "19",
        "descuento_porcentaje": "0",
        "descuento_valor": "0",
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
def test_calcular_totales_formulas_descuento_porcentaje():
    calc = ActivoFijoDocumentoService.calcular_totales(
        cantidad=Decimal("1"),
        valor_unitario=Decimal("200000"),
        porcentaje_iva=Decimal("19"),
        descuento_porcentaje=Decimal("10"),
        descuento_valor=Decimal("0"),
    )
    # subtotal 200000; dto = 20000; IVA = 38000; total = 200000+38000-20000
    assert calc["descuento_total"] == Decimal("20000.00")
    assert calc["valor_iva"] == Decimal("38000.00")
    assert calc["valor_total"] == Decimal("218000.00")


@pytest.mark.django_db
def test_calcular_totales_rechaza_ambos_descuentos():
    with pytest.raises(ActivoFijoDocumentoDescuentosExcluyentesError):
        ActivoFijoDocumentoService.calcular_totales(
            cantidad=Decimal("1"),
            valor_unitario=Decimal("200000"),
            porcentaje_iva=Decimal("19"),
            descuento_porcentaje=Decimal("10"),
            descuento_valor=Decimal("5000"),
        )


@pytest.mark.django_db
def test_crear_linea_af_calcula_totales_y_actualiza_cabecera(
    api_client, admin, factura_compra, activo_fijo, bodega
):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL, _payload(factura_compra, activo_fijo, bodega), format="json"
    )
    assert response.status_code == 201, response.data
    data = response.data["data"]
    assert data["cantidad"] == "1.000000"
    assert data["valor_iva"] == "19000.000000"
    assert data["valor_total"] == "119000.000000"
    assert data["bodega_id"] == bodega.id

    factura_compra.refresh_from_db()
    assert factura_compra.tot_valor_iva == Decimal("19000.000000")
    assert factura_compra.tot_gran_total == Decimal("119000.000000")


@pytest.mark.django_db
def test_activo_inactivo_no_permite_linea(
    api_client, admin, factura_compra, activo_inactivo, bodega
):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL, _payload(factura_compra, activo_inactivo, bodega), format="json"
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "AFDOC_006"


@pytest.mark.django_db
def test_cantidad_cero_invalida(api_client, admin, factura_compra, activo_fijo, bodega):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(factura_compra, activo_fijo, bodega, cantidad="0"),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "AFDOC_004"


@pytest.mark.django_db
def test_cantidad_mayor_a_uno_permitida(
    api_client, admin, factura_compra, activo_fijo, bodega
):
    """Se permite comprar varias unidades del mismo activo fijo en una línea."""
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(factura_compra, activo_fijo, bodega, cantidad="11"),
        format="json",
    )
    assert response.status_code == 201
    assert Decimal(str(response.data["data"]["cantidad"])) == Decimal("11")
    assert Decimal(str(response.data["data"]["valor_total"])) == Decimal("1309000.00")


@pytest.mark.django_db
def test_rn07_no_crea_saldo_producto(
    api_client, admin, factura_compra, activo_fijo, bodega
):
    """RN-07: la línea AF no afecta existencias."""
    api_client.force_authenticate(user=admin)
    producto = ProductoFactory()
    saldos_antes = SaldoProducto.objects.count()
    response = api_client.post(
        URL, _payload(factura_compra, activo_fijo, bodega), format="json"
    )
    assert response.status_code == 201
    assert SaldoProducto.objects.count() == saldos_antes
    assert not SaldoProducto.objects.filter(producto=producto, bodega=bodega).exists()


@pytest.mark.django_db
def test_listar_por_documento(api_client, admin, factura_compra, activo_fijo, bodega):
    api_client.force_authenticate(user=admin)
    api_client.post(URL, _payload(factura_compra, activo_fijo, bodega), format="json")
    response = api_client.get(URL, {"documento_id": factura_compra.id})
    assert response.status_code == 200
    assert len(response.data["data"]) == 1


@pytest.mark.django_db
def test_eliminar_linea_y_tiene_movimientos_compra(
    api_client, admin, factura_compra, activo_fijo, bodega
):
    api_client.force_authenticate(user=admin)
    created = api_client.post(
        URL, _payload(factura_compra, activo_fijo, bodega), format="json"
    )
    linea_id = created.data["data"]["id"]
    assert ActivoFijoService.tiene_movimientos_compra(activo_fijo) is True

    deleted = api_client.delete(f"{URL}{linea_id}/")
    assert deleted.status_code == 200
    assert ActivoFijoService.tiene_movimientos_compra(activo_fijo) is False
    assert not ActivoFijoDocumento.objects.filter(id=linea_id).exists()

    factura_compra.refresh_from_db()
    assert factura_compra.tot_gran_total == Decimal("0.000000")


@pytest.mark.django_db
def test_pagar_factura_compra_solo_activos_fijos(
    api_client, admin, factura_compra, activo_fijo, bodega
):
    """FC con líneas AF y sin ítems inventario debe poder pagarse."""
    from ewoa.inventory.models.documentos import EstadoPagoChoices
    from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
    from ewoa.inventory.services.documento_services import DocumentoService
    from ewoa.inventory.tests.factories import FormaDePagoFactory

    api_client.force_authenticate(user=admin)
    created = api_client.post(
        URL, _payload(factura_compra, activo_fijo, bodega), format="json"
    )
    assert created.status_code == 201, created.data

    factura_compra.refresh_from_db()
    assert factura_compra.tot_gran_total == Decimal("119000.000000")

    forma_pago = FormaDePagoFactory(activo=True)
    factura_compra.tipo_de_documento.cab_req_forma_pago = (
        CabReqFormaPagoChoices.SI_UNICO
    )
    factura_compra.tipo_de_documento.save(update_fields=["cab_req_forma_pago"])

    DocumentoService.pagar_documento(
        user=admin,
        documento_id=factura_compra.id,
        data={
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(factura_compra.tot_gran_total),
                }
            ],
            "imprimir": False,
        },
        request=None,
    )
    factura_compra.refresh_from_db()
    assert factura_compra.estado_pago == EstadoPagoChoices.PAGADO


@pytest.mark.django_db
def test_actualizar_linea_con_impuesto_iva_id_sin_porcentaje(
    api_client, admin, factura_compra, activo_fijo, bodega
):
    """PUT debe aceptar solo impuesto_iva_id (como envía el front diseño B)."""
    from ewoa.inventory.tests.factories import DianTarifaIvaFactory

    tarifa = DianTarifaIvaFactory(porcentaje=Decimal("19"), activo=True)
    api_client.force_authenticate(user=admin)
    created = api_client.post(
        URL,
        _payload(
            factura_compra,
            activo_fijo,
            bodega,
            porcentaje_iva="0",
        ),
        format="json",
    )
    assert created.status_code == 201, created.data
    linea_id = created.data["data"]["id"]
    assert created.data["data"]["valor_iva"] == "0.000000"

    updated = api_client.put(
        f"{URL}{linea_id}/",
        _payload(
            factura_compra,
            activo_fijo,
            bodega,
            valor_unitario="50000",
            impuesto_iva_id=tarifa.id,
        ),
        format="json",
    )
    assert updated.status_code == 200, updated.data
    data = updated.data["data"]
    assert data["impuesto_iva_id"] == tarifa.id
    assert data["porcentaje_iva"] == "19.0000"
    assert data["valor_iva"] == "9500.000000"
    assert data["valor_total"] == "59500.000000"


@pytest.mark.django_db
def test_documento_no_editable(api_client, admin, factura_compra, activo_fijo, bodega):
    api_client.force_authenticate(user=admin)
    Documento.objects.filter(id=factura_compra.id).update(estado_edicion=1)
    response = api_client.post(
        URL, _payload(factura_compra, activo_fijo, bodega), format="json"
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "AFDOC_005"


@pytest.mark.django_db
def test_no_permite_segunda_compra_mismo_activo(
    api_client, admin, factura_compra, activo_fijo, bodega
):
    api_client.force_authenticate(user=admin)
    first = api_client.post(
        URL, _payload(factura_compra, activo_fijo, bodega), format="json"
    )
    assert first.status_code == 201, first.data

    PeriodoFactory(anio=2024, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = factura_compra.tipo_de_documento
    otra = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2024, 7, 1),
        estado_edicion=0,
        anulado=False,
    )
    second = api_client.post(URL, _payload(otra, activo_fijo, bodega), format="json")
    assert second.status_code == 400
    assert second.data["errors"][0]["code"] == "AFDOC_007"


@pytest.mark.django_db
def test_no_permite_dos_lineas_mismo_activo_misma_factura(
    api_client, admin, factura_compra, activo_fijo, bodega, tipo_activo
):
    """Mismo activo dos veces en una FC también debe rechazarse."""
    api_client.force_authenticate(user=admin)
    first = api_client.post(
        URL, _payload(factura_compra, activo_fijo, bodega), format="json"
    )
    assert first.status_code == 201, first.data

    otro_activo = ActivoFijo.objects.create(
        codigo="AF000003",
        descripcion="Archivador",
        regla_depreciacion=tipo_activo,
        vida_util=120,
        activo=True,
        created_by=admin,
        updated_by=admin,
    )
    # Cambiar la segunda línea al mismo activo ya comprado en esta factura.
    second = api_client.post(
        URL, _payload(factura_compra, otro_activo, bodega), format="json"
    )
    assert second.status_code == 201, second.data

    modificar = api_client.put(
        f"{URL}{second.data['data']['id']}/",
        _payload(factura_compra, activo_fijo, bodega),
        format="json",
    )
    assert modificar.status_code == 400
    assert modificar.data["errors"][0]["code"] == "AFDOC_007"
