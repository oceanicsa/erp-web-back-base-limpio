"""Tests de textos y contexto de correos Consultas DIAN."""

from __future__ import annotations

import pytest

from ewoa.common.services.correo_transaccional import renderizar_correo_consultas_dian
from ewoa.contabilidad.constants.consultas_dian import FORMULARIO_LABELS
from ewoa.contabilidad.services.consultas_dian_correo_service import (
    ConsultasDianCorreoService,
)


def test_contexto_rut():
    ctx = ConsultasDianCorreoService.contexto_rut()
    assert ctx["asunto"] == "Tu documento DIAN está listo - RUT"
    assert ctx["tipo"] == "documento"
    assert "RUT" in ctx["intro"]
    assert ctx["firma"] == "Software Empresarial Oceanic"


def test_contexto_obligaciones_normaliza_campos():
    ctx = ConsultasDianCorreoService.contexto_obligaciones(
        [{"tipoSaldo": "Saldo a favor", "cantidad": 2, "valor": "$1.500.000"}]
    )
    assert ctx["asunto"] == "Tu reporte actualizado de obligaciones DIAN está listo"
    assert ctx["filas_obligaciones"][0]["tipo_saldo"] == "Saldo a favor"
    assert ctx["filas_obligaciones"][0]["cantidad"] == "2"


def test_contexto_vencimientos():
    ctx = ConsultasDianCorreoService.contexto_vencimientos(
        [{"fecha": "2024-12-15", "obligacion": "Declaración de IVA"}]
    )
    assert ctx["asunto"] == "Tu reporte actualizado de vencimientos DIAN está listo"
    assert ctx["filas_vencimientos"][0]["fecha"] == "2024-12-15"


@pytest.mark.parametrize("formulario", sorted(FORMULARIO_LABELS))
def test_contexto_formulario_usa_label_dian(formulario: int):
    etiqueta = FORMULARIO_LABELS[formulario]
    ctx = ConsultasDianCorreoService.contexto_formulario(formulario)

    assert ctx["documento_nombre"] == etiqueta
    assert ctx["asunto"] == f"Tu documento DIAN está listo - {etiqueta}"
    assert ctx["titulo_cabecera"] == ctx["asunto"]
    assert etiqueta in ctx["intro"]


@pytest.mark.parametrize("formulario", sorted(FORMULARIO_LABELS))
def test_render_correo_formulario_incluye_label_dian_en_asunto_y_cuerpo(
    formulario: int,
):
    etiqueta = FORMULARIO_LABELS[formulario]
    contexto = ConsultasDianCorreoService.contexto_formulario(formulario)

    asunto, html, texto = renderizar_correo_consultas_dian(
        asunto=contexto["asunto"],
        contexto_consultas_dian=contexto,
    )

    assert asunto == f"Tu documento DIAN está listo - {etiqueta}"
    assert etiqueta in html
    assert etiqueta in texto
    assert "Software Empresarial Oceanic" in html
    assert "Software Empresarial Oceanic" in texto


def test_contexto_formulario_110_no_menciona_retencion():
    ctx = ConsultasDianCorreoService.contexto_formulario(110)
    assert "Retención" not in ctx["documento_nombre"]
    assert "Retención" not in ctx["intro"]


def test_contexto_formulario_350_no_menciona_retencion_iva_como_nombre():
    etiqueta = FORMULARIO_LABELS[350]
    ctx = ConsultasDianCorreoService.contexto_formulario(350)
    assert ctx["documento_nombre"] == etiqueta
    assert "Retención de IVA" not in etiqueta
