"""
Errores de la pasarela de integraciones.
"""

from __future__ import annotations

from rest_framework import status


class IntegracionError(Exception):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "INTEGRACION_ERROR"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message}


class IntegracionAuthError(IntegracionError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "INTEGRACION_AUTH"


class IntegracionPermisoError(IntegracionError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "INTEGRACION_SCOPE"

    def __init__(  # pylint: disable=too-many-arguments
        self,
        message: str,
        *,
        code: str | None = None,
        scope_requerido: str | None = None,
        scopes_asignados: str | None = None,
        permisos_erp_requeridos: list[str] | None = None,
        usuario_integracion_id: int | None = None,
    ) -> None:
        super().__init__(message, code=code)
        self.scope_requerido = scope_requerido
        self.scopes_asignados = scopes_asignados
        self.permisos_erp_requeridos = permisos_erp_requeridos or []
        self.usuario_integracion_id = usuario_integracion_id

    def to_dict(self) -> dict:
        data = super().to_dict()
        if self.scope_requerido:
            data["scope_requerido"] = self.scope_requerido
        if self.scopes_asignados is not None:
            data["scopes_asignados"] = self.scopes_asignados
        if self.permisos_erp_requeridos:
            data["permisos_erp_requeridos"] = self.permisos_erp_requeridos
        if self.usuario_integracion_id is not None:
            data["usuario_integracion_id"] = self.usuario_integracion_id
        return data


class IntegracionRenovacionError(IntegracionError):
    """
    Misma regla que RenovacionActivaMiddleware (plan INACTIVO, debe pagar).
    """

    status_code = status.HTTP_409_CONFLICT
    code = "RENOVACION_NO_ACTIVA"

    def __init__(self) -> None:
        super().__init__("Usted debe pagar", code="RENOVACION_NO_ACTIVA")


class IntegracionValidacionError(IntegracionError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    code = "INTEGRACION_VALIDACION"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        errores_campo: list[dict] | None = None,
    ) -> None:
        super().__init__(message, code=code)
        self.errores_campo = errores_campo or []

    def to_dict(self) -> dict:
        data = super().to_dict()
        if self.errores_campo:
            data["errores"] = self.errores_campo
        return data


class IntegracionNegocioError(IntegracionError):
    """
    Error de reglas de negocio; el mensaje queda rechazado sin reintento.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    code = "INTEGRACION_NEGOCIO"


class IntegracionTransitorioError(IntegracionError):
    """
    Falla recuperable; el worker reintenta.
    """

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "INTEGRACION_TRANSITORIO"


def envelope_respuesta_integracion(exc: IntegracionError) -> dict:
    """Payload compatible con sanitizer API (message + errors[])."""
    errores: list[dict] = [
        {
            "code": exc.code,
            "message": exc.message,
            "field": None,
        }
    ]
    if isinstance(exc, IntegracionValidacionError) and exc.errores_campo:
        errores = [
            {
                "code": str(item.get("code") or exc.code),
                "message": str(item.get("message") or exc.message),
                "field": item.get("campo"),
            }
            for item in exc.errores_campo
        ]
    if isinstance(exc, IntegracionPermisoError):
        body = exc.to_dict()
        raw = body.get("errors")
        if isinstance(raw, list) and raw:
            errores = raw
    return {"message": exc.message, "errors": errores}
