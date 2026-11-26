"""Sanitización y validación de datos para análisis IA informes."""

import pytest

from ewoa.ia.errors.errores_ia import IaInformeAnalisisInvalidoError
from ewoa.ia.services.informe_insight_service import IaInformeInsightService


def test_tiene_contenido_con_filas():
    assert IaInformeInsightService._tiene_contenido_analizable(
        {"filas": [["a", 1]]}
    )


def test_tiene_contenido_con_totales():
    assert IaInformeInsightService._tiene_contenido_analizable(
        {"totales": {"total": 1}}
    )


def test_tiene_contenido_con_texto_resumen():
    assert IaInformeInsightService._tiene_contenido_analizable(
        {"texto_resumen": "Sin filas en pantalla."}
    )


def test_tiene_contenido_vacio():
    assert not IaInformeInsightService._tiene_contenido_analizable(
        {"filas": [], "totales": {}}
    )


def test_sanitizar_trunca_filas_y_marca_truncado():
    filas = [[i] for i in range(160)]
    out = IaInformeInsightService._sanitizar_datos({"filas": filas})
    assert len(out["filas"]) == 150
    assert out["truncado"] is True
    assert out["total_filas"] == 160


def test_sanitizar_trunca_celda_larga():
    largo = "x" * 600
    out = IaInformeInsightService._sanitizar_datos({"filas": [[largo]]})
    celda = out["filas"][0][0]
    assert len(celda) <= 501
    assert celda.endswith("…")


def test_sanitizar_filas_dict_y_columnas():
    out = IaInformeInsightService._sanitizar_datos(
        {
            "columnas": ["a", "b"],
            "filas": [{"producto": "P1", "total": 10}],
            "totales": {"gran_total": 10},
        }
    )
    assert out["columnas"] == ["a", "b"]
    assert out["filas"][0]["producto"] == "P1"


def test_sanitizar_rechaza_payload_excesivo(monkeypatch):
    monkeypatch.setattr(
        "ewoa.ia.services.informe_insight_service._MAX_DATOS_BYTES",
        50,
    )
    datos = {"texto_resumen": "x" * 200, "filas": [["y" * 200]]}
    with pytest.raises(IaInformeAnalisisInvalidoError) as exc:
        IaInformeInsightService._sanitizar_datos(datos)
    assert exc.value.detail["errors"][0]["code"] == "IA_016"


def test_resumen_filtros_omite_vacios():
    texto = IaInformeInsightService._resumen_filtros(
        {"fecha_desde": "2026-01-01", "bodega": "", "x": None}
    )
    assert "fecha_desde" in texto
    assert "bodega" not in texto
