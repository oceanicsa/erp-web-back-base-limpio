# pylint: disable=redefined-outer-name
"""CRUD NominaNovedad: valor resuelto y bloqueo por período liquidado."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import (
    DiaFestivo,
    EstadoNominaChoices,
    NominaConcepto,
    NominaNovedad,
    NominaNovedadPila,
    TipoNovedadPila,
)
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.novedad_service import (
    MSG_INCAPACIDAD_EN_PILA,
    MSG_PERIODO_BLOQUEADO,
    NovedadService,
)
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
        descripcion="Administración test",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


@pytest.fixture
def usuario_novedades(nomina_user):
    return grant_nomina_permissions(
        nomina_user,
        "add_nominanovedad",
        "change_nominanovedad",
        "delete_nominanovedad",
        "view_nominanovedad",
        "liquidar",
        "view_nominaencabezado",
        "add_nominaencabezado",
        "reabrir",
    )


def _payload_he(empleado, hedo):
    return {
        "empleado": empleado,
        "concepto": hedo,
        "fecha_inicio": PERIODO[0],
        "fecha_fin": PERIODO[1],
        "cantidad": Decimal("10"),
        "valor": Decimal("40000"),
    }


@pytest.mark.django_db
def test_incapacidad_laboral_no_se_captura_como_novedad(
    usuario_novedades, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100299")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
    )
    concepto, _ = NominaConcepto.objects.update_or_create(
        codigo="INCAPACIDAD_LABORAL",
        defaults={
            "nombre": "Incapacidad laboral",
            "descripcion": "Incapacidad laboral",
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
            "es_sistema": True,
            "activo": True,
        },
    )
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.crear(
            usuario_novedades,
            {
                "empleado": empleado,
                "concepto": concepto,
                "fecha_inicio": PERIODO[0],
                "fecha_fin": PERIODO[0],
                "cantidad": Decimal("5"),
            },
        )
    assert MSG_INCAPACIDAD_EN_PILA in str(exc.value.detail)


@pytest.mark.django_db
def test_crear_he_precalcula_valor_resuelto(usuario_novedades, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100201")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    novedad = NovedadService.crear(usuario_novedades, _payload_he(empleado, hedo))
    assert novedad.valor is None
    assert novedad.valor_resuelto == Decimal("125000.00")


@pytest.mark.django_db
def test_crear_bono_manual(usuario_novedades, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100202")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    bono = NominaConcepto.objects.get(codigo="BONO_MANUAL")
    novedad = NovedadService.crear(
        usuario_novedades,
        {
            "empleado": empleado,
            "concepto": bono,
            "fecha_inicio": PERIODO[0],
            "fecha_fin": PERIODO[1],
            "valor": Decimal("50000"),
        },
    )
    assert novedad.valor_resuelto == Decimal("50000")


@pytest.mark.django_db
def test_rechaza_concepto_automatico(usuario_novedades, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100203")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    salario = NominaConcepto.objects.get(codigo="SALARIO")
    with pytest.raises(NominaValidationError):
        NovedadService.crear(
            usuario_novedades,
            {
                "empleado": empleado,
                "concepto": salario,
                "fecha_inicio": PERIODO[0],
                "fecha_fin": PERIODO[1],
                "valor": Decimal("1"),
            },
        )


@pytest.mark.django_db
def test_bloqueo_crear_cuando_liquidada(usuario_novedades, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100204")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    encabezado = LiquidacionService.crear_borrador(
        usuario_novedades,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    LiquidacionService.liquidar_lote(usuario_novedades, encabezado.pk)
    encabezado.refresh_from_db()
    assert encabezado.estado == EstadoNominaChoices.LIQUIDADA
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.crear(usuario_novedades, _payload_he(empleado, hedo))
    assert MSG_PERIODO_BLOQUEADO in str(exc.value.detail)


@pytest.mark.django_db
def test_bloqueo_crear_dia_dentro_del_mes_liquidado(
    usuario_novedades, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100209")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    encabezado = LiquidacionService.crear_borrador(
        usuario_novedades,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    LiquidacionService.liquidar_lote(usuario_novedades, encabezado.pk)
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.crear(
            usuario_novedades,
            {
                "empleado": empleado,
                "concepto": hedo,
                "fecha_inicio": date(2026, 9, 15),
                "fecha_fin": date(2026, 9, 15),
                "cantidad": Decimal("2"),
            },
        )
    assert MSG_PERIODO_BLOQUEADO in str(exc.value.detail)


@pytest.mark.django_db
def test_bloqueo_editar_novedad_de_un_dia_cuando_liquidada(
    usuario_novedades, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100210")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    novedad = NovedadService.crear(
        usuario_novedades,
        {
            "empleado": empleado,
            "concepto": hedo,
            "fecha_inicio": date(2026, 9, 10),
            "fecha_fin": date(2026, 9, 12),
            "cantidad": Decimal("2"),
        },
    )
    encabezado = LiquidacionService.crear_borrador(
        usuario_novedades,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    LiquidacionService.liquidar_lote(usuario_novedades, encabezado.pk)
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.actualizar(
            usuario_novedades,
            novedad.pk,
            {"observacion": "no debe guardarse"},
        )
    assert MSG_PERIODO_BLOQUEADO in str(exc.value.detail)
    novedad.refresh_from_db()
    assert novedad.observacion == ""


@pytest.mark.django_db
def test_bloqueo_crear_cuando_liquidada_parcial(usuario_novedades, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(
        usuario_novedades, "910100206", nombre1="Novedad Parcial A"
    )
    otro = crear_empleado(usuario_novedades, "910100207", nombre1="Novedad Parcial B")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    crear_contrato(
        usuario_novedades,
        otro,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
        entidades_listo=False,
    )
    encabezado = LiquidacionService.crear_borrador(
        usuario_novedades,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    LiquidacionService.liquidar_lote(usuario_novedades, encabezado.pk)
    encabezado.refresh_from_db()
    assert encabezado.estado == EstadoNominaChoices.LIQUIDADA_PARCIAL
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.crear(usuario_novedades, _payload_he(empleado, hedo))
    assert MSG_PERIODO_BLOQUEADO in str(exc.value.detail)


@pytest.mark.django_db
def test_crear_ok_tras_devolver_borrador(usuario_novedades, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100205")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    encabezado = LiquidacionService.crear_borrador(
        usuario_novedades,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    LiquidacionService.liquidar_lote(usuario_novedades, encabezado.pk)
    LiquidacionService.devolver_borrador(usuario_novedades, encabezado.pk)
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    novedad = NovedadService.crear(usuario_novedades, _payload_he(empleado, hedo))
    assert isinstance(novedad, NominaNovedad)
    assert novedad.valor_resuelto == Decimal("125000.00")


@pytest.mark.django_db
def test_bloqueo_actualizar_fechas_cuando_liquidada(
    usuario_novedades, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100208")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    novedad = NovedadService.crear(usuario_novedades, _payload_he(empleado, hedo))
    encabezado = LiquidacionService.crear_borrador(
        usuario_novedades,
        tipo_nomina_id=catalogos_mensual["tipo_nomina"].pk,
        anio=2026,
        mes=9,
        quincena=None,
        nombre="Nomina prueba",
    )
    LiquidacionService.liquidar_lote(usuario_novedades, encabezado.pk)
    octubre = (date(2026, 10, 1), date(2026, 10, 31))
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.actualizar(
            usuario_novedades,
            novedad.pk,
            {"fecha_inicio": octubre[0], "fecha_fin": octubre[1]},
        )
    assert MSG_PERIODO_BLOQUEADO in str(exc.value.detail)


def _assert_concepto_clase_empleado(exc):
    error = exc.value.detail["errors"][0]
    assert error["field"] == "concepto"
    assert error["message"] == "El concepto debe ser de clase empleado"


@pytest.mark.django_db
def test_crear_rechaza_concepto_empleador_o_provision(
    usuario_novedades, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100211")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    for codigo in ("SALUD_PAT", "CESANTIAS"):
        concepto = NominaConcepto.objects.get(codigo=codigo)
        with pytest.raises(NominaValidationError) as exc:
            NovedadService.crear(
                usuario_novedades,
                {
                    "empleado": empleado,
                    "concepto": concepto,
                    "fecha_inicio": PERIODO[0],
                    "fecha_fin": PERIODO[1],
                    "valor": Decimal("1"),
                },
            )
        _assert_concepto_clase_empleado(exc)
    assert NominaNovedad.objects.count() == 0


@pytest.mark.django_db
def test_actualizar_rechaza_concepto_empleador_o_provision(
    usuario_novedades, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100212")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    bono = NominaConcepto.objects.get(codigo="BONO_MANUAL")
    novedad = NovedadService.crear(
        usuario_novedades,
        {
            "empleado": empleado,
            "concepto": bono,
            "fecha_inicio": PERIODO[0],
            "fecha_fin": PERIODO[1],
            "valor": Decimal("50000"),
        },
    )
    for codigo in ("SALUD_PAT", "CESANTIAS"):
        concepto = NominaConcepto.objects.get(codigo=codigo)
        with pytest.raises(NominaValidationError) as exc:
            NovedadService.actualizar(
                usuario_novedades,
                novedad.pk,
                {"concepto": concepto},
            )
        _assert_concepto_clase_empleado(exc)
    novedad.refresh_from_db()
    assert novedad.concepto_id == bono.pk


def _concepto_he(codigo: str) -> NominaConcepto:
    concepto, _ = NominaConcepto.objects.update_or_create(
        codigo=codigo,
        defaults={
            "nombre": codigo,
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": True,
            "afecta_ibc": True,
            "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
            "recargo_pct": Decimal("75"),
            "es_sistema": True,
            "emite_d2": False,
            "activo": True,
        },
    )
    return concepto


def _incapacidad(empleado, inicio, fin):
    tipo, _ = TipoNovedadPila.objects.get_or_create(
        codigo="INC",
        defaults={"descripcion": "Incapacidad"},
    )
    NominaNovedadPila.objects.create(
        tipo=tipo,
        empleado=empleado,
        anio=inicio.year,
        mes=inicio.month,
        fecha_inicio=inicio,
        fecha_fin=fin,
        dias=(fin - inicio).days + 1,
    )


@pytest.mark.django_db
def test_hedo_en_el_dia_de_incapacidad_no_se_guarda(
    usuario_novedades, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100501")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    _incapacidad(empleado, date(2026, 9, 1), date(2026, 9, 1))
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.crear(
            usuario_novedades,
            {
                "empleado": empleado,
                "concepto": hedo,
                "fecha_inicio": date(2026, 9, 1),
                "fecha_fin": date(2026, 9, 1),
                "cantidad": Decimal("2"),
            },
        )
    assert "2026-09-01" in str(exc.value.detail)
    assert NominaNovedad.objects.filter(empleado=empleado).count() == 0


@pytest.mark.django_db
def test_hedf_un_martes_falla_y_un_domingo_pasa(usuario_novedades, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100502")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    hedf = _concepto_he("HEDF")
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.crear(
            usuario_novedades,
            {
                "empleado": empleado,
                "concepto": hedf,
                "fecha_inicio": date(2026, 9, 1),
                "fecha_fin": date(2026, 9, 1),
                "cantidad": Decimal("2"),
            },
        )
    assert "HEDF" in str(exc.value.detail)
    novedad = NovedadService.crear(
        usuario_novedades,
        {
            "empleado": empleado,
            "concepto": hedf,
            "fecha_inicio": date(2026, 9, 6),
            "fecha_fin": date(2026, 9, 6),
            "cantidad": Decimal("2"),
        },
    )
    assert novedad.pk
    DiaFestivo.objects.create(
        fecha=date(2026, 9, 8),
        descripcion="Festivo de prueba",
        activo=True,
    )
    en_festivo = NovedadService.crear(
        usuario_novedades,
        {
            "empleado": empleado,
            "concepto": hedf,
            "fecha_inicio": date(2026, 9, 8),
            "fecha_fin": date(2026, 9, 8),
            "cantidad": Decimal("1"),
        },
    )
    assert en_festivo.fecha_inicio == date(2026, 9, 8)


@pytest.mark.django_db
def test_actualizar_hedo_sobre_incapacidad_falla(usuario_novedades, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_novedades, "910100503")
    crear_contrato(
        usuario_novedades,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    novedad = NovedadService.crear(
        usuario_novedades,
        {
            "empleado": empleado,
            "concepto": hedo,
            "fecha_inicio": date(2026, 9, 2),
            "fecha_fin": date(2026, 9, 2),
            "cantidad": Decimal("2"),
        },
    )
    _incapacidad(empleado, date(2026, 9, 3), date(2026, 9, 3))
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.actualizar(
            usuario_novedades,
            novedad.pk,
            {
                "fecha_inicio": date(2026, 9, 3),
                "fecha_fin": date(2026, 9, 3),
            },
        )
    assert "2026-09-03" in str(exc.value.detail)
    novedad.refresh_from_db()
    assert novedad.fecha_inicio == date(2026, 9, 2)
