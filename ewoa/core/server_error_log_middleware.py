"""
Middleware: persiste excepciones no manejadas y respuestas 500 en ``default``.
"""

from __future__ import annotations

import logging
import traceback

from django.conf import settings
from django.db import connections, transaction
from django.http import HttpResponseBase
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger(__name__)

_REQUEST_LOGGED_ATTR = "_server_error_logged"


def _client_ip(request) -> str:
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return (x_forwarded_for.split(",")[0] or "").strip()
    return (request.META.get("REMOTE_ADDR") or "").strip()


def _max_traceback_len() -> int:
    return int(getattr(settings, "SERVER_ERROR_LOG_MAX_TRACEBACK", 50000))


def _truncate(s: str, max_len: int) -> str:
    if len(s) <= max_len:
        return s
    return s[: max_len - 20] + "\n... [truncado]"


def _empresa_id_safe() -> int | None:
    try:
        from ewoa.core.middleware import get_current_empresa

        empresa = get_current_empresa()
        return int(empresa.id) if empresa and empresa.id else None
    except Exception:
        return None


def persist_server_error(request, exception: BaseException | None) -> None:
    """Escribe una fila en ``default``. Fallos internos no deben propagarse."""
    if not getattr(settings, "SERVER_ERROR_LOG_ENABLED", True):
        return

    from ewoa.core.models.server_error_log import ServerErrorLog

    alias = ServerErrorLog.default_db_alias()
    path = (getattr(request, "path", None) or "")[:2048]
    method = (getattr(request, "method", None) or "")[:16]
    qs = ""
    try:
        raw_qs = getattr(request, "META", {}).get("QUERY_STRING") or ""
        qs = str(raw_qs)[:2048]
    except Exception:
        pass

    uid = None
    try:
        u = getattr(request, "user", None)
        if u is not None and getattr(u, "is_authenticated", False):
            uid = u.pk
    except Exception:
        uid = None

    eid = _empresa_id_safe()

    if exception is not None:
        exc_type = type(exception).__name__
        try:
            exc_msg = str(exception)
        except Exception:
            exc_msg = ""
        tb = "".join(
            traceback.format_exception(
                type(exception), exception, exception.__traceback__
            )
        )
    else:
        exc_type = "Http500WithoutException"
        exc_msg = "Respuesta HTTP 500 sin excepción capturada en process_exception"
        tb = ""

    tb_max = _max_traceback_len()

    # Mismo patrón que el resto del ERP: ``.using("default")`` (o SERVER_ERROR_LOG_DATABASE).
    # Con ATOMIC_REQUESTS=True, un INSERT suelto en process_exception podría quedar dentro del
    # mismo ciclo de vida de la petición y revertirse al resolver el error. Se fuerza conexión
    # limpia al alias y ``atomic(using=…)`` como en documento_services / faclatam (commit al
    # salir del bloque en esa BD).
    try:
        connections[alias].close()
    except Exception:
        pass

    with transaction.atomic(using=alias):
        ServerErrorLog.objects.using(alias).create(
            path=path,
            method=method,
            query_string=qs,
            remote_addr=_client_ip(request)[:45],
            user_id=uid,
            empresa_id=eid,
            exception_type=_truncate(exc_type, 255),
            exception_message=_truncate(exc_msg, 10000),
            traceback_text=_truncate(tb, tb_max),
        )


class ServerErrorLogMiddleware(MiddlewareMixin):
    """
    Debe ir al final de MIDDLEWARE para que ``process_exception`` se ejecute primero
    cuando Django recorre la pila en orden inverso.
    """

    def process_exception(self, request, exception: BaseException):
        if not getattr(settings, "SERVER_ERROR_LOG_ENABLED", True):
            return None
        if getattr(request, _REQUEST_LOGGED_ATTR, False):
            return None
        try:
            persist_server_error(request, exception)
            setattr(request, _REQUEST_LOGGED_ATTR, True)
        except Exception:
            logger.exception("ServerErrorLogMiddleware: error al persistir excepción")
        return None

    def process_response(self, request, response: HttpResponseBase):
        if not getattr(settings, "SERVER_ERROR_LOG_ENABLED", True):
            return response
        code = getattr(response, "status_code", None)
        if code != 500:
            return response
        if getattr(request, _REQUEST_LOGGED_ATTR, False):
            return response
        try:
            persist_server_error(request, None)
            setattr(request, _REQUEST_LOGGED_ATTR, True)
        except Exception:
            logger.exception(
                "ServerErrorLogMiddleware: error al persistir respuesta 500"
            )
        return response
