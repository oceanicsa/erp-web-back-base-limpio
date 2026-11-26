"""Tests de aprobación, rechazo y asignación manual de extracto bancario."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import ReciboCaja, ReciboCuentaBancaria, ReciboFacturaPagada
from ewoa.cxc.models.extracto_bancario_cxc import CxcExtractoBancarioMovimiento
from ewoa.cxc.services.extracto_bancario_aprobacion_service import (
    ExtractoBancarioAprobacionService,
)
from ewoa.cxc.services.extracto_bancario_service import ExtractoBancarioCxcService
from ewoa.cxc.tests.conftest import (
    crear_factura_cxc_pendiente,
    fake_excel_file,
    grant_cxc_perm,
    user_con_empresa,
)
from ewoa.inventory.tests.factories import BodegaFactory


@pytest.fixture(autouse=True)
def _extracto_tenant_db(extracto_db_alias):
    yield


@pytest.fixture
def setup_aprobacion(db, forma_pago_ventas_activa, extracto_db_alias):
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    user = user_con_empresa()
    grant_cxc_perm(user, "add_recibocaja")
    grant_cxc_perm(user, "view_recibocaja")

    fecha = date(2026, 4, 10)
    _, doc_cxc = crear_factura_cxc_pendiente(
        fecha=fecha, saldo=Decimal("100000"), numero=50
    )
    f = fake_excel_file(
        [
            ["Fecha", "Crédito"],
            ["2026-04-10", 100000],
        ]
    )
    out = ExtractoBancarioCxcService.subir_extracto(
        user,
        archivo=f,
        data={"bodega": bodega.id, "forma_pago": forma_pago_ventas_activa.id},
    )
    return {
        "user": user,
        "ejecucion_id": out["data"]["id"],
        "mov_id": out["data"]["movimientos"][0]["id"],
        "doc_cxc": doc_cxc,
    }


@pytest.mark.django_db
class TestAprobar:
    def test_aprobar_genera_recibo(self, setup_aprobacion):
        ctx = setup_aprobacion
        out = ExtractoBancarioAprobacionService.aprobar(
            ctx["user"],
            ejecucion_id=ctx["ejecucion_id"],
            movimiento_ids=[ctx["mov_id"]],
        )
        assert len(out["data"]["aprobados"]) == 1
        mov = CxcExtractoBancarioMovimiento.objects.get(pk=ctx["mov_id"])
        assert mov.estado == CxcExtractoBancarioMovimiento.ESTADO_APROBADA
        assert ReciboCaja.objects.filter(pk=mov.recibo_caja_id).exists()
        assert ReciboFacturaPagada.objects.filter(
            recibo_caja_id=mov.recibo_caja_id,
            documento=ctx["doc_cxc"].documento,
        ).exists()
        linea = ReciboCuentaBancaria.objects.get(recibo_caja_id=mov.recibo_caja_id)
        assert linea.forma_pago_id is not None

    def test_aprobar_sin_ids_falla(self, setup_aprobacion):
        ctx = setup_aprobacion
        with pytest.raises(CxcCatalogoError) as exc:
            ExtractoBancarioAprobacionService.aprobar(
                ctx["user"],
                ejecucion_id=ctx["ejecucion_id"],
                movimiento_ids=[],
            )
        assert exc.value.detail["errors"][0]["code"] == "CXC_EXT_021"

    def test_aprobar_idempotente_si_ya_aprobado(self, setup_aprobacion):
        ctx = setup_aprobacion
        ExtractoBancarioAprobacionService.aprobar(
            ctx["user"],
            ejecucion_id=ctx["ejecucion_id"],
            movimiento_ids=[ctx["mov_id"]],
        )
        out2 = ExtractoBancarioAprobacionService.aprobar(
            ctx["user"],
            ejecucion_id=ctx["ejecucion_id"],
            movimiento_ids=[ctx["mov_id"]],
        )
        assert out2["data"]["aprobados"][0].get("ya_aprobado") is True

    def test_aprobar_con_retenciones_cuadra_recibo(self, setup_aprobacion):
        ctx = setup_aprobacion
        mov_id = ctx["mov_id"]
        mov = CxcExtractoBancarioMovimiento.objects.get(pk=mov_id)
        mov.valor = Decimal("95000")
        mov.save(update_fields=["valor"])
        out = ExtractoBancarioAprobacionService.aprobar(
            ctx["user"],
            ejecucion_id=ctx["ejecucion_id"],
            movimiento_ids=[mov_id],
            detalles_pago={
                str(mov_id): {
                    "valor_pagado": "100000",
                    "valor_retefuente": "5000",
                    "valor_reteica": "0",
                }
            },
        )
        assert len(out["data"]["aprobados"]) == 1
        fp = ReciboFacturaPagada.objects.get(recibo_caja_id=out["data"]["aprobados"][0]["recibo_caja_id"])
        assert fp.valor_pagado == Decimal("100000")
        assert fp.valor_retefuente == Decimal("5000")


@pytest.mark.django_db
class TestRechazar:
    def test_rechazar_cambia_estado(self, setup_aprobacion):
        ctx = setup_aprobacion
        ExtractoBancarioAprobacionService.rechazar(
            ctx["user"],
            ejecucion_id=ctx["ejecucion_id"],
            movimiento_ids=[ctx["mov_id"]],
        )
        mov = CxcExtractoBancarioMovimiento.objects.get(pk=ctx["mov_id"])
        assert mov.estado == CxcExtractoBancarioMovimiento.ESTADO_RECHAZADA
        assert mov.documento_cxc_id is None


@pytest.mark.django_db
class TestAsignarManual:
    def test_asignar_y_aprobar_sin_coincidencia(
        self, forma_pago_ventas_activa, extracto_db_alias
    ):
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(activo=True)
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")

        fecha_mov = date(2026, 6, 1)
        _, doc_cxc = crear_factura_cxc_pendiente(
            fecha=date(2026, 6, 2), saldo=Decimal("777")
        )
        f = fake_excel_file([["Fecha", "Crédito"], [fecha_mov.isoformat(), 777]])
        out = ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        mov_id = out["data"]["movimientos"][0]["id"]

        ExtractoBancarioAprobacionService.asignar_manual(
            user, movimiento_id=mov_id, documento_cxc_id=doc_cxc.id
        )
        aprob = ExtractoBancarioAprobacionService.aprobar(
            user,
            ejecucion_id=out["data"]["id"],
            movimiento_ids=[mov_id],
        )
        assert len(aprob["data"]["aprobados"]) == 1

    def test_no_permite_misma_factura_en_dos_movimientos(
        self, forma_pago_ventas_activa, extracto_db_alias
    ):
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(activo=True)
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")

        fecha_mov = date(2026, 6, 1)
        _, doc_cxc = crear_factura_cxc_pendiente(
            fecha=date(2026, 6, 2), saldo=Decimal("1000")
        )
        f = fake_excel_file(
            [
                ["Fecha", "Crédito"],
                [fecha_mov.isoformat(), 300],
                [fecha_mov.isoformat(), 200],
            ]
        )
        out = ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        mov_ids = [m["id"] for m in out["data"]["movimientos"]]

        ExtractoBancarioAprobacionService.asignar_manual(
            user, movimiento_id=mov_ids[0], documento_cxc_id=doc_cxc.id
        )
        with pytest.raises(CxcCatalogoError) as exc:
            ExtractoBancarioAprobacionService.asignar_manual(
                user, movimiento_id=mov_ids[1], documento_cxc_id=doc_cxc.id
            )
        assert exc.value.detail["errors"][0]["code"] == "CXC_EXT_038"


@pytest.mark.django_db
class TestAmbigua:
    def test_aprobar_ambigua_con_seleccion(
        self, forma_pago_ventas_activa, extracto_db_alias
    ):
        PeriodoFactory(anio=2026, mes=8, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(activo=True)
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")

        fecha = date(2026, 8, 1)
        _, doc_a = crear_factura_cxc_pendiente(
            fecha=fecha, saldo=Decimal("300"), numero=1
        )
        crear_factura_cxc_pendiente(fecha=fecha, saldo=Decimal("300"), numero=2)
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-08-01", 300]])
        out = ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        mov_id = out["data"]["movimientos"][0]["id"]

        sin_sel = ExtractoBancarioAprobacionService.aprobar(
            user,
            ejecucion_id=out["data"]["id"],
            movimiento_ids=[mov_id],
        )
        assert len(sin_sel["data"]["errores"]) == 1

        con_sel = ExtractoBancarioAprobacionService.aprobar(
            user,
            ejecucion_id=out["data"]["id"],
            movimiento_ids=[mov_id],
            selecciones={str(mov_id): doc_a.id},
        )
        assert len(con_sel["data"]["aprobados"]) == 1
