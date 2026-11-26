"""
API REST PrintBridge (agente + wizard).
"""

from __future__ import annotations

import base64
import logging

from django.http import Http404, HttpResponse
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.exceptions import PlanValidationError
from ewoa.core.permissions.plan_permissions import (
    ImpresionDirectaPlanPermission,
    PlanActivoPermission,
)
from ewoa.core.services.admin_api_client import (
    activar_impresion_directa_gratis_en_admin,
)
from ewoa.core.services.impresion_directa_admin_service import (
    impresion_directa_cobro_comercial_habilitado_admin,
    impresion_directa_gratis_plataforma_admin,
)
from ewoa.pos.services.pos_impresion_transport import send_pos_raw_ticket
from ewoa.pos.services.print_bridge_agent_logging import (
    agent_uuid_from_body,
    log_print_bridge_agent_denied,
)
from ewoa.pos.services.print_bridge_auth import (
    create_enroll_code,
    empresa_tiene_impresion_directa,
    ensure_tenant_bridge_key,
    get_agent_from_access_token,
    refresh_agent_tokens,
    register_agent_with_enroll_code,
    register_agent_with_erp_credentials,
    tenant_bridge_key,
)
from ewoa.pos.services.print_bridge_jobs import (
    ack_job,
    agent_heartbeat,
    list_pending_jobs,
    sync_agent_printers,
)
from ewoa.pos.services.print_bridge_printers import (
    list_print_bridge_printers_for_wizard,
)
from ewoa.pos.services.print_bridge_releases import (
    build_personalized_release,
    downloads_metadata,
    public_api_base,
    release_path,
)
from ewoa.pos.services.print_bridge_reset import reset_print_bridge_configuration

logger = logging.getLogger(__name__)


def _resolve_api_base(request) -> str:
    configured = public_api_base()
    if configured:
        return configured
    return request.build_absolute_uri("/api/").rstrip("/")


def _agent_auth(request):
    auth = request.headers.get("Authorization") or ""
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
        return get_agent_from_access_token(token)
    return None


def _require_agent(request):
    auth = request.headers.get("Authorization") or ""
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
    else:
        token = ""
    if not token:
        log_print_bridge_agent_denied(
            request,
            status_code=401,
            motivo="sin bearer token",
            agent_uuid=agent_uuid_from_body(getattr(request, "data", None)),
        )
        return None, Response(
            {"message": "Token de agente requerido."},
            status=status.HTTP_401_UNAUTHORIZED,
        )
    try:
        agente = get_agent_from_access_token(token)
    except ValidationError as exc:
        detail = exc.detail
        if isinstance(detail, dict) and detail.get("is_plan_error"):
            return None, Response(detail, status=status.HTTP_403_FORBIDDEN)
        msg = detail if isinstance(detail, str) else detail.get("message", str(detail))
        log_print_bridge_agent_denied(
            request,
            status_code=401,
            motivo=str(msg),
            agent_uuid=agent_uuid_from_body(getattr(request, "data", None)),
        )
        return None, Response({"message": msg}, status=status.HTTP_401_UNAUTHORIZED)
    except Exception as exc:
        log_print_bridge_agent_denied(
            request,
            status_code=401,
            motivo=str(exc),
            agent_uuid=agent_uuid_from_body(getattr(request, "data", None)),
        )
        return None, Response(
            {"message": str(exc)}, status=status.HTTP_401_UNAUTHORIZED
        )
    return agente, None


class PrintBridgeStatusView(APIView):
    """
    GET estado feature + tenant key (sin secretos).
    """

    permission_classes = [IsAuthenticated, PlanActivoPermission]

    def get(self, request):
        api_base = _resolve_api_base(request)
        activa = empresa_tiene_impresion_directa(request)
        cobro_habilitado = impresion_directa_cobro_comercial_habilitado_admin(
            getattr(request.user, "empresa_id", None)
        )
        gratis = impresion_directa_gratis_plataforma_admin()
        return Response(
            {
                "impresion_directa_activa": activa,
                "cobro_comercial_habilitado": cobro_habilitado,
                "impresion_directa_gratis_plataforma": gratis,
                "requiere_activacion_opt_in": gratis and not activa,
                "tenant_key_configured": bool(tenant_bridge_key()),
                "api_public_url": api_base,
                "downloads": downloads_metadata(api_base=api_base),
            },
            status=status.HTTP_200_OK,
        )


class PrintBridgeActivarGratisView(APIView):
    """
    POST opt-in impresión directa cuando la plataforma no cobra add-on.
    """

    permission_classes = [IsAuthenticated, PlanActivoPermission]

    def post(self, request):
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": "Empresa no identificada."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not impresion_directa_gratis_plataforma_admin():
            return Response(
                {
                    "message": (
                        "La activación gratuita no aplica: el add-on se cobra "
                        "por suscripción."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if empresa_tiene_impresion_directa(request):
            return Response(
                {
                    "message": "Impresión directa ya está activa.",
                    "impresion_directa_activa": True,
                },
                status=status.HTTP_200_OK,
            )
        try:
            activar_impresion_directa_gratis_en_admin(int(empresa_id))
            from ewoa.pos.services.printnode_asignaciones_cleanup import (
                limpiar_asignaciones_printnode_empresa,
            )

            limpiar_asignaciones_printnode_empresa(int(empresa_id))
        except ValueError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception(
                "Error activando impresión directa gratis empresa=%s", empresa_id
            )
            return Response(
                {"message": "No se pudo activar impresión directa. Intente más tarde."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(
            {
                "message": "Impresión directa activada.",
                "impresion_directa_activa": True,
            },
            status=status.HTTP_200_OK,
        )


class PrintBridgeDownloadView(APIView):
    """
    GET binario del agente (Windows / Linux).
    """

    permission_classes = [
        IsAuthenticated,
        PlanActivoPermission,
    ]

    def get(self, request, platform: str):
        path = release_path(platform)
        if not path:
            raise Http404(_("Instalador no disponible en el servidor."))
        api_base = _resolve_api_base(request)
        tenant_key = ensure_tenant_bridge_key()
        try:
            content, filename, content_type = build_personalized_release(
                platform,
                api_base=api_base,
                tenant_key=tenant_key,
            )
        except FileNotFoundError as exc:
            raise Http404(_("Instalador no disponible.")) from exc
        response = HttpResponse(content, content_type=content_type)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class PrintBridgePrintersView(APIView):
    """
    Impresoras reportadas por agentes (asistente ERP, similar a PrintNode).
    """

    permission_classes = [
        IsAuthenticated,
        PlanActivoPermission,
        ImpresionDirectaPlanPermission,
    ]

    def get(self, request):
        printers = list_print_bridge_printers_for_wizard()
        return Response({"data": printers}, status=status.HTTP_200_OK)


class PrintBridgeTestPrintView(APIView):
    """
    Prueba de impresión ESC/POS vía PrintBridge (wizard).
    """

    permission_classes = [
        IsAuthenticated,
        PlanActivoPermission,
        ImpresionDirectaPlanPermission,
    ]

    def post(self, request):
        try:
            printer_id = int(request.data.get("printer_id"))
        except (TypeError, ValueError):
            return Response(
                {"message": "printer_id inválido."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        b64 = request.data.get("content_base64") or ""
        try:
            raw = base64.b64decode(b64)
        except Exception:
            return Response(
                {"message": "content_base64 inválido."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        title = str(request.data.get("title") or "Prueba Oceanic")[:200]
        try:
            job_id = send_pos_raw_ticket(request.user, printer_id, raw, title=title)
        except ValueError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except RuntimeError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({"message": "OK", "data": {"job_id": job_id}})


class PrintBridgeResetView(APIView):
    """
    Reinicia PrintBridge: agentes, impresoras, cola y asignaciones POS.
    """

    permission_classes = [
        IsAuthenticated,
        PlanActivoPermission,
        ImpresionDirectaPlanPermission,
    ]

    def post(self, request):
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response(
                {"message": _("Empresa no identificada.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        raw_flag = request.data.get("borrar_tenant_key", True)
        borrar_tenant_key = raw_flag is not False and str(raw_flag).lower() not in (
            "0",
            "false",
        )
        try:
            stats = reset_print_bridge_configuration(
                empresa_id=int(empresa_id),
                borrar_tenant_key=borrar_tenant_key,
            )
        except ValueError as exc:
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "message": _("PrintBridge reiniciado. Vuelva a emparejar el agente."),
                "data": stats,
            },
            status=status.HTTP_200_OK,
        )


class PrintBridgeEnrollCreateView(APIView):
    permission_classes = [
        IsAuthenticated,
        PlanActivoPermission,
        ImpresionDirectaPlanPermission,
    ]

    def post(self, request):
        try:
            data = create_enroll_code(request)
        except ValidationError as exc:
            return Response(exc.detail, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response(
                {"message": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"message": "Código generado", "data": data})


class PrintBridgeAgentRegisterView(APIView):
    """
    Registro agente: código wizard o usuario/contraseña ERP (solo emparejamiento).
    """

    permission_classes = []  # auth propia

    def post(self, request):
        body = request.data or {}
        try:
            if body.get("enroll_code"):
                data = register_agent_with_enroll_code(
                    code=str(body.get("enroll_code")),
                    tenant_key=str(body.get("tenant_key") or ""),
                    machine_fingerprint=str(body.get("machine_fingerprint") or ""),
                    nombre_equipo=str(body.get("nombre_equipo") or ""),
                    version_agente=str(body.get("version_agente") or ""),
                )
            else:
                data = register_agent_with_erp_credentials(
                    request,
                    username=str(body.get("username") or ""),
                    password=str(body.get("password") or ""),
                    bodega_id=(
                        int(body["bodega_id"])
                        if body.get("bodega_id") not in (None, "")
                        else None
                    ),
                    machine_fingerprint=str(body.get("machine_fingerprint") or ""),
                    nombre_equipo=str(body.get("nombre_equipo") or ""),
                    version_agente=str(body.get("version_agente") or ""),
                )
        except PlanValidationError as exc:
            return Response(exc.detail, status=exc.status_code)
        except Exception as exc:
            detail = getattr(exc, "detail", None) or {"message": str(exc)}
            if isinstance(detail, dict):
                return Response(detail, status=status.HTTP_400_BAD_REQUEST)
            return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"message": "Agente registrado", "data": data})


class PrintBridgeAgentRefreshView(APIView):
    permission_classes = []

    def post(self, request):
        body = request.data or {}
        agent_uuid = str(body.get("agent_uuid") or "")
        try:
            data = refresh_agent_tokens(
                str(body.get("refresh_token") or ""),
                agent_uuid,
            )
        except ValidationError as exc:
            detail = exc.detail
            if isinstance(detail, dict) and detail.get("is_plan_error"):
                return Response(detail, status=status.HTTP_403_FORBIDDEN)
            msg = (
                detail
                if isinstance(detail, str)
                else detail.get("message", str(detail))
            )
            log_print_bridge_agent_denied(
                request,
                status_code=400,
                motivo=str(msg),
                agent_uuid=agent_uuid,
            )
            return Response(
                detail if isinstance(detail, dict) else {"message": str(detail)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as exc:
            detail = getattr(exc, "detail", None) or {"message": str(exc)}
            motivo = (
                detail.get("message", str(exc))
                if isinstance(detail, dict)
                else str(detail)
            )
            log_print_bridge_agent_denied(
                request,
                status_code=400,
                motivo=str(motivo),
                agent_uuid=agent_uuid,
            )
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        return Response({"message": "Token renovado", "data": data})


class PrintBridgeAgentPrintersSyncView(APIView):
    permission_classes = []

    def post(self, request):
        agente, err = _require_agent(request)
        if err:
            return err
        printers = request.data.get("printers") or []
        synced = sync_agent_printers(agente, printers)
        agent_heartbeat(agente, ip=_client_ip(request))
        return Response({"message": "Impresoras sincronizadas", "data": synced})


class PrintBridgeJobsPendingView(APIView):
    permission_classes = []

    def get(self, request):
        agente, err = _require_agent(request)
        if err:
            return err
        agent_heartbeat(agente, ip=_client_ip(request))
        jobs = list_pending_jobs(agente)
        return Response({"data": jobs})


class PrintBridgeJobAckView(APIView):
    permission_classes = []

    def post(self, request, job_id):
        agente, err = _require_agent(request)
        if err:
            return err
        ok = bool(request.data.get("ok", True))
        error_message = str(request.data.get("error_message") or "")
        ack_job(agente, int(job_id), ok=ok, error_message=error_message)
        return Response({"message": "ACK registrado"})


class PrintBridgeAgentHeartbeatView(APIView):
    permission_classes = []

    def post(self, request):
        agente, err = _require_agent(request)
        if err:
            return err
        agent_heartbeat(agente, ip=_client_ip(request))
        return Response({"message": "OK", "agent_uuid": str(agente.agent_uuid)})


def _client_ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")
