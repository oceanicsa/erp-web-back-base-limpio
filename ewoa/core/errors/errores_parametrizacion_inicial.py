"""
Errores del wizard de parametrización inicial (tenant ERP).
"""

from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import APIException


class ParametrizacionInicialError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "parametrizacion_inicial_error"


class ParametrizacionSinEmpresaError(ParametrizacionInicialError):
    default_detail = "El usuario no tiene una empresa asignada."


class ParametrizacionAdminNoDisponibleError(ParametrizacionInicialError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = (
        "No fue posible comunicarse con el servicio de datos de empresa. "
        "Intente más tarde o contacte al administrador."
    )


class ParametrizacionRegimenNoEncontradoError(ParametrizacionInicialError):
    default_detail = (
        "No se encontró el régimen fiscal esperado en el catálogo maestro "
        "(Responsable / No responsable de IVA)."
    )


class ParametrizacionTarifaIvaNoEncontradaError(ParametrizacionInicialError):
    default_detail = (
        "No se encontró ninguna tarifa de IVA.  "
        "Contacta a soporte para validar los datos faltantes."
    )


class ParametrizacionTarifaIvaRegimenError(ParametrizacionInicialError):
    """
    Tarifa IVA incompatible con responsable / no responsable de IVA.
    """

    default_code = "PARAM_TARIFA_IVA_001"

    def __init__(
        self,
        *,
        code: str | None = None,
        message: str | None = None,
        solution: str | None = None,
        field: str = "tarifa_iva_id",
    ) -> None:
        msg = message or _(
            "La tarifa IVA 0 % solo aplica cuando la empresa "
            "no es responsable de IVA."
        )
        sol = solution or _(
            "Seleccione otra tarifa o indique que no es responsable de IVA."
        )
        codigo = code or self.default_code
        detail = {
            "message": msg,
            "errors": [
                {
                    "code": codigo,
                    "message": msg,
                    "solution": sol,
                    "field": field,
                }
            ],
        }
        super().__init__(detail=detail, code=codigo)


class ParametrizacionTarifaIncNoEncontradaError(ParametrizacionInicialError):
    default_detail = (
        "No se encontró la tarifa de INC indicada. "
        "Verifique el catálogo DIAN de tarifas INC."
    )


class ParametrizacionTarifaIncRequeridaError(ParametrizacionInicialError):
    default_detail = (
        "Debe seleccionar una tarifa de INC cuando la empresa es responsable "
        "de Impuesto Nacional al Consumo."
    )


class ParametrizacionDatosGeneralesInvalidosError(ParametrizacionInicialError):
    default_code = "parametrizacion_datos_generales_invalidos"

    _CODIGOS_POR_CAMPO = {
        "nit": "PARAMDG_NIT_001",
        "email": "PARAMDG_EMAIL_001",
        "razon_social": "PARAMDG_RAZON_001",
    }

    _SOLUCION_POR_CAMPO = {
        "nit": "Use un NIT distinto al de otra empresa registrada.",
        "email": "Use un correo distinto al de otra empresa registrada.",
        "razon_social": "Verifique la razón social e intente con otra distinta.",
    }

    def __init__(
        self,
        field_errors: dict[str, list[str]] | None = None,
        message: str | None = None,
        detail=None,
        code=None,
    ) -> None:
        if detail is None:
            errores = field_errors or {}
            items: list[dict[str, str | None]] = []

            for field, mensajes in errores.items():
                if field == "__all__":
                    continue
                for msg in mensajes:
                    items.append(
                        {
                            "code": self._CODIGOS_POR_CAMPO.get(field, "PARAMDG_001"),
                            "message": msg,
                            "solution": self._SOLUCION_POR_CAMPO.get(
                                field,
                                "Verifique los datos e intente nuevamente.",
                            ),
                            "field": field,
                        }
                    )

            for msg in errores.get("__all__", []):
                items.append(
                    {
                        "code": "PARAMDG_001",
                        "message": msg,
                        "solution": "Verifique los datos e intente nuevamente.",
                        "field": None,
                    }
                )

            titulo = message
            if not titulo:
                for campo in ("nit", "email", "razon_social"):
                    if errores.get(campo):
                        titulo = errores[campo][0]
                        break
            if not titulo and items:
                titulo = str(items[0].get("message", ""))
            if not titulo:
                titulo = "Los datos de la empresa no son válidos."

            detail = {
                "message": titulo,
                "field_errors": {k: v for k, v in errores.items() if k != "__all__"},
                "errors": items
                or [
                    {
                        "code": "PARAMDG_001",
                        "message": titulo,
                        "solution": "Verifique los datos e intente nuevamente.",
                        "field": None,
                    }
                ],
            }

        super().__init__(detail=detail, code=code)
