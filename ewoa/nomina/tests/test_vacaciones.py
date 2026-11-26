# pylint: disable=redefined-outer-name
from datetime import date, timedelta
from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import (
    DiaFestivo,
    EstadoNominaChoices,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEncabezado,
    NominaNovedad,
    NominaNovedadPila,
    ProvisionMovimiento,
    TipoNovedadPila,
    TipoProvisionMovimiento,
    TipoVacacionMovimiento,
    VacacionMovimiento,
)
from ewoa.nomina.services.liquidacion_contrato_service import LiquidacionContratoService
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.novedad_service import NovedadService
from ewoa.nomina.services.pila.novedades import NovedadPilaService
from ewoa.nomina.services.vacacion_service import VacacionService
from ewoa.nomina.services.vacaciones_dias import (
    anios_cumplidos,
    dias_a_liquidar,
    dias_disponibles,
    fecha_fin_disfrute,
)
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import RetiroMotivoFactory, TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import (
    seed_catalogos_liquidacion,
    seed_conceptos_vacaciones,
    seed_fsp,
    seed_retencion,
    seed_uvt,
    seed_valores_ley,
)

LUNES = date(2026, 3, 16)
INGRESO_ANIO = date(2025, 3, 16)
MSG_VACACIONES = "Las vacaciones se registran en el proceso de vacaciones."
SALARIO_MES = Decimal("3000000.00")


def test_sabado_cuenta_y_domingo_no():
    # Monday 16 Mar 2026, 15 business days, no holiday: Wednesday 1 Apr.
    assert fecha_fin_disfrute(date(2026, 3, 16), 15, set()) == date(2026, 4, 1)
    # Monday 23 Mar is a holiday, so the 15th business day moves to Thursday 2 Apr.
    festivos = {date(2026, 3, 23)}
    assert fecha_fin_disfrute(date(2026, 3, 16), 15, festivos) == date(2026, 4, 2)


def test_el_derecho_nace_el_dia_del_aniversario():
    ingreso = date(2025, 3, 15)
    assert anios_cumplidos(ingreso, date(2026, 3, 14)) == 0
    assert anios_cumplidos(ingreso, date(2026, 3, 15)) == 1
    assert dias_disponibles(ingreso, date(2026, 1, 10), tomados=4) == -4
    assert dias_disponibles(ingreso, date(2026, 3, 15), tomados=4) == 11


def test_bisiesto_cae_en_febrero_28():
    assert anios_cumplidos(date(2024, 2, 29), date(2025, 2, 28)) == 1


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Mensual vacaciones",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


@pytest.fixture
def conceptos_vacaciones(db):
    seed_conceptos_vacaciones()


def _alta(  # pylint: disable=too-many-arguments
    user, catalogos, identificacion, nombre, apellido, ingreso, **contrato_kwargs
):
    empleado = crear_empleado(
        user,
        identificacion,
        nombre1=nombre,
        apellido1=apellido,
    )
    contrato = crear_contrato(
        user,
        empleado,
        catalogos,
        fecha_ingreso=ingreso,
        **contrato_kwargs,
    )
    return empleado, contrato


def _mensaje(exc) -> str:
    return exc.value.detail["message"]


def _puede_liquidar(user):
    return grant_nomina_permissions(
        user,
        "add_nominanovedad",
        "liquidar",
    )


def _vacacion_registrada(user, contrato, codigo):
    if codigo == "VACACIONES":
        return VacacionService.disfrutar(user, contrato.pk, LUNES, 5)
    return VacacionService.pagar_dinero(user, contrato.pk, LUNES, 3)


def _pago_vacaciones(detalle):
    return ProvisionMovimiento.objects.get(
        detalle=detalle,
        codigo="VACACIONES_PROV",
        tipo=TipoProvisionMovimiento.PAGO,
    )


@pytest.mark.django_db
def test_cinco_dias_desde_lunes_guardan_novedad_y_pila(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200001",
        "Marta",
        "Lunes",
        INGRESO_ANIO,
    )
    movimiento = VacacionService.disfrutar(nomina_user, contrato.pk, LUNES, 5)
    fin = date(2026, 3, 20)

    assert movimiento.dias_habiles == 5
    assert movimiento.dias_calendario == 5
    assert movimiento.fecha_fin == fin
    assert movimiento.fecha_fin.weekday() == 4
    assert movimiento.novedad_id is not None
    assert movimiento.novedad.generada_por_detalle_id is None

    novedad = NominaNovedad.objects.get(pk=movimiento.novedad_id)
    assert novedad.concepto.codigo == "VACACIONES"
    assert novedad.fecha_inicio == LUNES
    assert novedad.fecha_fin == fin
    assert novedad.cantidad == Decimal("5")
    assert NominaNovedad.objects.filter(empleado=contrato.empleado).count() == 1

    pila = NominaNovedadPila.objects.get(empleado=contrato.empleado)
    assert pila.tipo.codigo == "VAC"
    assert (pila.anio, pila.mes) == (2026, 3)
    assert pila.fecha_inicio == LUNES
    assert pila.fecha_fin == fin
    assert pila.dias == 5


@pytest.mark.django_db
def test_el_domingo_entra_en_el_calendario(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    # Friday 13 Mar 2026, 5 business days: Sunday 15 is inside, end Wednesday.
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200002",
        "Nora",
        "Domingo",
        date(2025, 3, 13),
    )
    inicio = date(2026, 3, 13)
    movimiento = VacacionService.disfrutar(nomina_user, contrato.pk, inicio, 5)
    assert movimiento.dias_habiles == 5
    assert movimiento.dias_calendario == 6
    assert movimiento.fecha_fin == date(2026, 3, 18)
    assert date(2026, 3, 15).weekday() == 6
    assert inicio <= date(2026, 3, 15) <= movimiento.fecha_fin


@pytest.mark.django_db
def test_un_festivo_lleva_el_fin_al_sabado(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    DiaFestivo.objects.create(
        fecha=date(2026, 3, 17),
        descripcion="Festivo vacaciones marzo",
        activo=True,
    )
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200003",
        "Vera",
        "Festivo",
        INGRESO_ANIO,
    )
    movimiento = VacacionService.disfrutar(nomina_user, contrato.pk, LUNES, 5)
    assert movimiento.dias_habiles == 5
    assert movimiento.dias_calendario == 6
    assert movimiento.fecha_fin == date(2026, 3, 21)
    assert movimiento.fecha_fin.weekday() == 5


@pytest.mark.django_db
def test_el_cruce_de_mes_parte_la_pila_y_deja_una_novedad(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200004",
        "Olga",
        "Mes",
        date(2025, 3, 30),
    )
    inicio = date(2026, 3, 30)
    movimiento = VacacionService.disfrutar(nomina_user, contrato.pk, inicio, 5)
    fin = date(2026, 4, 3)
    assert movimiento.fecha_fin == fin
    assert movimiento.dias_calendario == 5

    novedades = NominaNovedad.objects.filter(empleado=contrato.empleado)
    assert novedades.count() == 1
    assert novedades.get().fecha_inicio == inicio
    assert novedades.get().fecha_fin == fin
    assert novedades.get().cantidad == Decimal("5")

    filas = list(
        NominaNovedadPila.objects.filter(empleado=contrato.empleado).order_by(
            "anio", "mes"
        )
    )
    assert len(filas) == 2
    assert (filas[0].anio, filas[0].mes) == (2026, 3)
    assert filas[0].fecha_inicio == date(2026, 3, 30)
    assert filas[0].fecha_fin == date(2026, 3, 31)
    assert filas[0].dias == 2
    assert filas[0].tipo.codigo == "VAC"
    assert (filas[1].anio, filas[1].mes) == (2026, 4)
    assert filas[1].fecha_inicio == date(2026, 4, 1)
    assert filas[1].fecha_fin == fin
    assert filas[1].dias == 3


@pytest.mark.django_db
def test_cuatro_dias_antes_del_aniversario_quedan_en_menos(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200005",
        "Pablo",
        "Adelanto",
        date(2026, 6, 1),
    )
    VacacionService.disfrutar(nomina_user, contrato.pk, date(2026, 6, 1), 4)
    consulta = VacacionService.consultar(contrato.pk, date(2026, 12, 1))
    assert consulta["dias"] == -4
    assert consulta["adelantados"] is True
    assert consulta["anios"] == 0
    assert consulta["movimientos"][0]["dias_habiles"] == 4


@pytest.mark.django_db
def test_sin_fecha_el_disfrute_futuro_ya_resta(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    hoy = date.today()
    inicio = hoy + timedelta(days=40)
    inicio += timedelta(days=(7 - inicio.weekday()) % 7)
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200006",
        "Ulises",
        "Futuro",
        date(hoy.year - 2, 1, 10),
    )
    VacacionService.disfrutar(nomina_user, contrato.pk, inicio, 5)
    al_hoy = VacacionService.consultar(contrato.pk, hoy)
    todo = VacacionService.consultar(contrato.pk)
    assert todo["dias"] == al_hoy["dias"] - 5
    assert todo["movimientos"][0]["tipo"] == "disfrute"
    assert todo["movimientos"][0]["fecha_fin"] is not None


@pytest.mark.django_db
def test_pagar_ocho_no_crea_nada_y_siete_si(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200007",
        "Quique",
        "Dinero",
        INGRESO_ANIO,
    )
    fecha = date(2026, 4, 7)
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.pagar_dinero(nomina_user, contrato.pk, fecha, 8)
    assert _mensaje(exc) == "En dinero se pueden pagar hasta 7 días."
    assert VacacionMovimiento.objects.count() == 0
    assert NominaNovedad.objects.filter(empleado=contrato.empleado).count() == 0

    movimiento = VacacionService.pagar_dinero(nomina_user, contrato.pk, fecha, 7)
    assert movimiento.fecha_fin is None
    assert movimiento.dias_calendario == 0
    assert movimiento.dias_habiles == 7
    assert movimiento.tipo == "dinero"
    novedad = movimiento.novedad
    assert novedad.concepto.codigo == "VACACIONES_DINERO"
    assert novedad.cantidad == Decimal("7")
    assert novedad.fecha_inicio == fecha
    assert novedad.fecha_fin == fecha
    assert not NominaNovedadPila.objects.filter(
        empleado=contrato.empleado, tipo__codigo="VAC"
    ).exists()
    consulta = VacacionService.consultar(contrato.pk, fecha)
    assert consulta["dias"] == 8
    assert consulta["movimientos"][0]["tipo"] == "dinero"
    assert consulta["movimientos"][0]["fecha_fin"] is None
    assert consulta["movimientos"][0]["dias_calendario"] == 0


@pytest.mark.django_db
def test_el_segundo_disfrute_no_puede_cruzarse(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200008",
        "Rosa",
        "Cruce",
        INGRESO_ANIO,
    )
    VacacionService.disfrutar(nomina_user, contrato.pk, LUNES, 5)
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.disfrutar(nomina_user, contrato.pk, date(2026, 3, 18), 2)
    assert _mensaje(exc) == "El disfrute se cruza con otro ya registrado."
    assert VacacionMovimiento.objects.filter(contrato=contrato).count() == 1
    assert NominaNovedad.objects.filter(empleado=contrato.empleado).count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("codigo", ["INC", "IRL", "LMA"])
def test_el_disfrute_no_cruza_incapacidad_ni_licencia(
    nomina_user, catalogos_mensual, conceptos_vacaciones, codigo
):
    empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        f"9102001{codigo}",
        "Sara",
        codigo,
        INGRESO_ANIO,
    )
    tipo = TipoNovedadPila.objects.get(codigo=codigo)
    NominaNovedadPila.objects.create(
        tipo=tipo,
        empleado=empleado,
        anio=2026,
        mes=3,
        fecha_inicio=date(2026, 3, 18),
        fecha_fin=date(2026, 3, 18),
        dias=1,
    )
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.disfrutar(nomina_user, contrato.pk, LUNES, 5)
    assert _mensaje(exc) == ("Esos días se cruzan con una incapacidad o una licencia.")
    assert VacacionMovimiento.objects.filter(contrato=contrato).count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "estado",
    [EstadoNominaChoices.LIQUIDADA, EstadoNominaChoices.ENVIADA_DIAN],
)
def test_no_se_disfruta_sobre_nomina_cerrada(
    nomina_user, catalogos_mensual, conceptos_vacaciones, estado
):
    empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        f"9102002{estado}",
        "Tomas",
        estado[:8],
        INGRESO_ANIO,
    )
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=catalogos_mensual["tipo_nomina"],
        nombre=f"Nómina {estado}",
        fecha_inicio=date(2026, 3, 1),
        fecha_fin=date(2026, 3, 31),
        estado=estado,
    )
    NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=estado,
    )
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.disfrutar(nomina_user, contrato.pk, LUNES, 5)
    assert _mensaje(exc) == (
        "La nómina de esos días ya está liquidada. Devuélvala a borrador."
    )
    assert VacacionMovimiento.objects.filter(contrato=contrato).count() == 0


@pytest.mark.django_db
def test_el_borrador_no_bloquea_el_disfrute(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200009",
        "Iria",
        "Borrador",
        INGRESO_ANIO,
    )
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=catalogos_mensual["tipo_nomina"],
        nombre="Nómina borrador vacaciones",
        fecha_inicio=date(2026, 3, 1),
        fecha_fin=date(2026, 3, 31),
        estado=EstadoNominaChoices.BORRADOR,
    )
    NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.BORRADOR,
    )
    movimiento = VacacionService.disfrutar(nomina_user, contrato.pk, LUNES, 1)
    assert movimiento.dias_habiles == 1


@pytest.mark.django_db
def test_el_disfrute_no_empieza_antes_del_ingreso(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200010",
        "Wendy",
        "Ingreso",
        INGRESO_ANIO,
    )
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.disfrutar(nomina_user, contrato.pk, date(2025, 3, 15), 1)
    assert _mensaje(exc) == (
        "El disfrute no puede empezar antes de la fecha de ingreso."
    )
    assert VacacionMovimiento.objects.filter(contrato=contrato).count() == 0


@pytest.mark.django_db
def test_el_dinero_no_cae_en_nomina_cerrada(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200011",
        "Ximena",
        "Cerrada",
        INGRESO_ANIO,
    )
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=catalogos_mensual["tipo_nomina"],
        nombre="Nómina cerrada dinero",
        fecha_inicio=date(2026, 4, 1),
        fecha_fin=date(2026, 4, 30),
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.pagar_dinero(nomina_user, contrato.pk, date(2026, 4, 7), 3)
    assert _mensaje(exc) == (
        "La nómina de esos días ya está liquidada. Devuélvala a borrador."
    )
    assert VacacionMovimiento.objects.filter(contrato=contrato).count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("codigo", "identificacion"),
    [("VACACIONES", "910200301"), ("VACACIONES_DINERO", "910200302")],
)
def test_la_novedad_de_vacaciones_no_se_digita(
    nomina_user, catalogos_mensual, conceptos_vacaciones, codigo, identificacion
):
    user = _puede_liquidar(nomina_user)
    empleado, _contrato = _alta(
        user,
        catalogos_mensual,
        identificacion,
        "Pablo",
        "Manual",
        INGRESO_ANIO,
    )
    concepto = NominaConcepto.objects.get(codigo=codigo)
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.crear(
            user,
            {
                "empleado": empleado,
                "concepto": concepto,
                "fecha_inicio": LUNES,
                "fecha_fin": date(2026, 3, 20),
                "cantidad": Decimal("5"),
            },
        )
    assert _mensaje(exc) == MSG_VACACIONES
    assert NominaNovedad.objects.filter(empleado=empleado).count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("codigo", "identificacion"),
    [("VACACIONES", "910200308"), ("VACACIONES_DINERO", "910200309")],
)
def test_actualizar_no_cambia_el_concepto_a_vacaciones(
    nomina_user, catalogos_mensual, conceptos_vacaciones, codigo, identificacion
):
    seed_catalogos_liquidacion()
    user = grant_nomina_permissions(
        nomina_user,
        "add_nominanovedad",
        "change_nominanovedad",
    )
    empleado, _contrato = _alta(
        user,
        catalogos_mensual,
        identificacion,
        "Tomas",
        "Cambio",
        INGRESO_ANIO,
    )
    bono = NominaConcepto.objects.get(codigo="BONO_MANUAL")
    novedad = NovedadService.crear(
        user,
        {
            "empleado": empleado,
            "concepto": bono,
            "fecha_inicio": LUNES,
            "fecha_fin": LUNES,
            "valor": Decimal("50000"),
        },
    )
    vacaciones = NominaConcepto.objects.get(codigo=codigo)
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.actualizar(
            user,
            novedad.pk,
            {"concepto": vacaciones, "cantidad": Decimal("5")},
        )
    assert _mensaje(exc) == MSG_VACACIONES
    novedad.refresh_from_db()
    assert novedad.concepto_id == bono.pk


@pytest.mark.django_db
def test_la_pila_vac_no_se_digita(nomina_user, catalogos_mensual, conceptos_vacaciones):
    user = _puede_liquidar(nomina_user)
    empleado, _contrato = _alta(
        user,
        catalogos_mensual,
        "910200305",
        "Queta",
        "Planilla",
        INGRESO_ANIO,
    )
    tipo = TipoNovedadPila.objects.get(codigo="VAC")
    with pytest.raises(NominaValidationError) as exc:
        NovedadPilaService.crear(
            user,
            tipo_id=tipo.pk,
            empleado_id=empleado.pk,
            fecha_inicio=LUNES,
            fecha_fin=date(2026, 3, 20),
        )
    assert _mensaje(exc) == MSG_VACACIONES
    assert not NominaNovedadPila.objects.filter(empleado=empleado).exists()


@pytest.mark.django_db
def test_el_disfrute_de_seis_dias_paga_la_provision(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    user = _puede_liquidar(nomina_user)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200306",
        "Ramiro",
        "Seis",
        INGRESO_ANIO,
        salario_basico=SALARIO_MES,
    )
    # Viernes 13 mar 2026, 5 hábiles: el domingo queda dentro, 6 de calendario.
    VacacionService.disfrutar(user, contrato.pk, date(2026, 3, 13), 5)
    detalle = LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 3, 1),
        fecha_fin=date(2026, 3, 31),
    )
    linea = detalle.conceptos_calculados.get(codigo="VACACIONES")
    pago = _pago_vacaciones(detalle)
    causado = ProvisionMovimiento.objects.get(
        detalle=detalle,
        codigo="VACACIONES_PROV",
        tipo=TipoProvisionMovimiento.CAUSACION,
    )
    assert linea.cantidad == Decimal("6")
    assert pago.valor == linea.valor
    assert pago.detalle_id == detalle.pk
    assert pago.valor > causado.valor

    otra = LiquidacionService.reliquidar_detalle(
        user, detalle.encabezado_id, detalle.pk
    )
    pagos = ProvisionMovimiento.objects.filter(
        empleado=empleado,
        codigo="VACACIONES_PROV",
        tipo=TipoProvisionMovimiento.PAGO,
    )
    assert pagos.count() == 1
    assert pagos.get().detalle_id == otra.pk
    vacaciones = otra.conceptos_calculados.get(codigo="VACACIONES")
    assert pagos.get().valor == vacaciones.valor


@pytest.mark.django_db
def test_el_dinero_tambien_abona_la_provision(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    user = _puede_liquidar(nomina_user)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200307",
        "Silvia",
        "Pesos",
        INGRESO_ANIO,
        salario_basico=SALARIO_MES,
    )
    VacacionService.pagar_dinero(user, contrato.pk, date(2026, 4, 7), 3)
    detalle = LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 4, 1),
        fecha_fin=date(2026, 4, 30),
    )
    linea = detalle.conceptos_calculados.get(codigo="VACACIONES_DINERO")
    pago = _pago_vacaciones(detalle)
    assert linea.valor > 0
    assert pago.valor == linea.valor
    assert pago.detalle_id == detalle.pk
    assert not detalle.conceptos_calculados.filter(codigo="VACACIONES").exists()


def _sembrar_anios(*anios: int) -> None:
    for anio in anios:
        dia = date(anio, 1, 1)
        seed_valores_ley(fecha=dia)
        seed_uvt(anio=anio)
        seed_retencion(fecha=dia)
        seed_fsp(fecha=dia)


def _cerrar(user, empleado, fecha_retiro: date) -> dict:
    motivo = RetiroMotivoFactory()
    return LiquidacionContratoService.ejecutar(
        user,
        empleado_id=empleado.pk,
        fecha_retiro=fecha_retiro,
        retiro_motivo_id=motivo.pk,
    )


@pytest.mark.django_db
def test_el_cierre_paga_quince_dias_habiles(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    _sembrar_anios(2025)
    user = _puede_liquidar(nomina_user)
    ingreso = date(2025, 3, 16)
    retiro = date(2026, 3, 16)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200401",
        "Elena",
        "Cierre",
        ingreso,
        salario_basico=SALARIO_MES,
    )

    respuesta = _cerrar(user, empleado, retiro)

    cierre = VacacionMovimiento.objects.get(
        contrato=contrato,
        tipo=TipoVacacionMovimiento.CIERRE,
    )
    assert cierre.dias_habiles == 15
    assert cierre.dias_calendario == 0
    assert cierre.fecha_inicio == retiro
    assert cierre.fecha_fin is None
    assert cierre.liquidacion_contrato_id == respuesta["id"]
    novedad = cierre.novedad
    assert novedad.concepto.codigo == "VACACIONES_DINERO"
    assert novedad.fecha_inicio == retiro
    assert novedad.fecha_fin == retiro
    assert novedad.cantidad == Decimal("15")
    linea = NominaConceptoCalculado.objects.get(
        detalle__empleado=empleado,
        codigo="VACACIONES_DINERO",
    )
    assert linea.cantidad == Decimal("15")
    assert linea.valor == SALARIO_MES / Decimal("30") * Decimal("15")
    assert not ProvisionMovimiento.objects.filter(
        liquidacion_contrato_id=respuesta["id"],
        codigo="VACACIONES_PROV",
    ).exists()


@pytest.mark.django_db
def test_el_cierre_no_paga_un_saldo_negativo(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    user = _puede_liquidar(nomina_user)
    ingreso = date(2026, 3, 1)
    retiro = date(2026, 3, 20)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200402",
        "Felipe",
        "Adelanto",
        ingreso,
        salario_basico=SALARIO_MES,
    )
    VacacionService.disfrutar(user, contrato.pk, date(2026, 3, 2), 3)
    assert dias_disponibles(ingreso, retiro, tomados=3) == -3
    assert dias_a_liquidar(ingreso, retiro, tomados=3) == Decimal("0")

    _cerrar(user, empleado, retiro)

    assert not VacacionMovimiento.objects.filter(
        contrato=contrato,
        tipo=TipoVacacionMovimiento.CIERRE,
    ).exists()
    assert not NominaNovedad.objects.filter(
        empleado=empleado,
        concepto__codigo="VACACIONES_DINERO",
    ).exists()
    assert not NominaConceptoCalculado.objects.filter(
        detalle__empleado=empleado,
        codigo="VACACIONES_DINERO",
    ).exists()


@pytest.mark.django_db
def test_el_cierre_paga_siete_y_medio_en_seis_meses(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    _sembrar_anios(2026)
    user = _puede_liquidar(nomina_user)
    ingreso = date(2026, 1, 1)
    retiro = date(2026, 7, 1)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200412",
        "Vera",
        "Fraccion",
        ingreso,
        salario_basico=SALARIO_MES,
    )

    respuesta = _cerrar(user, empleado, retiro)

    cierre = VacacionMovimiento.objects.get(
        contrato=contrato,
        tipo=TipoVacacionMovimiento.CIERRE,
    )
    assert cierre.dias_habiles == Decimal("7.5")
    assert cierre.novedad.cantidad == Decimal("7.5")
    linea = NominaConceptoCalculado.objects.get(
        detalle__empleado=empleado,
        codigo="VACACIONES_DINERO",
    )
    assert linea.cantidad == Decimal("7.5")
    assert linea.valor == SALARIO_MES / Decimal("30") * Decimal("7.5")
    assert not ProvisionMovimiento.objects.filter(
        liquidacion_contrato_id=respuesta["id"],
        codigo="VACACIONES_PROV",
    ).exists()


@pytest.mark.django_db
def test_la_consulta_tras_el_cierre_proporcional_queda_en_cero(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    _sembrar_anios(2026)
    user = _puede_liquidar(nomina_user)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200414",
        "Olga",
        "Consulta",
        date(2026, 1, 1),
        salario_basico=SALARIO_MES,
    )

    _cerrar(user, empleado, date(2026, 7, 1))

    datos = VacacionService.consultar(contrato.pk)
    assert datos["dias"] == 0
    assert datos["adelantados"] is False
    cierres = [
        fila for fila in datos["movimientos"] if fila["tipo"] == "cierre"
    ]
    assert len(cierres) == 1
    assert cierres[0]["dias_habiles"] == Decimal("7.5")


@pytest.mark.django_db
def test_el_cierre_suma_un_anio_y_seis_meses(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    _sembrar_anios(2025, 2026)
    user = _puede_liquidar(nomina_user)
    ingreso = date(2025, 3, 16)
    retiro = date(2026, 9, 16)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200413",
        "Nora",
        "AnioMas",
        ingreso,
        salario_basico=SALARIO_MES,
    )

    _cerrar(user, empleado, retiro)

    cierre = VacacionMovimiento.objects.get(
        contrato=contrato,
        tipo=TipoVacacionMovimiento.CIERRE,
    )
    assert cierre.dias_habiles == Decimal("22.5")
    assert cierre.novedad.cantidad == Decimal("22.5")


@pytest.mark.django_db
def test_el_cierre_paga_veinte_si_ya_disfruto_diez(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    _sembrar_anios(2024, 2025)
    user = _puede_liquidar(nomina_user)
    ingreso = date(2024, 6, 3)
    retiro = date(2026, 6, 3)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200403",
        "Gloria",
        "DosAnios",
        ingreso,
        salario_basico=SALARIO_MES,
    )
    VacacionService.disfrutar(user, contrato.pk, date(2025, 6, 2), 10)

    _cerrar(user, empleado, retiro)

    cierre = VacacionMovimiento.objects.get(
        contrato=contrato,
        tipo=TipoVacacionMovimiento.CIERRE,
    )
    assert cierre.dias_habiles == 20
    linea = NominaConceptoCalculado.objects.get(
        detalle__empleado=empleado,
        detalle__encabezado__fecha_inicio=date(2026, 6, 1),
        codigo="VACACIONES_DINERO",
    )
    assert linea.cantidad == Decimal("20")
    assert linea.valor == SALARIO_MES / Decimal("30") * Decimal("20")


@pytest.mark.django_db
def test_deshacer_borra_el_cierre_y_deja_el_disfrute(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    _sembrar_anios(2025)
    user = _puede_liquidar(nomina_user)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200404",
        "Hector",
        "Deshace",
        date(2025, 3, 16),
        salario_basico=SALARIO_MES,
    )
    disfrute = VacacionService.disfrutar(user, contrato.pk, date(2026, 3, 2), 5)
    antes = VacacionService.consultar(contrato.pk)

    respuesta = _cerrar(user, empleado, date(2026, 3, 16))

    cierres = VacacionMovimiento.objects.filter(
        contrato=contrato,
        tipo=TipoVacacionMovimiento.CIERRE,
    )
    assert list(cierres.values_list("dias_habiles", flat=True)) == [10]
    LiquidacionContratoService.deshacer(user, respuesta["id"])
    assert not VacacionMovimiento.objects.filter(
        contrato=contrato,
        tipo=TipoVacacionMovimiento.CIERRE,
    ).exists()
    queda = VacacionMovimiento.objects.get(pk=disfrute.pk)
    assert queda.tipo == TipoVacacionMovimiento.DISFRUTE
    assert queda.dias_habiles == 5
    assert NominaNovedad.objects.filter(pk=queda.novedad_id).exists()
    assert not NominaNovedad.objects.filter(
        empleado=empleado,
        concepto__codigo="VACACIONES_DINERO",
    ).exists()
    assert VacacionService.consultar(contrato.pk)["dias"] == antes["dias"]


def _periodo_previo(user, empleado):
    return LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 3, 1),
        fecha_fin=date(2026, 3, 31),
    )


@pytest.mark.django_db
def test_deshacer_quita_el_pago_de_la_nomina_que_ya_existia(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    _sembrar_anios(2025)
    user = _puede_liquidar(nomina_user)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200405",
        "Irene",
        "Previa",
        date(2025, 3, 16),
        salario_basico=SALARIO_MES,
    )
    antes = VacacionService.consultar(contrato.pk)
    previa = _periodo_previo(user, empleado)

    respuesta = _cerrar(user, empleado, date(2026, 3, 16))

    assert NominaConceptoCalculado.objects.filter(
        detalle=previa,
        codigo="VACACIONES_DINERO",
    ).exists()
    LiquidacionContratoService.deshacer(user, respuesta["id"])
    assert NominaDetalle.objects.filter(pk=previa.pk).exists()
    assert not NominaConceptoCalculado.objects.filter(
        detalle_id=previa.pk,
        codigo="VACACIONES_DINERO",
    ).exists()
    assert not ProvisionMovimiento.objects.filter(
        detalle_id=previa.pk,
        codigo="VACACIONES_PROV",
        tipo=TipoProvisionMovimiento.PAGO,
    ).exists()
    assert VacacionService.consultar(contrato.pk)["dias"] == antes["dias"]


@pytest.mark.django_db
def test_deshacer_rechaza_la_nomina_previa_enviada_a_la_dian(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    seed_catalogos_liquidacion()
    _sembrar_anios(2025)
    user = _puede_liquidar(nomina_user)
    empleado, _contrato = _alta(
        user,
        catalogos_mensual,
        "910200406",
        "Julia",
        "Dian",
        date(2025, 3, 16),
        salario_basico=SALARIO_MES,
    )
    previa = _periodo_previo(user, empleado)
    respuesta = _cerrar(user, empleado, date(2026, 3, 16))
    previa.estado = EstadoNominaChoices.ENVIADA_DIAN
    previa.save(update_fields=["estado", "updated_at"])

    with pytest.raises(NominaValidationError) as exc:
        LiquidacionContratoService.deshacer(user, respuesta["id"])

    assert _mensaje(exc) == (
        "No se puede deshacer: la nómina previa al cierre " "ya fue enviada a la DIAN."
    )
    assert NominaDetalle.objects.filter(pk=previa.pk).exists()
    assert NominaConceptoCalculado.objects.filter(
        detalle_id=previa.pk,
        codigo="VACACIONES_DINERO",
    ).exists()


@pytest.mark.django_db
def test_get_devuelve_adelantados_si_el_saldo_es_negativo(
    api_client, nomina_user, catalogos_mensual
):
    user = grant_nomina_permissions(nomina_user, "view_nominanovedad")
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200501",
        "Ada",
        "Adelanto",
        date.today(),
    )
    VacacionMovimiento.objects.create(
        contrato=contrato,
        empleado=empleado,
        tipo=TipoVacacionMovimiento.DISFRUTE,
        fecha_inicio=date.today(),
        fecha_fin=date.today(),
        dias_habiles=4,
        dias_calendario=4,
    )
    api_client.force_authenticate(user=user)
    respuesta = api_client.get(
        "/api/nomina/vacaciones/",
        {"contrato": contrato.pk},
    )
    assert respuesta.status_code == 200
    assert respuesta.data["dias"] == -4
    assert respuesta.data["adelantados"] is True


def _usuario_api(nomina_user):
    return grant_nomina_permissions(nomina_user, "add_nominanovedad")


@pytest.mark.django_db
def test_post_disfrute_crea_el_movimiento_y_devuelve_fecha_fin(
    api_client, nomina_user, catalogos_mensual, conceptos_vacaciones
):
    user = _usuario_api(nomina_user)
    _empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200502",
        "Ines",
        "Disfrute",
        INGRESO_ANIO,
    )
    api_client.force_authenticate(user=user)
    respuesta = api_client.post(
        "/api/nomina/vacaciones/disfrute/",
        {
            "contrato_id": contrato.pk,
            "inicio": "2026-03-16",
            "dias_habiles": 5,
        },
        format="json",
    )
    movimiento = VacacionMovimiento.objects.get(contrato=contrato)
    assert respuesta.status_code == 201
    assert respuesta.data["fecha_fin"] == date(2026, 3, 20)
    assert movimiento.fecha_fin == date(2026, 3, 20)
    assert movimiento.dias_habiles == 5
    assert movimiento.tipo == TipoVacacionMovimiento.DISFRUTE


@pytest.mark.django_db
def test_post_dinero_rechaza_ocho_dias_y_acepta_siete(
    api_client, nomina_user, catalogos_mensual, conceptos_vacaciones
):
    user = _usuario_api(nomina_user)
    _empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200503",
        "Omar",
        "Dinero",
        INGRESO_ANIO,
    )
    api_client.force_authenticate(user=user)
    rechazo = api_client.post(
        "/api/nomina/vacaciones/dinero/",
        {
            "contrato_id": contrato.pk,
            "fecha": "2026-03-16",
            "dias_habiles": 8,
        },
        format="json",
    )
    assert rechazo.status_code == 400
    assert rechazo.data["message"] == "En dinero se pueden pagar hasta 7 días."
    assert VacacionMovimiento.objects.filter(contrato=contrato).count() == 0

    aceptado = api_client.post(
        "/api/nomina/vacaciones/dinero/",
        {
            "contrato_id": contrato.pk,
            "fecha": "2026-03-16",
            "dias_habiles": 7,
        },
        format="json",
    )
    movimiento = VacacionMovimiento.objects.get(contrato=contrato)
    assert aceptado.status_code == 201
    assert movimiento.dias_habiles == 7
    assert movimiento.tipo == TipoVacacionMovimiento.DINERO


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("codigo", "identificacion"),
    [("VACACIONES", "910200601"), ("VACACIONES_DINERO", "910200602")],
)
def test_actualizar_no_saca_la_novedad_de_vacaciones(
    nomina_user, catalogos_mensual, conceptos_vacaciones, codigo, identificacion
):
    seed_catalogos_liquidacion()
    user = grant_nomina_permissions(nomina_user, "change_nominanovedad")
    _empleado, contrato = _alta(
        user,
        catalogos_mensual,
        identificacion,
        "Nora",
        "Cambio",
        INGRESO_ANIO,
    )
    movimiento = _vacacion_registrada(user, contrato, codigo)
    bono = NominaConcepto.objects.get(codigo="BONO_MANUAL")
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.actualizar(
            user,
            movimiento.novedad_id,
            {"concepto": bono},
        )
    assert _mensaje(exc) == MSG_VACACIONES
    novedad = NominaNovedad.objects.get(pk=movimiento.novedad_id)
    assert novedad.concepto.codigo == codigo
    assert VacacionMovimiento.objects.filter(
        pk=movimiento.pk,
        novedad_id=novedad.pk,
    ).exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("codigo", "identificacion"),
    [("VACACIONES", "910200603"), ("VACACIONES_DINERO", "910200604")],
)
def test_eliminar_no_borra_la_novedad_de_vacaciones(
    nomina_user, catalogos_mensual, conceptos_vacaciones, codigo, identificacion
):
    user = grant_nomina_permissions(nomina_user, "delete_nominanovedad")
    _empleado, contrato = _alta(
        user,
        catalogos_mensual,
        identificacion,
        "Elena",
        "Borrar",
        INGRESO_ANIO,
    )
    movimiento = _vacacion_registrada(user, contrato, codigo)
    novedad_id = movimiento.novedad_id
    with pytest.raises(NominaValidationError) as exc:
        NovedadService.eliminar(user, novedad_id)
    assert _mensaje(exc) == MSG_VACACIONES
    assert NominaNovedad.objects.filter(pk=novedad_id).exists()
    movimiento.refresh_from_db()
    assert movimiento.novedad_id == novedad_id


@pytest.mark.django_db
def test_la_pila_vac_no_se_edita_ni_se_borra(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    user = _puede_liquidar(nomina_user)
    empleado, contrato = _alta(
        user,
        catalogos_mensual,
        "910200605",
        "Pilar",
        "Planilla",
        INGRESO_ANIO,
    )
    VacacionService.disfrutar(user, contrato.pk, LUNES, 5)
    pila = NominaNovedadPila.objects.get(empleado=empleado, tipo__codigo="VAC")
    inicio = pila.fecha_inicio
    fin = pila.fecha_fin
    with pytest.raises(NominaValidationError) as exc:
        NovedadPilaService.actualizar(
            user,
            pila.pk,
            fecha_inicio=inicio,
            fecha_fin=inicio,
        )
    assert _mensaje(exc) == MSG_VACACIONES
    pila.refresh_from_db()
    assert pila.fecha_inicio == inicio
    assert pila.fecha_fin == fin
    with pytest.raises(NominaValidationError) as exc_borrar:
        NovedadPilaService.eliminar(user, pila.pk)
    assert _mensaje(exc_borrar) == MSG_VACACIONES
    assert NominaNovedadPila.objects.filter(pk=pila.pk).exists()


@pytest.mark.django_db
def test_el_dinero_no_es_anterior_al_ingreso(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200606",
        "Dina",
        "Ingreso",
        INGRESO_ANIO,
    )
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.pagar_dinero(
            nomina_user,
            contrato.pk,
            date(2025, 3, 15),
            1,
        )
    assert _mensaje(exc) == ("La fecha no puede ser anterior a la fecha de ingreso.")
    assert VacacionMovimiento.objects.filter(contrato=contrato).count() == 0
    assert NominaNovedad.objects.filter(empleado=contrato.empleado).count() == 0


@pytest.mark.django_db
def test_el_dinero_no_pasa_de_siete_en_el_anio_de_servicio(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200607",
        "Vera",
        "Tope",
        INGRESO_ANIO,
    )
    VacacionService.pagar_dinero(nomina_user, contrato.pk, date(2026, 4, 1), 4)
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.pagar_dinero(nomina_user, contrato.pk, date(2026, 5, 1), 4)
    assert _mensaje(exc) == (
        "En dinero solo se pueden pagar 7 días por año de servicio."
    )
    assert (
        VacacionMovimiento.objects.filter(
            contrato=contrato,
            tipo=TipoVacacionMovimiento.DINERO,
        ).count()
        == 1
    )
    VacacionService.pagar_dinero(nomina_user, contrato.pk, date(2026, 5, 1), 3)
    VacacionService.pagar_dinero(nomina_user, contrato.pk, date(2027, 3, 16), 7)
    assert (
        VacacionMovimiento.objects.filter(
            contrato=contrato,
            tipo=TipoVacacionMovimiento.DINERO,
        ).count()
        == 3
    )


@pytest.mark.django_db
def test_el_cierre_puede_pagar_mas_de_siete_dias_en_dinero(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200608",
        "Ciro",
        "Cierre",
        INGRESO_ANIO,
        salario_basico=SALARIO_MES,
    )
    VacacionService.pagar_dinero(nomina_user, contrato.pk, date(2025, 6, 1), 7)
    cierre = VacacionService.cerrar(contrato, date(2026, 3, 16), None)
    assert cierre is not None
    assert cierre.dias_habiles == 8
    assert cierre.tipo == TipoVacacionMovimiento.CIERRE


@pytest.mark.django_db
def test_anular_disfrute_borra_novedad_y_pila(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200609",
        "Ana",
        "Anula",
        INGRESO_ANIO,
    )
    movimiento = VacacionService.disfrutar(nomina_user, contrato.pk, LUNES, 5)
    VacacionService.anular_disfrute(nomina_user, movimiento.pk)
    assert not VacacionMovimiento.objects.filter(pk=movimiento.pk).exists()
    assert not NominaNovedad.objects.filter(empleado=contrato.empleado).exists()
    assert not NominaNovedadPila.objects.filter(empleado=contrato.empleado).exists()
    assert VacacionService.consultar(contrato.pk, LUNES)["dias"] == 15


@pytest.mark.django_db
def test_no_se_anula_un_disfrute_en_nomina_liquidada(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200610",
        "Lina",
        "Cerrada",
        INGRESO_ANIO,
    )
    movimiento = VacacionService.disfrutar(nomina_user, contrato.pk, LUNES, 5)
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=catalogos_mensual["tipo_nomina"],
        nombre="Nómina anular",
        fecha_inicio=date(2026, 3, 1),
        fecha_fin=date(2026, 3, 31),
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.anular_disfrute(nomina_user, movimiento.pk)
    assert _mensaje(exc) == (
        "La nómina de esos días ya está liquidada. Devuélvala a borrador."
    )
    assert VacacionMovimiento.objects.filter(pk=movimiento.pk).exists()
    assert NominaNovedadPila.objects.filter(empleado=empleado).exists()


@pytest.mark.django_db
def test_no_se_anula_un_pago_en_dinero(
    nomina_user, catalogos_mensual, conceptos_vacaciones
):
    _empleado, contrato = _alta(
        nomina_user,
        catalogos_mensual,
        "910200611",
        "Dario",
        "Dinero",
        INGRESO_ANIO,
    )
    movimiento = VacacionService.pagar_dinero(
        nomina_user,
        contrato.pk,
        date(2026, 4, 7),
        2,
    )
    with pytest.raises(NominaValidationError) as exc:
        VacacionService.anular_disfrute(nomina_user, movimiento.pk)
    assert _mensaje(exc) == "Solo se puede anular un disfrute."
    assert VacacionMovimiento.objects.filter(pk=movimiento.pk).exists()
