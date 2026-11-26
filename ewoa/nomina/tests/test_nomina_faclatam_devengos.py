"""
Tests devengos especiales en payload NEL.
"""

# pylint: disable=redefined-outer-name

import pytest

from ewoa.nomina.models import NominaConcepto, NominaConceptoCalculado
from ewoa.nomina.services.faclatam.payload_builder import NominaFaclatamPayloadBuilder
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


def _concepto_devengo(codigo: str, nombre: str) -> NominaConcepto:
    obj, _ = NominaConcepto.objects.update_or_create(
        codigo=codigo,
        defaults={
            "nombre": nombre,
            "tipo": "devengo",
            "clase": "empleado",
            "salarial": True,
            "afecta_ibc": True,
            "tipo_valor": "manual",
            "activo": True,
        },
    )
    return obj


@pytest.mark.django_db
def test_payload_cesantias_prima_vacaciones(
    contrato_activo, patch_empresa_nel, company_id_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    for codigo, nombre, valor, cant in (
        ("CESANTIAS", "Cesantías pagadas", 500000, None),
        ("INT_CESANTIAS", "Int. cesantías", 60000, None),
        ("PRIMA", "Prima", 400000, 180),
        ("VACACIONES_DINERO", "Vacaciones en dinero", 250000, 15),
        ("VACACIONES", "Vacaciones disfrute", 180000, 20),
    ):
        c = _concepto_devengo(codigo, nombre)
        NominaConceptoCalculado.objects.create(
            detalle=det,
            concepto=c,
            codigo=codigo,
            nombre=nombre,
            tipo="devengo",
            clase="empleado",
            valor=valor,
            cantidad=cant,
        )
    doc = crear_doc_nel(det)
    payload = NominaFaclatamPayloadBuilder(company_id=company_id_nel).build(doc)
    acc = payload["accrued"]
    assert acc["severance"][0]["payment"] == "500000.00"
    assert acc["severance"][0]["interest_payment"] == "60000.00"
    assert acc["service_bonus"][0]["payment"] == "400000.00"
    assert acc["paid_vacation"][0]["quantity"] == "15"
    assert acc["paid_vacation"][0]["payment"] == "250000.00"
    assert acc["common_vacation"][0]["quantity"] == "20"
    assert acc["common_vacation"][0]["payment"] == "180000.00"
