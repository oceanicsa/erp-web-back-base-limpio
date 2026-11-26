"""Pruebas conversión de errores API a mensajes de cola contabilidad."""

from __future__ import annotations

from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtDatoRequeridoError
from ewoa.contabilidad.services.mensajes_error_contabilidad import (
    contabilidad_api_a_regla,
    texto_error_evento_cola,
)


def test_centro_costo_faltante_mensaje_claro():
    exc = contabilidad_api_a_regla(DocumentoCtDatoRequeridoError(field="centro_costo"))
    assert exc.code == "CTBEVT_028"
    assert "centro de costo" in exc.message.lower()
    assert "bodega" in exc.message.lower()
    assert "asiento" not in exc.message.lower()
    assert "{" not in exc.message


def test_texto_evento_cola_sin_codigo_ni_dict():
    exc = contabilidad_api_a_regla(DocumentoCtDatoRequeridoError(field="centro_costo"))
    texto = texto_error_evento_cola(exc)
    assert "CTBEVT_" not in texto
    assert "ErrorDetail" not in texto
