"""
API interna admin: cierre masivo de sesiones y bloqueo de ingreso ERP.
"""

# pylint: disable=broad-exception-caught

from __future__ import annotations

import logging

from django.contrib.sessions.models import Session
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.views.internal_views import (
    IsAdminServiceToken,
    _invalidate_sessions_for_empresa,
)

logger = logging.getLogger(__name__)


def _invalidate_all_erp_web_sessions() -> dict[str, int]:
    """
    Cierra sesiones autenticadas del ERP web y revoca tokens DRF.
    """
    tokens_revoked = 0
    try:
        from rest_framework.authtoken.models import Token

        tokens_revoked, _ = Token.objects.using("default").all().delete()
    except Exception as e:
        logger.warning("No se pudieron revocar todos los tokens DRF: %s", e)

    sessions_deleted = 0
    corrupt_removed = 0
    user_ids: set[int] = set()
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
            aid = data.get("_auth_user_id")
            if aid is None:
                continue
            try:
                user_ids.add(int(aid))
            except (TypeError, ValueError):
                pass
            try:
                session.delete()
                sessions_deleted += 1
            except Exception:
                pass

    logger.info(
        "[invalidate-all-sessions] sesiones=%s usuarios=%s corrupt=%s tokens=%s",
        sessions_deleted,
        len(user_ids),
        corrupt_removed,
        tokens_revoked,
    )
    from ewoa.core.services.erp_plataforma_acceso_service import (
        registrar_aviso_reingreso_tras_cierre,
    )

    registrar_aviso_reingreso_tras_cierre()
    return {
        "sessions_invalidated": sessions_deleted,
        "usuarios_afectados": len(user_ids),
        "corrupt_sessions_removed": corrupt_removed,
        "tokens_revoked": tokens_revoked,
    }


class ErpAccesoPlataformaEstadoView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def get(self, request):
        from ewoa.core.services.erp_plataforma_acceso_service import (
            obtener_estado_acceso_erp,
        )

        return Response({"ok": True, **obtener_estado_acceso_erp()}, status=200)


class ErpAccesoPlataformaBloquearView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request):
        from ewoa.core.services.erp_plataforma_acceso_service import (
            bloquear_ingreso_erp,
        )

        mensaje = (request.data.get("mensaje") or "").strip() or None
        mensaje_en = request.data.get("mensaje_en")
        if mensaje_en is not None:
            mensaje_en = (mensaje_en or "").strip()
        estado = bloquear_ingreso_erp(mensaje=mensaje, mensaje_en=mensaje_en)
        return Response({"ok": True, **estado}, status=200)


class ErpAccesoPlataformaDesbloquearView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request):
        from ewoa.core.services.erp_plataforma_acceso_service import (
            desbloquear_ingreso_erp,
        )

        estado = desbloquear_ingreso_erp()
        return Response({"ok": True, **estado}, status=200)


class InvalidateAllErpWebSessionsView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request):
        try:
            stats = _invalidate_all_erp_web_sessions()
        except Exception as e:
            logger.exception("[invalidate-all-sessions] error: %s", e)
            return Response(
                {"ok": False, "error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response({"ok": True, **stats}, status=200)


class InvalidateCompanySessionsView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminServiceToken]

    def post(self, request, empresa_id: int):
        if empresa_id is None:
            return Response(
                {"error": "empresa_id es requerido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        sessions_invalidated, tokens_revoked, corrupt_removed = (
            _invalidate_sessions_for_empresa(empresa_id)
        )
        logger.info(
            "[invalidate-sessions] empresa_id=%s sessions=%s tokens=%s corrupt=%s",
            empresa_id,
            sessions_invalidated,
            tokens_revoked,
            corrupt_removed,
        )
        return Response(
            {
                "ok": True,
                "empresa_id": int(empresa_id),
                "sessions_invalidated": sessions_invalidated,
                "corrupt_sessions_removed": corrupt_removed,
                "tokens_revoked": tokens_revoked,
            },
            status=200,
        )
