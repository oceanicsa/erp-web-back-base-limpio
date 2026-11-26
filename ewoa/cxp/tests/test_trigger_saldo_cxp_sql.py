from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.db import connection

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja
from ewoa.cxp.models import (
    DocumentoCxp,
    EgresoCuentaBancaria,
    EgresoObligacionPagada,
    EgresoPago,
    SaldoCxp,
)
from ewoa.cxp.services.comprobante_egreso_cxp_service import ComprobanteEgresoCxpService
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _grant_egreso_cancel(user):
    perm = Permission.objects.get(
        codename="change_egresopago",
        content_type__app_label="cxp",
        content_type__model="egresopago",
    )
    user.user_permissions.add(perm)


def _run_verificar_cxp(anio: int, mes: int, bodega_id=None, corregir=True):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT * FROM fn_verificar_recalcular_saldos_cxp(
                %s::INTEGER,
                %s::INTEGER,
                %s::BIGINT,
                %s::BOOLEAN,
                %s::TEXT,
                %s::BIGINT
            )
            """,
            [anio, mes, bodega_id, corregir, "pytest", 1],
        )
        return cursor.fetchall()


@pytest.fixture(autouse=True)
def _instalar_triggers_saldos_cxp(db):
    call_command("instalar_trigger_verificar_totales")
    call_command("instalar_trigger_saldos_cxp")
    call_command("instalar_trigger_verificar_saldos_cxp")


def _crear_base():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    user = UserFactory()
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    return user, bodega, tercero


@pytest.mark.django_db
def test_trigger_egreso_obligacion_actualiza_saldos_documento_y_periodo():
    user, bodega, tercero = _crear_base()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        anulado=False,
        prefijo="FC",
        numero_documento=1001,
    )
    cxp = DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_obligacion=Decimal("100"),
        saldo=Decimal("100"),
    )
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=1,
        fecha=date(2026, 4, 11),
        tercero=tercero,
        descripcion="prueba trigger",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("0"),
        excedente_es_anticipo=False,
        usuario=user,
    )

    EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=doc,
        valor_pagado=Decimal("30"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )

    cxp.refresh_from_db()
    saldo_abril = SaldoCxp.objects.get(documento_id=doc.id, anio=2026, mes=4)
    saldo_mayo = SaldoCxp.objects.get(documento_id=doc.id, anio=2026, mes=5)
    assert cxp.saldo == Decimal("70")
    assert saldo_abril.saldo == Decimal("70")
    assert saldo_mayo.saldo == Decimal("70")


@pytest.mark.django_db
def test_verificar_saldos_cxp_corrige_desbalance():
    user, bodega, tercero = _crear_base()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        anulado=False,
        prefijo="FC",
        numero_documento=1002,
    )
    cxp = DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_obligacion=Decimal("100"),
        saldo=Decimal("100"),
    )
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=2,
        fecha=date(2026, 4, 14),
        tercero=tercero,
        descripcion="prueba verificacion",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("0"),
        excedente_es_anticipo=False,
        usuario=user,
    )
    EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=doc,
        valor_pagado=Decimal("40"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )

    DocumentoCxp.objects.filter(pk=cxp.pk).update(saldo=Decimal("95"))
    SaldoCxp.objects.filter(documento_id=doc.id, anio=2026, mes=4).update(
        saldo=Decimal("95")
    )

    rows = _run_verificar_cxp(2026, 4, bodega.id, True)
    cxp.refresh_from_db()
    saldo_abril = SaldoCxp.objects.get(documento_id=doc.id, anio=2026, mes=4)

    assert rows
    assert cxp.saldo == Decimal("60")
    assert saldo_abril.saldo == Decimal("60")


@pytest.mark.django_db
def test_trigger_update_delete_y_anular_egreso_revierten_saldo():
    user, bodega, tercero = _crear_base()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 13),
        anulado=False,
        prefijo="FC",
        numero_documento=1003,
    )
    cxp = DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_obligacion=Decimal("100"),
        saldo=Decimal("100"),
    )
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=3,
        fecha=date(2026, 4, 15),
        tercero=tercero,
        descripcion="prueba iud",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("0"),
        excedente_es_anticipo=False,
        usuario=user,
    )
    detalle = EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=doc,
        valor_pagado=Decimal("30"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )

    cxp.refresh_from_db()
    assert cxp.saldo == Decimal("70")

    detalle.valor_pagado = Decimal("10")
    detalle.save(update_fields=["valor_pagado"])
    cxp.refresh_from_db()
    assert cxp.saldo == Decimal("90")

    detalle.delete()
    cxp.refresh_from_db()
    assert cxp.saldo == Decimal("100")

    detalle2 = EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=doc,
        valor_pagado=Decimal("25"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )
    cxp.refresh_from_db()
    assert cxp.saldo == Decimal("75")

    admin = UserFactory(is_staff=True, is_superuser=True)
    _grant_egreso_cancel(admin)
    ComprobanteEgresoCxpService.anular(admin, egreso.id)
    cxp.refresh_from_db()
    assert cxp.saldo == Decimal("100")
    detalle2.refresh_from_db()


@pytest.mark.django_db
def test_anticipo_incluye_excedente_marcado_como_anticipo():
    user, bodega, tercero = _crear_base()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 5, 5),
        anulado=False,
        prefijo="FC",
        numero_documento=1100,
    )
    DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 5, 30),
        valor_obligacion=Decimal("50000"),
        saldo=Decimal("50000"),
    )
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=10,
        fecha=date(2026, 5, 5),
        tercero=tercero,
        descripcion="excedente a anticipo",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("10000"),
        excedente_es_anticipo=True,
        usuario=user,
    )
    banco = BancoCaja.objects.create(descripcion="Banco test", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="CXP-ANT-1", activo=True
    )
    EgresoCuentaBancaria.objects.create(
        egreso_pago=egreso,
        cuenta_bancaria_caja_id=cuenta.id,
        valor_pagado=Decimal("50000"),
    )
    EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=doc,
        valor_pagado=Decimal("40000"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT saldo FROM cpe_saldo_anticipo_tercero WHERE anio=%s AND mes=%s AND tercero_id=%s",
            [2026, 5, tercero.id],
        )
        row = cursor.fetchone()
    assert row is not None
    assert Decimal(str(row[0])) == Decimal("10000")


@pytest.mark.django_db
def test_fn_cxp_sync_saldo_periodos_rechaza_saldo_negativo():
    _, _, tercero = _crear_base()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        anulado=False,
        prefijo="FC",
        numero_documento=1004,
    )
    DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_obligacion=Decimal("100"),
        saldo=Decimal("100"),
    )

    with pytest.raises(Exception, match="Saldo negativo no permitido"):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT public.fn_cxp_sync_saldo_periodos(%s::BIGINT, %s::DATE, %s::NUMERIC)",
                [doc.id, date(2026, 4, 10), Decimal("-1")],
            )


@pytest.mark.django_db
def test_verificar_saldos_cxp_rechaza_recalculo_negativo():
    user, bodega, tercero = _crear_base()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 16),
        anulado=False,
        prefijo="FC",
        numero_documento=1005,
    )
    DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_obligacion=Decimal("5"),
        saldo=Decimal("5"),
    )
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=4,
        fecha=date(2026, 4, 16),
        tercero=tercero,
        descripcion="prueba negativo",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("0"),
        excedente_es_anticipo=False,
        usuario=user,
    )
    EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=doc,
        valor_pagado=Decimal("4"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )

    # Fuerza inconsistencia de base para probar guardia anti-negativo del verificador SQL.
    DocumentoCxp.objects.filter(documento_id=doc.id).update(
        valor_obligacion=Decimal("1")
    )

    with pytest.raises(Exception, match="Saldo recalculado negativo no permitido"):
        _run_verificar_cxp(2026, 4, bodega.id, True)


@pytest.mark.django_db
def test_verificar_saldos_cxp_reporta_desfase_solo_en_cpe_mensual():
    user, bodega, tercero = _crear_base()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 18),
        anulado=False,
        prefijo="FC",
        numero_documento=1006,
    )
    cxp = DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_obligacion=Decimal("100"),
        saldo=Decimal("100"),
    )
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=5,
        fecha=date(2026, 4, 18),
        tercero=tercero,
        descripcion="prueba cpe mensual",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("0"),
        excedente_es_anticipo=False,
        usuario=user,
    )
    EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=doc,
        valor_pagado=Decimal("40"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )
    cxp.refresh_from_db()
    assert cxp.saldo == Decimal("60")

    SaldoCxp.objects.filter(documento_id=doc.id, anio=2026, mes=4).update(
        saldo=Decimal("52")
    )

    rows = _run_verificar_cxp(2026, 4, bodega.id, False)
    assert rows
    r0 = next(r for r in rows if r[4] == doc.id)
    assert r0[7] == Decimal("52")
    assert r0[8] == Decimal("60")
    assert r0[9] == Decimal("8")

    _run_verificar_cxp(2026, 4, bodega.id, True)
    saldo_abril = SaldoCxp.objects.get(documento_id=doc.id, anio=2026, mes=4)
    assert saldo_abril.saldo == Decimal("60")


@pytest.mark.django_db
def test_verificar_saldos_fc_usa_obligacion_mas_nd_menos_nc():
    _, bodega, tercero = _crear_base()
    tipo_fc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        tercero=tercero,
        fecha=date(2026, 4, 12),
        anulado=False,
        prefijo="FC",
        numero_documento=1099,
    )
    cxp = DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_obligacion=Decimal("100"),
        valor_notas_debito=Decimal("10"),
        valor_notas_credito=Decimal("40"),
        saldo=Decimal("100"),
    )

    rows = _run_verificar_cxp(2026, 4, None, True)
    cxp.refresh_from_db()
    saldo_abril = SaldoCxp.objects.get(documento_id=doc.id, anio=2026, mes=4)
    assert rows
    assert cxp.saldo == Decimal("70")
    assert saldo_abril.saldo == Decimal("70")
