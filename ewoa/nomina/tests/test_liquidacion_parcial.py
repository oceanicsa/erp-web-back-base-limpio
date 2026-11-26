"""Pruebas de liquidada_parcial, pendientes, reliquidar y reabrir."""

from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import NominaPermissionError
from ewoa.nomina.models import (
    EstadoNominaChoices,
    NominaConceptoCalculado,
    NominaDetalle,
    SueldoEmpleado,
)
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion


def _grant_liquidar(user):
    return grant_nomina_permissions(
        user,
        "liquidar",
        "view_nominaencabezado",
        "view_nominadetalle",
        "add_nominaencabezado",
    )


def _grant_reabrir(user):
    return grant_nomina_permissions(user, "reabrir")


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Administración test",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


@pytest.fixture
def usuario_liquida(nomina_user):
    return _grant_liquidar(nomina_user)


@pytest.mark.django_db
def test_lote_parcial_estado(usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    ok = crear_empleado(usuario_liquida, "300100201", nombre1="Ana")
    fail = crear_empleado(usuario_liquida, "300100202", nombre1="Luis")
    crear_contrato(
        usuario_liquida, ok, catalogos_mensual, salario_basico=Decimal("1500000")
    )
    crear_contrato(
        usuario_liquida,
        fail,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
        entidades_listo=False,
    )
    encabezado = LiquidacionService.crear_borrador(
        usuario_liquida,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    encabezado = LiquidacionService.liquidar_lote(usuario_liquida, encabezado.pk)
    encabezado.refresh_from_db()
    det_ok = encabezado.detalles.get(empleado=ok)
    det_fail = encabezado.detalles.get(empleado=fail)
    assert det_ok.estado == EstadoNominaChoices.LIQUIDADA
    assert det_fail.estado == EstadoNominaChoices.BORRADOR
    assert det_fail.error_liquidacion
    assert encabezado.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL


@pytest.mark.django_db
def test_liquidar_pendientes_cierra(usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    ok = crear_empleado(usuario_liquida, "300100203", nombre1="Ana")
    fail = crear_empleado(usuario_liquida, "300100204", nombre1="Luis")
    crear_contrato(
        usuario_liquida, ok, catalogos_mensual, salario_basico=Decimal("1500000")
    )
    contrato_fail = crear_contrato(
        usuario_liquida,
        fail,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
        entidades_listo=False,
    )
    encabezado = LiquidacionService.crear_borrador(
        usuario_liquida,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    encabezado = LiquidacionService.liquidar_lote(usuario_liquida, encabezado.pk)
    assert encabezado.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL
    contrato_fail.entidad_eps = catalogos_mensual["entidad_eps"]
    contrato_fail.entidad_afp = catalogos_mensual["entidad_afp"]
    contrato_fail.entidad_cesantia = catalogos_mensual["entidad_cesantia"]
    contrato_fail.entidad_ccf = catalogos_mensual["entidad_ccf"]
    contrato_fail.riesgo_arl = catalogos_mensual["riesgo_arl"]
    contrato_fail.save(
        update_fields=[
            "entidad_eps",
            "entidad_afp",
            "entidad_cesantia",
            "entidad_ccf",
            "riesgo_arl",
        ]
    )
    encabezado = LiquidacionService.liquidar_pendientes(usuario_liquida, encabezado.pk)
    encabezado.refresh_from_db()
    assert encabezado.estado == EstadoNominaChoices.LIQUIDADA
    det_fail = encabezado.detalles.get(empleado=fail)
    assert det_fail.estado == EstadoNominaChoices.LIQUIDADA
    assert not det_fail.error_liquidacion


@pytest.mark.django_db
def test_reliquidar_fila_actualiza_snapshot(usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "300100205", nombre1="Reliq")
    contrato = crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    encabezado = LiquidacionService.crear_borrador(
        usuario_liquida,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=encabezado.fecha_inicio,
        fecha_fin=encabezado.fecha_fin,
        tipo_nomina_id=encabezado.tipo_nomina_id,
    )
    neto_antes = detalle.neto
    ids_antes = set(
        NominaConceptoCalculado.objects.filter(detalle=detalle).values_list(
            "id", flat=True
        )
    )
    SueldoEmpleado.objects.filter(contrato=contrato).update(
        basico=Decimal("1600000.00")
    )
    contrato.salario_basico = Decimal("1600000.00")
    contrato.save(update_fields=["salario_basico"])
    detalle = LiquidacionService.reliquidar_detalle(
        usuario_liquida, encabezado.pk, detalle.pk
    )
    ids_despues = set(
        NominaConceptoCalculado.objects.filter(detalle=detalle).values_list(
            "id", flat=True
        )
    )
    assert detalle.estado == EstadoNominaChoices.LIQUIDADA
    assert detalle.neto != neto_antes
    assert ids_antes.isdisjoint(ids_despues)


@pytest.mark.django_db
def test_devolver_exige_reabrir(usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "300100206", nombre1="Reab")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    encabezado = LiquidacionService.crear_borrador(
        usuario_liquida,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    LiquidacionService.liquidar_lote(usuario_liquida, encabezado.pk)
    encabezado.refresh_from_db()
    with pytest.raises(NominaPermissionError):
        LiquidacionService.devolver_borrador(usuario_liquida, encabezado.pk)
    _grant_reabrir(usuario_liquida)
    usuario_liquida = type(usuario_liquida).objects.get(pk=usuario_liquida.pk)
    assert usuario_liquida.has_perm("nomina.reabrir")
    encabezado = LiquidacionService.devolver_borrador(usuario_liquida, encabezado.pk)
    assert encabezado.estado == EstadoNominaChoices.BORRADOR
    assert (
        NominaDetalle.objects.filter(encabezado=encabezado)
        .exclude(estado=EstadoNominaChoices.BORRADOR)
        .count()
        == 0
    )
