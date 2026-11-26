"""
Excepciones del módulo core. PlanValidationError se usa para restricciones
de plan (403 con is_plan_error) y es manejada por el exception_handler.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class PlanValidationError(APIException):
    """
    Error de restricción de plan. El exception_handler devuelve 403 con
    el payload (message, errors, is_plan_error) para que el front muestre
    la alerta naranja de planes.
    """

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Restricción de plan."

    def __init__(self, detail=None):
        if detail is None:
            detail = {
                "message": self.default_detail,
                "errors": [],
                "is_plan_error": True,
            }
        if isinstance(detail, dict) and "is_plan_error" not in detail:
            detail["is_plan_error"] = True
        super().__init__(detail=detail)
