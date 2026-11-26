"""
Tests payload FacLatam nómina electrónica.
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

import json

import pytest

from ewoa.common.tests.factories import CiudadFactory
from ewoa.nomina.models import TipoDocumentoNelChoices
from ewoa.nomina.models.nomina_electronica import EstadoEnvioNelChoices
from ewoa.nomina.services.faclatam.constants import (
    NOTA_ELIMINACION,
    TYPE_DOC_NOMINA_AJUSTE,
    TYPE_DOC_NOMINA_INDIVIDUAL,
)
from ewoa.nomina.services.faclatam.payload_builder import NominaFaclatamPayloadBuilder
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


@pytest.mark.django_db
def test_payload_nomina_individual_minimo(
    contrato_activo, patch_empresa_nel, empresa_emisora_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    payload = NominaFaclatamPayloadBuilder(
        company_id=empresa_emisora_nel.id,
    ).build(doc)

    assert payload["type_document_id"] == TYPE_DOC_NOMINA_INDIVIDUAL
    assert payload["payroll_period_id"] == "5"
    assert payload["accrued"]["salary"] == "3000000.00"


@pytest.mark.django_db
def test_payload_nota_eliminacion_solo_predecessor_y_period(
    contrato_activo, patch_empresa_nel, empresa_emisora_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    ref = crear_doc_nel(
        det,
        numero=1,
        cune="cune-ref-123",
        estado_envio=EstadoEnvioNelChoices.ENVIADO_OK,
        request_object=json.dumps(
            {
                "period": {
                    "admision_date": "2020-01-01",
                    "settlement_start_date": "2027-12-01",
                    "settlement_end_date": "2027-12-31",
                    "worked_time": "30",
                    "issue_date": "2027-12-31",
                }
            }
        ),
    )
    nota = crear_doc_nel(
        det,
        numero=2,
        tipo_documento=TipoDocumentoNelChoices.NOTA_ELIMINACION,
        referencia=ref,
    )
    payload = NominaFaclatamPayloadBuilder(
        company_id=empresa_emisora_nel.id,
    ).build(nota)
    assert payload["type_document_id"] == TYPE_DOC_NOMINA_AJUSTE
    assert payload["type_note"] == NOTA_ELIMINACION
    assert "worker" not in payload
    assert "accrued" not in payload
    assert payload["predecessor"]["predecessor_cune"] == "cune-ref-123"


@pytest.mark.django_db
def test_payload_falla_sin_municipio_laboral(
    contrato_activo, patch_empresa_nel, empresa_emisora_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    contrato.ciudad_laboral = None
    contrato.save(update_fields=["ciudad_laboral"])
    empleado = contrato.empleado
    empleado.ciudad_residencia = CiudadFactory(faclatam_id=None)
    empleado.save(update_fields=["ciudad_residencia"])
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    with pytest.raises(ValueError, match="faclatam_id"):
        NominaFaclatamPayloadBuilder(company_id=empresa_emisora_nel.id).build(doc)


@pytest.mark.django_db
def test_payload_falla_concepto_sin_mapeo(
    contrato_activo, patch_empresa_nel, empresa_emisora_nel
):
    from ewoa.nomina.models import NominaConcepto, NominaConceptoCalculado

    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    concepto = NominaConcepto.objects.get(codigo="SALARIO")
    NominaConceptoCalculado.objects.create(
        detalle=det,
        concepto=concepto,
        codigo="RARO_SIN_MAPEO",
        nombre="Bono",
        tipo="devengo",
        clase="devengo",
        valor=1000,
    )
    doc = crear_doc_nel(det, numero=9)
    with pytest.raises(ValueError, match="sin mapeo"):
        NominaFaclatamPayloadBuilder(company_id=empresa_emisora_nel.id).build(doc)
