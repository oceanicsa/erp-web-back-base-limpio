"""Errores del informe tirilla de cierre POS (copia consulta / impresión)."""

from __future__ import annotations

from datetime import date

from rest_framework import status

from ewoa.pos.errors.errores_control_diario import PosControlDiarioError


class PosInformeTirillaCierreError(PosControlDiarioError):
    """Base informe tirilla cierre."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "TIRCER_000"


class PosTirillaCierreRangoFechasError(PosInformeTirillaCierreError):
    """La fecha inicial es posterior a la final (TIRCER_001)."""

    default_code = "TIRCER_001"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Las fechas del informe no cuadran",
                "errors": [
                    {
                        "code": "TIRCER_001",
                        "message": "El primer día del rango no puede ser posterior al último.",
                        "solution": "Cambie las fechas para que el día de inicio sea igual o anterior al día final.",
                        "field": "fecha_inicial",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosTirillaCierreFechaFuturaError(PosInformeTirillaCierreError):
    """Alguna fecha del rango es futura (TIRCER_003)."""

    default_code = "TIRCER_003"

    def __init__(
        self,
        fecha: date,
        *,
        field: str = "fecha_final",
        detail=None,
        code=None,
    ):
        if detail is None:
            campo = (
                field if field in ("fecha_inicial", "fecha_final") else "fecha_final"
            )
            detail = {
                "message": "No se pueden usar fechas futuras",
                "errors": [
                    {
                        "code": "TIRCER_003",
                        "message": (
                            "No se puede sacar la tirilla de cierre para un día que aún no ha pasado "
                            f"({fecha.strftime('%d/%m/%Y')})."
                        ),
                        "solution": "Elija solo fechas hasta hoy, inclusive.",
                        "field": campo,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class PosTirillaCierreDiaNoCerradoError(PosInformeTirillaCierreError):
    """Día sin control, aperturado o no cerrado (TIRCER_002)."""

    default_code = "TIRCER_002"

    def __init__(self, fecha: date, motivo: str, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Tirilla de cierre no disponible",
                "errors": [
                    {
                        "code": "TIRCER_002",
                        "message": (
                            f"No hay tirilla de cierre para el día {fecha.strftime('%d/%m/%Y')}. "
                            f"{motivo}"
                        ),
                        "solution": (
                            "Solo puede imprimirse la tirilla cuando ese día ya está cerrado en caja."
                        ),
                        "field": "fecha_inicial",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
