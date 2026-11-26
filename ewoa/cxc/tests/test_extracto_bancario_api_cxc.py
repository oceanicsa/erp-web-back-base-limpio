"""Tests API REST extracto bancario CxC."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.cxc.models.extracto_bancario_cxc import CxcExtractoBancarioEjecucion
from ewoa.cxc.tests.conftest import (
    crear_factura_cxc_pendiente,
    fake_excel_file,
    grant_cxc_perm,
    user_con_empresa,
)
from ewoa.inventory.services.factura_ocr_cupo_service import FacturaOcrCupoService
from ewoa.inventory.tests.factories import BodegaFactory


@pytest.fixture(autouse=True)
def _extracto_tenant_db(extracto_db_alias):
    yield


@pytest.mark.django_db
class TestExtractoBancarioLimiteApi:
    def test_limite_ok(self, api_client, extracto_db_alias, monkeypatch):
        user = user_con_empresa()
        grant_cxc_perm(user, "view_recibocaja")
        monkeypatch.setattr(
            FacturaOcrCupoService,
            "estado_cupo",
            staticmethod(
                lambda _u, db_alias=None: {"limite": 5, "consumo": 1, "disponible": 4}
            ),
        )
        api_client.force_authenticate(user=user)
        resp = api_client.get("/api/cxc/extracto-bancario/limite/")
        assert resp.status_code == 200
        assert resp.data["data"]["limite"] == 5
        assert resp.data["data"]["fuente_limite"] == "factura_ocr_limite_mensual"

    def test_limite_sin_auth(self, api_client):
        resp = api_client.get("/api/cxc/extracto-bancario/limite/")
        assert resp.status_code in (401, 403)


@pytest.mark.django_db
class TestExtractoBancarioUploadApi:
    def test_upload_excel_201(self, api_client, forma_pago_ventas_activa):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        bodega = BodegaFactory(activo=True)
        fecha = date(2026, 4, 10)
        crear_factura_cxc_pendiente(fecha=fecha, saldo=Decimal("50000"))

        api_client.force_authenticate(user=user)
        f = fake_excel_file(
            [
                ["Fecha", "Crédito"],
                ["2026-04-10", 50000],
            ]
        )
        resp = api_client.post(
            "/api/cxc/extracto-bancario/upload/",
            {
                "archivo": f,
                "bodega": bodega.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
            format="multipart",
        )
        assert resp.status_code == 201
        assert resp.data["data"]["estado"] == CxcExtractoBancarioEjecucion.ESTADO_LISTO
        assert resp.data["data"]["total_propuestas"] == 1

    def test_upload_sin_permiso_403(self, api_client, forma_pago_ventas_activa):
        user = user_con_empresa()
        api_client.force_authenticate(user=user)
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100]])
        resp = api_client.post(
            "/api/cxc/extracto-bancario/upload/",
            {
                "archivo": f,
                "bodega": 1,
                "forma_pago": forma_pago_ventas_activa.id,
            },
            format="multipart",
        )
        assert resp.status_code == 403


@pytest.mark.django_db
class TestExtractoBancarioConsultasApi:
    def _subir(self, api_client, user, forma_pago_ventas_activa):
        grant_cxc_perm(user, "add_recibocaja")
        grant_cxc_perm(user, "view_recibocaja")
        bodega = BodegaFactory(activo=True)
        api_client.force_authenticate(user=user)
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100]])
        return api_client.post(
            "/api/cxc/extracto-bancario/upload/",
            {
                "archivo": f,
                "bodega": bodega.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
            format="multipart",
        )

    def test_listar_ejecuciones(self, api_client, forma_pago_ventas_activa):
        user = user_con_empresa()
        self._subir(api_client, user, forma_pago_ventas_activa)
        resp = api_client.get("/api/cxc/extracto-bancario/ejecuciones/")
        assert resp.status_code == 200
        assert resp.data["count"] >= 1

    def test_detalle_ejecucion(self, api_client, forma_pago_ventas_activa):
        user = user_con_empresa()
        upload = self._subir(api_client, user, forma_pago_ventas_activa)
        ej_id = upload.data["data"]["id"]
        resp = api_client.get(f"/api/cxc/extracto-bancario/ejecuciones/{ej_id}/")
        assert resp.status_code == 200
        assert resp.data["data"]["id"] == ej_id
        assert len(resp.data["data"]["movimientos"]) == 1

    def test_detalle_no_encontrada_404(self, api_client):
        user = user_con_empresa()
        grant_cxc_perm(user, "view_recibocaja")
        api_client.force_authenticate(user=user)
        resp = api_client.get("/api/cxc/extracto-bancario/ejecuciones/999999/")
        assert resp.status_code == 404


@pytest.mark.django_db
class TestExtractoBancarioAprobacionApi:
    def test_aprobar_y_rechazar(self, api_client, forma_pago_ventas_activa):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        grant_cxc_perm(user, "view_recibocaja")
        bodega = BodegaFactory(activo=True)
        fecha = date(2026, 4, 10)
        crear_factura_cxc_pendiente(fecha=fecha, saldo=Decimal("100000"))

        api_client.force_authenticate(user=user)
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100000]])
        upload = api_client.post(
            "/api/cxc/extracto-bancario/upload/",
            {
                "archivo": f,
                "bodega": bodega.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
            format="multipart",
        )
        ej_id = upload.data["data"]["id"]
        mov_id = upload.data["data"]["movimientos"][0]["id"]

        aprobar = api_client.post(
            f"/api/cxc/extracto-bancario/ejecuciones/{ej_id}/aprobar/",
            {"movimiento_ids": [mov_id]},
            format="json",
        )
        assert aprobar.status_code == 200
        assert len(aprobar.data["data"]["aprobados"]) == 1

        upload2 = api_client.post(
            "/api/cxc/extracto-bancario/upload/",
            {
                "archivo": fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 200]]),
                "bodega": bodega.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
            format="multipart",
        )
        mov2 = upload2.data["data"]["movimientos"][0]["id"]
        rechazar = api_client.post(
            f"/api/cxc/extracto-bancario/ejecuciones/{upload2.data['data']['id']}/rechazar/",
            {"movimiento_ids": [mov2]},
            format="json",
        )
        assert rechazar.status_code == 200

    def test_asignar_manual(self, api_client, forma_pago_ventas_activa):
        PeriodoFactory(anio=2026, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        bodega = BodegaFactory(activo=True)
        _, doc_cxc = crear_factura_cxc_pendiente(
            fecha=date(2026, 7, 2), saldo=Decimal("400")
        )

        api_client.force_authenticate(user=user)
        upload = api_client.post(
            "/api/cxc/extracto-bancario/upload/",
            {
                "archivo": fake_excel_file([["Fecha", "Crédito"], ["2026-07-01", 400]]),
                "bodega": bodega.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
            format="multipart",
        )
        mov_id = upload.data["data"]["movimientos"][0]["id"]
        resp = api_client.patch(
            f"/api/cxc/extracto-bancario/movimientos/{mov_id}/asignar/",
            {"documento_cxc_id": doc_cxc.id},
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["data"]["estado"] == "asignada_manual"
