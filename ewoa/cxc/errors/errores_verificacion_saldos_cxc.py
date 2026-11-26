"""Errores API para verificación de saldos CxC."""

from typing import Any, Dict, List, Optional

from rest_framework import status
from rest_framework.exceptions import APIException


class VerificacionSaldosCxcPeriodoNoExisteError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, *, anio: int, mes: int) -> None:
        super().__init__(
            detail={
                "message": f"El período {anio}-{mes:02d} no existe.",
                "errors": [
                    {
                        "code": "CXC_VER_SAL_001",
                        "message": f"El período {anio}-{mes:02d} no existe en el sistema.",
                        "solution": "Cree el período antes de ejecutar la verificación de saldos CxC.",
                        "field": "periodo",
                    }
                ],
            }
        )


class VerificacionSaldosCxcPeriodoCerradoError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, *, anio: int, mes: int) -> None:
        super().__init__(
            detail={
                "message": f"El período {anio}-{mes:02d} está cerrado.",
                "errors": [
                    {
                        "code": "CXC_VER_SAL_002",
                        "message": "El período debe estar abierto para verificar o corregir saldos CxC.",
                        "solution": "Abra el período antes de ejecutar la verificación o corrección de saldos CxC.",
                        "field": "periodo",
                    }
                ],
            }
        )


class VerificacionSaldosCxcErrorInesperadoError(APIException):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR

    def __init__(self, *, mensaje: str, solucion: Optional[str] = None) -> None:
        errs: List[Dict[str, Any]] = [
            {
                "code": "CXC_VER_SAL_500",
                "message": mensaje,
                "solution": (
                    "Revise el detalle técnico y, si el error persiste, reinstale funciones/triggers "
                    "de CxC para la empresa."
                ),
                "field": None,
            }
        ]
        if solucion:
            errs[0]["solution"] = solucion
        detail: Dict[str, Any] = {"message": mensaje, "errors": errs}
        super().__init__(detail=detail)
