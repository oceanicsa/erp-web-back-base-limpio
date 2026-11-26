"""Etiquetas legibles en mensajes de error de documentos contables."""

from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtDatoRequeridoError,
    DocumentoCtDatosInvalidosError,
)


def test_dato_requerido_usa_etiqueta_legible():
    error = DocumentoCtDatoRequeridoError(field="valor_movimiento")
    assert error.detail["errors"][0]["message"] == (
        "El campo valor del movimiento es obligatorio."
    )
    assert error.detail["errors"][0]["field"] == "valor_movimiento"


def test_datos_invalidos_por_campo_limite_numerico():
    error = DocumentoCtDatosInvalidosError.por_campo(
        "valor_movimiento",
        "excede el límite numérico permitido",
    )
    mensaje = error.detail["errors"][0]["message"]
    assert mensaje == (
        "El campo valor del movimiento excede el límite numérico permitido."
    )
    assert "valor_movimiento" not in mensaje
