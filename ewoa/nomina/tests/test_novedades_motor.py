"""Motor D3: novedades HE, bono manual y deducción (ctx.novedades inyectado)."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.models import (
    NominaConcepto,
    NominaNovedad,
    NominaNovedadPila,
    TipoNovedadPila,
    ValorLey,
)
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.motor import etapas
from ewoa.nomina.services.motor.contexto import NovedadMotor
from ewoa.nomina.services.motor.he import calcular_monto_he
from ewoa.nomina.services.motor.selector import ValorLeySelector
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
def usuario_liquida(nomina_user):
    grant_nomina_permissions(
        nomina_user,
        "liquidar",
        "view_nominaencabezado",
        "view_nominadetalle",
        "add_nominaconcepto",
        "view_nominaconcepto",
    )
    return nomina_user


def _patch_novedades(monkeypatch, novedades):
    orig = etapas.build_contexto

    def wrapped(**kwargs):
        ctx = orig(**kwargs)
        ctx.novedades = list(novedades)
        return ctx

    monkeypatch.setattr(etapas, "build_contexto", wrapped)
    monkeypatch.setattr(
        "ewoa.nomina.services.liquidacion_service.construir_contexto",
        wrapped,
    )


@pytest.mark.django_db
def test_he_hedo_persistida_sin_monkeypatch(usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "900100204")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hedo,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
        cantidad=Decimal("10"),
    )
    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )
    filas = list(detalle.conceptos_calculados.all())
    lineas = {fila.codigo: fila.valor for fila in filas}
    marcas = {fila.codigo: fila.es_novedad for fila in filas}
    assert lineas["HEDO"] == Decimal("125000.00")
    assert marcas["HEDO"] is True
    assert marcas["SALARIO"] is False


@pytest.mark.django_db
def test_hedo_ya_guardada_sobre_incapacidad_se_paga(usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "900100294")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    NominaConcepto.objects.update_or_create(
        codigo="INCAPACIDAD_COMUN",
        defaults={
            "nombre": "Incapacidad común",
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": True,
            "afecta_ibc": True,
            "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
            "es_sistema": True,
            "activo": True,
        },
    )
    tipo, _ = TipoNovedadPila.objects.get_or_create(
        codigo="INC",
        defaults={"descripcion": "Incapacidad"},
    )
    NominaNovedadPila.objects.create(
        tipo=tipo,
        empleado=empleado,
        anio=2026,
        mes=10,
        fecha_inicio=date(2026, 10, 5),
        fecha_fin=date(2026, 10, 5),
        dias=1,
    )
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hedo,
        fecha_inicio=date(2026, 10, 5),
        fecha_fin=date(2026, 10, 5),
        cantidad=Decimal("2"),
    )
    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 31),
    )
    lineas = {fila.codigo: fila.valor for fila in detalle.conceptos_calculados.all()}
    assert lineas["HEDO"] > 0


@pytest.mark.django_db
def test_he_hedo_42_horas_mes_210(monkeypatch, usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "900100200")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    _patch_novedades(
        monkeypatch,
        [NovedadMotor(concepto=hedo, cantidad=Decimal("10"), valor_resuelto=None)],
    )
    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )
    lineas = {r.codigo: r.valor for r in detalle.conceptos_calculados.all()}
    assert lineas["HEDO"] == Decimal("125000.00")
    assert detalle.ibc_empleado >= Decimal("2100000") + Decimal("125000")


@pytest.mark.django_db
def test_bono_manual_suma_neto_e_ibc(monkeypatch, usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "900100201")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
    )
    bono = NominaConcepto.objects.get(codigo="BONO_MANUAL")
    _patch_novedades(
        monkeypatch,
        [
            NovedadMotor(
                concepto=bono,
                cantidad=None,
                valor_resuelto=Decimal("100000"),
            )
        ],
    )
    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )
    assert Decimal(detalle.conceptos_calculados.get(codigo="BONO_MANUAL").valor) == (
        Decimal("100000")
    )
    assert detalle.neto > Decimal("1580000")


@pytest.mark.django_db
def test_deduccion_resta_neto_sin_ibc(monkeypatch, usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "900100202")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
    )
    ded = NominaConcepto.objects.get(codigo="DED_MANUAL")
    _patch_novedades(
        monkeypatch,
        [
            NovedadMotor(
                concepto=ded,
                cantidad=None,
                valor_resuelto=Decimal("50000"),
            )
        ],
    )
    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )
    assert detalle.ibc_empleado == Decimal("1500000.00")
    assert detalle.neto == Decimal("1580000.00") - Decimal("50000")


@pytest.mark.django_db
def test_sin_novedades_regresion_1580000(usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "900100203")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
    )
    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )
    assert detalle.neto == Decimal("1580000.00")


def _concepto_prueba(
    codigo: str,
    *,
    salarial: bool,
    afecta_ibc: bool,
    afecta_cesantias: bool = False,
) -> NominaConcepto:
    concepto, _ = NominaConcepto.objects.update_or_create(
        codigo=codigo,
        defaults={
            "nombre": codigo,
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": salarial,
            "afecta_ibc": afecta_ibc,
            "afecta_cesantias": afecta_cesantias,
            "tipo_valor": NominaConcepto.TipoValor.MANUAL,
            "es_sistema": False,
            "emite_d2": False,
            "activo": True,
        },
    )
    return concepto


@pytest.mark.django_db
def test_novedad_ibc_no_sube_la_provision(
    monkeypatch, usuario_liquida, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "900100205")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
    )
    bono = _concepto_prueba("BONO_IBC", salarial=False, afecta_ibc=True)
    _patch_novedades(
        monkeypatch,
        [NovedadMotor(concepto=bono, cantidad=None, valor_resuelto=Decimal("100000"))],
    )
    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )
    cesantias = detalle.conceptos_calculados.get(codigo="CESANTIAS")
    assert detalle.ibc_empleado == Decimal("1600000.00")
    assert cesantias.valor == Decimal("141610.00")


@pytest.mark.django_db
def test_novedad_salarial_no_sube_el_ibc(
    monkeypatch, usuario_liquida, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "900100206")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000.00"),
    )
    bono = _concepto_prueba(
        "BONO_SAL", salarial=True, afecta_ibc=False, afecta_cesantias=True
    )
    _patch_novedades(
        monkeypatch,
        [NovedadMotor(concepto=bono, cantidad=None, valor_resuelto=Decimal("100000"))],
    )
    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )
    cesantias = detalle.conceptos_calculados.get(codigo="CESANTIAS")
    assert detalle.ibc_empleado == Decimal("1500000.00")
    assert cesantias.valor == Decimal("149940.00")


def _concepto_horas(codigo: str, nombre: str, recargo: str) -> NominaConcepto:
    concepto, _ = NominaConcepto.objects.update_or_create(
        codigo=codigo,
        defaults={
            "nombre": nombre,
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": True,
            "afecta_ibc": True,
            "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
            "recargo_pct": Decimal(recargo),
            "es_sistema": True,
            "emite_d2": False,
            "activo": True,
        },
    )
    return concepto


@pytest.mark.django_db
def test_hedf_y_hodf_en_dia_habil_se_pagan(usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "900100250")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    hedf = _concepto_horas("HEDF", "Hora extra diurna festiva", "115")
    hodf = _concepto_horas("HODF", "Hora ordinaria diurna festiva", "75")
    dia_habil = date(2026, 10, 5)
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hedf,
        fecha_inicio=dia_habil,
        fecha_fin=dia_habil,
        cantidad=Decimal("2"),
    )
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hodf,
        fecha_inicio=dia_habil,
        fecha_fin=dia_habil,
        cantidad=Decimal("2"),
    )
    ValorLey.objects.update_or_create(
        codigo=ValorLey.Codigo.RECARGO_DOMINICAL,
        fecha=date(2026, 7, 1),
        defaults={"valor": Decimal("90"), "activo": True},
    )

    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 31),
    )
    jornada = ValorLeySelector.vigente("JORNADA_SEMANAL_HORAS", date(2026, 10, 31))
    for concepto, recargo in ((hedf, "115"), (hodf, "90")):
        linea = detalle.conceptos_calculados.get(codigo=concepto.codigo)
        esperado = calcular_monto_he(
            Decimal("2100000.00"), jornada, Decimal(recargo), Decimal("2")
        )
        assert linea.valor == esperado
        assert linea.cantidad == Decimal("2")
        assert linea.es_novedad is True


@pytest.mark.django_db
def test_novedad_se_paga_una_vez_en_las_dos_quincenas(
    usuario_liquida, contrato_catalogos
):
    seed_catalogos_liquidacion()
    tipo = TipoNominaFactory(
        descripcion="Quincenal novedad",
        numero_periodos_mes=2,
    )
    catalogos = {**contrato_catalogos, "tipo_nomina": tipo}
    empleado = crear_empleado(usuario_liquida, "900100210")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos,
        salario_basico=Decimal("1500000.00"),
    )
    bono = NominaConcepto.objects.get(codigo="BONO_MANUAL")
    deduccion = NominaConcepto.objects.get(codigo="DED_MANUAL")
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=bono,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 31),
        valor=Decimal("100000"),
        valor_resuelto=Decimal("100000"),
    )
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=deduccion,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 31),
        valor=Decimal("40000"),
        valor_resuelto=Decimal("40000"),
    )
    primera = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 15),
        tipo_nomina_id=tipo.pk,
    )
    segunda = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 16),
        fecha_fin=date(2026, 10, 31),
        tipo_nomina_id=tipo.pk,
    )
    bonos = list(primera.conceptos_calculados.filter(codigo="BONO_MANUAL")) + list(
        segunda.conceptos_calculados.filter(codigo="BONO_MANUAL")
    )
    deducciones = list(primera.conceptos_calculados.filter(codigo="DED_MANUAL")) + list(
        segunda.conceptos_calculados.filter(codigo="DED_MANUAL")
    )
    assert len(bonos) == 1
    assert bonos[0].valor == Decimal("100000")
    assert bonos[0].novedad_id is not None
    assert len(deducciones) == 1
    assert deducciones[0].valor == Decimal("40000")

    otra = LiquidacionService.reliquidar_detalle(
        usuario_liquida, primera.encabezado_id, primera.pk
    )
    assert otra.conceptos_calculados.filter(codigo="BONO_MANUAL").count() == 1


def _vigencia_dominical(fecha: date, valor: str) -> None:
    ValorLey.objects.update_or_create(
        codigo=ValorLey.Codigo.RECARGO_DOMINICAL,
        fecha=fecha,
        defaults={"valor": Decimal(valor), "activo": True},
    )


@pytest.mark.django_db
def test_dominical_de_sistema_sigue_la_vigencia(usuario_liquida, catalogos_mensual):
    seed_catalogos_liquidacion()
    _vigencia_dominical(date(2026, 1, 1), "80")
    _vigencia_dominical(date(2026, 7, 1), "90")
    empleado = crear_empleado(usuario_liquida, "900100260")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000.00"),
    )
    hodf = _concepto_horas("HODF", "Hora ordinaria diurna festiva", "75")
    honf = _concepto_horas("HONF", "Hora ordinaria nocturna festiva", "110")
    propia = _concepto_horas("HEXTRA_CIA", "Hora extra de la empresa", "40")
    propia.es_sistema = False
    propia.save(update_fields=["es_sistema"])
    marzo = date(2026, 3, 8)
    noviembre = date(2026, 11, 8)
    for concepto, dia in (
        (hodf, marzo),
        (honf, marzo),
        (hodf, noviembre),
        (honf, noviembre),
        (propia, noviembre),
    ):
        NominaNovedad.objects.create(
            empleado=empleado,
            concepto=concepto,
            fecha_inicio=dia,
            fecha_fin=dia,
            cantidad=Decimal("2"),
        )

    marzo_det = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 3, 1),
        fecha_fin=date(2026, 3, 31),
    )
    nov_det = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 11, 1),
        fecha_fin=date(2026, 11, 30),
    )
    salario = Decimal("2100000.00")
    jornada_marzo = ValorLeySelector.vigente("JORNADA_SEMANAL_HORAS", date(2026, 3, 31))
    jornada_nov = ValorLeySelector.vigente("JORNADA_SEMANAL_HORAS", date(2026, 11, 30))

    def monto(detalle, codigo):
        return detalle.conceptos_calculados.get(codigo=codigo).valor

    assert monto(marzo_det, "HODF") == calcular_monto_he(
        salario, jornada_marzo, Decimal("80"), Decimal("2")
    )
    assert monto(marzo_det, "HONF") == calcular_monto_he(
        salario, jornada_marzo, Decimal("115"), Decimal("2")
    )
    ordinario = calcular_monto_he(salario, jornada_nov, Decimal("0"), Decimal("2"))
    assert monto(nov_det, "HODF") == ordinario * Decimal("1.90")
    assert monto(nov_det, "HONF") == calcular_monto_he(
        salario, jornada_nov, Decimal("125"), Decimal("2")
    )
    assert monto(nov_det, "HEXTRA_CIA") == calcular_monto_he(
        salario, jornada_nov, Decimal("40"), Decimal("2")
    )
