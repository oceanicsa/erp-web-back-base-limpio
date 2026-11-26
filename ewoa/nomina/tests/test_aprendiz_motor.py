"""Aprendiz SENA: apoyo de ley, sin auxilio ni aportes del empleado."""

# pylint: disable=redefined-outer-name

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.models import NominaEmpresaConfig, TipoCotizante, ValorLey
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.pila.exportar import ExportadorPila
from ewoa.nomina.services.pila.generador import PilaGenerador
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion

SMLV = Decimal("1750905")
INICIO = date(2026, 10, 16)
FIN = date(2026, 10, 31)


def _liquidar(user, catalogos, cedula, codigo, salario):
    cotizante, _ = TipoCotizante.objects.get_or_create(
        codigo=codigo,
        defaults={
            "descripcion": f"Aprendiz SENA {codigo}",
            "activo": True,
        },
    )
    tipo = TipoNominaFactory(
        descripcion=f"Quincena aprendiz {codigo} {cedula}",
        numero_periodos_mes=2,
    )
    propios = {**catalogos, "tipo_nomina": tipo}
    if codigo != "12":
        propios["tipo_cotizante"] = cotizante
    empleado = crear_empleado(
        user,
        cedula,
        nombre1="Aprendiz",
        apellido1=f"Etapa{codigo}",
    )
    contrato = crear_contrato(user, empleado, propios, salario_basico=salario)
    if codigo == "12":
        contrato.tipo_cotizante = cotizante
        contrato.save(update_fields=["tipo_cotizante", "updated_at"])
    return LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=INICIO,
        fecha_fin=FIN,
        tipo_nomina_id=tipo.pk,
    )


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
def test_lectiva_se_paga_como_productiva_sin_descuentos(
    usuario_liquida, contrato_catalogos
):
    seed_catalogos_liquidacion(smlv=SMLV, auxilio=Decimal("249095"))
    config = NominaEmpresaConfig.obtener()
    config.exoneracion_114_1 = True
    config.save(update_fields=["exoneracion_114_1"])
    detalle = _liquidar(
        usuario_liquida,
        contrato_catalogos,
        "1089604261",
        "12",
        Decimal("9000000"),
    )
    lineas = _lineas(detalle)
    assert lineas["SALARIO"] == Decimal("875452.50")
    assert "AUX_TRANSPORTE" not in lineas
    assert "SALUD_EMP" not in lineas
    assert "PENSION_EMP" not in lineas
    assert "FSP" not in lineas
    assert lineas["SALUD_PAT"] > 0
    assert lineas["SENA"] == 0
    assert lineas["ARL"] > 0
    assert detalle.neto == Decimal("875452.50")
    planilla = PilaGenerador.generar(usuario_liquida, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)
    linea = ExportadorPila._linea(base, ExportadorPila._tarifas(FIN))
    assert linea.tipo_cotizante == "19"


@pytest.mark.django_db
def test_productiva_paga_el_minimo_sin_descuentos(usuario_liquida, contrato_catalogos):
    seed_catalogos_liquidacion(smlv=SMLV, auxilio=Decimal("249095"))
    detalle = _liquidar(
        usuario_liquida,
        contrato_catalogos,
        "1089604262",
        "19",
        Decimal("5000000"),
    )
    lineas = _lineas(detalle)
    assert lineas["SALARIO"] == Decimal("875452.50")
    assert "AUX_TRANSPORTE" not in lineas
    assert "SALUD_EMP" not in lineas
    assert "PENSION_EMP" not in lineas
    assert detalle.neto == Decimal("875452.50")


@pytest.mark.django_db
def test_lectiva_no_depende_del_porcentaje_de_apoyo(
    usuario_liquida, contrato_catalogos
):
    seed_catalogos_liquidacion(smlv=SMLV, auxilio=Decimal("249095"))
    ValorLey.objects.filter(codigo=ValorLey.Codigo.PCT_APOYO_LECTIVA).delete()
    detalle = _liquidar(
        usuario_liquida,
        contrato_catalogos,
        "1089604263",
        "12",
        SMLV,
    )
    assert _lineas(detalle)["SALARIO"] == Decimal("875452.50")
