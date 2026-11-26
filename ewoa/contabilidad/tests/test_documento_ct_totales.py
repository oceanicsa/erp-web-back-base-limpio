"""Pruebas — totales de cabecera sincronizados con ítems."""

from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    PlanDeCuentasFactory,
    TipoComprobanteFactory,
)

ITEMS_URL = "/api/contabilidad/items-documentos-ct/"
DOC_URL = "/api/contabilidad/documentos-ct/"


def _cuenta():
    return PlanDeCuentasFactory(
        cuenta_contable=f"110505{uuid4().hex[:4]}",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )


def _documento(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    return DocumentoCtFactory(
        usuario=admin,
        tipo_comprobante=TipoComprobanteFactory(activo=True),
        prefijo=f"T{uuid4().hex[:2].upper()}",
        numero_documento=DocumentoCt.objects.count() + 1,
        anio=2024,
        mes=6,
    )


def _item_payload(documento, cuenta, valor, dc):
    return {
        "documento": documento.id,
        "cuenta_contable": cuenta.id,
        "valor_movimiento": str(valor),
        "debito_credito": dc,
    }


@pytest.mark.django_db
def test_totales_se_actualizan_al_crear_items(api_client, admin):
    documento = _documento(admin)
    cuenta = _cuenta()
    api_client.force_authenticate(user=admin)

    r1 = api_client.post(
        ITEMS_URL,
        _item_payload(documento, cuenta, Decimal("100"), "D"),
        format="json",
    )
    r2 = api_client.post(
        ITEMS_URL,
        _item_payload(documento, cuenta, Decimal("40"), "C"),
        format="json",
    )

    assert r1.status_code == 201
    assert r2.status_code == 201
    documento.refresh_from_db()
    assert documento.total_debitos == Decimal("100")
    assert documento.total_creditos == Decimal("40")


@pytest.mark.django_db
def test_totales_se_actualizan_al_modificar_item(api_client, admin):
    documento = _documento(admin)
    cuenta = _cuenta()
    api_client.force_authenticate(user=admin)

    create = api_client.post(
        ITEMS_URL,
        _item_payload(documento, cuenta, Decimal("50"), "D"),
        format="json",
    )
    item_id = create.data["data"]["id"]

    update = api_client.put(
        f"{ITEMS_URL}{item_id}/",
        {
            "cuenta_contable": cuenta.id,
            "valor_movimiento": "80",
            "debito_credito": "D",
        },
        format="json",
    )

    assert update.status_code == 200
    documento.refresh_from_db()
    assert documento.total_debitos == Decimal("80")
    assert documento.total_creditos == Decimal("0")


@pytest.mark.django_db
def test_totales_se_actualizan_al_eliminar_item(api_client, admin):
    documento = _documento(admin)
    cuenta = _cuenta()
    api_client.force_authenticate(user=admin)

    r1 = api_client.post(
        ITEMS_URL,
        _item_payload(documento, cuenta, Decimal("100"), "D"),
        format="json",
    )
    r2 = api_client.post(
        ITEMS_URL,
        _item_payload(documento, cuenta, Decimal("100"), "C"),
        format="json",
    )
    item_id = r1.data["data"]["id"]

    delete = api_client.delete(f"{ITEMS_URL}{item_id}/")

    assert r2.status_code == 201
    assert delete.status_code == 200
    documento.refresh_from_db()
    assert documento.total_debitos == Decimal("0")
    assert documento.total_creditos == Decimal("100")


@pytest.mark.django_db
def test_cerrar_edicion_con_totales_desde_items(api_client, admin):
    documento = _documento(admin)
    cuenta = _cuenta()
    api_client.force_authenticate(user=admin)

    api_client.post(
        ITEMS_URL,
        _item_payload(documento, cuenta, Decimal("200"), "D"),
        format="json",
    )
    api_client.post(
        ITEMS_URL,
        _item_payload(documento, cuenta, Decimal("200"), "C"),
        format="json",
    )

    response = api_client.post(f"{DOC_URL}{documento.id}/cerrar_edicion/")

    assert response.status_code == 200
    documento.refresh_from_db()
    assert documento.esta_cerrado()


@pytest.mark.django_db
def test_api_expone_esta_descuadrado_segun_totales(api_client, admin):
    documento = _documento(admin)
    cuenta = _cuenta()
    api_client.force_authenticate(user=admin)

    vacio = api_client.get(f"{DOC_URL}{documento.id}/")
    assert vacio.status_code == 200
    assert vacio.data["data"]["esta_descuadrado"] is False

    api_client.post(
        ITEMS_URL,
        _item_payload(documento, cuenta, Decimal("100"), "D"),
        format="json",
    )
    api_client.post(
        ITEMS_URL,
        _item_payload(documento, cuenta, Decimal("40"), "C"),
        format="json",
    )

    descuadrado = api_client.get(f"{DOC_URL}{documento.id}/")
    assert descuadrado.status_code == 200
    assert descuadrado.data["data"]["esta_descuadrado"] is True

    items = api_client.get(f"{ITEMS_URL}?documento={documento.id}")
    debito = next(item for item in items.data["data"] if item["debito_credito"] == "D")
    api_client.put(
        f"{ITEMS_URL}{debito['id']}/",
        {
            "cuenta_contable": cuenta.id,
            "valor_movimiento": "40",
            "debito_credito": "D",
        },
        format="json",
    )

    cuadrado = api_client.get(f"{DOC_URL}{documento.id}/")
    assert cuadrado.status_code == 200
    assert cuadrado.data["data"]["esta_descuadrado"] is False
