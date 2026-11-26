"""Tests del servicio orquestador de extracto bancario."""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.errors.errores_extracto_bancario import (
    ExtractoBancarioArchivoError,
    ExtractoBancarioLimiteEjecucionesError,
)
from ewoa.cxc.models.extracto_bancario_cxc import (
    CxcExtractoBancarioEjecucion,
    CxcExtractoBancarioMovimiento,
)
from ewoa.cxc.services.extracto_bancario_aprobacion_service import (
    ExtractoBancarioAprobacionService,
)
from ewoa.cxc.services.extracto_bancario_parser_service import MovimientoExtractoRaw
from ewoa.cxc.services.extracto_bancario_service import ExtractoBancarioCxcService
from ewoa.cxc.tests.conftest import (
    crear_factura_cxc_pendiente,
    fake_excel_file,
    grant_cxc_perm,
    user_con_empresa,
)
from ewoa.ia.models.auditoria import IaActionType, IaCanal, IaConsultaAuditoria
from ewoa.inventory.services.factura_ocr_cupo_service import FacturaOcrCupoService
from ewoa.inventory.tests.factories import BodegaFactory


@pytest.fixture(autouse=True)
def _extracto_tenant_db(extracto_db_alias):
    """Activa parche multi-tenant default en tests de servicio extracto."""
    yield


class TestPermisosYValidacion:
    @pytest.mark.django_db
    def test_subir_sin_permiso_falla(self, forma_pago_ventas_activa, bodega_activa):
        user = user_con_empresa()
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100]])
        with pytest.raises(CxcCatalogoError) as exc:
            ExtractoBancarioCxcService.subir_extracto(
                user,
                archivo=f,
                data={
                    "bodega": bodega_activa.id,
                    "forma_pago": forma_pago_ventas_activa.id,
                },
            )
        assert exc.value.status_code == 403

    @pytest.mark.django_db
    def test_subir_sin_archivo_falla(self, forma_pago_ventas_activa, bodega_activa):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        with pytest.raises(CxcCatalogoError) as exc:
            ExtractoBancarioCxcService.subir_extracto(
                user,
                archivo=None,
                data={
                    "bodega": bodega_activa.id,
                    "forma_pago": forma_pago_ventas_activa.id,
                },
            )
        assert exc.value.detail["errors"][0]["field"] == "archivo"

    @pytest.mark.django_db
    def test_subir_sin_bodega_falla(self, forma_pago_ventas_activa):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100]])
        with pytest.raises(CxcCatalogoError) as exc:
            ExtractoBancarioCxcService.subir_extracto(
                user,
                archivo=f,
                data={"forma_pago": forma_pago_ventas_activa.id},
            )
        assert exc.value.detail["errors"][0]["field"] == "bodega"

    @pytest.mark.django_db
    def test_forma_pago_inactiva_falla(self, forma_pago_ventas_activa, bodega_activa):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        forma_pago_ventas_activa.activo = False
        forma_pago_ventas_activa.save()
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100]])
        with pytest.raises(CxcCatalogoError) as exc:
            ExtractoBancarioCxcService.subir_extracto(
                user,
                archivo=f,
                data={
                    "bodega": bodega_activa.id,
                    "forma_pago": forma_pago_ventas_activa.id,
                },
            )
            assert exc.value.detail["errors"][0]["field"] == "forma_pago"

    @pytest.mark.django_db
    def test_bodega_inactiva_falla(self, forma_pago_ventas_activa):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        bodega = BodegaFactory(activo=False)
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100]])
        with pytest.raises(CxcCatalogoError) as exc:
            ExtractoBancarioCxcService.subir_extracto(
                user,
                archivo=f,
                data={
                    "bodega": bodega.id,
                    "forma_pago": forma_pago_ventas_activa.id,
                },
            )
        assert exc.value.detail["errors"][0]["field"] == "bodega"


class TestCupoOcrCompartido:
    @pytest.mark.django_db
    def test_limite_agotado_bloquea_subida(
        self, forma_pago_ventas_activa, bodega_activa, monkeypatch
    ):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")

        def _bloquear(*_a, **_k):
            raise ExtractoBancarioLimiteEjecucionesError(consumo=10, limite=10)

        monkeypatch.setattr(
            FacturaOcrCupoService, "verificar_disponible", staticmethod(_bloquear)
        )
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100]])
        with pytest.raises(ExtractoBancarioLimiteEjecucionesError):
            ExtractoBancarioCxcService.subir_extracto(
                user,
                archivo=f,
                data={
                    "bodega": bodega_activa.id,
                    "forma_pago": forma_pago_ventas_activa.id,
                },
            )

    @pytest.mark.django_db
    def test_obtener_limite_retorna_estado_cupo(self, monkeypatch):
        user = user_con_empresa()
        grant_cxc_perm(user, "view_recibocaja")
        monkeypatch.setattr(
            FacturaOcrCupoService,
            "estado_cupo",
            staticmethod(
                lambda _u, db_alias=None: {"limite": 10, "consumo": 3, "disponible": 7}
            ),
        )
        out = ExtractoBancarioCxcService.obtener_limite(user)
        assert out["data"]["limite"] == 10
        assert out["data"]["consumo"] == 3
        assert out["data"]["fuente_limite"] == "factura_ocr_limite_mensual"


class TestSubirExtractoOk:
    @pytest.mark.django_db
    def test_upload_excel_crea_ejecucion_y_movimientos(
        self, forma_pago_ventas_activa, bodega_activa
    ):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        fecha = date(2026, 4, 10)
        crear_factura_cxc_pendiente(fecha=fecha, saldo=Decimal("100000"))

        f = fake_excel_file(
            [
                ["Fecha", "Descripción", "Débito", "Crédito"],
                ["2026-04-10", "Abono", 0, 100000],
            ]
        )
        out = ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega_activa.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        data = out["data"]
        assert data["estado"] == CxcExtractoBancarioEjecucion.ESTADO_LISTO
        assert data["total_creditos"] == 1
        assert data["total_propuestas"] == 1
        assert len(data["movimientos"]) == 1
        assert data["movimientos"][0]["estado"] == "propuesta"

        ejecucion = CxcExtractoBancarioEjecucion.objects.get(pk=data["id"])
        assert ejecucion.nombre_archivo == "extracto.xlsx"
        assert (
            CxcExtractoBancarioMovimiento.objects.filter(ejecucion=ejecucion).count()
            == 1
        )

    @pytest.mark.django_db
    def test_upload_registra_auditoria_cupo(
        self, forma_pago_ventas_activa, bodega_activa
    ):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 500]])
        ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega_activa.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        audit = IaConsultaAuditoria.objects.filter(
            action_type=IaActionType.LECTURA_EXTRACTO
        ).first()
        assert audit is not None
        assert audit.metadata.get("counts_for_quota") is False

    @pytest.mark.django_db
    def test_upload_sin_coincidencia(self, forma_pago_ventas_activa, bodega_activa):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 999999]])
        out = ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega_activa.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        assert out["data"]["total_sin_coincidencia"] == 1
        assert out["data"]["movimientos"][0]["estado"] == "sin_coincidencia"


class TestConsultas:
    @pytest.mark.django_db
    def test_detalle_ejecucion_no_encontrada(self):
        user = user_con_empresa()
        grant_cxc_perm(user, "view_recibocaja")
        with pytest.raises(CxcCatalogoError) as exc:
            ExtractoBancarioCxcService.detalle_ejecucion(user, ejecucion_id=99999)
        assert exc.value.status_code == 404

    @pytest.mark.django_db
    def test_listar_ejecuciones(self, forma_pago_ventas_activa, bodega_activa):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        grant_cxc_perm(user, "view_recibocaja")
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100]])
        ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega_activa.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        out = ExtractoBancarioCxcService.listar_ejecuciones(user)
        assert out["count"] >= 1
        assert len(out["data"]) >= 1

    @pytest.mark.django_db
    def test_parser_error_marca_ejecucion_error(
        self, forma_pago_ventas_activa, bodega_activa, monkeypatch
    ):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        from ewoa.cxc.errors.errores_extracto_bancario import (
            ExtractoBancarioArchivoError,
        )

        monkeypatch.setattr(
            "ewoa.cxc.services.extracto_bancario_service.ExtractoBancarioParserService.parse",
            lambda _a: (_ for _ in ()).throw(
                ExtractoBancarioArchivoError(
                    message="Archivo ilegible", solution="Retry"
                )
            ),
        )
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-04-10", 100]])
        with pytest.raises(ExtractoBancarioArchivoError):
            ExtractoBancarioCxcService.subir_extracto(
                user,
                archivo=f,
                data={
                    "bodega": bodega_activa.id,
                    "forma_pago": forma_pago_ventas_activa.id,
                },
            )
        ej = CxcExtractoBancarioEjecucion.objects.order_by("-id").first()
        assert ej.estado == CxcExtractoBancarioEjecucion.ESTADO_ERROR

    @pytest.mark.django_db
    def test_serializar_movimiento_con_factura(
        self, forma_pago_ventas_activa, bodega_activa
    ):
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        fecha = date(2026, 7, 1)
        _, doc_cxc = crear_factura_cxc_pendiente(fecha=fecha, saldo=Decimal("500"))
        f = fake_excel_file([["Fecha", "Crédito"], ["2026-07-01", 500]])
        out = ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega_activa.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        mov = out["data"]["movimientos"][0]
        assert mov["factura"] is not None
        assert mov["factura"]["documento_cxc_id"] == doc_cxc.id

    @pytest.mark.django_db
    def test_reupload_omite_movimiento_ya_aprobado(
        self, forma_pago_ventas_activa, bodega_activa
    ):
        PeriodoFactory(anio=2026, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        user = user_con_empresa()
        grant_cxc_perm(user, "add_recibocaja")
        fecha = date(2026, 1, 1)
        _, doc_cxc = crear_factura_cxc_pendiente(
            fecha=fecha, saldo=Decimal("130000"), numero=10
        )
        f = fake_excel_file(
            [
                ["Fecha", "Crédito", "Descripción"],
                ["2026-01-01", 130000, "TRANSFERENCIA DESDE NEQUI"],
                ["2026-01-02", 50000, "OTRO ABONO"],
            ]
        )
        out1 = ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega_activa.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        mov_nequi = next(
            m
            for m in out1["data"]["movimientos"]
            if "NEQUI" in (m.get("descripcion") or "")
        )
        ExtractoBancarioAprobacionService.aprobar(
            user,
            ejecucion_id=out1["data"]["id"],
            movimiento_ids=[mov_nequi["id"]],
        )

        out2 = ExtractoBancarioCxcService.subir_extracto(
            user,
            archivo=f,
            data={
                "bodega": bodega_activa.id,
                "forma_pago": forma_pago_ventas_activa.id,
            },
        )
        descripciones = [
            m.get("descripcion") or "" for m in out2["data"]["movimientos"]
        ]
        assert not any("NEQUI" in d for d in descripciones)
        assert out2["data"]["advertencia"] is not None
        assert "omitieron" in out2["data"]["advertencia"].lower()
