"""Middleware para cambiar dinámicamente la base de datos según el usuario logueado.

Middleware para validar que la renovación del plan esté activa en cada petición.
"""

import logging
import re
import threading

from django.db import close_old_connections, connections
from django.db.utils import DatabaseError as DjangoDatabaseError
from django.http import HttpResponse, JsonResponse
from django.utils.deprecation import MiddlewareMixin

from ewoa.core.dead_db_registry import is_db_schema_dead, mark_db_schema_dead

# Estados de EmpresaRenovacionPlan (deben coincidir con plan_admin_service)
ESTADO_RENOVACION_ACTIVO = 1
ESTADO_RENOVACION_EXPIRADO = 2
ESTADO_RENOVACION_INACTIVO = 3

# Código de error para que el front redirija a pantalla de pago (solo cuando INACTIVO)
CODE_RENOVACION_NO_ACTIVA = "RENOVACION_NO_ACTIVA"

# Rutas que no requieren validación de renovación activa
PATHS_SIN_VALIDACION_RENOVACION = (
    "/api/auth/",  # CSRF, login, logout, google-login, etc.
    "/api/auth/login/",
    "/api/auth/logout/",
    "/api/auth/google-login/",
    "/api/provisioning/",
    "/api/pago/",  # Pantalla de pago; otra persona implementará la vista
    "/api/planes/",  # Listado de planes para que el usuario pueda ver y elegir en pantalla de suscripción/pago
    "/api/empresa/onboarding-plan/",  # Elección plan gratuito / suscripción post-alta
    "/api/users/me/",  # Refresco de sesión durante onboarding de plan
    "/api/general/",  # Folios disponibles y otros datos usados en checkout (plan inactivo puede pagar)
    "/api/qr/",  # Carta / pedidos QR públicos (sin sesión ERP)
    "/api/public/qr/",
)

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH_PREFIXES = (
    "/api/internal/",
    "/api/version/",
    "/api/auth/csrf/",
    "/api/auth/logout/",
    "/api/provisioning/",
)


def _is_postgres_missing_database_error(exc: BaseException) -> bool:
    """True solo si el error viene de PostgreSQL/psycopg2 por BD inexistente o login
    fallido hacia esa BD.

    Evita confundir con DoesNotExist del ORM ("matching query does not exist").
    """
    try:
        msg = str(exc).lower()
    except Exception:
        return False
    if "invalidcatalogname" in msg:
        return True
    if 'database "' in msg and "does not exist" in msg:
        return True
    if "server login has been failing" in msg and "does not exist" in msg:
        return True
    return False


def _extract_missing_pg_db_name(exc: BaseException) -> str | None:
    m = re.search(r'database "([^"]+)" does not exist', str(exc), re.I)
    return m.group(1) if m else None


def _compute_force_default_db(request) -> bool:
    for raw in (
        request.path or "",
        getattr(request, "path_info", "") or "",
    ):
        if not raw:
            continue
        path = raw.rstrip("/") + "/"
        if any(
            path.startswith((p.rstrip("/") + "/")) for p in DEFAULT_DB_PATH_PREFIXES
        ):
            return True
    return False


class RenovacionActivaMiddleware(MiddlewareMixin):
    """Valida en cada petición el estado de renovación del plan.

    Solo cuando el estado es INACTIVO (3) responde 402 para que el front redirija a la
    pantalla de pago. Si está EXPIRADO (2) se permite el acceso.
    """

    def process_request(self, request):
        if not request.path.startswith("/api/"):
            return None
        path_norm = (request.path.rstrip("/") + "/") if request.path else ""
        if any(
            path_norm == (p.rstrip("/") + "/")
            or path_norm.startswith(p.rstrip("/") + "/")
            for p in PATHS_SIN_VALIDACION_RENOVACION
        ):
            return None
        if not getattr(request, "user", None) or not request.user.is_authenticated:
            return None
        if request.session.get("requiere_modal_seleccion_plan"):
            return None
        plan_empresa_id = request.session.get("plan_empresa_id")
        if not plan_empresa_id:
            return None
        plan_suscripcion = request.session.get("plan_suscripcion") or {}
        estado = plan_suscripcion.get("estado")
        if estado is None:
            return None
        if estado == ESTADO_RENOVACION_ACTIVO:
            return None
        # Solo redirigir a pago cuando está INACTIVO; si está EXPIRADO permitir uso
        if estado != ESTADO_RENOVACION_INACTIVO:
            return None
        return JsonResponse(
            {
                "detail": "Usted debe pagar",
                "code": CODE_RENOVACION_NO_ACTIVA,
            },
            status=409,
        )


# Thread local storage para almacenar el usuario actual y datos cacheados
_thread_locals = threading.local()


def is_force_default_db_request() -> bool:
    return getattr(_thread_locals, "force_default_db", False)


def _missing_pg_db_is_current_users_tenant(request, pg_name: str | None) -> bool:
    """True solo si el nombre de BD Postgres en el error corresponde al
    SuscriptorEmpresa del usuario autenticado.

    Si el error es por la BD de *otra* empresa (conexión obsoleta en pool / otro
    worker), devuelve False y se puede reintentar la petición tras purgar.
    """
    if not pg_name or not str(pg_name).strip():
        # Sin nombre: mejor reintentar tras close_old_connections que asumir fallo del tenant.
        return False
    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False):
        return False
    eid = getattr(user, "empresa_id", None)
    if not eid:
        return False
    try:
        from ewoa.core.models.suscriptor import SuscriptorEmpresa

        empresa = SuscriptorEmpresa.objects.using("default").filter(pk=int(eid)).first()
        if not empresa or not empresa.bd_schema:
            return False
        return str(empresa.bd_schema).strip() == str(pg_name).strip()
    except Exception as exc:
        # Nunca asumir "es mi tenant" ante fallos aislados: eso bloquea el reintento y
        # deja a usuarios de otra empresa con 400 citando el bd_schema ajeno eliminado.
        logger.warning(
            "No se pudo comparar tenant con pg_name=%r empresa_id=%r: %s",
            pg_name,
            getattr(user, "empresa_id", None),
            exc,
        )
        return False


def _request_content_encoding_includes_brotli(request) -> bool:
    """True si la petición trae cuerpo comprimido con Brotli (Content-Encoding: br)."""
    raw = request.META.get("HTTP_CONTENT_ENCODING", "")
    if not raw:
        return False
    for token in raw.split(","):
        if token.strip().lower() == "br":
            return True
    return False


class RejectBrotliRequestContentEncodingMiddleware:
    """Rechaza peticiones entrantes con Content-Encoding: br (defensa descompresión)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if _request_content_encoding_includes_brotli(request):
            return JsonResponse(
                {
                    "message": "Content-Encoding 'br' no está permitido en peticiones.",
                    "solution": "Envíe el cuerpo sin comprimir Brotli o use gzip.",
                },
                status=415,
            )
        return self.get_response(request)


class RetryStaleTenantDbMiddleware:
    """Si una petición falla porque Postgres/PgBouncer intenta una BD ya eliminada (otro
    tenant), purgar alias y reintentar **una vez**. Así un usuario de empresa B no
    recibe ``COMPANY_DB_NOT_FOUND`` por un error residual de la empresa A eliminada.

    Debe ir pronto en MIDDLEWARE (p. ej. justo después de SecurityMiddleware) para
    envolver el resto de la pila con ``get_response``.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            return self.get_response(request)
        except DjangoDatabaseError as exc:
            if getattr(request, "_tenant_stale_db_retry_done", False):
                raise
            if not _is_postgres_missing_database_error(exc):
                raise
            pg_name = _extract_missing_pg_db_name(exc)
            if _missing_pg_db_is_current_users_tenant(request, pg_name):
                raise
            setattr(request, "_tenant_stale_db_retry_done", True)
            if pg_name:
                mark_db_schema_dead(pg_name)
                try:
                    from ewoa.core.routers import (
                        purge_company_aliases_by_postgres_db_name,
                    )

                    purge_company_aliases_by_postgres_db_name(pg_name)
                except Exception:
                    pass
            try:
                connections.close_all()
            except Exception:
                close_old_connections()
            return self.get_response(request)


class InternalApiMiddleware(MiddlewareMixin):
    """
    Debe ir antes de SessionMiddleware: marca rutas que usan siempre la BD default
    (/api/internal/, /api/version/, auth sin empresa, etc.) para que el router y el
    motor de sesiones no accedan a la BD de empresa en esas peticiones.
    """

    def process_request(self, request):
        _thread_locals.force_default_db = _compute_force_default_db(request)
        return None


class DynamicDatabaseMiddleware(MiddlewareMixin):
    """Middleware que cambia dinámicamente la base de datos según el usuario logueado.

    Optimizado para cachear empresa y db_name y evitar consultas repetidas.
    """

    def process_request(self, request):
        """
        Almacena el usuario actual en thread locals y cachea empresa/db_name para
        optimizar el router.
        """
        try:
            _thread_locals.force_default_db = _compute_force_default_db(request)
        except Exception:
            pass

        # QrPublicTenantMiddleware / WooCommerceWebhookTenantMiddleware ya enlazaron BD.
        if getattr(request, "qr_public_empresa_id", None):
            return None
        if getattr(request, "fqr_public_empresa_id", None):
            return None
        if getattr(request, "woo_webhook_empresa_id", None):
            return None
        if getattr(request, "marketing_public_empresa_id", None):
            return None
        if getattr(request, "agenda_public_empresa_id", None):
            return None
        if getattr(request, "print_bridge_empresa_id", None):
            return None

        # Blindaje: limpiar antes de calcular para evitar "db_name" stale
        try:
            _thread_locals.current_user = None
            _thread_locals.current_empresa = None
            _thread_locals.current_db_name = None
        except Exception:
            pass

        if not request.user.is_authenticated:
            _thread_locals.current_user = None
            _thread_locals.current_empresa = None
            _thread_locals.current_db_name = None
            return None

        if is_force_default_db_request():
            _thread_locals.current_user = None
            _thread_locals.current_empresa = None
            _thread_locals.current_db_name = None
            return None

        try:
            self._sync_plan_empresa_session(request, request.user)
            # Almacenar el usuario actual en thread locals
            _thread_locals.current_user = request.user

            # Obtener empresa una sola vez y cachearla
            empresa = self._obtener_empresa_usuario(request.user)
            from ewoa.core.routers import purge_company_db_alias

            uid_empresa = getattr(request.user, "empresa_id", None)
            # Fila SuscriptorEmpresa ya no existe (eliminada en admin) pero el User aún
            # puede traer empresa_id residual: no enrutar a alias empresa_* fantasma.
            if not empresa and uid_empresa and hasattr(request, "session"):
                purge_company_db_alias(f"empresa_{int(uid_empresa)}")
                request.session.pop("plan_empresa_id", None)
                request.session.pop("plan_suscripcion", None)
                request.session.modified = True

            # Otro worker o caché: la fila existe pero la BD Postgres ya se hizo DROP;
            # mark_db_schema_dead debe estar en cache compartido (p. ej. Redis).
            if empresa and empresa.bd_schema and is_db_schema_dead(empresa.bd_schema):
                from ewoa.core.services.company_db_resolver import (
                    attempt_recover_company_tenant,
                )

                if attempt_recover_company_tenant(empresa.id):
                    logger.info(
                        "DynamicDatabaseMiddleware: tenant recuperado "
                        "empresa id=%s schema=%r user=%s",
                        empresa.id,
                        empresa.bd_schema,
                        getattr(request.user, "username", ""),
                    )
                else:
                    logger.info(
                        "DynamicDatabaseMiddleware: bd_schema %r marcada muerta; "
                        "se omite enrutamiento a empresa id=%s user=%s",
                        empresa.bd_schema,
                        empresa.id,
                        getattr(request.user, "username", ""),
                    )
                    purge_company_db_alias(f"empresa_{empresa.id}")
                    if hasattr(request, "session"):
                        request.session.pop("plan_empresa_id", None)
                        request.session.pop("plan_suscripcion", None)
                        request.session.modified = True
                    empresa = None

            _thread_locals.current_empresa = empresa

            if empresa:
                # Pre-configurar la BD una sola vez por petición
                db_name = self._ensure_company_database(empresa)
                _thread_locals.current_db_name = db_name

                logger.debug(
                    f"Usuario {request.user.username} asociado a empresa: {empresa.bd_schema}, BD: {db_name}"
                )
            else:
                _thread_locals.current_db_name = None
                logger.debug(f"Usuario {request.user.username} sin empresa asignada")

        except Exception as e:
            logger.error(f"Error en middleware: {str(e)}")
            _thread_locals.current_user = None
            _thread_locals.current_empresa = None
            _thread_locals.current_db_name = None

        return None

    def process_response(self, request, response):
        """
        Limpia el thread local al final de la request.
        """
        if hasattr(_thread_locals, "current_user"):
            delattr(_thread_locals, "current_user")
        if hasattr(_thread_locals, "current_empresa"):
            delattr(_thread_locals, "current_empresa")
        if hasattr(_thread_locals, "current_db_name"):
            delattr(_thread_locals, "current_db_name")
        if hasattr(_thread_locals, "force_default_db"):
            delattr(_thread_locals, "force_default_db")
        # Limpiar también el caché del router
        try:
            from ewoa.core.routers import clear_router_cache

            clear_router_cache()
        except Exception:
            pass  # Ignorar errores al limpiar el caché

        return response

    def process_exception(self, request, exception):
        """Limpia también en caso de excepción.

        En Django, process_response puede no ejecutarse en ciertos escenarios. Si queda
        un db_name stale en thread locals, el router puede intentar conectar a una BD ya
        eliminada en requests posteriores.
        """
        try:
            if hasattr(_thread_locals, "current_user"):
                delattr(_thread_locals, "current_user")
            if hasattr(_thread_locals, "current_empresa"):
                delattr(_thread_locals, "current_empresa")
            if hasattr(_thread_locals, "current_db_name"):
                delattr(_thread_locals, "current_db_name")
            if hasattr(_thread_locals, "force_default_db"):
                delattr(_thread_locals, "force_default_db")
        except Exception:
            pass

        # Si la causa es "database does not exist" (empresa borrada), convertimos 500 a 400
        # para que el sistema no reviente.
        # Solo errores reales de PostgreSQL (BD eliminada). NO usar "does not exist"
        # genérico: capturaría DoesNotExist del ORM ("matching query does not exist")
        # y devolvería 400 COMPANY_DB_NOT_FOUND en /api/auth/csrf/, etc.
        if not isinstance(exception, DjangoDatabaseError):
            return None

        # APIs internas: responder 200 para evitar 500 al admin si la BD ya no existe
        path = request.path or ""
        if path.startswith("/api/internal/") and _is_postgres_missing_database_error(
            exception
        ):
            return JsonResponse(
                {
                    "ok": True,
                    "warning": str(exception),
                    "code": "COMPANY_DB_ALREADY_GONE",
                },
                status=200,
            )

        if request.path.startswith("/api/") and _is_postgres_missing_database_error(
            exception
        ):
            pg_name = _extract_missing_pg_db_name(exception)
            if pg_name:
                mark_db_schema_dead(pg_name)
                try:
                    from ewoa.core.routers import (
                        purge_company_aliases_by_postgres_db_name,
                    )

                    purge_company_aliases_by_postgres_db_name(pg_name)
                except Exception:
                    pass
            db_name = pg_name
            tenant_own_db_gone = bool(
                pg_name and _missing_pg_db_is_current_users_tenant(request, pg_name)
            )

            # Rutas que deben usar solo "default" (version, internal, csrf, etc.): no
            # devolver 400 aquí — el balanceador / health suele esperar 200 en /api/version/.
            # Tras eliminar empresa, otro worker o conexión stale aún puede disparar este
            # error una vez hasta purgar alias en ese proceso.
            if _compute_force_default_db(request):
                if request.path.startswith("/api/version/"):
                    from ewoa.common.views.version import VersionViewSet

                    return JsonResponse(VersionViewSet.json_response, status=200)
                return JsonResponse(
                    {
                        "ok": True,
                        "warning": "BD empresa eliminada; estado saneado en este proceso.",
                        "code": "COMPANY_DB_GONE_SANITIZED",
                        "db": db_name,
                    },
                    status=200,
                )

            if request.path and not request.path.startswith("/api/"):
                # Evitar 500 en rutas no-API (scanners, healthchecks falsos).
                return HttpResponse(status=200)

            if tenant_own_db_gone:
                try:
                    if hasattr(request, "session"):
                        request.session.pop("plan_empresa_id", None)
                        request.session.modified = True
                except Exception:
                    pass
                return JsonResponse(
                    {
                        "detail": "La base de datos de la empresa ya no existe.",
                        "code": "COMPANY_DB_NOT_FOUND",
                        "db": db_name,
                    },
                    status=400,
                )

            # Error de BD inexistente pero el nombre no coincide con el tenant del usuario:
            # conexión obsoleta / otro cliente eliminado; no tocar la sesión de plan.
            try:
                connections.close_all()
            except Exception:
                close_old_connections()
            return JsonResponse(
                {
                    "detail": "Conexión de base de datos desactualizada. Vuelva a intentar.",
                    "code": "TENANT_DB_STALE",
                    "db": db_name,
                },
                status=409,
            )

        return None

    @staticmethod
    def _sync_plan_empresa_session(request, user):
        """
        Si plan_empresa_id en sesión no coincide con user.empresa_id, limpia sesión
        (evita tenant incorrecto).
        """
        if not hasattr(request, "session"):
            return
        plan_id = request.session.get("plan_empresa_id")
        uid = getattr(user, "empresa_id", None)
        try:
            plan_id = int(plan_id) if plan_id is not None else None
        except (TypeError, ValueError):
            plan_id = None
        try:
            uid = int(uid) if uid is not None else None
        except (TypeError, ValueError):
            uid = None
        if plan_id is not None and uid is not None and plan_id != uid:
            request.session.pop("plan_empresa_id", None)
            request.session.modified = True

    def _obtener_empresa_usuario(self, user):
        """Obtiene la empresa asociada al usuario.

        No usar user.empresa (lazy): si el SuscriptorEmpresa fue borrado, lanza
        DoesNotExist y rompe el request (y antes process_exception lo confundía con BD
        borrada).
        """
        try:
            empresa_id = getattr(user, "empresa_id", None)
            if not empresa_id:
                return None

            from ewoa.core.models.suscriptor import SuscriptorEmpresa

            empresa = (
                SuscriptorEmpresa.objects.using("default").filter(pk=empresa_id).first()
            )
            if not empresa:
                return None
            return empresa

        except Exception as e:
            logger.error(f"Error al obtener empresa del usuario: {str(e)}")
            return None

    def _ensure_company_database(self, empresa):
        """Asegura que la BD de la empresa esté configurada.

        Devuelve el nombre de la BD.
        """
        if not empresa:
            return None

        from ewoa.core.services.company_db_resolver import get_company_db_name

        return get_company_db_name(empresa.id)


def get_current_user():
    """
    Función helper para obtener el usuario actual desde thread locals.
    """
    return getattr(_thread_locals, "current_user", None)


def get_current_empresa():
    """
    Función helper para obtener la empresa actual desde thread locals (cacheada).
    """
    return getattr(_thread_locals, "current_empresa", None)


def get_current_db_name():
    """
    Función helper para obtener el nombre de BD actual desde thread locals (cacheado).
    """
    return getattr(_thread_locals, "current_db_name", None)


def set_current_db_name(db_name):
    """Fija la BD actual para este thread (p.

    ej. en management commands como poblar_datos_empresa). El router usará esta BD para
    todo el ORM hasta que se limpie.
    """
    _thread_locals.current_db_name = db_name


def clear_current_db_name():
    """
    Quita el db_name del thread local (llamar en finally de commands).
    """
    if hasattr(_thread_locals, "current_db_name"):
        delattr(_thread_locals, "current_db_name")


def set_current_user(user):
    """Fija el usuario actual en thread locals (p.

    ej. en la señal de login para que el router use la BD de la empresa al escribir
    LogAcceso). También cachea empresa y db_name si están disponibles.
    """
    _thread_locals.current_user = user
    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        _thread_locals.current_empresa = None
        _thread_locals.current_db_name = None
        return

    try:
        from ewoa.core.models.suscriptor import SuscriptorEmpresa

        empresa = (
            SuscriptorEmpresa.objects.using("default").filter(pk=empresa_id).first()
        )
        if not empresa:
            _thread_locals.current_empresa = None
            _thread_locals.current_db_name = None
            return

        if is_db_schema_dead(empresa.bd_schema):
            from ewoa.core.services.company_db_resolver import (
                attempt_recover_company_tenant,
            )

            if not attempt_recover_company_tenant(int(empresa_id)):
                _thread_locals.current_empresa = None
                _thread_locals.current_db_name = None
                return

        _thread_locals.current_empresa = empresa
        from ewoa.core.services.company_db_resolver import get_company_db_name

        _thread_locals.current_db_name = get_company_db_name(empresa.id)
    except Exception:
        _thread_locals.current_empresa = None
        _thread_locals.current_db_name = None
