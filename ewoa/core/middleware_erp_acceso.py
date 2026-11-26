"""
Bloqueo manual de ingreso al ERP web (activado solo desde admin).
"""

from __future__ import annotations

from django.http import JsonResponse

from ewoa.core.services.erp_plataforma_acceso_service import (
    ERP_ACTUALIZACION_EN_CURSO_CODE,
    ingreso_erp_esta_bloqueado,
    mensaje_ingreso_bloqueado,
)
from ewoa.utils.request_language import language_code_from_request


def _path_normalized(path: str) -> str:
    p = (path or "").strip()
    if p and not p.endswith("/"):
        p = f"{p}/"
    return p


def _ruta_exenta_de_bloqueo(path: str) -> bool:
    p = _path_normalized(path)
    if p.startswith("/api/internal/"):
        return True
    if p.startswith("/api/version/"):
        return True
    if p.startswith("/api/auth/csrf/"):
        return True
    if p.startswith("/api/auth/mantenimiento-aviso/"):
        return True
    return False


def _ruta_afectada_por_bloqueo(path: str) -> bool:
    p = _path_normalized(path)
    if not p.startswith("/api/"):
        return False
    return not _ruta_exenta_de_bloqueo(p)


class ErpIngresoBloqueadoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not _ruta_afectada_por_bloqueo(request.path or ""):
            return self.get_response(request)
        if not ingreso_erp_esta_bloqueado():
            return self.get_response(request)

        lang = language_code_from_request(request)
        detail = mensaje_ingreso_bloqueado(lang)
        return JsonResponse(
            {
                "code": ERP_ACTUALIZACION_EN_CURSO_CODE,
                "detail": detail,
            },
            status=503,
        )
