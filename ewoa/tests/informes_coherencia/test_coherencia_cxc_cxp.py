"""Coherencia CxC/CxP: contexto PDF vs totales del documento."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja, DocumentoCxc, ReciboCaja
from ewoa.cxc.services.recibo_cxc_service import ReciboCxcService
from ewoa.cxp.models import EgresoPago
from ewoa.cxp.services.comprobante_egreso_cxp_service import ComprobanteEgresoCxpService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.tests.informes_coherencia.assertions import (
    assert_montos_equivalentes,
    suma_campo,
)
from ewoa.users.tests.factories import UserFactory


def _grant(user, codename: str, model: str, app: str = "cxc") -> None:
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label=app,
        content_type__model=model,
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
@pytest.mark.unit
def test_cxc_contexto_pdf_totales_cuadran_con_recibo():
    user = UserFactory()
    _grant(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True, descripcion="Transferencia CxC")
    banco = BancoCaja.objects.create(descripcion="Banco coh", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="COH-1", activo=True
    )
    tipo = TipoDocumentoFactory()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 5, 5),
        prefijo="01",
        numero_documento=77,
        forma_de_pago=forma,
        tipo_de_documento=tipo,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 5, 30),
        valor_factura=Decimal("50000"),
        saldo=Decimal("50000"),
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-05-10",
            "tercero": tercero.id,
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "30000"}
            ],
            "facturas_pagadas": [
                {
                    "factura": doc_cxc.id,
                    "valor_pagado": "28000",
                    "valor_descuento": "1000",
                    "valor_retefuente": "1000",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    recibo = ReciboCaja.objects.prefetch_related(
        "cuentas_bancarias",
        "facturas_pagadas",
    ).get(pk=out["data"]["id"])
    ctx = ReciboCxcService()._contexto_pdf_recibo(None, recibo)
    tot = ctx["totales"]

    assert_montos_equivalentes(
        tot["recibido"],
        suma_campo(ctx["cuentas"], "valor_recibido"),
        etiqueta="recibido vs cuentas",
    )
    assert_montos_equivalentes(
        tot["pagado"],
        suma_campo(ctx["facturas"], "valor_pagado"),
        etiqueta="pagado vs facturas",
    )
    assert_montos_equivalentes(
        tot["aplicado"],
        tot["pagado"] - (tot["descuento"] + tot["retefuente"] + tot["reteica"]),
        etiqueta="aplicado neto",
    )
    assert_montos_equivalentes(tot["recibido"], Decimal("30000"))


@pytest.mark.django_db
@pytest.mark.unit
def test_cxp_serializacion_cuadra_con_modelo():
    from ewoa.cxp.tests.test_comprobante_egreso_cxp_service import (
        _grant_egreso,
        _setup_base_cxp,
    )

    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("2000")
    )
    r = ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Coherencia CxP",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "1000"}
            ],
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "1100",
                    "valor_retefuente": "100",
                    "valor_descuento": "0",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    egreso = EgresoPago.objects.prefetch_related(
        "obligaciones_pagadas",
        "cuentas_bancarias",
    ).get(pk=r["data"]["id"])
    ser = ComprobanteEgresoCxpService._serialize_egreso(egreso)

    sum_ob = sum(
        (x.valor_pagado for x in egreso.obligaciones_pagadas.all()),
        Decimal("0"),
    )
    sum_cuentas = sum(
        (x.valor_pagado for x in egreso.cuentas_bancarias.all()),
        Decimal("0"),
    )

    assert_montos_equivalentes(ser["valor_pagado"], sum_ob)
    assert_montos_equivalentes(ser["valor_pagado_cuentas"], sum_cuentas)
    assert_montos_equivalentes(ser["valor_aplicado_obligaciones"], sum_ob)
    assert_montos_equivalentes(r["data"]["valor_pagado"], ser["valor_pagado"])


@pytest.mark.django_db
@pytest.mark.unit
def test_cxc_listado_relacion_total_cuadra_recibos():
    from django.http import QueryDict

    from ewoa.cxc.services.listado_recibos_cxc_service import ListadoRecibosCxcService

    user = UserFactory()
    _grant(user, "add_recibocaja", "recibocaja")
    _grant(user, "view_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True)
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-05-12",
            "tercero": tercero.id,
            "valor_cuenta_bancaria": [
                {"forma_pago": forma.id, "valor_recibido": "1500"}
            ],
        },
    )
    out2 = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-05-18",
            "tercero": tercero.id,
            "valor_cuenta_bancaria": [
                {"forma_pago": forma.id, "valor_recibido": "2500"}
            ],
        },
    )
    assert out["data"]["id"] and out2["data"]["id"]

    q = QueryDict(mutable=True)
    q["tipo_documento"] = "recibo"
    q["fecha_inicial"] = "2026-05-01"
    q["fecha_final"] = "2026-05-31"
    q["presentacion"] = "relacion"
    q["estado"] = "activos"
    req = type("R", (), {"user": user, "query_params": q})()
    bundle = ListadoRecibosCxcService.build_informe_bundle(req)
    ctx = bundle["ctx"]
    manual = Decimal("4000")
    assert_montos_equivalentes(ctx["total_valor_recibido"], manual)


@pytest.mark.django_db
@pytest.mark.unit
def test_cxp_obtener_igual_serializar():
    from ewoa.cxp.tests.test_comprobante_egreso_cxp_service import (
        _grant_egreso,
        _setup_base_cxp,
    )

    user = UserFactory()
    _grant_egreso(user, "view_egresopago")
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 11)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    creado = ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-11",
            "tercero": tercero.id,
            "descripcion": "Solo caja",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "750"}
            ],
        },
    )
    egreso_id = creado["data"]["id"]
    obtenido = ComprobanteEgresoCxpService.obtener(user, egreso_id)["data"]
    egreso = EgresoPago.objects.get(pk=egreso_id)
    serial = ComprobanteEgresoCxpService._serialize_egreso(egreso)
    assert_montos_equivalentes(
        obtenido["valor_pagado_cuentas"],
        serial["valor_pagado_cuentas"],
    )
    assert_montos_equivalentes(obtenido["valor_pagado"], serial["valor_pagado"])


def _listado_request(user, **params):
    from django.http import QueryDict

    q = QueryDict(mutable=True)
    q["tipo_documento"] = "recibo"
    q["fecha_inicial"] = params.get("fecha_inicial", "2026-05-01")
    q["fecha_final"] = params.get("fecha_final", "2026-05-31")
    q["presentacion"] = params.get("presentacion", "relacion")
    q["estado"] = params.get("estado", "activos")
    return type("R", (), {"user": user, "query_params": q})()


@pytest.mark.django_db
@pytest.mark.unit
def test_cxc_listado_tres_presentaciones_mismo_total_recibido():
    from ewoa.cxc.services.listado_recibos_cxc_service import ListadoRecibosCxcService

    user = UserFactory()
    _grant(user, "add_recibocaja", "recibocaja")
    _grant(user, "view_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True, descripcion="Consignacion")
    ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-05-08",
            "tercero": tercero.id,
            "valor_cuenta_bancaria": [
                {"forma_pago": forma.id, "valor_recibido": "3200"}
            ],
        },
    )

    totales = {}
    for pres in ("relacion", "pagos", "total-tercero"):
        req = _listado_request(user, presentacion=pres)
        ctx = ListadoRecibosCxcService.build_informe_bundle(req)["ctx"]
        if pres == "pagos":
            totales[pres] = ctx["gran_valor_recibido"]
        else:
            totales[pres] = ctx["total_valor_recibido"]

    assert_montos_equivalentes(totales["relacion"], Decimal("3200"))
    assert_montos_equivalentes(totales["pagos"], Decimal("3200"))
    assert_montos_equivalentes(totales["total-tercero"], Decimal("3200"))


@pytest.mark.django_db
@pytest.mark.unit
def test_cxc_listado_pagos_gran_pagado_cuadra_facturas():
    from ewoa.cxc.services.listado_recibos_cxc_service import ListadoRecibosCxcService

    user = UserFactory()
    _grant(user, "add_recibocaja", "recibocaja")
    _grant(user, "view_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True)
    tipo = TipoDocumentoFactory()
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 5, 1),
        tipo_de_documento=tipo,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 5, 30),
        valor_factura=Decimal("5000"),
        saldo=Decimal("5000"),
    )
    ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-05-09",
            "tercero": tercero.id,
            "valor_cuenta_bancaria": [
                {"forma_pago": forma.id, "valor_recibido": "5000"}
            ],
            "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "5000"}],
        },
    )

    ctx = ListadoRecibosCxcService.build_informe_bundle(
        _listado_request(user, presentacion="pagos")
    )["ctx"]
    assert_montos_equivalentes(ctx["gran_valor_recibido"], Decimal("5000"))
    assert_montos_equivalentes(ctx["gran_pagado"], Decimal("5000"))


@pytest.mark.django_db
@pytest.mark.unit
def test_cxc_listado_total_tercero_suma_por_cliente():
    from ewoa.cxc.services.listado_recibos_cxc_service import ListadoRecibosCxcService

    user = UserFactory()
    _grant(user, "add_recibocaja", "recibocaja")
    _grant(user, "view_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    t1 = TerceroFactory(activo=True, descripcion="Cliente A")
    t2 = TerceroFactory(activo=True, descripcion="Cliente B")
    forma = FormaDePagoFactory(activo=True)
    for tercero, monto, dia in (
        (t1, "1000", "2026-05-10"),
        (t1, "500", "2026-05-11"),
        (t2, "2000", "2026-05-12"),
    ):
        ReciboCxcService().create_recibo(
            user,
            {
                "tipo_documento": "recibo",
                "bodega": bodega.id,
                "fecha": dia,
                "tercero": tercero.id,
                "valor_cuenta_bancaria": [
                    {"forma_pago": forma.id, "valor_recibido": monto}
                ],
            },
        )

    ctx = ListadoRecibosCxcService.build_informe_bundle(
        _listado_request(user, presentacion="total-tercero")
    )["ctx"]
    assert len(ctx["filas"]) == 2
    assert_montos_equivalentes(ctx["total_valor_recibido"], Decimal("3500"))
    fila_t1 = next(f for f in ctx["filas"] if f["tercero_nit"] == t1.identificacion)
    fila_t2 = next(f for f in ctx["filas"] if f["tercero_nit"] == t2.identificacion)
    assert_montos_equivalentes(fila_t1["valor_recibido"], Decimal("1500"))
    assert_montos_equivalentes(fila_t2["valor_recibido"], Decimal("2000"))
