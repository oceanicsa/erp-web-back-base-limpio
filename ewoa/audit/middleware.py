"""Middleware para capturar automáticamente la IP del cliente."""

import logging
import threading

from django.apps import apps
from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.db import transaction
from django.db.models.signals import pre_save
from django.dispatch import receiver
from django.utils.deprecation import MiddlewareMixin

from ewoa.core.middleware import set_current_user

from .models import LogEntry

threadlocal = threading.local()

LOGGER = logging.getLogger(__name__)


class AuditMiddleware(MiddlewareMixin):
    """
    Middleware para capturar automáticamente la IP del cliente.
    """

    def process_request(self, request):
        """
        Procesa la petición para capturar la IP del cliente y el usuario actual.
        """
        import uuid

        from .models import LogEntry

        # Configurar threadlocal con el usuario actual y la IP
        signal_duid = str(uuid.uuid4())
        threadlocal.auditlog = {
            "signal_duid": signal_duid,
            "remote_addr": get_client_ip(request),
            "user": getattr(request, "user", None),
        }

        # Conectar el signal para asignar el actor cuando se cree un LogEntry
        if hasattr(request, "user") and request.user.is_authenticated:
            from functools import partial

            set_actor_partial = partial(self.set_actor, request.user)
            pre_save.connect(
                set_actor_partial, sender=LogEntry, dispatch_uid=signal_duid, weak=False
            )

        return None

    def process_response(self, request, response):
        """
        Disconnects the signal receiver to prevent it from staying active.
        """
        if hasattr(threadlocal, "auditlog"):
            pre_save.disconnect(
                sender=LogEntry, dispatch_uid=threadlocal.auditlog["signal_duid"]
            )

        return response

    def process_exception(self, request, exception):
        """
        Disconnects the signal receiver to prevent it from staying active in case of an exception.
        """
        if hasattr(threadlocal, "auditlog"):
            pre_save.disconnect(
                sender=LogEntry, dispatch_uid=threadlocal.auditlog["signal_duid"]
            )

        return None

    @staticmethod
    def set_actor(user, sender, instance, dispatch_uid=None, **kwargs):
        """
        Signal receiver with an extra, required 'user' kwarg. This method becomes a real (valid) signal receiver when
        it is curried with the actor.
        """
        if hasattr(threadlocal, "auditlog"):
            if threadlocal.auditlog.get("sin_actor_auditoria"):
                return
            if dispatch_uid and dispatch_uid != threadlocal.auditlog.get("signal_duid"):
                return
            try:
                app_label, model_name = settings.AUTH_USER_MODEL.split(".")
                auth_user_model = apps.get_model(app_label, model_name)
            except ValueError:
                auth_user_model = apps.get_model("auth", "user")
            if (
                sender == LogEntry
                and isinstance(user, auth_user_model)
                and instance.actor is None
                and hasattr(user, "is_authenticated")
                and user.is_authenticated
            ):
                instance.actor = user

            if (
                hasattr(threadlocal, "auditlog")
                and "remote_addr" in threadlocal.auditlog
            ):
                instance.remote_addr = threadlocal.auditlog["remote_addr"]


def get_client_ip(request):
    """Obtiene la IP del cliente desde el request"""
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        ip = x_forwarded_for.split(",")[0]
    else:
        ip = request.META.get("REMOTE_ADDR")
    return ip


def get_access_method(request):
    """Determina el método de acceso basado en el request"""
    if hasattr(request, "META") and "HTTP_USER_AGENT" in request.META:
        user_agent = request.META.get("HTTP_USER_AGENT", "").lower()
        if "api" in user_agent or "application/json" in request.META.get(
            "CONTENT_TYPE", ""
        ):
            return "api"
        elif "google" in user_agent or "oauth" in user_agent:
            return "google_oauth"
        elif "admin" in request.path or "django" in user_agent:
            return "admin"
    return "otro"


@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    from ewoa.users.utils import (
        company_db_table_exists,
        reset_company_db_connection,
        sync_user_to_company_db,
    )

    set_current_user(user)
    if getattr(user, "empresa_id", None):
        from ewoa.core.services.company_db_resolver import resolve_company_db_alias

        resolve_company_db_alias(int(user.empresa_id))
    skip_tenant_sync = bool(
        request and (request.path or "").startswith("/api/provisioning/finalize")
    )
    if not skip_tenant_sync:
        try:
            sync_user_to_company_db(user)
        except Exception:
            LOGGER.warning(
                "Sync tenant omitido tras login por error no bloqueante",
                exc_info=True,
            )

    ip = get_client_ip(request)
    ua = request.META.get("HTTP_USER_AGENT", "")
    metodo = get_access_method(request)

    def write_log_acceso():
        tenant_db_name = None
        try:
            from ewoa.core.services.company_db_resolver import resolve_company_db_alias
            from ewoa.users.utils import create_log_acceso_en_tenant_db

            if getattr(user, "empresa_id", None):
                tenant_db_name = resolve_company_db_alias(user.empresa_id)
            if not create_log_acceso_en_tenant_db(
                user,
                user_agent=ua,
                ip_publica=ip,
                tipo_acceso="login",
                metodo=metodo,
                exitoso=True,
            ):
                if tenant_db_name and not company_db_table_exists(
                    tenant_db_name, "log_evento"
                ):
                    LOGGER.debug(
                        "Omitiendo LogAcceso tras login: log_evento aún no existe en %s",
                        tenant_db_name,
                    )
                return
        except Exception as e:
            reset_company_db_connection(tenant_db_name)
            LOGGER.warning(
                "No se pudo registrar LogAcceso tras login "
                "(p. ej. falta tabla log_evento en BD empresa; ejecutar migrate en esa BD): %s",
                e,
            )

    transaction.on_commit(write_log_acceso)


@receiver(user_logged_out)
def log_user_logout(sender, request, user, **kwargs):
    if request and (request.path or "").startswith("/api/auth/logout"):
        return

    from ewoa.core.dead_db_registry import is_db_schema_dead
    from ewoa.core.models.suscriptor import SuscriptorEmpresa
    from ewoa.users.utils import (
        company_db_table_exists,
        reset_company_db_connection,
        sync_user_to_company_db,
    )

    if user and getattr(user, "empresa_id", None):
        emp = (
            SuscriptorEmpresa.objects.using("default")
            .filter(pk=user.empresa_id)
            .first()
        )
        if emp and is_db_schema_dead(emp.bd_schema):
            return

    set_current_user(user)
    try:
        sync_user_to_company_db(user)
    except Exception:
        LOGGER.warning(
            "Sync tenant omitido tras logout por error no bloqueante",
            exc_info=True,
        )
    ip = get_client_ip(request)
    ua = request.META.get("HTTP_USER_AGENT", "")
    metodo = get_access_method(request)

    def write_log_acceso_logout():
        tenant_db_name = None
        try:
            from ewoa.core.services.company_db_resolver import resolve_company_db_alias
            from ewoa.users.utils import create_log_acceso_en_tenant_db

            if user and getattr(user, "empresa_id", None):
                tenant_db_name = resolve_company_db_alias(user.empresa_id)
            if not create_log_acceso_en_tenant_db(
                user,
                user_agent=ua,
                ip_publica=ip,
                tipo_acceso="logout",
                metodo=metodo,
                exitoso=True,
            ):
                if tenant_db_name and not company_db_table_exists(
                    tenant_db_name, "log_evento"
                ):
                    LOGGER.debug(
                        "Omitiendo LogAcceso tras logout: log_evento aún no existe en %s",
                        tenant_db_name,
                    )
                return
        except Exception as e:
            reset_company_db_connection(tenant_db_name)
            LOGGER.warning(
                "No se pudo registrar LogAcceso tras logout "
                "(p. ej. falta tabla log_evento en BD empresa): %s",
                e,
                exc_info=True,
            )

    transaction.on_commit(write_log_acceso_logout)
