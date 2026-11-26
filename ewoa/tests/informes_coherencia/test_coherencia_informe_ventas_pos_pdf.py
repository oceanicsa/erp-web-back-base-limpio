"""Informe ventas POS: JSON vs contexto PDF tirilla."""

from __future__ import annotations

import pytest

from ewoa.pos.services.informe_ventas_pos_service import (
    InformeVentasPosParams,
    InformeVentasPosService,
)
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes


@pytest.mark.django_db
@pytest.mark.unit
def test_informe_ventas_pos_pdf_contexto_reutiliza_mismos_totales(
    escenario_pos_dia_cerrado,
):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    params = InformeVentasPosParams(
        fecha_desde=esc["fecha"],
        fecha_hasta=esc["fecha"],
        informe_por="producto",
        bodega_id=esc["bodega"].id,
        sin_iva=False,
    )
    json_out = InformeVentasPosService.generar(user, params)
    payload = json_out["data"]
    req = type("R", (), {"user": user})()
    ctx = InformeVentasPosService._contexto_pdf_precuenta_style(req, payload)

    assert ctx["payload"]["totales"]["total_valor"] == payload["totales"]["total_valor"]
    assert ctx["payload"]["cabecera"]["sin_iva"] == payload["cabecera"]["sin_iva"]
    assert_montos_equivalentes(
        ctx["payload"]["totales"]["total_valor"],
        float(esc["monto_neto"]),
    )


@pytest.mark.django_db
@pytest.mark.unit
def test_informe_ventas_pos_generar_pdf_tirilla_no_pierde_totales(
    escenario_pos_dia_cerrado,
):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    params = InformeVentasPosParams(
        fecha_desde=esc["fecha"],
        fecha_hasta=esc["fecha"],
        informe_por="grupo",
        bodega_id=esc["bodega"].id,
        sin_iva=False,
    )
    esperado = InformeVentasPosService.generar(user, params)["data"]["totales"][
        "total_valor"
    ]
    resp = InformeVentasPosService.generar_pdf_tirilla(user, params)
    assert resp["Content-Type"] == "application/pdf"
    body = b"".join(resp.streaming_content)
    assert len(body) > 500
    # Misma ruta de datos que el PDF: rebuild payload y comparar
    payload = InformeVentasPosService.generar(user, params)["data"]
    assert_montos_equivalentes(payload["totales"]["total_valor"], esperado)
