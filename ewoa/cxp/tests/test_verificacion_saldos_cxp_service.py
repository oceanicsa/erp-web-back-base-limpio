"""Pruebas de verificación de saldos CxP (service)."""

from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.db import DatabaseError
from django.db.models import Max

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.services import verificacion_saldos_cxp_service as service_mod
from ewoa.cxp.services.verificacion_saldos_cxp_service import (
    VerificacionSaldosCxpService,
    _sql_numeric_a_numero,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.tests.factories import BodegaFactory


def test_sql_numeric_a_numero_redondea_correctamente():
    assert _sql_numeric_a_numero(None) == 0.0
    assert _sql_numeric_a_numero(Decimal("12.345")) == 12.35
    assert _sql_numeric_a_numero("99.994") == 99.99


def test_ejecutar_usa_bd_empresa_y_retorna_detalle(monkeypatch):
    detalle_rows = [
        (
            2026,
            4,
            1,
            "Bodega 1",
            15,
            "FC",
            1001,
            Decimal("100.00"),
            Decimal("80.00"),
            Decimal("-20.00"),
        )
    ]

    class _CursorCtx:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, *_args, **_kwargs):
            return None

        def fetchall(self):
            return detalle_rows

    class _Conn:
        def cursor(self):
            return _CursorCtx()

    class _AtomicCtx:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    fake_user = SimpleNamespace(id=9, empresa=SimpleNamespace(id=5))

    monkeypatch.setattr(
        service_mod, "get_company_db_name", lambda _empresa_id: "company_db"
    )
    monkeypatch.setattr(service_mod, "connections", {"company_db": _Conn()})
    monkeypatch.setattr(
        service_mod.transaction, "atomic", lambda using=None: _AtomicCtx()
    )

    out = VerificacionSaldosCxpService.ejecutar(
        data={"anio": 2026, "mes": 4, "corregir_saldos": True},
        user=fake_user,
    )

    assert out["message"] == "Verificación realizada"
    assert len(out["data"]) == 1
    assert out["data"][0]["obligacion"] == 15
    assert isinstance(out["data"][0]["saldo_sistema"], float)


def test_ejecutar_mapea_periodo_no_existe_a_400(monkeypatch):
    class _CursorCtx:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, *_args, **_kwargs):
            raise DatabaseError("El período no existe")

    class _Conn:
        def cursor(self):
            return _CursorCtx()

    class _AtomicCtx:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    fake_user = SimpleNamespace(id=9, empresa=SimpleNamespace(id=5))
    monkeypatch.setattr(
        service_mod, "get_company_db_name", lambda _empresa_id: "company_db"
    )
    monkeypatch.setattr(service_mod, "connections", {"company_db": _Conn()})
    monkeypatch.setattr(
        service_mod.transaction, "atomic", lambda using=None: _AtomicCtx()
    )

    with pytest.raises(CxpError) as exc:
        VerificacionSaldosCxpService.ejecutar(
            data={"anio": 2026, "mes": 4, "corregir_saldos": False},
            user=fake_user,
        )
    assert exc.value.status_code == 400
    assert exc.value.detail["errors"][0]["code"] == "CXP_VER_011"


def test_ejecutar_mapea_periodo_cerrado_a_400(monkeypatch):
    class _CursorCtx:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, *_args, **_kwargs):
            raise DatabaseError("Periodo cerrado")

    class _Conn:
        def cursor(self):
            return _CursorCtx()

    class _AtomicCtx:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    fake_user = SimpleNamespace(id=9, empresa=SimpleNamespace(id=5))
    monkeypatch.setattr(
        service_mod, "get_company_db_name", lambda _empresa_id: "company_db"
    )
    monkeypatch.setattr(service_mod, "connections", {"company_db": _Conn()})
    monkeypatch.setattr(
        service_mod.transaction, "atomic", lambda using=None: _AtomicCtx()
    )

    with pytest.raises(CxpError) as exc:
        VerificacionSaldosCxpService.ejecutar(
            data={"anio": 2026, "mes": 4, "corregir_saldos": True},
            user=fake_user,
        )
    assert exc.value.status_code == 400
    assert exc.value.detail["errors"][0]["code"] == "CXP_VER_012"


@pytest.mark.django_db
def test_ejecutar_rechaza_bodega_inexistente_o_inactiva(monkeypatch):
    BodegaFactory(activo=True)
    inactiva = BodegaFactory(activo=False)
    max_id = Bodega.objects.aggregate(m=Max("id"))["m"] or 0
    fake_user = SimpleNamespace(id=1, empresa=SimpleNamespace(id=1))
    monkeypatch.setattr(service_mod, "get_company_db_name", lambda _eid: "default")

    with pytest.raises(CxpError) as exc:
        VerificacionSaldosCxpService.ejecutar(
            data={
                "anio": 2026,
                "mes": 4,
                "corregir_saldos": False,
                "bodega": max_id + 9999,
            },
            user=fake_user,
        )
    assert exc.value.status_code == 400
    assert exc.value.detail["errors"][0]["code"] == "CXP_VER_013"

    with pytest.raises(CxpError) as exc2:
        VerificacionSaldosCxpService.ejecutar(
            data={
                "anio": 2026,
                "mes": 4,
                "corregir_saldos": False,
                "bodega": inactiva.id,
            },
            user=fake_user,
        )
    assert exc2.value.status_code == 400
    assert exc2.value.detail["errors"][0]["code"] == "CXP_VER_013"
