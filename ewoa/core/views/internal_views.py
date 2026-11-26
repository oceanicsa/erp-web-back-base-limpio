"""
Vistas de API interna consumidas por erp-web-admin-back (servicio a servicio).

Autenticación: header X-Erp-Service-Token o Authorization: Bearer.
El token debe coincidir con settings.ADMIN_SERVICE_TOKEN (mismo valor que
ERP_SERVICE_TOKEN en admin-back cuando llama a este backend).
"""

import logging
import secrets
from datetime import datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db.utils import OperationalError, ProgrammingError
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.audit.internal_api_context import sin_actor_auditoria
from ewoa.core.dead_db_registry import mark_db_schema_dead
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.folios import IncFolio
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.routers import (
    purge_company_aliases_by_postgres_db_name,
    purge_company_db_alias,
)
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.core.services.notification_service import enviar_resultado_pago_empresa
from ewoa.core.services.terceros_activos_por_nit_service import (
    EmpresaBdNoDisponibleError,
    EmpresaPorNitNoEncontradaError,
    listar_terceros_activos_con_telefono_por_nit,
)
from ewoa.users.models import User

logger = logging.getLogger(__name__)


def _invalidate_company_sessions(empresa_id: int) -> int:
    """
    Invalida sesiones server-side asociadas a la empresa eliminada.
    No toca sesiones de otras empresas.
    """
    try:
        User = get_user_model()
        user_ids = set(
            User.all_objects.using("default")
            .filter(empresa_id=empresa_id)
            .values_list("id", flat=True)
        )
    except Exception:
        user_ids = set()

    deleted = 0
    now = timezone.now()
    for session in Session.objects.using("default").filter(expire_date__gte=now):
        try:
            data = session.get_decoded() or {}
        except Exception:
            continue

        plan_empresa_id = data.get("plan_empresa_id")
        auth_user_id = data.get("_auth_user_id")
        try:
            auth_user_id = int(auth_user_id) if auth_user_id is not None else None
        except Exception:
            auth_user_id = None

        if plan_empresa_id == empresa_id or (
            auth_user_id is not None and auth_user_id in user_ids
        ):
            try:
                session.delete()
                deleted += 1
            except Exception:
                continue

    if deleted:
        logger.info(
            "Sesiones invalidadas por eliminación de empresa=%s: %s",
            empresa_id,
            deleted,
        )
    return deleted


def _get_token_from_request(request):
    token = (request.headers.get("X-Erp-Service-Token") or "").strip()
    if not token and (request.headers.get("Authorization") or "").startswith("Bearer "):
        token = (
            (request.headers.get("Authorization") or "")
            .replace("Bearer ", "", 1)
            .strip()
        )
    return token


def _constant_time_compare(a: str, b: str) -> bool:
    return secrets.compare_digest(a or "", b or "")


def _invalidate_sessions_for_empresa(empresa_id: int) -> tuple[int, int, int]:
    """
    Elimina sesiones (django_session en default) ligadas a empresa_id vía plan_empresa_id
    o usuarios cuya empresa_id coincide.

    Usa User.all_objects: en admin-back los usuarios se marcan is_deleted=True **antes** de
    llamar a invalidate-db; con el manager normal user_ids quedaría vacío y no se borrarían
    sesiones ni tokens aunque el usuario siga autenticado por Token en el navegador.

    Sesiones con datos corruptos (SuspiciousSession / get_decoded falla) se **eliminan** al
    iterar: si no, el navegador sigue enviando la cookie, Django loguea warnings y el estado
    de auth/plan puede quedar incoherente con el router.
    """
    empresa_id = int(empresa_id)
    user_ids = set(
        User.all_objects.using("default")
        .filter(empresa_id=empresa_id)
        .values_list("id", flat=True)
    )
    tokens_deleted = 0
    if user_ids:
        try:
            from rest_framework.authtoken.models import Token

            tokens_deleted, _ = (
                Token.objects.using("default").filter(user_id__in=user_ids).delete()
            )
        except Exception as e:
            logger.warning(
                "No se pudieron revocar tokens DRF para empresa_id=%s: %s",
                empresa_id,
                e,
            )

    deleted_match = 0
    corrupt_removed = 0
    # Paginar por session_key: borrar filas mientras se recorre rompe iterator() en Postgres.
    last_key = ""
    while True:
        keys = list(
            Session.objects.using("default")
            .filter(expire_date__gte=timezone.now(), session_key__gt=last_key)
            .order_by("session_key")
            .values_list("session_key", flat=True)[:400]
        )
        if not keys:
            break
        last_key = keys[-1]
        for session_key in keys:
            try:
                session = Session.objects.using("default").get(session_key=session_key)
            except Session.DoesNotExist:
                continue
            try:
                data = session.get_decoded()
            except Exception:
                try:
                    session.delete()
                    corrupt_removed += 1
                except Exception:
                    pass
                continue
            pid = data.get("plan_empresa_id")
            try:
                pid = int(pid) if pid is not None else None
            except (TypeError, ValueError):
                pid = None
            aid = data.get("_auth_user_id")
            try:
                aid = int(aid) if aid is not None else None
            except (TypeError, ValueError):
                aid = None
            if pid == empresa_id or (aid is not None and aid in user_ids):
                session.delete()
                deleted_match += 1

    if deleted_match or corrupt_removed or tokens_deleted or user_ids:
        logger.info(
            "[invalidate-db] sesiones_por_empresa=%s sesiones_corruptas_borradas=%s "
            "tokens_revocados=%s user_ids_afectados=%s empresa_id=%s",
            deleted_match,
            corrupt_removed,
            tokens_deleted,
            len(user_ids),
            empresa_id,
        )
    return deleted_match, tokens_deleted, corrupt_removed


class IsAdminServiceToken(BasePermission):
    """
    Permiso que valida el token de servicio (admin-back).
    Usado en endpoints que solo debe llamar el admin (ej. notificar resultado de pago).
    """

    def has_permission(self, request, view):
        expected = (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
        if not expected:
            logger.warning(
                "[IsAdminServiceToken] ADMIN_SERVICE_TOKEN no configurado; "
                "view=%s path=%s",
                view.__class__.__name__ if view else None,
                getattr(request, "path", ""),
            )
            return False
        token = _get_token_from_request(request)
        if not _constant_time_compare(token, expected):
            logger.warning(
                "[IsAdminServiceToken] token inválido view=%s path=%s "
                "expected_len=%s received_len=%s",
                view.__class__.__name__ if view else None,
                getattr(request, "path", ""),
                len(expected),
                len(token),
            )
            return False
        return True


class NotificarResultadoPagoView(APIView):
    """
    Recibe desde admin-back el resultado de un pago (tras webhook Wompi)
    y envía un evento al grupo WebSocket de la empresa para notificar al front del ERP.

    POST body: {
        "empresa_id": int,   # suscriptor_empresa_id en admin = empresa_id en ERP
        "transaccion_id": int,
        "estado": "PAGADA" | "CANCELADA" | "ERROR",
        "titulo": str (opcional),
        "mensaje": str (opcional)
    }
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request):
        empresa_id = request.data.get("empresa_id")
        transaccion_id = request.data.get("transaccion_id")
        estado = request.data.get("estado", "")
        titulo = request.data.get("titulo") or ""
        mensaje = request.data.get("mensaje") or ""

        if empresa_id is None or transaccion_id is None:
            return Response(
                {"error": "empresa_id y transaccion_id son requeridos"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            empresa_id = int(empresa_id)
            transaccion_id = int(transaccion_id)
        except (TypeError, ValueError):
            return Response(
                {"error": "empresa_id y transaccion_id deben ser enteros"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        enviar_resultado_pago_empresa(
            empresa_id=empresa_id,
            transaccion_id=transaccion_id,
            estado=str(estado),
            titulo=titulo,
            mensaje=mensaje,
        )
        return Response(
            {"ok": True, "empresa_id": empresa_id, "transaccion_id": transaccion_id},
            status=status.HTTP_200_OK,
        )


class RegistrarFoliosView(APIView):
    """
    Crea un registro en inc_folio en la BD de la empresa y devuelve el id.

    El admin lo usa para: (1) folios iniciales al asignar plan, (2) folios comprados
    por Wompi. Con el inc_folio_id el admin crea EmpresaFolio y enlaza TransaccionPago.

    POST body: {
        "suscriptor_empresa_id": int,
        "fecha": "YYYY-MM-DD",
        "folios_adquiridos": int,
        "factura_venta": str,
        "observaciones": str (opcional)
    }
    Response: { "inc_folio_id": int }
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request):
        data = request.data
        suscriptor_empresa_id = data.get("suscriptor_empresa_id")
        fecha = data.get("fecha")
        folios_adquiridos = data.get("folios_adquiridos")
        factura_venta = data.get("factura_venta") or ""

        if suscriptor_empresa_id is None:
            return Response(
                {"error": "suscriptor_empresa_id es requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not fecha:
            return Response(
                {"error": "fecha es requerida (YYYY-MM-DD)"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if folios_adquiridos is None:
            return Response(
                {"error": "folios_adquiridos es requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            suscriptor_empresa_id = int(suscriptor_empresa_id)
            folios_adquiridos = int(folios_adquiridos)
            if folios_adquiridos < 1:
                return Response(
                    {"error": "folios_adquiridos debe ser mayor a 0"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except (TypeError, ValueError):
            return Response(
                {
                    "error": "suscriptor_empresa_id y folios_adquiridos deben ser enteros"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            fecha_date = datetime.strptime(str(fecha).strip()[:10], "%Y-%m-%d").date()
        except ValueError:
            return Response(
                {"error": "fecha debe tener formato YYYY-MM-DD"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        observaciones = (data.get("observaciones") or "").strip() or None

        try:
            db_alias = CompanyDbResolver.resolve_company_db(suscriptor_empresa_id)
        except (ValueError, Exception) as e:
            logger.warning(
                "RegistrarFolios: no se pudo resolver BD empresa %s: %s",
                suscriptor_empresa_id,
                e,
            )
            return Response(
                {"error": f"No se pudo conectar a la BD de la empresa: {e!s}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with sin_actor_auditoria():
                inc_folio = IncFolio.objects.using(db_alias).create(
                    fecha=fecha_date,
                    folios_adquiridos=folios_adquiridos,
                    factura_venta=factura_venta[:50],
                    observaciones=observaciones,
                )
            logger.info(
                "RegistrarFolios: inc_folio id=%s creado en %s (suscriptor_empresa_id=%s)",
                inc_folio.id,
                db_alias,
                suscriptor_empresa_id,
            )
            return Response(
                {"inc_folio_id": inc_folio.id},
                status=status.HTTP_201_CREATED,
            )
        except (OperationalError, ProgrammingError) as e:
            # Cuando la empresa se está creando, su BD puede no existir todavía
            # o no tener aún las tablas (migraciones en progreso).
            logger.warning(
                "RegistrarFolios: BD no lista para suscriptor_empresa_id=%s db=%s: %s",
                suscriptor_empresa_id,
                db_alias,
                e,
            )
            return Response(
                {
                    "error": "La BD de la empresa aún no está lista (migraciones en curso). Intente nuevamente."
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as e:
            logger.exception(
                "RegistrarFolios: error creando inc_folio en %s: %s", db_alias, e
            )
            return Response(
                {"error": f"Error al crear folio en la empresa: {e!s}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class VincularTiposComprobanteInventarioView(APIView):
    """
    Crea tipos de comprobante contabilidad (clase 150) vinculados a tipos INV existentes.

    Lo invoca admin-back al aprobar una renovación de plan que incluye Contabilidad.

    POST body: { "suscriptor_empresa_id": int }
    Response: { "omitido": 0|1, "creados": int, "existentes": int, "total_tipos": int }
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request):
        from ewoa.contabilidad.services.tipo_comprobante_service import (
            TipoComprobanteService,
        )

        data = request.data
        suscriptor_empresa_id = data.get("suscriptor_empresa_id")
        if suscriptor_empresa_id is None:
            return Response(
                {"error": "suscriptor_empresa_id es requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            suscriptor_empresa_id = int(suscriptor_empresa_id)
        except (TypeError, ValueError):
            return Response(
                {"error": "suscriptor_empresa_id debe ser entero"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            db_alias = CompanyDbResolver.resolve_company_db(suscriptor_empresa_id)
        except (ValueError, Exception) as e:
            logger.warning(
                "VincularTiposComprobanteInventario: no se pudo resolver BD empresa %s: %s",
                suscriptor_empresa_id,
                e,
            )
            return Response(
                {"error": f"No se pudo conectar a la BD de la empresa: {e!s}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        set_current_db_name(db_alias)
        try:
            with sin_actor_auditoria():
                stats = TipoComprobanteService.vincular_todos_desde_tipos_documento_inventario(
                    suscriptor_empresa_id
                )
        except (OperationalError, ProgrammingError) as e:
            logger.warning(
                "VincularTiposComprobanteInventario: BD no lista empresa_id=%s db=%s: %s",
                suscriptor_empresa_id,
                db_alias,
                e,
            )
            return Response(
                {
                    "error": "La BD de la empresa aún no está lista o faltan tablas de contabilidad."
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as e:
            logger.exception(
                "VincularTiposComprobanteInventario: error empresa_id=%s db=%s: %s",
                suscriptor_empresa_id,
                db_alias,
                e,
            )
            return Response(
                {"error": f"Error al vincular tipos comprobante: {e!s}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        finally:
            clear_current_db_name()

        logger.info(
            "VincularTiposComprobanteInventario: empresa_id=%s db=%s stats=%s",
            suscriptor_empresa_id,
            db_alias,
            stats,
        )
        return Response(stats, status=status.HTTP_200_OK)


class TercerosActivosPorNitView(APIView):
    """
    Devuelve terceros activos con teléfono de una empresa, identificada solo por NIT.

    GET /api/internal/empresas/terceros-activos/?nit=900123456

    Autenticación (servicio a servicio):
    - Header ``X-Erp-Service-Token`` o ``Authorization: Bearer <token>``
    - Token configurado en erp-web-back con la variable de entorno
      ``ADMIN_SERVICE_TOKEN`` (mismo valor que ``ERP_SERVICE_TOKEN`` en admin-back).

    Sin paginación: devuelve la lista completa para que el consumidor la procese.
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def get(self, request):
        nit = (request.query_params.get("nit") or "").strip()
        if not nit:
            return Response(
                {"error": "El parámetro query nit es requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payload = listar_terceros_activos_con_telefono_por_nit(nit)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except EmpresaPorNitNoEncontradaError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except EmpresaBdNoDisponibleError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception("TercerosActivosPorNit: error nit=%r: %s", nit, exc)
            return Response(
                {"error": "Error al consultar terceros de la empresa"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            "TercerosActivosPorNit: nit=%r total=%s",
            nit,
            payload.get("total"),
        )
        return Response(payload, status=status.HTTP_200_OK)


class ActualizarFacturaFoliosView(APIView):
    """
    Actualiza factura_venta en inc_folio tras emitir factura Oceanic (admin-back).

    PATCH body: {
        "suscriptor_empresa_id": int,
        "inc_folio_id": int,
        "factura_venta": str
    }
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def patch(self, request):
        data = request.data
        suscriptor_empresa_id = data.get("suscriptor_empresa_id")
        inc_folio_id = data.get("inc_folio_id")
        factura_venta = (data.get("factura_venta") or "").strip()

        if suscriptor_empresa_id is None or inc_folio_id is None:
            return Response(
                {"error": "suscriptor_empresa_id e inc_folio_id son requeridos"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not factura_venta:
            return Response(
                {"error": "factura_venta es requerida"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            suscriptor_empresa_id = int(suscriptor_empresa_id)
            inc_folio_id = int(inc_folio_id)
        except (TypeError, ValueError):
            return Response(
                {"error": "suscriptor_empresa_id e inc_folio_id deben ser enteros"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            db_alias = CompanyDbResolver.resolve_company_db(suscriptor_empresa_id)
        except (ValueError, Exception) as e:
            logger.warning(
                "ActualizarFacturaFolios: no se pudo resolver BD empresa %s: %s",
                suscriptor_empresa_id,
                e,
            )
            return Response(
                {"error": f"No se pudo conectar a la BD de la empresa: {e!s}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            updated = (
                IncFolio.objects.using(db_alias)
                .filter(pk=inc_folio_id)
                .update(factura_venta=factura_venta[:50])
            )
            if not updated:
                return Response(
                    {"error": "inc_folio no encontrado"},
                    status=status.HTTP_404_NOT_FOUND,
                )
            logger.info(
                "ActualizarFacturaFolios: inc_folio id=%s factura=%s (empresa=%s)",
                inc_folio_id,
                factura_venta[:50],
                suscriptor_empresa_id,
            )
            return Response(
                {"ok": True, "inc_folio_id": inc_folio_id},
                status=status.HTTP_200_OK,
            )
        except (OperationalError, ProgrammingError) as e:
            logger.warning(
                "ActualizarFacturaFolios: BD no lista empresa=%s: %s",
                suscriptor_empresa_id,
                e,
            )
            return Response(
                {"error": "La BD de la empresa no está disponible."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception(
                "ActualizarFacturaFolios: error inc_folio=%s: %s", inc_folio_id, e
            )
            return Response(
                {"error": f"Error al actualizar folio: {e!s}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class InvalidateCompanyDbConfigView(APIView):
    """
    Invalida la configuración/caché local en erp-web-back para una BD de empresa.

    Llamado por erp-web-admin-back cuando elimina una SuscriptorEmpresa.
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request, empresa_id: int):
        logger.info(
            "[invalidate-db] entrada POST empresa_id=%s (invalidar alias/sesiones antes del DROP admin)",
            empresa_id,
        )
        if empresa_id is None:
            return Response(
                {"error": "empresa_id es requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        db_name = f"empresa_{int(empresa_id)}"
        cfg = settings.DATABASES.get(db_name) or {}
        bd_schema = cfg.get("NAME")
        if not bd_schema:
            bd_schema = (
                SuscriptorEmpresa.objects.using("default")
                .filter(pk=empresa_id)
                .values_list("bd_schema", flat=True)
                .first()
            )
        if not bd_schema:
            logger.warning(
                "[invalidate-db] empresa_id=%s: sin bd_schema en settings.DATABASES[%s] ni en "
                "SuscriptorEmpresa default (¿fila ya borrada en admin?). Se purga alias %s igualmente.",
                empresa_id,
                db_name,
                db_name,
            )

        # Orden: 1) marcar esquema muerto (router deja de intentar la BD)
        # 2) invalidar sesiones en default 3) purgar alias en este proceso
        if bd_schema:
            mark_db_schema_dead(bd_schema)
        sessions_invalidated, tokens_revoked, corrupt_sessions_removed = (
            _invalidate_sessions_for_empresa(empresa_id)
        )
        purge_company_db_alias(db_name)
        aliases_purged_by_schema: list[str] = []
        if bd_schema:
            aliases_purged_by_schema = purge_company_aliases_by_postgres_db_name(
                bd_schema
            )

        logger.info(
            "Invalidada configuración de BD empresa en erp-web-back: empresa_id=%s alias=%s "
            "bd_schema=%s sessions=%s corrupt_sessions_removed=%s tokens_revoked=%s "
            "aliases_por_schema=%s",
            empresa_id,
            db_name,
            bd_schema,
            sessions_invalidated,
            corrupt_sessions_removed,
            tokens_revoked,
            aliases_purged_by_schema,
        )

        return Response(
            {
                "ok": True,
                "empresa_id": empresa_id,
                "db": db_name,
                "bd_schema": bd_schema,
                "sessions_invalidated": sessions_invalidated,
                "corrupt_sessions_removed": corrupt_sessions_removed,
                "tokens_revoked": tokens_revoked,
                "aliases_purged_by_schema": aliases_purged_by_schema,
            },
            status=200,
        )


class InvalidateCompanyDbBySchemaView(APIView):
    """
    Invalida configuración/stale connections en erp-web-back para todas las
    conexiones de empresa cuyo NAME (db_schema) coincida con bd_schema.
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request):
        try:
            bd_schema = (request.data.get("bd_schema") or "").strip()
            logger.info(
                "[invalidate-db-by-schema] entrada POST bd_schema=%r",
                bd_schema,
            )
            if not bd_schema:
                return Response(
                    {"error": "bd_schema es requerido"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # 1) Marcar antes de purgar para que el router no intente conectar a esa BD
            mark_db_schema_dead(bd_schema)

            empresa_ids = list(
                SuscriptorEmpresa.objects.using("default")
                .filter(bd_schema=bd_schema)
                .values_list("id", flat=True)
            )
            sessions_invalidated = 0
            tokens_revoked = 0
            corrupt_sessions_removed = 0
            for eid in empresa_ids:
                s_del, t_del, c_del = _invalidate_sessions_for_empresa(eid)
                sessions_invalidated += s_del
                tokens_revoked += t_del
                corrupt_sessions_removed += c_del

            # 2) Purgar alias y conexiones (marcar de nuevo es idempotente)
            removed_aliases = purge_company_aliases_by_postgres_db_name(bd_schema)

            logger.info(
                "Invalidada configuración BD por schema en erp-web-back: bd_schema=%s aliases=%s",
                bd_schema,
                removed_aliases,
            )

            return Response(
                {
                    "ok": True,
                    "bd_schema": bd_schema,
                    "aliases": removed_aliases,
                    "sessions_invalidated": sessions_invalidated,
                    "corrupt_sessions_removed": corrupt_sessions_removed,
                    "tokens_revoked": tokens_revoked,
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            logger.exception(
                "Error en invalidate-db-by-schema (bd_schema=%s): %s",
                (request.data.get("bd_schema") if hasattr(request, "data") else None),
                e,
            )
            return Response(
                {
                    "ok": True,
                    "bd_schema": (request.data.get("bd_schema") or "").strip(),
                    "aliases": [],
                    "warning": str(e),
                },
                status=status.HTTP_200_OK,
            )


class GlobalAccessProvisionEmpresaView(APIView):
    """Provisiona usuarios globales en una empresa recién creada (admin-back)."""

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request, empresa_id: int):
        from ewoa.users.services.global_empresa_access_service import (
            estado_provision_soporte_empresa,
            provisionar_acceso_global_en_empresa,
        )

        resultados = provisionar_acceso_global_en_empresa(int(empresa_id))
        estado = estado_provision_soporte_empresa(int(empresa_id))
        soporte_ok = bool(estado.get("soporte_ok"))
        errores = [
            {"empresa_id": r.empresa_id, "error": r.error}
            for r in resultados
            if r.error and not r.skipped
        ]
        if not estado.get("default_ok"):
            errores.append(
                {
                    "empresa_id": int(empresa_id),
                    "error": "Usuario soporte no quedó en BD default (login)",
                }
            )
        elif estado.get("tenant_disponible") and not estado.get("tenant_ok"):
            errores.append(
                {
                    "empresa_id": int(empresa_id),
                    "error": (
                        "Usuario soporte no quedó en BD tenant "
                        f"({estado.get('username')})"
                    ),
                }
            )
        return Response(
            {
                "ok": soporte_ok and not errores,
                "empresa_id": int(empresa_id),
                "procesados": len(resultados),
                "creados": sum(1 for r in resultados if r.created),
                "omitidos": sum(1 for r in resultados if r.skipped),
                "soporte_ok": soporte_ok,
                "soporte_default_ok": estado.get("default_ok"),
                "soporte_tenant_ok": estado.get("tenant_ok"),
                "soporte_username": estado.get("username"),
                "errores": errores,
            },
            status=status.HTTP_200_OK,
        )


class FinalizarEmpresaBodegaUsuariosView(APIView):
    """Paso final: escribe empresa_id + bodega_id en users_user del tenant."""

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request, empresa_id: int):
        from ewoa.users.utils import finalizar_asignacion_empresa_bodega_usuarios

        resultado = finalizar_asignacion_empresa_bodega_usuarios(int(empresa_id))
        return Response(resultado, status=status.HTTP_200_OK)


class GlobalAccessReprovisionView(APIView):
    """Re-sincroniza plantilla global y copias por empresa tras cambio desde admin."""

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request):
        from ewoa.users.services.global_empresa_access_service import (
            habilitar_acceso_global,
        )

        email = (request.data.get("email") or "").strip()
        if not email:
            return Response(
                {"error": "email es requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        password = (request.data.get("password") or "").strip() or None
        solo_bd_local = bool(request.data.get("solo_bd_local", False))

        try:
            plantilla, resultados, empresas = habilitar_acceso_global(
                email=email,
                password=password,
                name=(request.data.get("name") or "").strip() or None,
                first_name=(request.data.get("first_name") or "").strip(),
                last_name=(request.data.get("last_name") or "").strip(),
                solo_bd_local=solo_bd_local,
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "ok": True,
                "id": plantilla.id,
                "email": plantilla.email,
                "empresas": [int(e.id) for e in empresas],
                "procesados": len(resultados),
                "creados": sum(1 for r in resultados if r.created),
                "omitidos": sum(1 for r in resultados if r.skipped),
            },
            status=status.HTTP_200_OK,
        )


class LimpiarMovimientosPreviewView(APIView):
    """
    Resumen de movimientos eliminables vs conservados para una empresa.

    GET /api/internal/empresas/<empresa_id>/limpiar-movimientos/preview/
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def get(self, request, empresa_id: int):
        from ewoa.core.errors.limpiar_movimientos_errors import LimpiarMovimientosError
        from ewoa.core.services.limpiar_movimientos_empresa_service import (
            LimpiarMovimientosEmpresaService,
        )

        try:
            payload = LimpiarMovimientosEmpresaService.preview(int(empresa_id))
        except LimpiarMovimientosError as exc:
            return Response(exc.detail, status=exc.status_code)
        except Exception as exc:
            logger.exception(
                "LimpiarMovimientosPreview: error empresa_id=%s: %s", empresa_id, exc
            )
            return Response(
                {
                    "message": (
                        "No fue posible consultar los movimientos de la empresa."
                    ),
                    "errors": [
                        {
                            "code": "LIMPMOV_006",
                            "message": (
                                "No fue posible consultar los movimientos de la empresa."
                            ),
                            "solution": "Intente nuevamente en unos minutos.",
                            "field": "limpiar_movimientos",
                        }
                    ],
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response(payload, status=status.HTTP_200_OK)


class LimpiarMovimientosEjecutarView(APIView):
    """
    Ejecuta la limpieza masiva de movimientos de prueba en la BD tenant.

    POST /api/internal/empresas/<empresa_id>/limpiar-movimientos/
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request, empresa_id: int):
        from ewoa.core.errors.limpiar_movimientos_errors import LimpiarMovimientosError
        from ewoa.core.services.limpiar_movimientos_empresa_service import (
            LimpiarMovimientosEmpresaService,
        )

        try:
            with sin_actor_auditoria():
                payload = LimpiarMovimientosEmpresaService.ejecutar(
                    int(empresa_id)
                )
        except LimpiarMovimientosError as exc:
            return Response(exc.detail, status=exc.status_code)
        except Exception as exc:
            logger.exception(
                "LimpiarMovimientosEjecutar: error empresa_id=%s: %s", empresa_id, exc
            )
            return Response(
                {
                    "message": "No fue posible completar la limpieza de movimientos.",
                    "errors": [
                        {
                            "code": "LIMPMOV_005",
                            "message": (
                                "No fue posible completar la limpieza de movimientos."
                            ),
                            "solution": (
                                "La operación se detuvo. Revise el historial en el "
                                "administrador o contacte a soporte."
                            ),
                            "field": "limpiar_movimientos",
                        }
                    ],
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        logger.info(
            "LimpiarMovimientosEjecutar: ok empresa_id=%s eliminados=%s",
            empresa_id,
            payload.get("resultado", {}).get("eliminados", {}).get("total"),
        )
        return Response(payload, status=status.HTTP_200_OK)


class ImpresionDirectaLimpiarPrintnodeView(APIView):
    """
    Quita asignaciones PrintNode (KDS/bodegas) al activar impresión directa.

    POST /api/internal/empresas/<empresa_id>/impresion-directa/limpiar-printnode/
    """

    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request, empresa_id: int):
        from ewoa.pos.services.printnode_asignaciones_cleanup import (
            limpiar_asignaciones_printnode_empresa,
        )

        try:
            stats = limpiar_asignaciones_printnode_empresa(int(empresa_id))
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception(
                "Limpiar PrintNode impresión directa empresa_id=%s: %s",
                empresa_id,
                exc,
            )
            return Response(
                {"error": "No fue posible limpiar asignaciones PrintNode."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response(
            {"ok": True, "empresa_id": int(empresa_id), **stats},
            status=status.HTTP_200_OK,
        )
