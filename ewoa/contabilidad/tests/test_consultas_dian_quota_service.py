"""Tests cupo Consultas DIAN."""

from datetime import date
from unittest.mock import patch

import pytest

from ewoa.contabilidad.services.consultas_dian_quota_service import (
    ConsultasDianQuotaService,
    _proxima_renovacion_calendario,
    _resolver_limite_default,
)


def test_proxima_renovacion_diciembre():
    assert _proxima_renovacion_calendario(date(2026, 12, 15)) == date(2027, 1, 1)


def test_proxima_renovacion_mes_intermedio():
    assert _proxima_renovacion_calendario(date(2026, 7, 6)) == date(2026, 8, 1)


@patch("ewoa.contabilidad.services.consultas_dian_quota_service.settings")
def test_resolver_limite_default(settings_mock):
    settings_mock.DIAN_LIMITE_MENSUAL_DEFAULT = 20
    assert _resolver_limite_default() == 20


@pytest.mark.django_db
def test_registrar_consumo_incrementa(admin):
    from ewoa.contabilidad.models.consultas_dian_auditoria import ConsultasDianAuditoria

    assert ConsultasDianAuditoria.consumo_mes_actual() == 0
    ConsultasDianQuotaService.registrar_consumo(admin, "rut", tiempo_respuesta_ms=1200)
    assert ConsultasDianAuditoria.consumo_mes_actual() == 1


@pytest.mark.django_db
def test_auditoria_fallida_no_incrementa_consumo(admin):
    from ewoa.contabilidad.models.consultas_dian_auditoria import ConsultasDianAuditoria

    ConsultasDianQuotaService.registrar_auditoria(
        admin,
        "rut",
        exito=False,
        tiempo_respuesta_ms=500,
    )
    assert ConsultasDianAuditoria.consumo_mes_actual() == 0
    registro = ConsultasDianAuditoria.objects.first()
    assert registro is not None
    assert registro.exito is False
    assert registro.tiempo_respuesta_ms == 500
