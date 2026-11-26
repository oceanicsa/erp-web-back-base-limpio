"""QA Nota Contable / Nota Bancaria — gaps alineados al producto Oceanic.

Glosario QA → producto:
- borrador / pendiente → estado_edicion = EN_EDICION
- contabilizar / postear → cerrar_edicion
- mínimo 2 líneas → se valida al cerrar (descuadrado / sin ítems), no al crear cabecera
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory

URL = "/api/contabilidad/documentos-ct/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _periodo_y_bodega(*, anio=2024, mes=6, prefijo="NB1"):
    PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    return BodegaFactory(prefijo=prefijo)


@pytest.mark.django_db
def test_nc03_cerrar_con_una_sola_linea_bloquea(api_client, admin):
    """NC-03: una sola línea → no se puede cerrar (descuadrado / sin contrapartida)."""
    api_client.force_authenticate(user=admin)
    _periodo_y_bodega()
    doc = DocumentoCtFactory(
        usuario=admin,
        anio=2024,
        mes=6,
        estado_edicion=EstadoEdicionDocumentoCtChoices.EN_EDICION,
    )
    DocumentoCtItemFactory(
        documento=doc,
        debito_credito=DebitoCreditoChoices.DEBITO,
        valor_movimiento=Decimal("100.00"),
    )
    DocumentoCt.objects.filter(pk=doc.pk).update(
        total_debitos=Decimal("100.00"),
        total_creditos=Decimal("0.00"),
    )

    response = api_client.post(f"{URL}{doc.id}/cerrar_edicion/")
    assert response.status_code == 400
    assert _error_code(response)


@pytest.mark.django_db
def test_nc01_nc07_crear_balanceada_y_cerrar(api_client, admin):
    """NC-01 + NC-07: nota balanceada se cierra y queda CERRADO."""
    api_client.force_authenticate(user=admin)
    _periodo_y_bodega(prefijo="NC1")
    doc = DocumentoCtFactory(
        usuario=admin,
        anio=2024,
        mes=6,
        estado_edicion=EstadoEdicionDocumentoCtChoices.EN_EDICION,
    )
    DocumentoCtItemFactory(
        documento=doc,
        debito_credito=DebitoCreditoChoices.DEBITO,
        valor_movimiento=Decimal("100.00"),
    )
    DocumentoCtItemFactory(
        documento=doc,
        debito_credito=DebitoCreditoChoices.CREDITO,
        valor_movimiento=Decimal("100.00"),
    )
    DocumentoCt.objects.filter(pk=doc.pk).update(
        total_debitos=Decimal("100.00"),
        total_creditos=Decimal("100.00"),
    )

    response = api_client.post(f"{URL}{doc.id}/cerrar_edicion/")
    assert response.status_code == 200
    assert (
        response.data["data"]["estado_edicion"]
        == EstadoEdicionDocumentoCtChoices.CERRADO
    )


@pytest.mark.django_db
def test_nc06_persiste_en_edicion_al_reconsultar(api_client, admin):
    """NC-06: datos en edición persisten al reabrir/consultar."""
    api_client.force_authenticate(user=admin)
    _periodo_y_bodega(prefijo="NC6")
    doc = DocumentoCtFactory(
        usuario=admin,
        anio=2024,
        mes=6,
        observaciones="Borrador QA NC-06",
        estado_edicion=EstadoEdicionDocumentoCtChoices.EN_EDICION,
    )
    DocumentoCtItemFactory(documento=doc, valor_movimiento=Decimal("50.00"))

    response = api_client.get(f"{URL}{doc.id}/")
    assert response.status_code == 200
    data = response.data["data"]
    assert data["estado_edicion"] == EstadoEdicionDocumentoCtChoices.EN_EDICION
    assert data["observaciones"] == "Borrador QA NC-06"


@pytest.mark.django_db
def test_nc08_documento_cerrado_no_permite_update_directo(api_client, admin):
    """NC-08: cerrado no se edita por PUT; hay que abrir_edicion."""
    api_client.force_authenticate(user=admin)
    _periodo_y_bodega(prefijo="NC8")
    doc = DocumentoCtFactory(
        usuario=admin,
        anio=2024,
        mes=6,
        estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
    )
    response = api_client.put(
        f"{URL}{doc.id}/",
        {
            "tipo_comprobante": doc.tipo_comprobante_id,
            "prefijo": doc.prefijo,
            "numero_documento": doc.numero_documento,
            "anio": doc.anio,
            "mes": doc.mes,
            "dia": doc.dia,
            "observaciones": "intento editar cerrado",
        },
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_nb01_crear_nota_bancaria(api_client, admin):
    """NB-01: alta de movimiento con tipo clase Notas Bancarias."""
    api_client.force_authenticate(user=admin)
    bodega = _periodo_y_bodega(prefijo="XY")
    tipo = TipoComprobanteFactory(
        codigo="NB",
        descripcion="Notas Bancarias",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
        activo=True,
    )
    response = api_client.post(
        URL,
        {
            "tipo_comprobante": tipo.id,
            "prefijo": bodega.prefijo,
            "anio": 2024,
            "mes": 6,
            "dia": 15,
        },
        format="json",
    )
    assert response.status_code == 201
    data = response.data["data"]
    assert data["estado_edicion"] == EstadoEdicionDocumentoCtChoices.EN_EDICION
    assert data["tipo_comprobante"] == tipo.id
    doc = DocumentoCt.objects.get(pk=data["id"])
    assert doc.tipo_comprobante.clase_documento == (
        ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS
    )
