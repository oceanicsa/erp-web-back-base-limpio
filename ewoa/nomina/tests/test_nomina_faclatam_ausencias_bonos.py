"""
Tests mapeo ausencias, bonos y sindicato NEL → payload FacLatam.
"""

# pylint: disable=redefined-outer-name

import pytest

from ewoa.nomina.models import NominaConcepto, NominaConceptoCalculado
from ewoa.nomina.services.faclatam.concepto_mapper import acumular_conceptos
from ewoa.nomina.services.faclatam.constants import CODIGO_DEDUCCION_SINDICATO
from ewoa.nomina.services.faclatam.payload_builder import NominaFaclatamPayloadBuilder
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


def _linea(  # pylint: disable=too-many-arguments
    codigo, valor, cantidad=None, *, salarial=True, tipo="devengo", clase="empleado"
):
    class _L:
        pass

    obj = _L()
    obj.codigo = codigo
    obj.valor = valor
    obj.cantidad = cantidad
    obj.clase = clase
    obj.tipo = tipo
    obj.salarial = salarial
    return obj


def test_acumula_incapacidad_y_licencias():
    acc = acumular_conceptos(
        [
            _linea("INCAPACIDAD_COMUN", 100000, 3),
            _linea("INCAPACIDAD_LABORAL", 50000, 2),
            _linea("LICENCIA_MATERNIDAD", 200000, 10),
            _linea("LICENCIA_REMUNERADA", 80000, 4),
            _linea("LICENCIA_NO_REMUNERADA", 0, 5),
        ]
    )
    assert acc.work_disabilities[0]["type"] == "1"
    assert acc.work_disabilities[1]["type"] == "3"
    assert len(acc.maternity_leave) == 1
    assert len(acc.paid_leave) == 1
    assert acc.non_paid_leave[0]["quantity"] == 5
    assert acc.codigos_sin_mapeo == []


def test_acumula_bono_prefijo_y_sindicato():
    acc = acumular_conceptos(
        [
            _linea("BONO_MANUAL", 150000, salarial=True),
            _linea("BONO_NS", 50000, salarial=False),
            _linea(
                CODIGO_DEDUCCION_SINDICATO,
                30000,
                2.5,
                tipo="deduccion",
                clase="empleado",
            ),
        ]
    )
    assert acc.bonuses[0]["salary_bonus"] == 150000
    assert acc.bonuses[1]["non_salary_bonus"] == 50000
    assert acc.labor_unions[0]["deduction"] == 30000


@pytest.mark.django_db
def test_payload_incluye_work_disabilities_y_labor_union(
    contrato_activo, patch_empresa_nel, company_id_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)

    def _crear(  # pylint: disable=too-many-arguments
        codigo, nombre, valor, cant, *, tipo="devengo", salarial=True
    ):
        c, _ = NominaConcepto.objects.update_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "tipo": tipo,
                "clase": "empleado",
                "salarial": salarial,
                "afecta_ibc": True,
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
            cantidad=cant,
            salarial=salarial,
        )

    _crear("INCAPACIDAD_COMUN", "Inc común", 120000, 2)
    _crear("BONO_MANUAL", "Bono", 50000, None, salarial=True)
    _crear(
        CODIGO_DEDUCCION_SINDICATO,
        "Sindicato",
        10000,
        1,
        tipo="deduccion",
    )

    doc = crear_doc_nel(det)
    payload = NominaFaclatamPayloadBuilder(company_id=company_id_nel).build(doc)
    assert payload["accrued"]["work_disabilities"][0]["type"] == "1"
    assert payload["accrued"]["bonuses"][0]["salary_bonus"] == "50000.00"
    assert payload["deductions"]["labor_union"][0]["deduction"] == "10000.00"
