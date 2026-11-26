# pylint: disable=redefined-outer-name
"""
Préstamos y embargos en la liquidación.
"""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.tercero import Tercero
from ewoa.common.tests.factories import TerceroFactory, TipoDeIdentificacionFactory
from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import (
    Embargo,
    EstadoNominaChoices,
    ModoEmbargo,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaDeduccionAplicada,
    NominaDetalle,
    NominaEncabezado,
    Prestamo,
    PrestamoPeriodo,
    ProvisionMovimiento,
    TipoExcepcionPrestamo,
    TipoProvisionMovimiento,
)
from ewoa.nomina.serializers.deducciones import PrestamoSerializer
from ewoa.nomina.services.deducciones_service import DeduccionService
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.motor.contexto import ContextoLiquidacion, LineaCalculada
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion

PERIODO = (date(2026, 9, 1), date(2026, 9, 30))


def _sumar(detalle, codigo: str) -> Decimal:
    total = Decimal("0")
    for fila in NominaConceptoCalculado.objects.filter(detalle=detalle, codigo=codigo):
        total += Decimal(fila.valor)
    return total


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Administración deducciones",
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
def test_prestamo_genera_linea_y_baja_el_saldo(usuario_nomina, catalogos_mensual):
    seed_catalogos_liquidacion()
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100200")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )
    prestamo = Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("500000"),
        cuota=Decimal("100000"),
    )

    detalle = _liquidar(user, empleado)
    prestamo.refresh_from_db()

    assert _sumar(detalle, "PRESTAMO") == Decimal("100000")
    assert prestamo.saldo == Decimal("400000")
    linea = detalle.conceptos_calculados.get(codigo="PRESTAMO")
    assert linea.es_novedad is False


@pytest.mark.django_db
def test_excepcion_no_descuenta_el_prestamo(usuario_nomina, catalogos_mensual):
    seed_catalogos_liquidacion()
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100201")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )
    prestamo = Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("500000"),
        cuota=Decimal("100000"),
    )
    PrestamoPeriodo.objects.create(
        prestamo=prestamo,
        anio=2026,
        mes=9,
        tipo=TipoExcepcionPrestamo.NO_DESCONTAR,
    )

    detalle = _liquidar(user, empleado)
    prestamo.refresh_from_db()

    assert _sumar(detalle, "PRESTAMO") == Decimal("0")
    assert prestamo.saldo == Decimal("500000")


@pytest.mark.django_db
def test_abono_en_prima_baja_saldo_sin_linea_de_nomina(
    usuario_nomina, catalogos_mensual
):
    seed_catalogos_liquidacion()
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100203")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )
    prestamo = Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("500000"),
        cuota=Decimal("100000"),
    )
    PrestamoPeriodo.objects.create(
        prestamo=prestamo,
        anio=2026,
        mes=9,
        tipo=TipoExcepcionPrestamo.ABONO_PRIMA,
    )

    detalle = _liquidar(user, empleado)
    prestamo.refresh_from_db()
    pago = ProvisionMovimiento.objects.get(
        detalle=detalle,
        codigo="PRIMA",
        tipo=TipoProvisionMovimiento.PAGO,
    )

    assert _sumar(detalle, "PRESTAMO") == Decimal("0")
    assert prestamo.saldo == Decimal("400000")
    assert pago.valor == Decimal("100000")


@pytest.mark.django_db
def test_embargo_respeta_dos_quintos_y_deja_pendiente(
    usuario_nomina, catalogos_mensual
):
    seed_catalogos_liquidacion()
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100202")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )
    embargo = Embargo.objects.create(
        empleado=empleado,
        modo=ModoEmbargo.FIJO,
        valor=Decimal("2000000"),
        prioridad=1,
        beneficiario=TerceroFactory(),
    )

    detalle = _liquidar(user, empleado)
    embargo.refresh_from_db()
    # Neto tras SS: 2.000.000 + 200.000 auxilio − 80.000 − 80.000 = 2.040.000.
    # Dos quintos = 816.000. El resto queda pendiente.
    assert _sumar(detalle, "EMBARGO") == Decimal("816000")
    assert embargo.saldo_pendiente == Decimal("1184000")
    assert "PRESTAMO" not in {
        fila.codigo for fila in detalle.conceptos_calculados.all()
    }


@pytest.mark.django_db
def test_embargo_fijo_cobra_solo_el_saldo_en_el_segundo_periodo(
    usuario_nomina, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_nomina, "300100207")
    contrato = crear_contrato(
        usuario_nomina,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1380000.00"),
    )
    embargo = Embargo.objects.create(
        empleado=empleado,
        modo=ModoEmbargo.FIJO,
        valor=Decimal("800000"),
        prioridad=1,
        beneficiario=TerceroFactory(),
    )
    primero = _aplicar_neto(
        empleado, contrato, PERIODO[0], PERIODO[1], Decimal("1380000")
    )
    segundo = _aplicar_neto(
        empleado,
        contrato,
        date(2026, 10, 1),
        date(2026, 10, 31),
        Decimal("1380000"),
    )
    embargo.refresh_from_db()

    assert _embargo_de(primero) == Decimal("552000")
    assert _embargo_de(segundo) == Decimal("248000")
    assert embargo.saldo_pendiente == Decimal("0")


@pytest.mark.django_db
def test_embargo_usa_el_neto_tras_seguridad_social(usuario_nomina, catalogos_mensual):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(usuario_nomina, "300100205")
    contrato = crear_contrato(
        usuario_nomina,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1000000.00"),
    )
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=catalogos_mensual["tipo_nomina"],
        nombre="Embargo con novedad",
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )
    detalle = NominaDetalle.objects.create(encabezado=encabezado, empleado=empleado)
    embargo = Embargo.objects.create(
        empleado=empleado,
        modo=ModoEmbargo.FIJO,
        valor=Decimal("1000000"),
        prioridad=1,
        beneficiario=TerceroFactory(),
    )
    salario = NominaConcepto.objects.get(codigo="SALARIO")
    salud = NominaConcepto.objects.get(codigo="SALUD_EMP")
    deduccion = NominaConcepto.objects.get(codigo="DED_MANUAL")
    ctx = ContextoLiquidacion(
        empleado=empleado,
        contrato=contrato,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
        encabezado=encabezado,
        detalle=detalle,
        valores_ley={"TOPE_EMBARGO_FRACCION": Decimal("0.4")},
        conceptos={"EMBARGO": NominaConcepto.objects.get(codigo="EMBARGO")},
        exoneracion_114_1=False,
        salario_mensual=Decimal("1000000"),
    )
    ctx.lineas = [
        LineaCalculada(concepto=salario, valor=Decimal("1000000")),
        LineaCalculada(concepto=salud, valor=Decimal("40000")),
        LineaCalculada(concepto=deduccion, valor=Decimal("200000"), es_novedad=True),
    ]

    DeduccionService.aplicar(ctx)

    embargo.refresh_from_db()
    tomado = sum(
        (linea.valor for linea in ctx.lineas if linea.concepto.codigo == "EMBARGO"),
        Decimal("0"),
    )
    # Neto tras SS = 960.000. Dos quintos = 384.000.
    # La deducción de novedad no entra en esa base.
    assert tomado == Decimal("384000")
    assert embargo.saldo_pendiente == Decimal("616000")


@pytest.mark.django_db
def test_embargo_sin_neto_no_mueve_el_pendiente(usuario_nomina, catalogos_mensual):
    seed_catalogos_liquidacion()
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100203")
    contrato = crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=catalogos_mensual["tipo_nomina"],
        nombre="Sin neto",
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
    )
    detalle = NominaDetalle.objects.create(encabezado=encabezado, empleado=empleado)
    embargo = Embargo.objects.create(
        empleado=empleado,
        modo=ModoEmbargo.PORCENTAJE,
        valor=Decimal("50"),
        prioridad=1,
        beneficiario=TerceroFactory(),
    )
    ctx = ContextoLiquidacion(
        empleado=empleado,
        contrato=contrato,
        fecha_inicio=PERIODO[0],
        fecha_fin=PERIODO[1],
        encabezado=encabezado,
        detalle=detalle,
        valores_ley={"TOPE_EMBARGO_FRACCION": Decimal("0.4")},
        conceptos={"EMBARGO": NominaConcepto.objects.get(codigo="EMBARGO")},
        exoneracion_114_1=False,
        salario_mensual=Decimal("2000000"),
    )

    DeduccionService.aplicar(ctx)

    embargo.refresh_from_db()
    assert embargo.saldo_pendiente == Decimal("0")
    assert not NominaDeduccionAplicada.objects.filter(detalle=detalle).exists()


@pytest.mark.django_db
def test_no_devuelve_si_otra_nomina_del_mismo_dia_ya_desconto(
    usuario_nomina, catalogos_mensual
):
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100204")
    tipo = catalogos_mensual["tipo_nomina"]
    prestamo = Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("300000"),
        cuota=Decimal("100000"),
    )
    primera, detalle_1 = _periodo(tipo, empleado, date(2026, 9, 1), date(2026, 9, 15))
    segunda, detalle_2 = _periodo(tipo, empleado, date(2026, 9, 1), date(2026, 9, 30))
    NominaDeduccionAplicada.objects.create(
        detalle=detalle_1,
        prestamo=prestamo,
        valor=Decimal("100000"),
        saldo_antes=Decimal("500000"),
        saldo_despues=Decimal("400000"),
    )
    NominaDeduccionAplicada.objects.create(
        detalle=detalle_2,
        prestamo=prestamo,
        valor=Decimal("100000"),
        saldo_antes=Decimal("400000"),
        saldo_despues=Decimal("300000"),
    )

    with pytest.raises(NominaValidationError):
        DeduccionService.revertir_encabezado(primera)

    DeduccionService.revertir_encabezado(segunda)
    prestamo.refresh_from_db()
    assert prestamo.saldo == Decimal("400000")


@pytest.mark.django_db
def test_no_reasigna_un_prestamo_a_otro_empleado(usuario_nomina, catalogos_mensual):
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100205")
    prestamo = Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("500000"),
        cuota=Decimal("100000"),
    )
    serializer = PrestamoSerializer(
        prestamo,
        data={"empleado": 999999, "cuota": "150000"},
        partial=True,
    )
    assert serializer.is_valid(), serializer.errors
    serializer.save()
    prestamo.refresh_from_db()

    assert prestamo.empleado_id == empleado.pk
    assert prestamo.cuota == Decimal("150000.000000")


@pytest.mark.django_db
def test_crear_prestamo_sin_saldo_copia_el_monto(usuario_nomina, catalogos_mensual):
    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100206")
    serializer = PrestamoSerializer(
        data={
            "empleado": empleado.pk,
            "monto": "600000",
            "cuota": "200000",
        }
    )
    assert serializer.is_valid(), serializer.errors
    prestamo = serializer.save()

    assert prestamo.saldo == Decimal("600000.000000")


def _embargo_de(ctx: ContextoLiquidacion) -> Decimal:
    total = Decimal("0")
    for linea in ctx.lineas:
        if linea.concepto.codigo == "EMBARGO":
            total += linea.valor
    return total


def _aplicar_neto(empleado, contrato, inicio, fin, neto: Decimal):
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=contrato.tipo_nomina,
        nombre=f"Embargo {fin}",
        fecha_inicio=inicio,
        fecha_fin=fin,
    )
    detalle = NominaDetalle.objects.create(encabezado=encabezado, empleado=empleado)
    salario = NominaConcepto.objects.get(codigo="SALARIO")
    ctx = ContextoLiquidacion(
        empleado=empleado,
        contrato=contrato,
        fecha_inicio=inicio,
        fecha_fin=fin,
        encabezado=encabezado,
        detalle=detalle,
        valores_ley={"TOPE_EMBARGO_FRACCION": Decimal("0.4")},
        conceptos={"EMBARGO": NominaConcepto.objects.get(codigo="EMBARGO")},
        exoneracion_114_1=False,
        salario_mensual=neto,
    )
    ctx.lineas = [LineaCalculada(concepto=salario, valor=neto)]
    return DeduccionService.aplicar(ctx)


def _periodo(tipo, empleado, inicio, fin):
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=tipo,
        nombre=f"Nómina {fin}",
        fecha_inicio=inicio,
        fecha_fin=fin,
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    detalle = NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    return encabezado, detalle


@pytest.fixture
def usuario_nomina(nomina_user):
    return nomina_user


@pytest.mark.django_db
def test_abono_de_prima_se_aplica_una_vez_en_el_mes(usuario_nomina, contrato_catalogos):
    seed_catalogos_liquidacion()
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    tipo = TipoNominaFactory(descripcion="Quincenal abono", numero_periodos_mes=2)
    catalogos = {**contrato_catalogos, "tipo_nomina": tipo}
    empleado = crear_empleado(user, "300100210")
    crear_contrato(user, empleado, catalogos, salario_basico=Decimal("2000000.00"))
    prestamo = Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("500000"),
        cuota=Decimal("100000"),
    )
    PrestamoPeriodo.objects.create(
        prestamo=prestamo,
        anio=2026,
        mes=10,
        tipo=TipoExcepcionPrestamo.ABONO_PRIMA,
    )
    LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 15),
        tipo_nomina_id=tipo.pk,
    )
    LiquidacionService.liquidar_empleado(
        user,
        empleado_id=empleado.pk,
        fecha_inicio=date(2026, 10, 16),
        fecha_fin=date(2026, 10, 31),
        tipo_nomina_id=tipo.pk,
    )
    prestamo.refresh_from_db()
    assert prestamo.saldo == Decimal("408370.000000")
    assert NominaDeduccionAplicada.objects.filter(prestamo=prestamo).count() == 1


@pytest.mark.django_db
def test_embargo_con_pagos_conserva_lo_descontado(api_client, usuario_nomina):
    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100280")
    embargo = Embargo.objects.create(
        empleado=empleado,
        modo=ModoEmbargo.FIJO,
        valor=Decimal("200000"),
        saldo_pendiente=Decimal("100000"),
        prioridad=1,
        beneficiario=TerceroFactory(),
    )
    tipo = TipoNominaFactory()
    encabezado = NominaEncabezado.objects.create(
        tipo_nomina=tipo,
        fecha_inicio=date(2026, 8, 1),
        fecha_fin=date(2026, 8, 30),
    )
    detalle = NominaDetalle.objects.create(encabezado=encabezado, empleado=empleado)
    NominaDeduccionAplicada.objects.create(
        detalle=detalle,
        embargo=embargo,
        valor=Decimal("100000"),
        saldo_antes=Decimal("200000"),
        saldo_despues=Decimal("100000"),
    )
    api_client.force_authenticate(user=user)
    url = f"/api/nomina/embargos/{embargo.pk}/"

    borrado = api_client.delete(url)
    assert borrado.status_code == 400
    embargo.refresh_from_db()
    assert embargo.activo is True

    bajo = api_client.patch(url, {"valor": "50000"}, format="json")
    assert bajo.status_code == 400

    modo = api_client.patch(url, {"modo": "porcentaje", "valor": "10"}, format="json")
    assert modo.status_code == 400

    sube = api_client.patch(url, {"valor": "250000", "prioridad": 2}, format="json")
    assert sube.status_code == 200, sube.content
    embargo.refresh_from_db()
    assert embargo.valor == Decimal("250000.000000")
    assert embargo.saldo_pendiente == Decimal("150000.000000")
    assert embargo.prioridad == 2
    pago = NominaDeduccionAplicada.objects.get(embargo=embargo)
    assert pago.valor == Decimal("100000")


@pytest.mark.django_db
def test_prestamo_empieza_en_el_periodo_de_la_fecha_inicio(
    usuario_nomina, catalogos_mensual
):
    seed_catalogos_liquidacion()
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100210")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )
    prestamo = Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("500000"),
        cuota=Decimal("100000"),
        fecha_inicio=date(2026, 10, 1),
    )

    detalle = _liquidar(user, empleado)
    prestamo.refresh_from_db()

    assert _sumar(detalle, "PRESTAMO") == Decimal("0")
    assert prestamo.saldo == Decimal("500000")


@pytest.mark.django_db
def test_abono_usa_el_valor_de_la_excepcion(usuario_nomina, catalogos_mensual):
    seed_catalogos_liquidacion()
    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100211")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )
    prestamo = Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("500000"),
        cuota=Decimal("100000"),
    )
    PrestamoPeriodo.objects.create(
        prestamo=prestamo,
        anio=2026,
        mes=9,
        tipo=TipoExcepcionPrestamo.ABONO_PRIMA,
        valor=Decimal("25000"),
    )

    detalle = _liquidar(user, empleado)
    prestamo.refresh_from_db()
    pago = ProvisionMovimiento.objects.get(
        detalle=detalle,
        codigo="PRIMA",
        tipo=TipoProvisionMovimiento.PAGO,
    )

    assert _sumar(detalle, "PRESTAMO") == Decimal("0")
    assert prestamo.saldo == Decimal("475000")
    assert pago.valor == Decimal("25000")


@pytest.mark.django_db
def test_abono_no_pasa_de_la_prima_que_queda(usuario_nomina, catalogos_mensual):
    seed_catalogos_liquidacion()
    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100212")
    crear_contrato(
        user,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2000000.00"),
    )
    ProvisionMovimiento.objects.create(
        empleado=empleado,
        codigo="PRIMA",
        tipo=TipoProvisionMovimiento.CAUSACION,
        anio=2026,
        mes=8,
        valor=Decimal("100000"),
    )
    ProvisionMovimiento.objects.create(
        empleado=empleado,
        codigo="PRIMA",
        tipo=TipoProvisionMovimiento.PAGO,
        anio=2026,
        mes=8,
        valor=Decimal("100000"),
    )
    prestamo = Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("500000"),
        cuota=Decimal("100000"),
    )
    PrestamoPeriodo.objects.create(
        prestamo=prestamo,
        anio=2026,
        mes=9,
        tipo=TipoExcepcionPrestamo.ABONO_PRIMA,
        valor=Decimal("500000"),
    )

    detalle = _liquidar(user, empleado)
    causacion = ProvisionMovimiento.objects.get(
        detalle=detalle,
        codigo="PRIMA",
        tipo=TipoProvisionMovimiento.CAUSACION,
    )
    pago = ProvisionMovimiento.objects.get(
        detalle=detalle,
        codigo="PRIMA",
        tipo=TipoProvisionMovimiento.PAGO,
    )
    prestamo.refresh_from_db()

    assert pago.valor == causacion.valor
    assert prestamo.saldo == Decimal("500000") - causacion.valor


@pytest.mark.django_db
def test_beneficiario_usa_el_tipo_indicado(api_client, usuario_nomina):
    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    api_client.force_authenticate(user=user)
    tipo = TipoDeIdentificacionFactory()
    otro = TipoDeIdentificacionFactory()
    url = "/api/nomina/embargos/beneficiarios/"

    sin_tipo = api_client.post(
        url,
        {"identificacion": "900111222", "nombre": "Ana Lopez"},
        format="json",
    )
    assert sin_tipo.status_code == 400

    creado = api_client.post(
        url,
        {
            "identificacion": "900111222",
            "nombre": "Ana Lopez",
            "tipo_identificacion": tipo.pk,
        },
        format="json",
    )
    assert creado.status_code == 201
    tercero = Tercero.objects.get(pk=creado.data["id"])
    assert tercero.tipo_identificacion_id == tipo.pk

    conflicto = api_client.post(
        url,
        {
            "identificacion": "900111222",
            "nombre": "Ana Lopez",
            "tipo_identificacion": otro.pk,
        },
        format="json",
    )
    assert conflicto.status_code == 400


def _prestamo(empleado) -> Prestamo:
    return Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("500000"),
        saldo=Decimal("500000"),
        cuota=Decimal("100000"),
    )


@pytest.mark.django_db
def test_excepcion_se_elimina_si_el_mes_esta_abierto(api_client, usuario_nomina):
    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100290")
    prestamo = _prestamo(empleado)
    fila = PrestamoPeriodo.objects.create(
        prestamo=prestamo,
        anio=2026,
        mes=9,
        tipo=TipoExcepcionPrestamo.NO_DESCONTAR,
    )
    api_client.force_authenticate(user=user)
    url = f"/api/nomina/prestamos/{prestamo.pk}/excepciones/{fila.pk}/"

    respuesta = api_client.delete(url)

    assert respuesta.status_code == 204
    assert not PrestamoPeriodo.objects.filter(pk=fila.pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "estado",
    [EstadoNominaChoices.LIQUIDADA, EstadoNominaChoices.ENVIADA_DIAN],
)
def test_excepcion_no_se_elimina_si_el_mes_esta_cerrado(
    api_client, usuario_nomina, contrato_catalogos, estado
):
    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100291")
    crear_contrato(user, empleado, contrato_catalogos)
    prestamo = _prestamo(empleado)
    fila = PrestamoPeriodo.objects.create(
        prestamo=prestamo,
        anio=2026,
        mes=9,
        tipo=TipoExcepcionPrestamo.NO_DESCONTAR,
    )
    NominaEncabezado.objects.create(
        tipo_nomina=contrato_catalogos["tipo_nomina"],
        fecha_inicio=date(2026, 9, 1),
        fecha_fin=date(2026, 9, 30),
        estado=estado,
    )
    api_client.force_authenticate(user=user)
    url = f"/api/nomina/prestamos/{prestamo.pk}/excepciones/{fila.pk}/"

    respuesta = api_client.delete(url)

    assert respuesta.status_code == 400
    assert PrestamoPeriodo.objects.filter(pk=fila.pk).exists()


@pytest.mark.django_db
def test_prestamo_desactivado_se_puede_activar(api_client, usuario_nomina):
    user = grant_nomina_permissions(usuario_nomina, "liquidar")
    empleado = crear_empleado(user, "300100292")
    prestamo = _prestamo(empleado)
    api_client.force_authenticate(user=user)
    url = f"/api/nomina/prestamos/{prestamo.pk}/"

    apagado = api_client.delete(url)
    assert apagado.status_code == 204
    prestamo.refresh_from_db()
    assert prestamo.activo is False

    encendido = api_client.patch(url, {"activo": True}, format="json")
    assert encendido.status_code == 200
    prestamo.refresh_from_db()
    assert prestamo.activo is True
