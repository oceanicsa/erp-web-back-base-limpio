"""Pago de prima por semestre y de cesantías por año."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import (
    EstadoNominaChoices,
    NominaConcepto,
    NominaDetalle,
    NominaEncabezado,
    NominaNovedad,
    ProvisionMovimiento,
    TipoProvisionMovimiento,
)
from ewoa.nomina.services.dotacion_service import DotacionService
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.provision_service import (
    ProvisionService,
    fechas_novedad_intereses,
)
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import EntidadNominaFactory, TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion


def _concepto(codigo: str) -> None:
    NominaConcepto.objects.update_or_create(
        codigo=codigo,
        defaults={
            "nombre": codigo,
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "activo": True,
        },
    )


def _causar(empleado, codigo: str, anio: int, mes: int, valor: str) -> None:
    ProvisionMovimiento.objects.create(
        empleado=empleado,
        codigo=codigo,
        tipo=TipoProvisionMovimiento.CAUSACION,
        anio=anio,
        mes=mes,
        valor=Decimal(valor),
    )


def test_prima_en_junio_sugiere_el_primer_semestre():
    assert ProvisionService.sugerir_prima(date(2026, 6, 15)) == (2026, 1)
    assert ProvisionService.sugerir_prima(date(2026, 2, 1)) == (2025, 2)
    assert ProvisionService.sugerir_cesantias(date(2027, 2, 10)) == 2026


@pytest.mark.django_db
def test_pago_de_prima_no_incluye_el_otro_semestre(nomina_user):
    _concepto("PRIMA")
    empleado = crear_empleado(nomina_user, "710100201")
    _causar(empleado, "PRIMA", 2026, 6, "100000")
    _causar(empleado, "PRIMA", 2026, 7, "50000")

    filas = ProvisionService.saldos_ventana("PRIMA", 2026, 1, 6)
    assert filas[0]["saldo"] == "100000.000000"

    ProvisionService.pagar_ventana(
        codigo="PRIMA",
        anio=2026,
        mes_desde=1,
        mes_hasta=6,
        observacion="Pago PRIMA 2026",
        hoy=date(2026, 7, 15),
    )
    pago = ProvisionMovimiento.objects.get(
        empleado=empleado,
        codigo="PRIMA",
        tipo=TipoProvisionMovimiento.PAGO,
    )
    assert pago.valor == Decimal("100000")
    assert pago.mes == 6
    novedad = NominaNovedad.objects.get(empleado=empleado)
    assert novedad.valor_resuelto == Decimal("100000")
    assert novedad.fecha_inicio == date(2026, 7, 1)
    assert novedad.fecha_fin == date(2026, 7, 31)
    assert ProvisionService.saldos_ventana("PRIMA", 2026, 7, 12)[0]["saldo"] == (
        "50000.000000"
    )


@pytest.mark.django_db
def test_pagar_un_empleado_no_repite_ni_toca_al_otro(nomina_user):
    _concepto("PRIMA")
    uno = crear_empleado(nomina_user, "710100205")
    otro = crear_empleado(
        nomina_user,
        "710100206",
        nombre1="Ana",
        apellido1="Lopez",
    )
    _causar(uno, "PRIMA", 2026, 6, "100000")
    _causar(otro, "PRIMA", 2026, 6, "40000")

    filas = ProvisionService.pagar_ventana(
        codigo="PRIMA",
        anio=2026,
        mes_desde=1,
        mes_hasta=6,
        observacion="Pago PRIMA 2026",
        hoy=date(2026, 7, 15),
        empleado_id=uno.pk,
    )
    assert [fila["empleado"] for fila in filas] == [uno.pk]

    with pytest.raises(NominaValidationError):
        ProvisionService.pagar_ventana(
            codigo="PRIMA",
            anio=2026,
            mes_desde=1,
            mes_hasta=6,
            observacion="Pago PRIMA 2026",
            hoy=date(2026, 7, 15),
            empleado_id=uno.pk,
        )
    pagos = ProvisionMovimiento.objects.filter(
        codigo="PRIMA",
        tipo=TipoProvisionMovimiento.PAGO,
    )
    assert pagos.filter(empleado=uno).count() == 1
    assert pagos.filter(empleado=otro).count() == 0
    restante = ProvisionService.saldos_ventana("PRIMA", 2026, 1, 6)
    assert [fila["empleado"] for fila in restante] == [otro.pk]


@pytest.mark.django_db
def test_pago_de_cesantias_no_incluye_el_enero_siguiente(nomina_user):
    _concepto("CESANTIAS")
    empleado = crear_empleado(nomina_user, "710100202")
    _causar(empleado, "CESANTIAS", 2026, 12, "80000")
    _causar(empleado, "CESANTIAS", 2027, 1, "20000")

    filas = ProvisionService.saldos_ventana("CESANTIAS", 2026, 1, 12)
    assert len(filas) == 1
    assert filas[0]["saldo"] == "80000.000000"

    ProvisionService.pagar_ventana(
        codigo="CESANTIAS",
        anio=2026,
        mes_desde=1,
        mes_hasta=12,
        observacion="Pago CESANTIAS 2026",
        hoy=date(2027, 2, 10),
    )
    novedad = NominaNovedad.objects.get(empleado=empleado)
    assert novedad.valor_resuelto == Decimal("80000")
    assert novedad.fecha_inicio == date(2027, 2, 1)
    assert novedad.fecha_fin == date(2027, 2, 28)
    assert ProvisionService.saldos_ventana("CESANTIAS", 2027, 1, 12)[0]["saldo"] == (
        "20000.000000"
    )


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


@pytest.mark.django_db
def test_el_pago_de_prima_entra_en_la_nomina_de_julio(
    usuario_liquida, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "710100204")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    _causar(empleado, "PRIMA", 2026, 6, "100000")
    ProvisionService.pagar_ventana(
        codigo="PRIMA",
        anio=2026,
        mes_desde=1,
        mes_hasta=6,
        observacion="Pago PRIMA 2026",
        hoy=date(2026, 7, 15),
    )

    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 7, 1),
        fecha_fin=date(2026, 7, 31),
    )
    linea = detalle.conceptos_calculados.get(codigo="PRIMA", es_novedad=True)
    assert linea.valor == Decimal("100000")
    assert linea.clase == NominaConcepto.Clase.EMPLEADO
    assert linea.tipo == NominaConcepto.Tipo.DEVENGO


@pytest.mark.django_db
def test_el_pago_de_intereses_entra_en_la_nomina_de_enero(
    usuario_liquida, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_liquida, "710100205")
    crear_contrato(
        usuario_liquida,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000"),
        fecha_ingreso=date(2025, 1, 1),
    )
    _causar(empleado, "INT_CESANTIAS", 2025, 12, "19992")
    ProvisionService.pagar_ventana(
        codigo="INT_CESANTIAS",
        anio=2025,
        mes_desde=1,
        mes_hasta=12,
        observacion="Pago INT_CESANTIAS 2025",
        hoy=date(2026, 11, 14),
        fechas_novedad=lambda empleado_id: fechas_novedad_intereses(
            2025, 1, empleado_id
        ),
    )

    detalle = LiquidacionService.liquidar_empleado(
        usuario_liquida,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 1, 1),
        fecha_fin=date(2026, 1, 31),
    )
    linea = detalle.conceptos_calculados.get(
        codigo="INT_CESANTIAS", es_novedad=True
    )
    assert linea.valor == Decimal("19992")
    assert linea.clase == NominaConcepto.Clase.EMPLEADO
    assert linea.tipo == NominaConcepto.Tipo.DEVENGO


@pytest.mark.django_db
def test_excel_de_cesantias_ordena_por_fondo(nomina_user, contrato_catalogos):
    fondo_z = contrato_catalogos["entidad_cesantia"]
    fondo_z.codigo_pila = "2301"
    fondo_z.save(update_fields=["codigo_pila"])
    fondo_a = EntidadNominaFactory(
        es_cesantias=True,
        es_eps=False,
        es_afp=False,
        es_arl=False,
        es_ccf=False,
        codigo_pila="0201",
    )
    primero = crear_empleado(nomina_user, "710100301", nombre1="Zoe", apellido1="Zulu")
    segundo = crear_empleado(
        nomina_user, "710100302", nombre1="Ana", apellido1="Arango"
    )
    for empleado, segundo_nombre, segundo_apellido in (
        (primero, "Luz", "Paz"),
        (segundo, "Maria", "Diaz"),
    ):
        empleado.nombre2 = segundo_nombre
        empleado.apellido2 = segundo_apellido
        empleado.tipo_identificacion.codigo_dian = "13"
        empleado.tipo_identificacion.save(update_fields=["codigo_dian"])
        empleado.save(update_fields=["nombre2", "apellido2"])
    contrato_primero = crear_contrato(
        nomina_user,
        primero,
        contrato_catalogos,
        salario_basico=Decimal("1800000"),
    )
    contrato_primero.entidad_cesantia = fondo_a
    contrato_primero.save(update_fields=["entidad_cesantia"])
    crear_contrato(
        nomina_user,
        segundo,
        contrato_catalogos,
        salario_basico=Decimal("2000000"),
    )
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=contrato_catalogos["tipo_nomina"],
        nombre="Cesantías 2026",
        fecha_inicio=date(2026, 12, 1),
        fecha_fin=date(2026, 12, 30),
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    detalle = NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=primero,
        estado=EstadoNominaChoices.LIQUIDADA,
        dias_netos=Decimal("30"),
    )
    ProvisionMovimiento.objects.create(
        empleado=primero,
        codigo="CESANTIAS",
        tipo=TipoProvisionMovimiento.CAUSACION,
        anio=2026,
        mes=12,
        valor=Decimal("100000"),
        detalle=detalle,
    )
    _causar(segundo, "CESANTIAS", 2026, 12, "80000")

    filas = ProvisionService.filas_fondo(2026)
    assert [fila["codigo_fondo"] for fila in filas] == ["0201", "2301"]
    assert [fila["apellido1"] for fila in filas] == ["Zulu", "Arango"]
    fila = filas[0]
    assert list(fila) == [
        "tipo_doc",
        "numero_doc",
        "apellido1",
        "apellido2",
        "nombre1",
        "nombre2",
        "salario_basico",
        "dias",
        "salario_base",
        "aporte",
        "codigo_fondo",
    ]
    assert fila["tipo_doc"] == "CC"
    assert fila["numero_doc"] == "710100301"
    assert fila["nombre2"] == "Luz"
    assert fila["salario_basico"] == Decimal("1800000.00")
    assert fila["dias"] == 30
    assert fila["aporte"] == Decimal("100000.00")
    assert fila["salario_base"] == Decimal("1200000.00")
    assert filas[1]["aporte"] == Decimal("80000.00")
    assert filas[1]["dias"] == 0
    assert filas[1]["salario_base"] == Decimal("2000000.00")
    solo = ProvisionService.filas_fondo(2026, segundo.pk)
    assert [item["numero_doc"] for item in solo] == ["710100302"]


@pytest.mark.django_db
def test_dotacion_exige_valor(nomina_user):
    empleado = crear_empleado(nomina_user, "710100203")
    with pytest.raises(NominaValidationError):
        DotacionService.crear(
            empleado_id=empleado.pk,
            fecha=date(2026, 9, 1),
            descripcion="Camisa",
            valor=Decimal("0"),
        )
