"""Causación mensual de provisiones."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import ProvisionMovimiento, TipoProvisionMovimiento
from ewoa.nomina.models.contrato import TipoSalarioChoices
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.provision_service import ProvisionService
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion

PERIODO = (date(2026, 9, 1), date(2026, 9, 30))


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Administración provisiones",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


def _liquidar(user, empleado):
    return LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )


@pytest.mark.django_db
def test_causa_las_cuatro_provisiones(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = grant_nomina_permissions(nomina_user, "liquidar")
    empleado = crear_empleado(user, "400100200")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )

    detalle = _liquidar(user, empleado)
    montos = {
        fila.codigo: Decimal(fila.valor)
        for fila in detalle.conceptos_calculados.filter(
            codigo__in=(
                "CESANTIAS",
                "INT_CESANTIAS",
                "PRIMA",
                "VACACIONES_PROV",
            )
        )
    }
    assert montos["CESANTIAS"] == Decimal("183260.00")
    assert montos["INT_CESANTIAS"] == Decimal("22000.00")
    assert montos["PRIMA"] == Decimal("183260.00")
    assert montos["VACACIONES_PROV"] == Decimal("83200.00")
    assert (
        ProvisionMovimiento.objects.filter(
            detalle=detalle, tipo=TipoProvisionMovimiento.CAUSACION
        ).count()
        == 4
    )


@pytest.mark.django_db
def test_salario_integral_solo_causa_vacaciones(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = grant_nomina_permissions(nomina_user, "liquidar")
    empleado = crear_empleado(user, "400100201")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("5000000.00"),
        tipo_salario=TipoSalarioChoices.INTEGRAL,
    )

    detalle = _liquidar(user, empleado)
    codigos = set(
        detalle.conceptos_calculados.filter(clase="provision").values_list(
            "codigo", flat=True
        )
    )
    assert codigos == {"VACACIONES_PROV"}
    vacaciones = detalle.conceptos_calculados.get(codigo="VACACIONES_PROV")
    assert Decimal(vacaciones.valor) == Decimal("208000.00")


@pytest.mark.django_db
def test_auxilio_entra_en_prima_y_cesantias(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = grant_nomina_permissions(nomina_user, "liquidar")
    empleado = crear_empleado(user, "400100202")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2010000.00"),
    )

    detalle = _liquidar(user, empleado)
    montos = {
        fila.codigo: Decimal(fila.valor)
        for fila in detalle.conceptos_calculados.filter(
            codigo__in=(
                "CESANTIAS",
                "INT_CESANTIAS",
                "PRIMA",
                "VACACIONES_PROV",
            )
        )
    }
    assert montos["CESANTIAS"] == Decimal("184093.00")
    assert montos["PRIMA"] == Decimal("184093.00")
    assert montos["INT_CESANTIAS"] == Decimal("22100.00")
    assert montos["VACACIONES_PROV"] == Decimal("83616.00")


@pytest.mark.django_db
def test_pago_no_supera_el_saldo(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = grant_nomina_permissions(nomina_user, "liquidar")
    empleado = crear_empleado(user, "400100203")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )
    _liquidar(user, empleado)
    saldo = Decimal("83200.00")

    with pytest.raises(NominaValidationError) as excedido:
        ProvisionService.registrar_pago(
            empleado_id=empleado.pk,
            codigo="VACACIONES_PROV",
            anio=2026,
            mes=9,
            valor=saldo + Decimal("0.01"),
        )
    assert excedido.value.detail["errors"][0]["field"] == "valor"

    ProvisionService.registrar_pago(
        empleado_id=empleado.pk,
        codigo="VACACIONES_PROV",
        anio=2026,
        mes=9,
        valor=saldo,
    )
    with pytest.raises(NominaValidationError):
        ProvisionService.registrar_pago(
            empleado_id=empleado.pk,
            codigo="VACACIONES_PROV",
            anio=2026,
            mes=9,
            valor=Decimal("1.00"),
        )

    pagos = ProvisionMovimiento.objects.filter(
        empleado=empleado,
        codigo="VACACIONES_PROV",
        tipo=TipoProvisionMovimiento.PAGO,
    )
    assert pagos.count() == 1
    assert pagos.get().valor == saldo
