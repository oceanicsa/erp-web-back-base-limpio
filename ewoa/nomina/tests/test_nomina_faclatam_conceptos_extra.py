"""
Tests conceptos extra NEL (comisiones, EPCTV, sanciones, libranzas).
"""

# pylint: disable=redefined-outer-name

import pytest

from ewoa.nomina.models import NominaConcepto, NominaConceptoCalculado
from ewoa.nomina.services.faclatam.constants import (
    CODIGO_LIBRANZA,
    CODIGO_SANCION_PUBLICA,
)
from ewoa.nomina.services.faclatam.payload_builder import NominaFaclatamPayloadBuilder
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


@pytest.mark.django_db
def test_payload_comisiones_sanciones_libranza(
    contrato_activo, patch_empresa_nel, company_id_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)

    def _add(codigo, nombre, valor, *, tipo="devengo"):
        c, _ = NominaConcepto.objects.update_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "tipo": tipo,
                "clase": "empleado",
                "salarial": tipo == "devengo",
                "afecta_ibc": False,
                "tipo_valor": "manual",
                "activo": True,
            },
        )
        NominaConceptoCalculado.objects.create(
            detalle=det,
            concepto=c,
            codigo=codigo,
            nombre=nombre,
            tipo=tipo,
            clase="empleado",
            valor=valor,
            salarial=tipo == "devengo",
        )

    _add("COMISION", "Comisión", 90000)
    _add("EPCTV_PAGO_NS", "EPCTV NS", 15000)
    _add(CODIGO_SANCION_PUBLICA, "Sanción", 3000, tipo="deduccion")
    _add(CODIGO_LIBRANZA, "Libranza Banco", 7000, tipo="deduccion")

    doc = crear_doc_nel(det)
    payload = NominaFaclatamPayloadBuilder(company_id=company_id_nel).build(doc)
    assert payload["accrued"]["commissions"][0]["commission"] == "90000.00"
    assert payload["accrued"]["epctv_bonuses"][0]["paymentNS"] == "15000.00"
    assert payload["deductions"]["sanctions"][0]["public_sanction"] == "3000.00"
    assert payload["deductions"]["orders"][0]["deduction"] == "7000.00"
