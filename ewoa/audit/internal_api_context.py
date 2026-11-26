"""Contexto de auditoría para endpoints /api/internal/ (servicio a servicio)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from django.contrib.auth.models import AnonymousUser

# Clave en threadlocal.auditlog: desactiva actor en log_create y pre_save set_actor.
SIN_ACTOR_AUDITORIA_KEY = "sin_actor_auditoria"


@contextmanager
def sin_actor_auditoria() -> Iterator[None]:
    """
    Evita actor_id en audit_logentry del tenant.

    En peticiones internas el threadlocal puede arrastrar un User de default
    (otra empresa) que no existe en users_user del tenant → FK rota al auditar.
    """
    from django.db.models.signals import pre_save

    from ewoa.audit.middleware import threadlocal as audit_threadlocal
    from ewoa.audit.models import LogEntry
    from ewoa.core.middleware import _thread_locals

    anon = AnonymousUser()
    had_auditlog = hasattr(audit_threadlocal, "auditlog")
    prev_auditlog = dict(audit_threadlocal.auditlog) if had_auditlog else None
    prev_current_user = getattr(_thread_locals, "current_user", None)
    signal_duid = (
        audit_threadlocal.auditlog.get("signal_duid") if had_auditlog else None
    )

    pre_save_desconectado = False
    if signal_duid:
        try:
            pre_save.disconnect(sender=LogEntry, dispatch_uid=signal_duid)
            pre_save_desconectado = True
        except Exception:
            pass

    if had_auditlog:
        audit_threadlocal.auditlog["user"] = anon
        audit_threadlocal.auditlog[SIN_ACTOR_AUDITORIA_KEY] = True
    else:
        audit_threadlocal.auditlog = {
            "signal_duid": None,
            "remote_addr": None,
            "user": anon,
            SIN_ACTOR_AUDITORIA_KEY: True,
        }
    _thread_locals.current_user = None

    try:
        yield
    finally:
        if prev_auditlog is not None:
            audit_threadlocal.auditlog = prev_auditlog
        elif had_auditlog:
            delattr(audit_threadlocal, "auditlog")
        if prev_current_user is not None:
            _thread_locals.current_user = prev_current_user
        elif hasattr(_thread_locals, "current_user"):
            delattr(_thread_locals, "current_user")
