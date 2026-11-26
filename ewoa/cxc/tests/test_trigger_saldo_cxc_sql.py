from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.db import connection

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.models import (
    BancoCaja,
    CuentaBancariaCaja,
    DocumentoCxc,
    ReciboCaja,
    ReciboFacturaPagada,
    SaldoAnticipoTercero,
    SaldoCxc,
)
from ewoa.cxc.services.recibo_cxc_service import ReciboCxcService
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _grant_perm(user, codename, model):
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxc",
        content_type__model=model,
    )
    user.user_permissions.add(perm)


def _run_verificar_recalcular(
    anio: int, mes: int, modo_corregir: bool, documento_ids=None
):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT * FROM fn_verificar_recalcular_saldos_cxc(
                %s::INTEGER,
                %s::INTEGER,
                %s::BIGINT[],
                %s::BOOLEAN,
                %s::BIGINT
            )
            """,
            [anio, mes, documento_ids, modo_corregir, 1],
        )
        return cursor.fetchone()


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_cxc(db):
    call_command("instalar_trigger_verificar_totales")
    call_command("instalar_trigger_saldos_cxc")
    call_command("instalar_trigger_verificar_saldos_cxc")


def _crear_base_operacion():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    _grant_perm(user, "delete_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja trigger CxC", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="TR-001",
        activo=True,
    )
    return user, bodega, tercero, cuenta


@pytest.mark.django_db
def test_trigger_documento_cxc_insert_sincroniza_saldos_periodo_y_futuros():
    _, _, tercero, _ = _crear_base_operacion()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="FV",
        numero_documento=900,
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )

    saldo_abril = SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=4)
    saldo_mayo = SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=5)
    assert saldo_abril.saldo == Decimal("100")
    assert saldo_mayo.saldo == Decimal("100")


@pytest.mark.django_db
def test_trigger_detalle_recibo_insert_update_delete_afecta_saldo_y_periodos():
    user, bodega, tercero, cuenta = _crear_base_operacion()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="FV",
        numero_documento=901,
        anulado=False,
    )
    cxc = DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )

    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-11",
            "tercero": tercero.id,
            "descripcion": "Detalle trigger",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "30"}
            ],
            "facturas_pagadas": [{"documento": doc.id, "valor_pagado": "30"}],
        },
    )

    cxc.refresh_from_db()
    assert cxc.saldo == Decimal("70")
    assert SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=4).saldo == Decimal(
        "70"
    )

    detalle = ReciboFacturaPagada.objects.get(recibo_caja_id=out["data"]["id"])
    detalle.valor_pagado = Decimal("10")
    detalle.save(update_fields=["valor_pagado", "updated_at"])
    cxc.refresh_from_db()
    assert cxc.saldo == Decimal("90")
    assert SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=5).saldo == Decimal(
        "90"
    )

    detalle.delete()
    cxc.refresh_from_db()
    assert cxc.saldo == Decimal("100")
    assert SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=4).saldo == Decimal(
        "100"
    )


@pytest.mark.django_db
def test_trigger_anular_y_borrar_recibo_revierte_movimientos():
    user, bodega, tercero, cuenta = _crear_base_operacion()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="FV",
        numero_documento=902,
        anulado=False,
    )
    cxc = DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("80"),
        saldo=Decimal("80"),
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-11",
            "tercero": tercero.id,
            "descripcion": "Anular trigger",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "20"}
            ],
            "facturas_pagadas": [{"documento": doc.id, "valor_pagado": "20"}],
        },
    )
    recibo_id = out["data"]["id"]
    cxc.refresh_from_db()
    assert cxc.saldo == Decimal("60")

    ReciboCxcService().anular_recibo(user, recibo_id, "anulado")
    cxc.refresh_from_db()
    assert cxc.saldo == Decimal("80")

    out2 = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-12",
            "tercero": tercero.id,
            "descripcion": "Delete trigger",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "20"}
            ],
            "facturas_pagadas": [{"documento": doc.id, "valor_pagado": "20"}],
        },
    )
    cxc.refresh_from_db()
    assert cxc.saldo == Decimal("60")
    ReciboCxcService().delete_recibo(user, out2["data"]["id"])
    cxc.refresh_from_db()
    assert cxc.saldo == Decimal("80")


@pytest.mark.django_db
def test_trigger_nc_suma_y_saldo_nunca_negativo():
    user, bodega, tercero, cuenta = _crear_base_operacion()
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        activo=True,
    )
    doc_nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="NC",
        numero_documento=903,
        anulado=False,
    )
    cxc_nc = DocumentoCxc.objects.create(
        documento=doc_nc,
        forma_de_pago=doc_nc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_notas_credito=Decimal("50"),
        saldo=Decimal("10"),
    )

    recibo = ReciboCaja.objects.create(
        bodega=bodega,
        tipo_documento_recibo="recibo",
        numero_recibo=999,
        fecha=date(2026, 4, 11),
        tercero=tercero,
        descripcion="NC directo",
        anulado=False,
        usuario=user,
    )
    detalle = ReciboFacturaPagada.objects.create(
        recibo_caja=recibo,
        documento=doc_nc,
        valor_pagado=Decimal("20"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )
    cxc_nc.refresh_from_db()
    assert cxc_nc.saldo == Decimal("30")

    # Forzamos un caso extremo por UPDATE directo: no puede bajar de cero.
    detalle.valor_pagado = Decimal("200")
    detalle.save(update_fields=["valor_pagado", "updated_at"])
    cxc_nc.refresh_from_db()
    assert cxc_nc.saldo >= 0


@pytest.mark.django_db
def test_trigger_saldo_anticipo_insert_anular_delete():
    user, bodega, tercero, cuenta = _crear_base_operacion()

    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-11",
            "tercero": tercero.id,
            "descripcion": "Saldo anticipo",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "40"}
            ],
            "valor_anticipo_aplicado": "0",
        },
    )
    recibo = ReciboCaja.objects.get(id=out["data"]["id"])

    saldo_abril = SaldoAnticipoTercero.objects.get(anio=2026, mes=4, tercero=tercero)
    saldo_mayo = SaldoAnticipoTercero.objects.get(anio=2026, mes=5, tercero=tercero)
    assert saldo_abril.saldo == Decimal("40")
    assert saldo_mayo.saldo == Decimal("40")

    recibo.valor_anticipo_aplicado = Decimal("10")
    recibo.save(update_fields=["valor_anticipo_aplicado", "updated_at"])
    saldo_abril.refresh_from_db()
    assert saldo_abril.saldo == Decimal("30")

    ReciboCxcService().anular_recibo(user, recibo.id, "reversa anticipo")
    saldo_abril.refresh_from_db()
    assert saldo_abril.saldo == Decimal("0")

    recibo.anulado = False
    recibo.save(update_fields=["anulado", "updated_at"])
    ReciboCxcService().delete_recibo(user, recibo.id)
    saldo_abril.refresh_from_db()
    assert saldo_abril.saldo == Decimal("0")


@pytest.mark.django_db
def test_verificar_saldos_factura_sin_abonos_no_reporta_ni_corrige():
    _, _, tercero, _ = _crear_base_operacion()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 15),
        prefijo="FV",
        numero_documento=950,
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )

    revisados, corregidos = _run_verificar_recalcular(2026, 4, False)
    assert revisados == 1
    assert corregidos == 0

    revisados_fix, corregidos_fix = _run_verificar_recalcular(2026, 4, True)
    assert revisados_fix == 1
    assert corregidos_fix == 0


@pytest.mark.django_db
def test_verificar_saldos_corrige_solo_documento_cxc_cuando_mensual_esta_bien():
    user, bodega, tercero, cuenta = _crear_base_operacion()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 15),
        prefijo="FV",
        numero_documento=951,
        anulado=False,
    )
    cxc = DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )

    ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-16",
            "tercero": tercero.id,
            "descripcion": "abono test",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "30"}
            ],
            "facturas_pagadas": [{"documento": doc.id, "valor_pagado": "30"}],
        },
    )

    # Estado esperado tras abono: 70. Se fuerza desbalance solo en inm_documento_cxc.
    DocumentoCxc.objects.filter(pk=cxc.pk).update(saldo=Decimal("95"))
    saldo_mes = SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=4)
    saldo_original = saldo_mes.saldo

    _run_verificar_recalcular(2026, 4, True)
    cxc.refresh_from_db()
    saldo_mes.refresh_from_db()
    assert cxc.saldo == Decimal("70")
    assert saldo_mes.saldo == saldo_original


@pytest.mark.django_db
def test_verificar_saldos_corrige_solo_saldo_mensual_cuando_documento_cxc_esta_bien():
    user, bodega, tercero, cuenta = _crear_base_operacion()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 15),
        prefijo="FV",
        numero_documento=952,
        anulado=False,
    )
    cxc = DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-16",
            "tercero": tercero.id,
            "descripcion": "abono test mensual",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "30"}
            ],
            "facturas_pagadas": [{"documento": doc.id, "valor_pagado": "30"}],
        },
    )
    SaldoCxc.objects.filter(documento_id=doc.id, anio=2026, mes=4).update(
        saldo=Decimal("95")
    )

    _run_verificar_recalcular(2026, 4, True)
    cxc.refresh_from_db()
    saldo_mes = SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=4)
    assert cxc.saldo == Decimal("70")
    assert saldo_mes.saldo == Decimal("70")


@pytest.mark.django_db
def test_verificar_saldos_con_nota_credito_corrige_documento_y_mensual():
    user, bodega, tercero, cuenta = _crear_base_operacion()
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        activo=True,
    )
    doc_nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        tercero=tercero,
        fecha=date(2026, 4, 15),
        prefijo="NC",
        numero_documento=953,
        anulado=False,
    )
    cxc_nc = DocumentoCxc.objects.create(
        documento=doc_nc,
        forma_de_pago=doc_nc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_notas_credito=Decimal("100"),
        saldo=Decimal("100"),
    )
    ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-16",
            "tercero": tercero.id,
            "descripcion": "abono NC",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "30"}
            ],
            "facturas_pagadas": [{"documento": doc_nc.id, "valor_pagado": "30"}],
        },
    )

    DocumentoCxc.objects.filter(pk=cxc_nc.pk).update(saldo=Decimal("10"))
    SaldoCxc.objects.filter(documento_id=doc_nc.id, anio=2026, mes=4).update(
        saldo=Decimal("15")
    )

    _run_verificar_recalcular(2026, 4, True)
    cxc_nc.refresh_from_db()
    saldo_mes = SaldoCxc.objects.get(documento_id=doc_nc.id, anio=2026, mes=4)
    assert cxc_nc.saldo == Decimal("130")
    assert saldo_mes.saldo == Decimal("130")


@pytest.mark.django_db
def test_verificar_saldos_mes_factura_con_abono_mes_posterior_recalcula_correctamente():
    user, bodega, tercero, cuenta = _crear_base_operacion()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="FV",
        numero_documento=954,
        anulado=False,
    )
    cxc = DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-05-02",
            "tercero": tercero.id,
            "descripcion": "abono mes posterior",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "40"}
            ],
            "facturas_pagadas": [{"documento": doc.id, "valor_pagado": "40"}],
        },
    )

    DocumentoCxc.objects.filter(pk=cxc.pk).update(saldo=Decimal("99"))
    SaldoCxc.objects.filter(documento_id=doc.id, anio=2026, mes=4).update(
        saldo=Decimal("88")
    )

    _run_verificar_recalcular(2026, 4, True)
    cxc.refresh_from_db()
    saldo_abril = SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=4)
    saldo_mayo = SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=5)
    assert cxc.saldo == Decimal("60")
    assert saldo_abril.saldo == Decimal("60")
    assert saldo_mayo.saldo == Decimal("60")


@pytest.mark.django_db
def test_verificar_saldos_fv_usa_factura_mas_nd_menos_nc():
    _, _, tercero, _ = _crear_base_operacion()
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        fecha=date(2026, 4, 15),
        prefijo="FV",
        numero_documento=956,
        anulado=False,
    )
    cxc = DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        valor_notas_debito=Decimal("10"),
        valor_notas_credito=Decimal("30"),
        saldo=Decimal("100"),
    )

    revisados, corregidos = _run_verificar_recalcular(2026, 4, False)
    assert revisados == 1
    assert corregidos == 1

    _run_verificar_recalcular(2026, 4, True)
    cxc.refresh_from_db()
    saldo_mes = SaldoCxc.objects.get(documento_id=doc.id, anio=2026, mes=4)
    assert cxc.saldo == Decimal("80")
    assert saldo_mes.saldo == Decimal("80")


@pytest.mark.django_db
def test_fn_cxc_sync_saldo_periodos_rechaza_saldo_negativo():
    _, _, tercero, _ = _crear_base_operacion()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="FV",
        numero_documento=955,
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=doc.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )

    with pytest.raises(Exception, match="Saldo negativo no permitido"):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT public.fn_cxc_sync_saldo_periodos(%s::BIGINT, %s::DATE, %s::NUMERIC)",
                [doc.id, date(2026, 4, 10), Decimal("-1")],
            )
