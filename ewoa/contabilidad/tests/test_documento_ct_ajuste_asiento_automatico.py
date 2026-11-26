"""
Edición manual de asientos con documento origen (contabilización automática).
"""

from __future__ import annotations

import pytest

from ewoa.common.errors.errores_periodo import PeriodoClosedError
from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.documento_ct import EstadoEdicionDocumentoCtChoices
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, DocumentoCtItemFactory
from ewoa.inventory.tests.factories import DocumentoFactory


@pytest.mark.django_db
def test_abrir_edicion_asiento_con_origen_inv(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    doc_inv = DocumentoFactory()
    documento = DocumentoCtFactory(
        usuario=admin,
        anio=2024,
        mes=6,
        documento_inv_origen=doc_inv,
        estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
    )
    DocumentoCtItemFactory(documento=documento)

    abierto = DocumentoCtService.abrir_edicion(admin, documento.pk)
    assert abierto.en_estado_edicion()


@pytest.mark.django_db
def test_abrir_edicion_origen_periodo_cerrado(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.CERRADO)
    doc_inv = DocumentoFactory()
    documento = DocumentoCtFactory(
        usuario=admin,
        anio=2024,
        mes=6,
        documento_inv_origen=doc_inv,
        estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
    )

    with pytest.raises(PeriodoClosedError):
        DocumentoCtService.abrir_edicion(admin, documento.pk)


@pytest.mark.django_db
def test_modificar_item_servicio_marca_flag(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    doc_inv = DocumentoFactory()
    documento = DocumentoCtFactory(
        usuario=admin,
        anio=2024,
        mes=6,
        documento_inv_origen=doc_inv,
        estado_edicion=EstadoEdicionDocumentoCtChoices.EN_EDICION,
    )
    item = DocumentoCtItemFactory(documento=documento)

    DocumentoCtItemService.modificar(
        admin,
        item.pk,
        {
            "documento": documento.pk,
            "cuenta_contable": item.cuenta_contable_id,
            "tercero": item.tercero_id,
            "centro_costo": item.centro_costo_id,
            "valor_movimiento": "200",
            "debito_credito": item.debito_credito,
            "observaciones": "x",
        },
    )
    documento.refresh_from_db()
    assert documento.asiento_ajustado_manual is True


@pytest.mark.django_db
def test_adicionar_item_motor_no_marca_ajuste_manual(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    doc_inv = DocumentoFactory()
    documento = DocumentoCtFactory(
        usuario=admin,
        anio=2024,
        mes=6,
        documento_inv_origen=doc_inv,
        estado_edicion=EstadoEdicionDocumentoCtChoices.EN_EDICION,
    )
    item = DocumentoCtItemFactory(documento=documento)

    DocumentoCtItemService.adicionar(
        admin,
        {
            "documento": documento.pk,
            "cuenta_contable": item.cuenta_contable_id,
            "tercero": item.tercero_id,
            "centro_costo": item.centro_costo_id,
            "valor_movimiento": "50",
            "debito_credito": item.debito_credito,
            "observaciones": "línea motor",
        },
        registrar_ajuste_manual=False,
    )
    documento.refresh_from_db()
    assert documento.asiento_ajustado_manual is False
