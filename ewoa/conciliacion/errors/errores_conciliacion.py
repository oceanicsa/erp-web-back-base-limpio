"""Errores del módulo de integración de conciliaciones."""

from __future__ import annotations

from rest_framework import status


class ConciliacionError(Exception):
    """Error base para el módulo de conciliaciones."""

    status_code: int = status.HTTP_400_BAD_REQUEST

    def __init__(self, detail: str, *, status_code: int | None = None) -> None:
        if status_code is not None:
            self.status_code = status_code
        self.detail = {"detail": detail}
        super().__init__(detail)


class ConciliacionParametroRequeridoError(ConciliacionError):
    """Parámetro requerido ausente o inválido."""

    status_code = status.HTTP_400_BAD_REQUEST


class ConciliacionSinModuloContabilidadError(ConciliacionError):
    """La empresa no tiene el módulo de Contabilidad habilitado."""

    status_code = status.HTTP_403_FORBIDDEN


class ConciliacionEmpresaNoAutorizadaError(ConciliacionError):
    """empresaId del request no coincide con la empresa autenticada."""

    status_code = status.HTTP_403_FORBIDDEN

    def __init__(
        self,
        detail: str = "La empresa solicitada no está autorizada para este token/usuario.",
    ) -> None:
        super().__init__(detail)


class ConciliacionSsoError(ConciliacionError):
    """Error al iniciar SSO con el Portal de Conciliación."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    def __init__(
        self,
        detail: str,
        *,
        status_code: int = status.HTTP_503_SERVICE_UNAVAILABLE,
    ) -> None:
        super().__init__(detail, status_code=status_code)


class ConciliacionCuentasInvalidasError(ConciliacionError):
    """Cuentas contables inexistentes o inactivas. No se contabiliza nada."""

    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, cuentas_invalidas: list[dict]) -> None:
        self.cuentas_invalidas = cuentas_invalidas
        cuentas_txt = ", ".join(
            str(item.get("cuenta") or "") for item in cuentas_invalidas
        )
        super().__init__(
            "Las siguientes cuentas no existen o no están habilitadas en la "
            f"empresa: {cuentas_txt}. No se generó ninguna contabilización."
        )
        self.detail["cuentas_invalidas"] = cuentas_invalidas
