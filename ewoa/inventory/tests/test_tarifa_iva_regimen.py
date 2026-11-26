"""
Tarifa IVA 0 % y régimen responsable.
"""

from decimal import Decimal

import pytest

from ewoa.common.tests.factories import RegimenFactory
from ewoa.core.errors.errores_parametrizacion_inicial import (
    ParametrizacionTarifaIvaRegimenError,
)
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.services.tarifa_iva_regimen import (
    empresa_es_responsable_de_iva,
    es_regimen_no_responsable_iva,
    es_tarifa_iva_cero_sin_clasificacion,
    filtrar_filas_impuestos_tabla_por_regimen,
    filtrar_tarifas_iva_queryset_por_regimen,
    responsable_iva_desde_descripcion_regimen,
    tarifa_iva_permitida_para_responsable,
    validar_tarifa_iva_para_regimen,
)
from ewoa.inventory.tests.factories import DianTarifaIvaFactory


@pytest.mark.django_db
def test_es_tarifa_iva_cero_sin_clasificacion():
    iva0 = DianTarifaIvaFactory(
        descripcion="IVA 0%",
        porcentaje=Decimal("0"),
        exento=False,
        excluido=False,
    )
    excl = DianTarifaIvaFactory(
        descripcion="Excluido",
        porcentaje=Decimal("0"),
        excluido=True,
    )
    assert es_tarifa_iva_cero_sin_clasificacion(iva0) is True
    assert es_tarifa_iva_cero_sin_clasificacion(excl) is False


@pytest.mark.django_db
def test_tarifa_iva_cero_solo_no_responsable():
    iva0 = DianTarifaIvaFactory(
        porcentaje=Decimal("0"),
        exento=False,
        excluido=False,
    )
    assert tarifa_iva_permitida_para_responsable(iva0, responsable_iva=False)
    assert not tarifa_iva_permitida_para_responsable(iva0, responsable_iva=True)

    with pytest.raises(ParametrizacionTarifaIvaRegimenError):
        validar_tarifa_iva_para_regimen(iva0, responsable_iva=True)


@pytest.mark.django_db
def test_filtrar_queryset_oculta_iva_cero_si_responsable():
    iva0 = DianTarifaIvaFactory(
        porcentaje=Decimal("0"),
        exento=False,
        excluido=False,
    )
    iva19 = DianTarifaIvaFactory(
        porcentaje=Decimal("19"),
        exento=False,
        excluido=False,
    )
    qs = DianTarifaIva.objects.filter(pk__in=[iva0.pk, iva19.pk])
    filtrado = filtrar_tarifas_iva_queryset_por_regimen(qs, responsable_iva=True)
    ids = set(filtrado.values_list("pk", flat=True))
    assert iva19.pk in ids
    assert iva0.pk not in ids

    sin_filtro = filtrar_tarifas_iva_queryset_por_regimen(qs, responsable_iva=False)
    assert set(sin_filtro.values_list("pk", flat=True)) == {iva0.pk, iva19.pk}


def test_regimen_simple_tratado_como_responsable_iva():
    assert responsable_iva_desde_descripcion_regimen("Régimen Simple de Tributación")
    assert es_regimen_no_responsable_iva("No responsable de IVA")
    assert not es_regimen_no_responsable_iva("Responsable de IVA")


def test_descripcion_no_responsable_cubre_variantes():
    assert es_regimen_no_responsable_iva("NO RESPONSABLE DE IVA")


@pytest.mark.django_db
def test_empresa_es_responsable_de_iva_desde_regimen(mocker):
    no_resp = RegimenFactory(descripcion="No responsable de IVA")
    resp = RegimenFactory(descripcion="Responsable de IVA")
    emp = SuscriptorEmpresaFactory(regimen=no_resp)

    def _admin_data(regimen_id):
        return {
            "empresa": {"regimen": regimen_id},
            "regimenes": [
                {"id": no_resp.id, "descripcion": no_resp.descripcion},
                {"id": resp.id, "descripcion": resp.descripcion},
            ],
        }

    mock_get = mocker.patch(
        "ewoa.inventory.services.tarifa_iva_regimen.get_empresa_comercial"
    )
    mocker.patch("ewoa.core.middleware.get_current_empresa", return_value=emp)
    mock_get.return_value = _admin_data(no_resp.id)
    assert empresa_es_responsable_de_iva() is False
    mock_get.return_value = _admin_data(resp.id)
    assert empresa_es_responsable_de_iva() is True


def test_filtrar_filas_impuestos_tabla_mantiene_excluido_omite_iva_cero():
    filas = [
        {
            "nombre": "IVA Excluido",
            "porcentaje": 0.0,
            "base": 250.0,
            "total": 0.0,
        },
        {"nombre": "IVA", "porcentaje": 0.0, "base": 100.0, "total": 0.0},
        {"nombre": "IVA", "porcentaje": 19.0, "base": 100.0, "total": 19.0},
    ]
    out = filtrar_filas_impuestos_tabla_por_regimen(filas)
    assert len(out) == 2
    assert out[0]["nombre"] == "IVA Excluido"
    assert out[1]["porcentaje"] == 19.0
