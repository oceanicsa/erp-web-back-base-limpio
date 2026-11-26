"""Pruebas de alerta de certificado digital en plan_admin_service."""

from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pytest

from ewoa.core.services.plan_admin_service import _get_certificado_digital_alerta

HOY = date(2026, 3, 19)


def _mock_cursor_cert_row(activo, vigencia_desde, vigencia_hasta):
    cursor = MagicMock()
    cursor.fetchone.side_effect = [
        (activo, vigencia_desde, vigencia_hasta),
        (None,),
    ]
    return cursor


DIAS_AVISO_PRUEBA = {1, 2, 3, 4, 5}


@pytest.mark.parametrize(
    "dias_offset,expect_tipo",
    [
        (5, "pronto_a_vencer"),
        (4, "pronto_a_vencer"),
        (3, "pronto_a_vencer"),
        (2, "pronto_a_vencer"),
        (1, "pronto_a_vencer"),
        (6, None),
        (-1, "expirado"),
    ],
)
def test_get_certificado_digital_alerta_dias(dias_offset, expect_tipo):
    vigencia_hasta = HOY + timedelta(days=dias_offset)
    vigencia_desde = HOY - timedelta(days=300)
    cursor = _mock_cursor_cert_row(True, vigencia_desde, vigencia_hasta)

    with patch(
        "ewoa.core.services.plan_admin_service"
        "._get_certificado_digital_dias_aviso_set",
        return_value=DIAS_AVISO_PRUEBA,
    ), patch("datetime.date.today", return_value=HOY):
        result = _get_certificado_digital_alerta(cursor, 1)

    assert result is not None
    assert result["activo"] is True
    alerta = result.get("alerta")
    if expect_tipo is None:
        assert alerta is None
    else:
        assert alerta["tipo"] == expect_tipo
        if expect_tipo == "pronto_a_vencer":
            assert alerta["dias"] == dias_offset


def test_get_certificado_digital_alerta_expirado_contacto_soporte():
    vigencia_hasta = HOY - timedelta(days=1)
    cursor = _mock_cursor_cert_row(True, HOY - timedelta(days=400), vigencia_hasta)

    with patch(
        "ewoa.core.services.plan_admin_service"
        "._get_certificado_digital_dias_aviso_set",
        return_value={5},
    ), patch("datetime.date.today", return_value=HOY):
        result = _get_certificado_digital_alerta(cursor, 1)

    assert result["alerta"]["tipo"] == "expirado"
    assert "soporte" in result["alerta"]["mensaje"].lower()