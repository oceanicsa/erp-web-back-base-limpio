# pylint: disable=redefined-outer-name
"""Diferidos cerrados el 4 de noviembre de 2026."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import (
    EstadoNominaChoices,
    EstadoPilaChoices,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaEncabezado,
    NominaNovedad,
    NominaNovedadPila,
    PilaDetalle,
    PilaPlanilla,
    Prestamo,
    SueldoEmpleado,
    TablaRangoLey,
    TipoContrato,
    TipoNovedadPila,
)
from ewoa.nomina.serializers.pila import PilaPlanillaSerializer
from ewoa.nomina.services.archivo_bancario_service import ArchivoBancarioService
from ewoa.nomina.services.config_service import NominaConfigService
from ewoa.nomina.services.liquidacion_contrato_service import (
    _dias_articulo_64,
    _dias_indefinido,
    _promedio_devengos,
    _valor_indemnizacion,
)
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.motor.tramos_incapacidad import tramos_incapacidad
from ewoa.nomina.services.novedad_service import NovedadService
from ewoa.nomina.services.pila.archivo import (
    _SPEC_REG01,
    _SPEC_REG02,
    DatosAportante,
    LineaCotizante,
    PlanillaArchivo,
    armar_registro_01,
    armar_registro_02,
)
from ewoa.nomina.services.pila.exportar import ExportadorPila
from ewoa.nomina.services.pila.generador import PilaGenerador
from ewoa.nomina.services.pila.novedades import NovedadPilaService
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import (
    EntidadNominaFactory,
    SubTipoCotizanteFactory,
    TipoNominaFactory,
)
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion, seed_fsp
from ewoa.nomina.tests.test_pila_archivo import _trozo


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Administración test",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


SMLV = Decimal("1423500")
PCT_66 = Decimal("66.67") / Decimal("100")
PCT_50 = Decimal("50") / Decimal("100")


def _user(nomina_user):
    return grant_nomina_permissions(
        nomina_user,
        "liquidar",
        "view_nominaempresaconfig",
        "change_nominaempresaconfig",
        "add_nominanovedad",
    )


def _devengo(codigo, nombre):
    concepto, _ = NominaConcepto.objects.update_or_create(
        codigo=codigo,
        defaults={
            "nombre": nombre,
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": True,
            "afecta_ibc": True,
            "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
            "es_sistema": True,
            "activo": True,
        },
    )
    return concepto


def _deduccion(codigo, nombre):
    concepto, _ = NominaConcepto.objects.update_or_create(
        codigo=codigo,
        defaults={
            "nombre": nombre,
            "tipo": NominaConcepto.Tipo.DEDUCCION,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "tipo_valor": NominaConcepto.TipoValor.MANUAL,
            "es_sistema": True,
            "activo": True,
        },
    )
    return concepto


def _liquidar(user, empleado, catalogos, inicio, fin):
    return LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=inicio,
        fecha_fin=fin,
        tipo_nomina_id=catalogos["tipo_nomina"].pk,
    )


def _sumar(detalle, codigo):
    total = Decimal("0")
    for linea in detalle.conceptos_calculados.filter(codigo=codigo):
        total += Decimal(linea.valor)
    return total


def _inc(empleado, inicio, fin, previa=None):
    tipo, _ = TipoNovedadPila.objects.get_or_create(
        codigo="INC", defaults={"descripcion": "Incapacidad", "activo": True}
    )
    return NominaNovedadPila.objects.create(
        tipo=tipo,
        empleado=empleado,
        anio=inicio.year,
        mes=inicio.month,
        fecha_inicio=inicio,
        fecha_fin=fin,
        dias=(fin - inicio).days + 1,
        prorroga_de=previa,
    )


def test_tramos_parten_90_91_y_181():
    primeros = tramos_incapacidad(0, 10)
    assert primeros == [(10, PCT_66, False)]
    cruce = tramos_incapacidad(89, 3)
    assert cruce == [(1, PCT_66, False), (2, PCT_50, False)]
    fuera = tramos_incapacidad(180, 2)
    assert fuera == [(2, PCT_50, True)]


@pytest.mark.django_db
def test_incapacidad_nueva_sin_enlace_empieza_en_el_dia_1(
    nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _user(nomina_user)
    _devengo("INCAPACIDAD_COMUN", "Incapacidad común")
    empleado = crear_empleado(user, "910100001", nombre1="Nora", apellido1="Nueva")
    crear_contrato(user, empleado, catalogos_mensual, salario_basico=Decimal("3000000"))
    _inc(empleado, date(2026, 7, 4), date(2026, 9, 30))
    _inc(empleado, date(2026, 10, 1), date(2026, 10, 10))
    detalle = _liquidar(
        user, empleado, catalogos_mensual, date(2026, 10, 1), date(2026, 10, 31)
    )
    assert _sumar(detalle, "INCAPACIDAD_COMUN") == Decimal("666700")
    assert not detalle.conceptos_calculados.filter(excluir_plano_banco=True).exists()


@pytest.mark.django_db
def test_prorroga_cruza_el_dia_91_y_el_181_sale_del_banco(
    nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _user(nomina_user)
    _devengo("INCAPACIDAD_COMUN", "Incapacidad común")
    _devengo("INCAPACIDAD_LABORAL", "Incapacidad laboral")
    empleado = crear_empleado(user, "910100002", nombre1="Paz", apellido1="Prorroga")
    crear_contrato(user, empleado, catalogos_mensual, salario_basico=Decimal("3000000"))
    raiz = _inc(empleado, date(2026, 7, 4), date(2026, 9, 30))
    _inc(empleado, date(2026, 10, 1), date(2026, 10, 10), raiz)
    detalle = _liquidar(
        user, empleado, catalogos_mensual, date(2026, 10, 1), date(2026, 10, 31)
    )
    assert _sumar(detalle, "INCAPACIDAD_COMUN") == Decimal("516670")

    larga = crear_empleado(user, "910100003", nombre1="Leo", apellido1="Larga")
    crear_contrato(user, larga, catalogos_mensual, salario_basico=Decimal("3000000"))
    raiz_larga = _inc(larga, date(2026, 4, 4), date(2026, 9, 30))
    _inc(larga, date(2026, 10, 1), date(2026, 10, 2), raiz_larga)
    octubre = _liquidar(
        user, larga, catalogos_mensual, date(2026, 10, 1), date(2026, 10, 31)
    )
    fuera = octubre.conceptos_calculados.filter(excluir_plano_banco=True)
    assert list(fuera.values_list("valor", flat=True)) == [Decimal("100000")]
    assert _sumar(octubre, "INCAPACIDAD_COMUN") == Decimal("100000")

    tipo_irl, _ = TipoNovedadPila.objects.get_or_create(
        codigo="IRL",
        defaults={"descripcion": "Laboral", "activo": True},
    )
    NominaNovedadPila.objects.create(
        tipo=tipo_irl,
        empleado=larga,
        anio=2026,
        mes=11,
        fecha_inicio=date(2026, 11, 1),
        fecha_fin=date(2026, 11, 10),
        dias=10,
    )
    noviembre = _liquidar(
        user, larga, catalogos_mensual, date(2026, 11, 1), date(2026, 11, 30)
    )
    assert _sumar(noviembre, "INCAPACIDAD_LABORAL") == Decimal("1000000")


@pytest.mark.django_db
def test_el_banco_resta_solo_el_tramo_excluido(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = _user(nomina_user)
    from ewoa.cxc.models.banco_caja import BancoCaja

    empleado = crear_empleado(user, "910100004", nombre1="Beto", apellido1="Banco")
    contrato = crear_contrato(
        user, empleado, catalogos_mensual, salario_basico=Decimal("3000000")
    )
    contrato.banco = BancoCaja.objects.create(descripcion="Bancolombia prueba")
    contrato.cuenta_bancaria = "12345678901"
    contrato.tipo_cuenta = "A"
    contrato.save()
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=catalogos_mensual["tipo_nomina"],
        nombre="Banco",
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 31),
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    detalle = NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.LIQUIDADA,
        neto=Decimal("500000"),
        dias_netos=Decimal("30"),
    )
    concepto = _devengo("INCAPACIDAD_COMUN", "Incapacidad común")
    NominaConceptoCalculado.objects.create(
        detalle=detalle,
        concepto=concepto,
        codigo=concepto.codigo,
        nombre=concepto.nombre,
        tipo=concepto.tipo,
        clase=concepto.clase,
        valor=Decimal("100000"),
        excluir_plano_banco=True,
    )
    incluidos, excluidos = ArchivoBancarioService._separar(encabezado, "pab1")
    assert excluidos == []
    assert incluidos[0]["centavos"] == 40000000


@pytest.mark.django_db
def test_sln_toma_el_ultimo_ibc_prorrateado(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = _user(nomina_user)
    empleado = crear_empleado(user, "910100005", nombre1="Sara", apellido1="Licencia")
    crear_contrato(user, empleado, catalogos_mensual, salario_basico=Decimal("3000000"))
    _liquidar(user, empleado, catalogos_mensual, date(2026, 9, 1), date(2026, 9, 30))
    tipo, _ = TipoNovedadPila.objects.get_or_create(
        codigo="SLN", defaults={"descripcion": "Suspensión", "activo": True}
    )
    NominaNovedadPila.objects.create(
        tipo=tipo,
        empleado=empleado,
        anio=2026,
        mes=10,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 10),
        dias=10,
    )
    detalle = _liquidar(
        user, empleado, catalogos_mensual, date(2026, 10, 1), date(2026, 10, 31)
    )
    assert Decimal(detalle.bases_liquidacion["ibc_sln"]) == Decimal("1000000")
    encabezado = detalle.encabezado
    encabezado.estado = EstadoNominaChoices.LIQUIDADA
    encabezado.save(update_fields=["estado"])
    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    extra = planilla.detalles.get(es_linea_base=False, novedad_sln=True)
    assert extra.ibc_calculado == Decimal("1000000")
    base = planilla.detalles.get(es_linea_base=True)
    assert base.ibc_calculado == detalle.ibc_empleado - Decimal("1000000")

    quincena = TipoNominaFactory(descripcion="Quincena SLN", numero_periodos_mes=2)
    catalogos_q = dict(catalogos_mensual)
    catalogos_q["tipo_nomina"] = quincena
    quincenal = crear_empleado(user, "910100015", nombre1="Quino", apellido1="Sln")
    crear_contrato(user, quincenal, catalogos_q, salario_basico=Decimal("3000000"))
    _liquidar(user, quincenal, catalogos_q, date(2026, 10, 1), date(2026, 10, 15))
    NominaNovedadPila.objects.create(
        tipo=tipo,
        empleado=quincenal,
        anio=2026,
        mes=10,
        fecha_inicio=date(2026, 10, 16),
        fecha_fin=date(2026, 10, 25),
        dias=10,
    )
    segunda = _liquidar(
        user, quincenal, catalogos_q, date(2026, 10, 16), date(2026, 10, 31)
    )
    assert Decimal(segunda.bases_liquidacion["ibc_sln"]) == Decimal("1000000")


@pytest.mark.django_db
def test_maternidad_es_novedad_pila_y_marca_el_campo_26(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = _user(nomina_user)
    _devengo("LICENCIA_MATERNIDAD", "Licencia de maternidad")
    empleado = crear_empleado(user, "910100006", nombre1="Lina", apellido1="Madre")
    crear_contrato(user, empleado, catalogos_mensual, salario_basico=Decimal("3000000"))
    concepto = NominaConcepto.objects.get(codigo="LICENCIA_MATERNIDAD")
    with pytest.raises(NominaValidationError) as error:
        NovedadService.crear(
            user,
            {
                "empleado": empleado,
                "concepto": concepto,
                "fecha_inicio": date(2026, 10, 1),
                "fecha_fin": date(2026, 10, 10),
                "valor": Decimal("100000"),
            },
        )
    assert "maternidad" in error.value.detail["errors"][0]["message"]
    tipo, _ = TipoNovedadPila.objects.get_or_create(
        codigo="LMA", defaults={"descripcion": "Maternidad", "activo": True}
    )
    NovedadPilaService.crear(
        user,
        tipo_id=tipo.pk,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 10),
    )
    detalle = _liquidar(
        user, empleado, catalogos_mensual, date(2026, 10, 1), date(2026, 10, 31)
    )
    assert _sumar(detalle, "LICENCIA_MATERNIDAD") == Decimal("1000000")
    detalle.encabezado.estado = EstadoNominaChoices.LIQUIDADA
    detalle.encabezado.save(update_fields=["estado"])
    planilla = PilaGenerador.generar(user, anio=2026, mes=10)
    extra = planilla.detalles.get(novedad_lma=True)
    linea = LineaCotizante(
        secuencia=1,
        tipo_documento="CC",
        identificacion="1",
        tipo_cotizante="01",
        licencia_maternidad=extra.novedad_lma,
    )
    assert _trozo(armar_registro_02(linea), _SPEC_REG02, 26) == "X"


@pytest.mark.django_db
def test_prestamo_se_detiene_en_la_mitad_y_subsana_el_resto(
    nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _user(nomina_user)
    empleado = crear_empleado(user, "910100007", nombre1="Dario", apellido1="Deuda")
    crear_contrato(user, empleado, catalogos_mensual, salario_basico=Decimal("2000000"))
    Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("5000000"),
        saldo=Decimal("5000000"),
        cuota=Decimal("5000000"),
    )
    otra = _deduccion("OTRA_DEDUCCION", "Otra deducción")
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=otra,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 31),
        valor=Decimal("10000000"),
        valor_resuelto=Decimal("10000000"),
    )
    _deduccion("DEDUCCION_POR_SUBSANAR", "Deducción por subsanar")
    detalle = _liquidar(
        user, empleado, catalogos_mensual, date(2026, 10, 1), date(2026, 10, 31)
    )
    devengos = sum(
        Decimal(linea.valor)
        for linea in detalle.conceptos_calculados.filter(tipo="devengo")
    )
    ss = _sumar(detalle, "SALUD_EMP") + _sumar(detalle, "PENSION_EMP")
    mitad = (devengos - ss) * Decimal("0.5")
    assert _sumar(detalle, "PRESTAMO") == mitad
    generada = NominaNovedad.objects.get(generada_por_detalle=detalle)
    assert generada.concepto.codigo == "DEDUCCION_POR_SUBSANAR"
    assert generada.fecha_inicio == date(2026, 11, 1)
    assert generada.valor > 0
    generada.delete()
    assert not NominaNovedad.objects.filter(pk=generada.pk).exists()


@pytest.mark.django_db
def test_pensionado_01_usa_la_tabla_y_no_paga_aportes_del_empleador(
    nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    seed_fsp()
    user = _user(nomina_user)
    for cant, pct in (
        (Decimal("1"), Decimal("4")),
        (Decimal("3"), Decimal("10")),
        (Decimal("999"), Decimal("12")),
    ):
        TablaRangoLey.objects.update_or_create(
            codigo="SALUD_PENSIONADO",
            fecha=date(2026, 1, 1),
            cant_smmlv=cant,
            defaults={"porcentaje": pct, "activo": True},
        )
    subtipo = SubTipoCotizanteFactory(codigo="01", descripcion="Pensionado")
    casos = (
        (Decimal("1000000"), Decimal("4")),
        (Decimal("3000000"), Decimal("10")),
        (SMLV * 4, Decimal("12")),
    )
    for indice, (salario, porcentaje) in enumerate(casos):
        empleado = crear_empleado(
            user, f"91010001{indice}", nombre1="Pepe", apellido1=f"P{indice}"
        )
        contrato = crear_contrato(
            user, empleado, catalogos_mensual, salario_basico=salario
        )
        contrato.sub_tipo_cotizante = subtipo
        contrato.save(update_fields=["sub_tipo_cotizante"])
        detalle = _liquidar(
            user,
            empleado,
            catalogos_mensual,
            date(2026, 10, 1),
            date(2026, 10, 31),
        )
        esperado = (detalle.ibc_empleado * porcentaje / Decimal("100")).quantize(
            Decimal("0.000001")
        )
        assert _sumar(detalle, "SALUD_EMP").quantize(Decimal("0.000001")) == esperado
        assert _sumar(detalle, "PENSION_EMP") == 0
        assert _sumar(detalle, "FSP") == 0
        assert _sumar(detalle, "SALUD_PAT") == 0
        assert _sumar(detalle, "PENSION_PAT") == 0
        assert _sumar(detalle, "ARL") > 0


@pytest.mark.django_db
def test_arl_del_contrato_no_llena_el_registro_01(nomina_user, catalogos_mensual):
    user = _user(nomina_user)
    arl = EntidadNominaFactory(descripcion="ARL Sura", es_arl=True, codigo_pila="14-7")
    config = NominaConfigService.actualizar(user, {"entidad_arl_defecto": arl.pk})
    assert config.entidad_arl_defecto_id == arl.pk
    empleado = crear_empleado(user, "910100020", nombre1="Ana", apellido1="Riesgo")
    contrato = crear_contrato(user, empleado, catalogos_mensual)
    contrato.entidad_arl = arl
    contrato.save(update_fields=["entidad_arl"])
    otra = EntidadNominaFactory(descripcion="Otra ARL", es_arl=True, codigo_pila="14-8")
    contrato.entidad_arl = otra
    contrato.save(update_fields=["entidad_arl"])
    assert contrato.entidad_arl_id == otra.pk
    aportante = DatosAportante("Oceanic", "900", "1")
    fila = armar_registro_01(PlanillaArchivo(anio=2026, mes=10, aportante=aportante))
    assert aportante.codigo_arl == ""
    assert _trozo(fila, _SPEC_REG01, 14).strip() == ""


@pytest.mark.django_db
def test_reliquidar_devuelve_la_pila_a_borrador_sin_armar(
    nomina_user, catalogos_mensual
):
    seed_catalogos_liquidacion()
    user = _user(nomina_user)
    empleado = crear_empleado(user, "910100021", nombre1="Rita", apellido1="Liquida")
    crear_contrato(user, empleado, catalogos_mensual)
    detalle = _liquidar(
        user, empleado, catalogos_mensual, date(2026, 10, 1), date(2026, 10, 31)
    )
    detalle.encabezado.estado = EstadoNominaChoices.LIQUIDADA
    detalle.encabezado.save(update_fields=["estado"])
    planilla = PilaPlanilla.objects.create(
        anio=2026, mes=10, version_pila=1, estado=EstadoPilaChoices.LIQUIDADA
    )
    planilla.nominas.add(detalle.encabezado)
    antes = PilaDetalle.objects.count()
    aviso = PilaGenerador.marcar_por_reliquidacion(2026, 10)
    planilla.refresh_from_db()
    assert planilla.estado == EstadoPilaChoices.BORRADOR
    assert aviso
    assert planilla.advertencia == aviso
    assert PilaDetalle.objects.count() == antes
    with pytest.raises(NominaValidationError):
        ExportadorPila.archivos(planilla)

    planilla.estado = EstadoPilaChoices.LIQUIDADA
    planilla.advertencia = ""
    planilla.save(update_fields=["estado", "advertencia"])
    detalle.encabezado.save(update_fields=["updated_at"])
    data = PilaPlanillaSerializer(planilla).data
    assert data["advertencia"] == ""


@pytest.mark.django_db
def test_indemnizacion_de_salario_alto_corto_y_promedio(nomina_user, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = _user(nomina_user)
    assert _dias_indefinido(Decimal("0.5"), SMLV * 10, SMLV) == Decimal("20")
    assert _dias_indefinido(Decimal("0.5"), SMLV * 9, SMLV) == Decimal("15")
    empleado = crear_empleado(user, "910100022", nombre1="Ivan", apellido1="Indemniza")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000"),
        fecha_ingreso=date(2026, 1, 1),
    )
    contrato.tipo_contrato.tipo_duracion = TipoContrato.TipoDuracion.FIJO
    contrato.tipo_contrato.save(update_fields=["tipo_duracion"])
    contrato.fecha_vencimiento = date(2026, 10, 15)
    contrato.save(update_fields=["fecha_vencimiento"])
    assert _dias_articulo_64(contrato, date(2026, 10, 15), Decimal("1"), SMLV) == 0
    with pytest.raises(NominaValidationError):
        _dias_articulo_64(contrato, date(2026, 10, 16), Decimal("1"), SMLV)
    contrato.tipo_contrato.tipo_duracion = TipoContrato.TipoDuracion.OBRA
    contrato.tipo_contrato.save(update_fields=["tipo_duracion"])
    assert _dias_articulo_64(contrato, date(2026, 10, 15), Decimal("1"), SMLV) == 0
    contrato.fecha_vencimiento = None
    contrato.save(update_fields=["fecha_vencimiento"])
    assert _dias_articulo_64(contrato, date(2026, 10, 15), Decimal("1"), SMLV) == 0

    concepto = _devengo("BONO_PROMEDIO", "Bono")
    for mes, valor in ((8, "3000000"), (9, "1000000")):
        encabezado = NominaEncabezado.objects.create(
            tipo_nomina=catalogos_mensual["tipo_nomina"],
            nombre=f"Mes {mes}",
            fecha_inicio=date(2026, mes, 1),
            fecha_fin=date(2026, mes, 28),
            estado=EstadoNominaChoices.LIQUIDADA,
        )
        fila = NominaDetalle.objects.create(
            encabezado=encabezado,
            empleado=empleado,
            estado=EstadoNominaChoices.LIQUIDADA,
            dias_netos=Decimal("30"),
        )
        NominaConceptoCalculado.objects.create(
            detalle=fila,
            concepto=concepto,
            codigo=concepto.codigo,
            nombre=concepto.nombre,
            tipo=concepto.tipo,
            clase=concepto.clase,
            valor=Decimal(valor),
        )
    no_salarial = _devengo("BONO_NO_SAL", "Bono no salarial")
    no_salarial.salarial = False
    no_salarial.save(update_fields=["salarial"])
    NominaConceptoCalculado.objects.create(
        detalle=fila,
        concepto=no_salarial,
        codigo=no_salarial.codigo,
        nombre=no_salarial.nombre,
        tipo=no_salarial.tipo,
        clase=no_salarial.clase,
        valor=Decimal("9000000"),
    )
    assert _promedio_devengos(empleado.pk, date(2026, 10, 15)) == Decimal("2000000")
    SueldoEmpleado.objects.filter(contrato=contrato).update(basico=Decimal("4000000"))
    contrato.tipo_contrato.tipo_duracion = TipoContrato.TipoDuracion.INDEFINIDO
    contrato.tipo_contrato.save(update_fields=["tipo_duracion"])
    valor = _valor_indemnizacion(contrato, date(2026, 10, 15), True)
    dias = Decimal((date(2026, 10, 15) - date(2026, 1, 1)).days) / Decimal("365")
    esperado = (Decimal("2000000") / Decimal("30") * (Decimal("30") * dias)).quantize(
        Decimal("1")
    )
    assert valor == esperado
