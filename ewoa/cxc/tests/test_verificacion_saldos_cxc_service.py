"""Pruebas de validación y orquestación de verificación de saldos CxC."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.services import verificacion_saldos_cxc_service as service_mod
from ewoa.cxc.services.verificacion_saldos_cxc_service import (
    VerificacionSaldosCxcService,
    _sql_numeric_a_numero,
)


class TestParseMesesSiguientes:
    def test_default_omitido(self):
        assert VerificacionSaldosCxcService._parse_meses_siguientes({}) is False

    def test_json_bool(self):
        assert (
            VerificacionSaldosCxcService._parse_meses_siguientes(
                {"meses_siguientes": True}
            )
            is True
        )
        assert (
            VerificacionSaldosCxcService._parse_meses_siguientes(
                {"meses_siguientes": False}
            )
            is False
        )

    def test_string_false(self):
        assert (
            VerificacionSaldosCxcService._parse_meses_siguientes(
                {"meses_siguientes": "false"}
            )
            is False
        )
        assert (
            VerificacionSaldosCxcService._parse_meses_siguientes(
                {"meses_siguientes": "true"}
            )
            is True
        )


class TestParseModoCorregir:
    def test_default_omitido(self):
        assert VerificacionSaldosCxcService._parse_modo_corregir({}) is False

    def test_json_bool(self):
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": True})
            is True
        )
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": False})
            is False
        )

    def test_string_false_no_se_confunde_con_verdadero(self):
        # bool("false") en Python es True; aquí no.
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir(
                {"modo_corregir": "false"}
            )
            is False
        )
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir(
                {"modo_corregir": "FALSE"}
            )
            is False
        )
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": "0"})
            is False
        )
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": "true"})
            is True
        )
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": "1"})
            is True
        )

    def test_numeros(self):
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": 0})
            is False
        )
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": 1})
            is True
        )
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": 0.0})
            is False
        )
        assert (
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": 1.0})
            is True
        )

    def test_rechaza_valor_ambiguo(self):
        with pytest.raises(CxcCatalogoError) as exc:
            VerificacionSaldosCxcService._parse_modo_corregir({"modo_corregir": 2})
        assert exc.value.detail["errors"][0]["field"] == "modo_corregir"
        with pytest.raises(CxcCatalogoError):
            VerificacionSaldosCxcService._parse_modo_corregir(
                {"modo_corregir": "quizás"}
            )


def test_sql_numeric_a_numero_devuelve_float_redondeado():
    assert _sql_numeric_a_numero(None) == 0.0
    assert _sql_numeric_a_numero(Decimal("12.345")) == 12.35
    assert _sql_numeric_a_numero("99.994") == 99.99


def test_ejecutar_persiste_detalle_truncado_y_retorna_detalle_en_periodos(
    monkeypatch, settings
):
    settings.CXC_VERIFICACION_SALDOS_MAX_DETALLE_ROWS = 1

    detalle_rows = [
        (
            "documento_cxc",
            101,
            1,
            "FV",
            1,
            Decimal("100.00"),
            Decimal("80.00"),
            Decimal("20.00"),
            None,
            None,
        ),
        (
            "saldo_cxc_mensual",
            101,
            1,
            "FV",
            1,
            Decimal("100.00"),
            Decimal("80.00"),
            Decimal("20.00"),
            2026,
            4,
        ),
    ]

    class _CursorCtx:
        def __init__(self):
            self._call = 0

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, *_args, **_kwargs):
            self._call += 1

        def fetchall(self):
            return detalle_rows

        def fetchone(self):
            return (2, 1)

    class _Conn:
        def cursor(self):
            return _CursorCtx()

    class _AtomicCtx:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    create_kwargs = {}

    class _Objects:
        def using(self, _alias):
            return self

        def create(self, **kwargs):
            create_kwargs.update(kwargs)
            return SimpleNamespace(id=77)

    fake_user = SimpleNamespace(id=9, empresa=SimpleNamespace(id=5))

    monkeypatch.setattr(
        service_mod, "get_company_db_name", lambda _empresa_id: "company_db"
    )
    monkeypatch.setattr(service_mod, "connections", {"company_db": _Conn()})
    monkeypatch.setattr(
        service_mod.transaction, "atomic", lambda using=None: _AtomicCtx()
    )
    monkeypatch.setattr(
        VerificacionSaldosCxcService,
        "_periodos_a_procesar",
        staticmethod(lambda _db, _a, _m, meses_siguientes=False: [(2026, 4)]),
    )
    monkeypatch.setattr(
        service_mod,
        "CxcVerificacionSaldoEjecucion",
        SimpleNamespace(objects=_Objects()),
    )

    out = VerificacionSaldosCxcService.ejecutar(
        fake_user,
        {"anio": 2026, "mes": 4, "modo_corregir": True},
    )

    assert out["data"]["ejecucion_id"] == 77
    assert out["data"]["documentos_revisados"] == 2
    assert out["data"]["documentos_corregidos"] == 1
    assert out["data"]["documentos_con_diferencias"] == 1
    assert len(out["data"]["periodos"][0]["detalle"]) == 2
    assert isinstance(
        out["data"]["periodos"][0]["detalle"][0]["saldo_registrado"], float
    )
    assert "detalle" not in out["data"]
    assert create_kwargs["detalle_registros_truncados"] is True
    assert create_kwargs["detalle_cantidad_total"] == 2
    assert len(create_kwargs["detalle"]) == 1
    assert len(out["data"]["periodos"]) == 1
    assert out["data"]["periodos"][0]["anio"] == 2026
    assert out["data"]["periodos"][0]["mes"] == 4
    assert out["data"]["periodos"][0]["documentos_revisados"] == 2


def test_ejecutar_meses_siguientes_procesa_varios_periodos(monkeypatch, settings):
    settings.CXC_VERIFICACION_SALDOS_MAX_DETALLE_ROWS = 500

    periodos_plan = [(2026, 1), (2026, 2), (2026, 3)]

    class _CursorCtx:
        def __init__(self):
            self._call = 0

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, sql, params=None):
            self._call += 1
            self._last_params = params

        def fetchall(self):
            anio, mes = self._last_params[0], self._last_params[1]
            return [
                (
                    "documento_cxc",
                    100 + mes,
                    1,
                    "FV",
                    mes,
                    Decimal("10"),
                    Decimal("9"),
                    Decimal("1"),
                    None,
                    None,
                )
            ]

        def fetchone(self):
            return (1, 0)

    class _Conn:
        def cursor(self):
            return _CursorCtx()

    class _AtomicCtx:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class _Objects:
        def using(self, _alias):
            return self

        def create(self, **_kwargs):
            return SimpleNamespace(id=88)

    fake_user = SimpleNamespace(id=1, empresa=SimpleNamespace(id=2))

    monkeypatch.setattr(service_mod, "get_company_db_name", lambda _e: "company_db")
    monkeypatch.setattr(service_mod, "connections", {"company_db": _Conn()})
    monkeypatch.setattr(
        service_mod.transaction, "atomic", lambda using=None: _AtomicCtx()
    )
    monkeypatch.setattr(
        VerificacionSaldosCxcService,
        "_periodos_a_procesar",
        staticmethod(
            lambda _db, _a, _m, meses_siguientes=False: (
                list(periodos_plan) if meses_siguientes else [(_a, _m)]
            )
        ),
    )
    monkeypatch.setattr(
        service_mod,
        "CxcVerificacionSaldoEjecucion",
        SimpleNamespace(objects=_Objects()),
    )

    out = VerificacionSaldosCxcService.ejecutar(
        fake_user,
        {"anio": 2026, "mes": 1, "modo_corregir": False, "meses_siguientes": True},
    )

    assert out["data"]["meses_siguientes"] is True
    assert len(out["data"]["periodos"]) == 3
    assert out["data"]["periodos"][0]["documentos_revisados"] == 1
    assert len(out["data"]["periodos"][0]["detalle"]) == 1
    assert out["data"]["periodos"][1]["documentos_revisados"] == 1
    assert out["data"]["periodos"][2]["mes"] == 3
    assert out["data"]["documentos_revisados"] == 3
    assert "detalle" not in out["data"]
    assert out["data"]["periodos"][0]["detalle"][0]["periodo_anio"] == 2026
    assert out["data"]["periodos"][0]["detalle"][0]["periodo_mes"] == 1
