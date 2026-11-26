"""CA-023, CA-024, ingreso/retiro y reliquidación de la PILA."""

from datetime import date
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ewoa.nomina.errors.errores_nomina import (
    NominaPermissionError,
    NominaValidationError,
    PilaBaseFaltanteError,
)
from ewoa.nomina.models import (
    EstadoNominaChoices,
    EstadoPilaChoices,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEncabezado,
    NominaNovedadPila,
    PilaDetalle,
    PilaPlanilla,
    SueldoEmpleado,
    TipoNovedadPila,
)
from ewoa.nomina.serializers.pila import PilaPlanillaSerializer
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.pila.exportar import ExportadorPila
from ewoa.nomina.services.pila.generador import PilaGenerador
from ewoa.nomina.services.pila.novedades import NovedadPilaService
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory

IBC = Decimal("1500000.50")
DEVENGADO = Decimal("1500000.25")


def _usuario(nomina_user):
    return grant_nomina_permissions(nomina_user, "liquidar")


def _nomina(  # pylint: disable=too-many-arguments
    tipo, empleado, inicio, fin, *, ibc=IBC, estado=None, devengado=DEVENGADO
):
    estado = estado or EstadoNominaChoices.LIQUIDADA
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=tipo,
        nombre=f"Nómina {inicio}",
        fecha_inicio=inicio,
        fecha_fin=fin,
        estado=estado,
    )
    NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=estado,
        dias_netos=Decimal("15") if inicio.day > 1 else Decimal("30"),
        devengado_salarial=devengado,
        ibc_empleado=ibc,
        bases_liquidacion={"aportes": {"fsp": "12500.40"}},
    )
    return encabezado


@pytest.mark.django_db
def test_ca023_mensual_conserva_el_ibc_del_snapshot(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1010101010")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)

    assert base.ibc_calculado == IBC
    assert base.devengado_salarial == DEVENGADO


@pytest.mark.django_db
def test_ca023_dos_quincenas_suman_los_snapshots(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "2020202020")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    tipo = contrato_catalogos["tipo_nomina"]
    _nomina(
        tipo,
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 15),
        ibc=Decimal("700000"),
        devengado=Decimal("700000"),
    )
    _nomina(
        tipo,
        empleado,
        date(2026, 10, 16),
        date(2026, 10, 30),
        ibc=Decimal("800000.25"),
        devengado=Decimal("800000"),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)

    assert base.ibc_calculado == Decimal("1500000.25")
    assert base.devengado_salarial == Decimal("1500000")
    assert planilla.nominas.count() == 2


@pytest.mark.django_db
def test_dos_empleados_leen_el_contrato_una_vez(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    tipo = contrato_catalogos["tipo_nomina"]
    primero = crear_empleado(user, "2020202021", nombre1="Pila0", apellido1="Contrato")
    segundo = crear_empleado(user, "2020202022", nombre1="Pila1", apellido1="Contrato")
    crear_contrato(user, primero, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    crear_contrato(user, segundo, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    encabezado = _nomina(tipo, primero, date(2026, 10, 1), date(2026, 10, 30))
    NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=segundo,
        estado=EstadoNominaChoices.LIQUIDADA,
        dias_netos=Decimal("30"),
        devengado_salarial=DEVENGADO,
        ibc_empleado=IBC,
        bases_liquidacion={"aportes": {"fsp": "12500.40"}},
    )

    with CaptureQueriesContext(connection) as captura:
        planilla = PilaGenerador.generar(user, anio=2026, mes=10)

    contratos = [
        consulta["sql"]
        for consulta in captura.captured_queries
        if '"nop_contrato_empleado"' in consulta["sql"]
        and consulta["sql"].lstrip().upper().startswith("SELECT")
    ]
    assert len(contratos) == 1
    assert planilla.detalles.filter(es_linea_base=True).count() == 2


@pytest.mark.django_db
def test_ca024_rechaza_nomina_sin_liquidar(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "3030303030")
    tipo = contrato_catalogos["tipo_nomina"]
    _nomina(tipo, empleado, date(2026, 10, 1), date(2026, 10, 15))
    _nomina(
        tipo,
        empleado,
        date(2026, 10, 16),
        date(2026, 10, 30),
        estado=EstadoNominaChoices.BORRADOR,
        ibc=None,
    )

    with pytest.raises(PilaBaseFaltanteError):
        PilaGenerador.generar(user, anio=2026, mes=10)
    assert PilaPlanilla.objects.count() == 0


@pytest.mark.django_db
def test_ca024_rechaza_snapshot_vacio(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "4040404040")
    encabezado = _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    NominaDetalle.objects.filter(encabezado=encabezado).update(ibc_empleado=None)

    with pytest.raises(PilaBaseFaltanteError):
        PilaGenerador.generar(user, anio=2026, mes=10)


@pytest.mark.django_db
def test_liquidada_parcial_usa_solo_filas_con_snapshot(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    listo = crear_empleado(user, "7070707070", nombre1="Listo")
    falla = crear_empleado(user, "8080808080", nombre1="Falla")
    crear_contrato(user, listo, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    crear_contrato(user, falla, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    encabezado = _nomina(
        contrato_catalogos["tipo_nomina"],
        listo,
        date(2026, 10, 1),
        date(2026, 10, 31),
    )
    encabezado.estado = EstadoNominaChoices.LIQUIDADA_PARCIAL
    encabezado.save(update_fields=["estado", "updated_at"])
    NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=falla,
        estado=EstadoNominaChoices.BORRADOR,
        error_liquidacion="falta EPS",
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)

    bases = planilla.detalles.filter(es_linea_base=True)
    assert bases.count() == 1
    assert bases.get().empleado_id == listo.pk
    assert bases.get().ibc_calculado == IBC


@pytest.mark.django_db
def test_ingreso_dia_10_y_retiro_dia_21_no_cambian_el_ibc(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    ingresa = crear_empleado(user, "5050505050", nombre1="Ingreso")
    se_retira = crear_empleado(user, "6060606060", nombre1="Retiro")
    crear_contrato(user, ingresa, contrato_catalogos, fecha_ingreso=date(2026, 10, 10))
    contrato_retiro = crear_contrato(
        user, se_retira, contrato_catalogos, fecha_ingreso=date(2026, 1, 1)
    )
    contrato_retiro.fecha_retiro = date(2026, 10, 21)
    contrato_retiro.save(update_fields=["fecha_retiro", "updated_at"])
    encabezado = _nomina(
        contrato_catalogos["tipo_nomina"],
        ingresa,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=se_retira,
        estado=EstadoNominaChoices.LIQUIDADA,
        dias_netos=Decimal("30"),
        devengado_salarial=DEVENGADO,
        ibc_empleado=IBC,
        bases_liquidacion={"aportes": {"fsp": "0"}},
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    linea_ingreso = planilla.detalles.get(empleado=ingresa, es_linea_base=True)
    linea_retiro = planilla.detalles.get(empleado=se_retira, es_linea_base=True)

    assert linea_ingreso.novedad_ing is True
    assert linea_ingreso.ibc_calculado == IBC
    assert linea_retiro.novedad_ret is True
    assert linea_retiro.ibc_calculado == IBC


@pytest.mark.django_db
def test_regenerar_versiona_sin_duplicar(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "7070707070")
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )

    primera = PilaGenerador.generar(user, anio=2026, mes=10)
    segunda = PilaGenerador.generar(user, anio=2026, mes=10)

    assert primera.pk == segunda.pk
    assert segunda.version_pila == 2
    assert PilaPlanilla.objects.filter(anio=2026, mes=10).count() == 1
    assert PilaDetalle.objects.filter(planilla=segunda, es_linea_base=True).count() == 1


@pytest.mark.django_db
def test_incapacidad_agrega_linea_sin_cambiar_el_ibc(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "8080808080")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    tipo = TipoNovedadPila.objects.create(
        codigo="INC", descripcion="Incapacidad de prueba"
    )
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 5),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)
    extra = planilla.detalles.get(es_linea_base=False)

    assert base.ibc_calculado == IBC
    assert base.dias_pension == 25
    assert extra.novedad_ige is True
    assert extra.ibc_calculado == Decimal("0")
    assert extra.dias_pension == 5


@pytest.mark.django_db
def test_variacion_salarial_marca_la_base_sin_linea_extra(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "8080808081")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    tipo = TipoNovedadPila.objects.create(codigo="VST", descripcion="Variación")
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 5),
        fecha_fin=date(2026, 10, 5),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    base = planilla.detalles.get()

    assert base.es_linea_base is True
    assert base.novedad_vst is True
    assert base.dias_pension == 30


@pytest.mark.django_db
def test_planilla_pasada_imprime_el_salario_vigente_del_mes(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "8080808082")
    contrato = crear_contrato(
        user,
        empleado,
        contrato_catalogos,
        salario_basico=Decimal("1800000"),
        fecha_ingreso=date(2026, 1, 1),
    )
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    contrato.salario_basico = Decimal("2500000")
    contrato.save(update_fields=["salario_basico", "updated_at"])
    SueldoEmpleado.objects.create(
        contrato=contrato,
        fecha=date(2026, 11, 1),
        basico=Decimal("2500000"),
    )
    concepto = NominaConcepto.objects.create(
        codigo="SALUD_PAT",
        nombre="Salud empleador",
        tipo=NominaConcepto.Tipo.APORTE,
        clase=NominaConcepto.Clase.EMPLEADOR,
    )
    NominaConceptoCalculado.objects.create(
        detalle=NominaDetalle.objects.get(empleado=empleado),
        concepto=concepto,
        codigo="SALUD_PAT",
        nombre=concepto.nombre,
        tipo=concepto.tipo,
        clase=concepto.clase,
        valor=Decimal("0"),
    )

    base = planilla.detalles.get(es_linea_base=True)
    linea = ExportadorPila._linea(base, {"smlv": Decimal("1423500")})

    assert linea.salario_basico == Decimal("1800000")


@pytest.mark.django_db
def test_reliquidar_vuelve_obsoleto_el_borrador_y_no_bloquea_la_liquidada(
    nomina_user, contrato_catalogos
):
    user = grant_nomina_permissions(nomina_user, "liquidar", "reabrir")
    empleado = crear_empleado(user, "9090909090")
    encabezado = _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    borrador = PilaPlanilla.objects.create(anio=2026, mes=10, version_pila=1)
    liquidada = PilaPlanilla.objects.create(
        anio=2026,
        mes=10,
        version_pila=2,
        estado=EstadoPilaChoices.LIQUIDADA,
    )

    devuelta = LiquidacionService.devolver_borrador(user, encabezado.pk)
    borrador.refresh_from_db()
    liquidada.refresh_from_db()

    assert devuelta.estado == EstadoNominaChoices.BORRADOR
    assert borrador.estado == EstadoPilaChoices.OBSOLETA
    assert liquidada.estado == EstadoPilaChoices.BORRADOR
    assert liquidada.advertencia


@pytest.mark.django_db
def test_snapshot_ignora_el_detalle_que_volvio_a_borrador(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "3030303030")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    tipo = contrato_catalogos["tipo_nomina"]
    _nomina(tipo, empleado, date(2026, 10, 1), date(2026, 10, 30))
    parcial = NominaEncabezado.objects.create(
        tipo_nomina=TipoNominaFactory(),
        nombre="Nómina vieja",
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 30),
        estado=EstadoNominaChoices.LIQUIDADA_PARCIAL,
    )
    NominaDetalle.objects.create(
        encabezado=parcial,
        empleado=empleado,
        estado=EstadoNominaChoices.BORRADOR,
        dias_netos=Decimal("30"),
        devengado_salarial=Decimal("500000"),
        ibc_empleado=Decimal("500000"),
        bases_liquidacion={"aportes": {"fsp": "0"}},
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    fila = next(
        item
        for item in PilaPlanillaSerializer(planilla).data["detalles"]
        if item["es_linea_base"]
    )

    assert Decimal(fila["snapshot_ibc"]) == IBC
    assert Decimal(fila["ibc_calculado"]) == IBC
    assert fila["coincide_ibc"] is True
    assert fila["ibc_nota"] == ""
    assert Decimal(fila["snapshot_dias"]) == Decimal("30")


@pytest.mark.django_db
def test_devolver_planilla_permite_novedades(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "4040404040")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    planilla = PilaGenerador.liquidar(user, planilla.pk)
    tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Incapacidad")
    with pytest.raises(NominaValidationError):
        NovedadPilaService.crear(
            user,
            tipo_id=tipo.pk,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 10, 2),
            fecha_fin=date(2026, 10, 4),
        )
    with pytest.raises(NominaPermissionError):
        PilaGenerador.devolver_borrador(user, planilla.pk)
    user = grant_nomina_permissions(user, "reabrir")
    user = user.__class__.objects.get(pk=user.pk)

    devuelta = PilaGenerador.devolver_borrador(user, planilla.pk)
    filas = NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 2),
        fecha_fin=date(2026, 10, 4),
    )

    assert devuelta.estado == EstadoPilaChoices.BORRADOR
    assert filas[0].dias == 3


@pytest.mark.django_db
def test_novedad_que_cruza_el_mes_se_parte(nomina_user):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "111222333")
    tipo = TipoNovedadPila.objects.create(codigo="SLN", descripcion="Suspensión")

    filas = NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 28),
        fecha_fin=date(2026, 11, 3),
    )

    assert [fila.mes for fila in filas] == [10, 11]
    assert NominaNovedadPila.objects.count() == 2


@pytest.mark.django_db
def test_liquidar_incluye_la_novedad_creada_despues_de_armar(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1212121212")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Incapacidad")
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 5),
    )

    liquidada = PilaGenerador.liquidar(user, planilla.pk)
    base = liquidada.detalles.get(es_linea_base=True)
    extra = liquidada.detalles.get(es_linea_base=False)

    assert liquidada.estado == EstadoPilaChoices.LIQUIDADA
    assert base.ibc_calculado == IBC
    assert base.dias_pension == 25
    assert extra.novedad_ige is True
    assert extra.dias_pension == 5


@pytest.mark.django_db
def test_vacaciones_abren_linea_con_ibc_del_mes_anterior(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1414141414")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    tipo_nomina = contrato_catalogos["tipo_nomina"]
    _nomina(
        tipo_nomina,
        empleado,
        date(2026, 9, 1),
        date(2026, 9, 30),
        ibc=Decimal("3000000"),
    )
    _nomina(tipo_nomina, empleado, date(2026, 10, 1), date(2026, 10, 30))
    tipo = TipoNovedadPila.objects.create(codigo="VAC", descripcion="Vacaciones")
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 15),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)
    extra = planilla.detalles.get(es_linea_base=False)

    assert base.dias_pension == 15
    assert base.ibc_calculado == IBC / Decimal("2")
    assert extra.novedad_vac is True
    assert extra.marca_vac_lr == "X"
    assert extra.dias_pension == 15
    assert extra.dias_salud == 15
    assert extra.dias_riesgos == 15
    assert extra.dias_ccf == 15
    assert extra.ibc_calculado == Decimal("1500000")
    fila = next(
        item
        for item in PilaPlanillaSerializer(planilla).data["detalles"]
        if item["es_linea_base"]
    )
    assert fila["coincide_ibc"] is False
    assert "15 días de vacaciones" in fila["ibc_nota"]
    assert "licencia" not in fila["ibc_nota"]
    assert "incapacidad" not in fila["ibc_nota"]
    assert Decimal(fila["snapshot_ibc"]) == IBC
    assert Decimal(fila["snapshot_dias"]) == Decimal("30")
    linea = ExportadorPila._linea(  # pylint: disable=protected-access
        extra, {"smlv": Decimal("1423500")}
    )
    assert linea.vacaciones is True
    assert linea.marca_vac_lr == "X"
    assert linea.ibc == Decimal("1500000")


@pytest.mark.django_db
def test_vacaciones_que_cruzan_el_mes_reusan_la_misma_base_diaria(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1515151515")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    tipo_nomina = contrato_catalogos["tipo_nomina"]
    _nomina(
        tipo_nomina,
        empleado,
        date(2026, 9, 1),
        date(2026, 9, 30),
        ibc=Decimal("3000000"),
    )
    _nomina(tipo_nomina, empleado, date(2026, 10, 1), date(2026, 10, 30))
    _nomina(tipo_nomina, empleado, date(2026, 11, 1), date(2026, 11, 30))
    tipo = TipoNovedadPila.objects.create(codigo="VAC", descripcion="Vacaciones")
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 20),
        fecha_fin=date(2026, 11, 10),
    )

    octubre = PilaGenerador.generar(user, anio=2026, mes=10)
    noviembre = PilaGenerador.generar(user, anio=2026, mes=11)
    extra_octubre = octubre.detalles.get(es_linea_base=False)
    extra_noviembre = noviembre.detalles.get(es_linea_base=False)

    assert octubre.detalles.get(es_linea_base=True).dias_pension == 19
    assert extra_octubre.novedad_vac is True
    assert extra_octubre.dias_pension == 11
    assert extra_octubre.ibc_calculado == Decimal("1100000")
    assert noviembre.detalles.get(es_linea_base=True).dias_pension == 20
    assert extra_noviembre.ibc_calculado == Decimal("1000000")


@pytest.mark.django_db
def test_vacaciones_sin_nomina_del_mes_anterior_usa_el_salario(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1616161616")
    crear_contrato(
        user,
        empleado,
        contrato_catalogos,
        salario_basico=Decimal("3000000"),
        fecha_ingreso=date(2026, 1, 1),
    )
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    tipo = TipoNovedadPila.objects.create(codigo="VAC", descripcion="Vacaciones")
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 15),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    extra = planilla.detalles.get(es_linea_base=False)

    assert extra.ibc_calculado == Decimal("1500000")
    assert extra.marca_vac_lr == "X"


@pytest.mark.django_db
def test_incapacidad_laboral_resta_dias_como_la_comun(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1717171717")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    tipo = TipoNovedadPila.objects.create(codigo="IRL", descripcion="Laboral")
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 5),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)
    extra = planilla.detalles.get(es_linea_base=False)

    assert base.dias_pension == 25
    assert extra.novedad_ige is False
    assert extra.novedad_irl is True
    assert extra.dias_pension == 5
    assert extra.ibc_calculado == Decimal("0")


@pytest.mark.django_db
def test_licencia_remunerada_marca_l_y_usa_la_base_de_vacaciones(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1818181818")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    tipo_nomina = contrato_catalogos["tipo_nomina"]
    _nomina(
        tipo_nomina,
        empleado,
        date(2026, 9, 1),
        date(2026, 9, 30),
        ibc=Decimal("3000000"),
    )
    _nomina(tipo_nomina, empleado, date(2026, 10, 1), date(2026, 10, 30))
    tipo = TipoNovedadPila.objects.create(codigo="LR", descripcion="Remunerada")
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 10),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    extra = planilla.detalles.get(es_linea_base=False)
    linea = ExportadorPila._linea(  # pylint: disable=protected-access
        extra, {"smlv": Decimal("1423500")}
    )

    assert extra.novedad_vac is False
    assert extra.marca_vac_lr == "L"
    assert extra.dias_pension == 10
    assert extra.ibc_calculado == Decimal("1000000")
    assert linea.marca_vac_lr == "L"
    base = next(
        item
        for item in PilaPlanillaSerializer(planilla).data["detalles"]
        if item["es_linea_base"]
    )
    assert "10 días de licencia remunerada" in base["ibc_nota"]
    assert "vacaciones" not in base["ibc_nota"]


@pytest.mark.django_db
def test_novedades_que_se_pisan_cuentan_el_dia_una_vez(nomina_user, contrato_catalogos):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1919191919")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
    )
    incapacidad = TipoNovedadPila.objects.create(codigo="INC", descripcion="Común")
    vacaciones = TipoNovedadPila.objects.create(codigo="VAC", descripcion="Vacaciones")
    NovedadPilaService.crear(
        user,
        tipo_id=incapacidad.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 20),
    )
    NovedadPilaService.crear(
        user,
        tipo_id=vacaciones.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 20),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)
    extras = list(planilla.detalles.filter(es_linea_base=False))

    assert base.dias_pension == 10
    assert len(extras) == 1
    assert extras[0].dias_pension == 20
    assert base.dias_pension + extras[0].dias_pension == 30


@pytest.mark.django_db
def test_febrero_pila_cuenta_30_aunque_la_novedad_guarde_28(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "2020202020")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 2, 1),
        date(2026, 2, 28),
    )
    tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Febrero")
    filas = NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 2, 1),
        fecha_fin=date(2026, 2, 28),
    )

    assert filas[0].dias == 28
    planilla = PilaGenerador.generar(user, anio=2026, mes=2)
    base = planilla.detalles.get(es_linea_base=True)
    extra = planilla.detalles.get(es_linea_base=False)

    assert base.dias_pension == 0
    assert extra.dias_pension == 30
    assert extra.novedad_ige is True


def test_ingreso_manual_se_rechaza_porque_sale_del_contrato(nomina_user):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1313131313")
    tipo = TipoNovedadPila.objects.create(codigo="ING", descripcion="Ingreso")

    with pytest.raises(NominaValidationError):
        NovedadPilaService.crear(
            user,
            tipo_id=tipo.pk,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 10, 10),
            fecha_fin=date(2026, 10, 10),
        )


@pytest.mark.django_db
def test_vacaciones_en_ciclo_no_se_quedan_buscando_el_inicio(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "1919191920")
    contrato = crear_contrato(
        user,
        empleado,
        contrato_catalogos,
        fecha_ingreso=date(2026, 1, 1),
        salario_basico=Decimal("1500000.00"),
    )
    tipo = TipoNovedadPila.objects.create(codigo="VAC", descripcion="Vacaciones")
    primera = NominaNovedadPila.objects.create(
        tipo=tipo,
        empleado=empleado,
        anio=2026,
        mes=10,
        fecha_inicio=date(2026, 10, 11),
        fecha_fin=date(2026, 10, 20),
        dias=10,
    )
    NominaNovedadPila.objects.create(
        tipo=tipo,
        empleado=empleado,
        anio=2026,
        mes=10,
        fecha_inicio=date(2026, 10, 21),
        fecha_fin=date(2026, 10, 10),
        dias=10,
    )

    valor = PilaGenerador._ibc_vacaciones(  # pylint: disable=protected-access
        primera, 10, contrato
    )

    assert valor > 0


def _concepto(codigo: str, clase: str) -> NominaConcepto:
    return NominaConcepto.objects.create(
        codigo=codigo,
        nombre=codigo,
        tipo=NominaConcepto.Tipo.APORTE,
        clase=clase,
    )


def _aporte(detalle, codigo: str, valor: Decimal, clase: str) -> None:
    NominaConceptoCalculado.objects.create(
        detalle=detalle,
        concepto=_concepto(codigo, clase),
        codigo=codigo,
        nombre=codigo,
        tipo=NominaConcepto.Tipo.APORTE,
        clase=clase,
        valor=valor,
    )


@pytest.mark.django_db
def test_incapacidad_del_mes_no_abre_30_dias_en_una_quincena(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "2121212121")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=contrato_catalogos["tipo_nomina"],
        nombre="Quincena 1",
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 15),
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.LIQUIDADA,
        dias_netos=Decimal("15"),
        devengado_salarial=DEVENGADO,
        ibc_empleado=IBC,
        bases_liquidacion={"aportes": {"fsp": "0"}},
    )
    tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Mes")
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 30),
    )

    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    extra = planilla.detalles.get(es_linea_base=False)

    assert extra.dias_pension == 15


@pytest.mark.django_db
def test_vacaciones_llevan_aportes_y_la_base_no_conserva_el_ibc(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "2121212122")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    tipo_nomina = contrato_catalogos["tipo_nomina"]
    _nomina(
        tipo_nomina,
        empleado,
        date(2026, 9, 1),
        date(2026, 9, 30),
        ibc=Decimal("3000000"),
    )
    octubre = _nomina(tipo_nomina, empleado, date(2026, 10, 1), date(2026, 10, 30))
    detalle = octubre.detalles.get(empleado=empleado)
    _aporte(detalle, "SALUD_PAT", Decimal("120000"), "empleador")
    _aporte(detalle, "PENSION_EMP", Decimal("60000"), "empleado")
    _aporte(detalle, "PENSION_PAT", Decimal("180000"), "empleador")
    tipo = TipoNovedadPila.objects.create(codigo="VAC", descripcion="Vacaciones")
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 15),
    )
    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)
    extra = planilla.detalles.get(es_linea_base=False)
    tarifas = {
        "smlv": Decimal("1423500"),
        "pension_empleado": Decimal("4"),
        "pension_empleador": Decimal("12"),
        "salud_empleado": Decimal("4"),
        "salud_empleador": Decimal("8.5"),
        "ccf": Decimal("4"),
        "sena": Decimal("2"),
        "icbf": Decimal("3"),
    }

    assert base.ibc_calculado != IBC
    assert base.ibc_calculado == IBC / Decimal("2")
    linea_extra = ExportadorPila._linea(  # pylint: disable=protected-access
        extra, tarifas
    )
    linea_base = ExportadorPila._linea(  # pylint: disable=protected-access
        base, tarifas
    )
    assert linea_extra.ibc == Decimal("1500000")
    assert linea_extra.cotizacion_pension > 0
    assert linea_base.cotizacion_pension == Decimal("120000")


@pytest.mark.django_db
def test_fsp_de_uno_por_ciento_se_parte_en_solidaridad_y_subsistencia(
    nomina_user, contrato_catalogos
):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "2121212123")
    crear_contrato(user, empleado, contrato_catalogos, fecha_ingreso=date(2026, 1, 1))
    ibc = Decimal("6000000")
    encabezado = _nomina(
        contrato_catalogos["tipo_nomina"],
        empleado,
        date(2026, 10, 1),
        date(2026, 10, 30),
        ibc=ibc,
    )
    detalle = encabezado.detalles.get(empleado=empleado)
    detalle.bases_liquidacion = {"aportes": {"fsp": "60000"}}
    detalle.save(update_fields=["bases_liquidacion", "updated_at"])
    _aporte(detalle, "SALUD_PAT", Decimal("100000"), "empleador")
    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    base = planilla.detalles.get(es_linea_base=True)
    tarifas = {
        "smlv": Decimal("1423500"),
        "pension_empleado": Decimal("4"),
        "pension_empleador": Decimal("12"),
        "salud_empleado": Decimal("4"),
        "salud_empleador": Decimal("8.5"),
        "ccf": Decimal("4"),
        "sena": Decimal("2"),
        "icbf": Decimal("3"),
    }

    linea = ExportadorPila._linea(base, tarifas)  # pylint: disable=protected-access
    assert linea.fsp_solidaridad == Decimal("30000")
    assert linea.fsp_subsistencia == Decimal("30000")

    base.fsp = Decimal("0")
    base.save(update_fields=["fsp", "updated_at"])
    cero = ExportadorPila._linea(base, tarifas)  # pylint: disable=protected-access
    assert cero.fsp_solidaridad == Decimal("0")
    assert cero.fsp_subsistencia == Decimal("0")


def _mensaje(exc) -> str:
    detail = exc.value.detail
    if isinstance(detail, dict):
        return str(detail.get("message") or "")
    return str(detail)


@pytest.mark.django_db
def test_borrador_permite_novedad_aunque_exista_liquidada(nomina_user):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "3030303030")
    tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Común")
    PilaPlanilla.objects.create(
        anio=2026,
        mes=12,
        estado=EstadoPilaChoices.LIQUIDADA,
        version_pila=1,
    )
    PilaPlanilla.objects.create(
        anio=2026,
        mes=12,
        estado=EstadoPilaChoices.BORRADOR,
        version_pila=2,
    )

    filas = NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 12, 20),
        fecha_fin=date(2026, 12, 22),
    )

    assert filas[0].dias == 3


@pytest.mark.django_db
def test_liquidada_sin_borrador_explica_guardar_y_eliminar(nomina_user):
    user = _usuario(nomina_user)
    empleado = crear_empleado(user, "3131313131")
    tipo = TipoNovedadPila.objects.create(codigo="INC", descripcion="Común")
    filas = NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 12, 20),
        fecha_fin=date(2026, 12, 22),
    )
    PilaPlanilla.objects.create(
        anio=2026,
        mes=12,
        estado=EstadoPilaChoices.LIQUIDADA,
        version_pila=1,
    )

    with pytest.raises(NominaValidationError) as guardar:
        NovedadPilaService.crear(
            user,
            tipo_id=tipo.pk,
            empleado_id=empleado.pk,
            fecha_inicio=date(2026, 12, 10),
            fecha_fin=date(2026, 12, 12),
        )
    assert "no se puede guardar" in _mensaje(guardar)
    assert "Corrija los datos" not in _mensaje(guardar)

    with pytest.raises(NominaValidationError) as eliminar:
        NovedadPilaService.eliminar(user, filas[0].pk)
    assert "no se puede eliminar" in _mensaje(eliminar)
    solution = eliminar.value.detail["errors"][0]["solution"]
    assert "borrador" in solution
