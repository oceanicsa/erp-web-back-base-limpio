"""
Tests mensajes legibles en bandeja.
"""

from __future__ import annotations

from rest_framework.exceptions import ErrorDetail, ValidationError

from ewoa.common.errors.errores_tercero import TerceroValidationError
from ewoa.integraciones.services.error_detalle_util import (
    mensaje_usuario_desde_excepcion,
)


def test_extrae_mensajes_de_errors_anidados():
    exc = ValidationError(
        {
            "message": "Falta(n) dato(s) requerido(s)",
            "errors": [
                {
                    "code": "PRO_004",
                    "message": "El campo Usar en Facturación es requerido",
                    "field": "usar_en_facturacion",
                }
            ],
        }
    )
    texto = mensaje_usuario_desde_excepcion(exc)
    assert "Usar en Facturación" in texto


def test_errors_incluye_campo_y_solucion():
    from ewoa.inventory.errors.errores_documento import DocumentoCreateError

    exc = DocumentoCreateError(
        mensaje="El tercero no existe.",
        solucion="Verificar que el tercero esté registrado.",
    )
    texto = mensaje_usuario_desde_excepcion(exc)
    assert "tercero" in texto.lower() or "existe" in texto.lower()
    assert "registrado" in texto.lower()


def test_tercero_validation_error_sin_repr_cruda():
    exc = TerceroValidationError(
        errors=[
            {
                "code": "TER_009",
                "message": ErrorDetail(
                    string="El campo Primer Nombre excede el límite de 30 caracteres",
                    code="tercero_validation_error",
                ),
                "field": "primerNombre",
            }
        ]
    )
    texto = mensaje_usuario_desde_excepcion(exc)
    assert "30 caracteres" in texto
    assert "ErrorDetail" not in texto
