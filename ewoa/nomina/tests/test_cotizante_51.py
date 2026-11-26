"""Cotizante 51: tramos del esquema anterior, sin descuento al empleado."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import TipoCotizante
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.motor.etapas import ibc_tiempo_parcial
from ewoa.nomina.services.pila.archivo import _SPEC_REG02, armar_registro_02
from ewoa.nomina.services.pila.exportar import ExportadorPila
from ewoa.nomina.services.pila.generador import PilaGenerador
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion
from ewoa.nomina.tests.test_pila_archivo import _trozo

SMLV = Decimal("1750905")
INICIO = date(2026, 10, 1)
FIN = date(2026, 10, 31)
INGRESO_CINCO_DIAS = date(2026, 10, 26)


def _liquidar(
    user,
    catalogos,
    cedula,
    salario,
    inicio=INICIO,
    fin=FIN,
    ingreso=INGRESO_CINCO_DIAS,
):
    cotizante, _ = TipoCotizante.objects.get_or_create(
        codigo="51",
        defaults={
            "descripcion": "Trabajador de tiempo parcial",
            "activo": True,
        },
    )
    tipo = TipoNominaFactory(
        descripcion=f"Parcial {cedula}",
        numero_periodos_mes=1,
    )
    propios = {**catalogos, "tipo_nomina": tipo, "tipo_cotizante": cotizante}
    empleado = crear_empleado(user, cedula, nombre1="Nora", apellido1="Parcial")
    contrato = crear_contrato(
        user,
        empleado,
        propios,
        salario_basico=salario,
        fecha_ingreso=ingreso,
    )
    detalle = LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=inicio,
        fecha_fin=fin,
        tipo_nomina_id=tipo.pk,
    )
    return detalle, contrato


def _lineas(detalle):
    return {
        fila.codigo: Decimal(fila.valor) for fila in detalle.conceptos_calculados.all()
    }


@pytest.fixture
def usuario_liquida(nomina_user):
    return grant_nomina_permissions(
        nomina_user,
        "liquidar",
        "view_nominaencabezado",
        "view_nominadetalle",
    )


@pytest.mark.django_db
def test_cinco_dias_bajo_el_minimo_usa_un_cuarto(usuario_liquida, contrato_catalogos):
    seed_catalogos_liquidacion(smlv=SMLV, auxilio=Decimal("249095"))
    detalle, contrato = _liquidar(
        usuario_liquida,
        contrato_catalogos,
        "1089605101",
        Decimal("800000"),
    )
    lineas = _lineas(detalle)
    banda = ibc_tiempo_parcial(Decimal("5"), SMLV)
    assert "SALUD_EMP" not in lineas
    assert "PENSION_EMP" not in lineas
    assert "FSP" not in lineas
    assert lineas["PENSION_PAT"] == banda * Decimal("16") / Decimal("100")
    assert lineas["CCF"] == banda * Decimal("4") / Decimal("100")
    assert lineas["ARL"] == SMLV * Decimal(contrato.riesgo_arl.porcentaje) / Decimal(
        "100"
    )
    assert lineas["SALUD_PAT"] == Decimal("0")
    assert lineas["SENA"] == Decimal("0")
    assert lineas["ICBF"] == Decimal("0")
    neto = (lineas["SALARIO"] + lineas["AUX_TRANSPORTE"]).quantize(Decimal("0.01"))
    assert detalle.neto.quantize(Decimal("0.01")) == neto
    assert detalle.ibc_empleado == banda

    planilla = PilaGenerador.generar(usuario_liquida, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)
    assert base.dias_pension == 5
    assert base.dias_salud == 0
    assert base.dias_riesgos == 30
    assert base.dias_ccf == 5
    assert base.ibc_calculado == banda

    tarifas = ExportadorPila._tarifas(FIN)
    linea = ExportadorPila._linea(base, tarifas)
    assert linea.ibc_salud == Decimal("0")
    assert linea.ibc_pension == banda
    assert linea.ibc_ccf == banda
    assert linea.ibc_arl == SMLV
    assert linea.tarifa_pension == Decimal("16")
    assert linea.tarifa_salud == Decimal("0")
    texto = armar_registro_02(linea)
    assert int(_trozo(texto, _SPEC_REG02, 42)) == int(banda)
    assert int(_trozo(texto, _SPEC_REG02, 43)) == 0
    assert int(_trozo(texto, _SPEC_REG02, 44)) == int(SMLV)
    assert int(_trozo(texto, _SPEC_REG02, 45)) == int(banda)


@pytest.mark.django_db
def test_mes_completo_no_liquida_tiempo_parcial(usuario_liquida, contrato_catalogos):
    seed_catalogos_liquidacion(smlv=SMLV, auxilio=Decimal("249095"))
    with pytest.raises(NominaValidationError) as completo:
        _liquidar(
            usuario_liquida,
            contrato_catalogos,
            "1089605102",
            Decimal("800000"),
            ingreso=date(2026, 1, 15),
        )
    assert "30 días" in str(completo.value.detail["message"])


@pytest.mark.django_db
def test_salario_de_un_minimo_no_liquida_tiempo_parcial(
    usuario_liquida, contrato_catalogos
):
    seed_catalogos_liquidacion(smlv=SMLV, auxilio=Decimal("249095"))
    with pytest.raises(NominaValidationError) as alto:
        _liquidar(
            usuario_liquida,
            contrato_catalogos,
            "1089605103",
            SMLV,
        )
    assert "inferior al mínimo" in str(alto.value.detail["message"])
