"""Convierte excepciones API en errores de regla legibles para cola y notificaciones."""

from __future__ import annotations

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)


def _primer_error_api(exc: ContabilidadError) -> tuple[str, str, str]:
    detail = getattr(exc, "detail", None)
    if not isinstance(detail, dict):
        return "CTBEVT_029", str(detail or exc), ""

    errors = detail.get("errors") or []
    if errors and isinstance(errors[0], dict):
        err = errors[0]
        code = str(err.get("code") or getattr(exc, "default_code", "CTBEVT_029"))
        message = str(err.get("message") or detail.get("message") or exc)
        field = str(err.get("field") or "")
        return code, message, field

    message = str(detail.get("message") or exc)
    code = str(getattr(exc, "default_code", "CTBEVT_029"))
    return code, message, ""


def contabilidad_api_a_regla(exc: ContabilidadError) -> ContabilizarDocumentoReglaError:
    code, message, field = _primer_error_api(exc)

    if code == "DOCCT_004" and field == "centro_costo":
        return ContabilizarDocumentoReglaError(
            "CTBEVT_028",
            (
                "Al contabilizar automáticamente falta el centro de costo exigido por "
                "una cuenta del PUC. Revise la bodega del usuario, la forma de pago o la "
                "parametrización contable."
            ),
        )

    if code == "DOCCT_004":
        return ContabilizarDocumentoReglaError(
            "CTBEVT_029",
            message,
        )

    ctb_code = code if str(code).startswith("CTBEVT_") else "CTBEVT_029"
    return ContabilizarDocumentoReglaError(ctb_code, message)


def texto_error_evento_cola(exc: ContabilizarDocumentoReglaError) -> str:
    """Texto corto para ``EventoCola.ultimo_error`` (sin dict ni traceback)."""
    mensaje = (exc.message or "").strip()
    if len(mensaje) > 480:
        mensaje = f"{mensaje[:477].rstrip()}…"
    return mensaje
