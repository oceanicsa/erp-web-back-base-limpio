"""
Tests mapeo horas extra → JSON FacLatam.
"""

# pylint: disable=redefined-outer-name

import pytest

from ewoa.nomina.models import NominaConcepto, NominaConceptoCalculado
from ewoa.nomina.services.faclatam.payload_builder import NominaFaclatamPayloadBuilder
from ewoa.nomina.tests.helpers_liquidacion import seed_conceptos_novedades_d3
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


@pytest.mark.django_db
def test_payload_incluye_hedo_como_HEDs(
    contrato_activo, patch_empresa_nel, company_id_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    seed_conceptos_novedades_d3()
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    NominaConceptoCalculado.objects.create(
        detalle=det,
        concepto=hedo,
        codigo="HEDO",
        nombre="HEDO",
        tipo="devengo",
        clase="hora_extra",
        valor=125000,
        cantidad=2,
    )
    doc = crear_doc_nel(det)
    payload = NominaFaclatamPayloadBuilder(company_id=company_id_nel).build(doc)
    assert "HEDs" in payload["accrued"]
    assert payload["accrued"]["HEDs"][0]["percentage"] == 1
    assert payload["accrued"]["HEDs"][0]["quantity"] == 2
