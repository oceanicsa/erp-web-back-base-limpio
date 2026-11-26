"""API — facturas de compra recibidas por correo."""

from __future__ import annotations

import logging

from django.core.cache import cache
from django.db.models import Prefetch
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoError
from ewoa.inventory.models.correo_factura_compra import (
    CorreoFacturaCompraLog,
    TipoConexionCorreoChoices,
)
from ewoa.inventory.models.documentos import DocumentoItem
from ewoa.inventory.serializers.correo_factura_compra import (
    ConfirmarClasificacionCompraSerializer,
    CorreoFacturaCompraConfigSerializer,
    CorreoFacturaCompraLogSerializer,
    CorreoFacturaImapInputSerializer,
    CorreoFacturaOAuthCallbackSerializer,
)
from ewoa.inventory.services.correo_factura_compra.clasificacion_service import (
    ClasificacionCompraService,
)
from ewoa.inventory.services.correo_factura_compra.config_service import (
    CorreoFacturaCompraConfigError,
    CorreoFacturaCompraConfigService,
)
from ewoa.inventory.services.correo_factura_compra.oauth_service import (
    CorreoFacturaOAuthService,
)
from ewoa.inventory.services.correo_factura_compra.procesador_service import (
    CorreoFacturaProcesadorService,
)
from ewoa.utils.permissions import get_dynamic_permissions

_OAUTH_STATE_TTL = 600
logger = logging.getLogger(__name__)


class CorreoFacturaCompraViewSet(viewsets.ViewSet):
    def get_permissions(self):
        action = getattr(self, "action", None)
        if action == "confirmar_clasificacion":
            return [
                get_dynamic_permissions(
                    ["inventory.change_documento"], methods=["POST"]
                )()
            ]
        if action in ("list", "logs"):
            return [
                get_dynamic_permissions(
                    ["inventory.view_correofacturacompraconfig"], methods=["GET"]
                )()
            ]
        if action == "sincronizar":
            return [
                get_dynamic_permissions(
                    ["inventory.change_correofacturacompraconfig"], methods=["POST"]
                )()
            ]
        if action in ("oauth_gmail_iniciar", "oauth_outlook_iniciar"):
            return [
                get_dynamic_permissions(
                    ["inventory.change_correofacturacompraconfig"], methods=["GET"]
                )()
            ]
        return [
            get_dynamic_permissions(
                ["inventory.change_correofacturacompraconfig"], methods=["POST"]
            )()
        ]

    def list(self, request):
        config = CorreoFacturaCompraConfigService.obtener_o_crear()
        return Response(CorreoFacturaCompraConfigSerializer(config).data)

    @action(detail=False, methods=["post"], url_path="guardar-imap")
    def guardar_imap(self, request):
        ser = CorreoFacturaImapInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            config = CorreoFacturaCompraConfigService.guardar_imap(ser.validated_data)
        except CorreoFacturaCompraConfigError as exc:
            return Response({"mensaje": exc.mensaje}, status=exc.status_code)
        return Response(CorreoFacturaCompraConfigSerializer(config).data)

    @action(detail=False, methods=["post"], url_path="probar-conexion")
    def probar_conexion(self, request):
        try:
            CorreoFacturaCompraConfigService.probar_conexion()
        except CorreoFacturaCompraConfigError as exc:
            return Response({"mensaje": exc.mensaje}, status=exc.status_code)
        config = CorreoFacturaCompraConfigService.obtener_o_crear()
        return Response(
            {
                "mensaje": "Conexión exitosa.",
                "config": CorreoFacturaCompraConfigSerializer(config).data,
            }
        )

    @action(detail=False, methods=["post"], url_path="desconectar")
    def desconectar(self, request):
        config = CorreoFacturaCompraConfigService.desconectar()
        return Response(CorreoFacturaCompraConfigSerializer(config).data)

    @action(detail=False, methods=["get"], url_path="oauth/gmail/iniciar")
    def oauth_gmail_iniciar(self, request):
        state = CorreoFacturaOAuthService.generar_state()
        cache.set(
            f"correo_oauth_state:{request.user.id}:{state}",
            "gmail",
            timeout=_OAUTH_STATE_TTL,
        )
        try:
            url = CorreoFacturaOAuthService.iniciar_gmail(state)
        except ValueError as exc:
            return Response({"mensaje": str(exc)}, status=400)
        return Response({"authorization_url": url, "state": state})

    @action(detail=False, methods=["get"], url_path="oauth/outlook/iniciar")
    def oauth_outlook_iniciar(self, request):
        state = CorreoFacturaOAuthService.generar_state()
        cache.set(
            f"correo_oauth_state:{request.user.id}:{state}",
            "outlook",
            timeout=_OAUTH_STATE_TTL,
        )
        try:
            url = CorreoFacturaOAuthService.iniciar_outlook(state)
        except ValueError as exc:
            return Response({"mensaje": str(exc)}, status=400)
        return Response({"authorization_url": url, "state": state})

    @action(detail=False, methods=["post"], url_path="oauth/callback")
    def oauth_callback(self, request):
        ser = CorreoFacturaOAuthCallbackSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        state = ser.validated_data["state"]
        cache_key = f"correo_oauth_state:{request.user.id}:{state}"
        cached = cache.get(cache_key)
        if not cached:
            return Response({"mensaje": "State OAuth inválido o expirado."}, status=400)
        cache.delete(cache_key)
        provider = cached
        code = ser.validated_data["code"]
        try:
            if provider == "gmail":
                tokens = CorreoFacturaOAuthService.callback_gmail(code)
                tipo = TipoConexionCorreoChoices.GMAIL_OAUTH
            else:
                tokens = CorreoFacturaOAuthService.callback_outlook(code)
                tipo = TipoConexionCorreoChoices.OUTLOOK_OAUTH
            config = CorreoFacturaCompraConfigService.obtener_o_crear()
            tipo_doc = ser.validated_data.get("tipo_documento_id")
            if tipo_doc:
                config.tipo_documento_id = int(tipo_doc)
            config = CorreoFacturaOAuthService.aplicar_oauth_a_config(
                config, tipo, tokens
            )
        except CorreoFacturaCompraConfigError as exc:
            return Response({"mensaje": exc.mensaje}, status=exc.status_code)
        except Exception:
            logger.exception("Error en callback OAuth correo factura compra")
            return Response(
                {"mensaje": "No se pudo completar la autorización OAuth."},
                status=400,
            )
        return Response(CorreoFacturaCompraConfigSerializer(config).data)

    @action(detail=False, methods=["post"], url_path="confirmar-clasificacion")
    def confirmar_clasificacion(self, request):
        ser = ConfirmarClasificacionCompraSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            documento = ClasificacionCompraService.confirmar(
                request.user,
                documento_id=ser.validated_data["documento_id"],
                modo_detalle=ser.validated_data["modo_detalle"],
            )
        except DocumentoError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(
            {
                "mensaje": "Clasificación confirmada.",
                "documento_id": documento.id,
                "modo_detalle": documento.modo_detalle,
                "clasificacion_compra_estado": documento.clasificacion_compra_estado,
            }
        )

    @action(detail=False, methods=["post"], url_path="sincronizar")
    def sincronizar(self, request):
        empresa_id = getattr(request.user, "empresa_id", None)
        if not empresa_id:
            return Response({"mensaje": "Empresa no identificada."}, status=400)

        config = CorreoFacturaCompraConfigService.obtener_o_crear()
        if not config.activo:
            return Response(
                {
                    "mensaje": "No hay buzón activo.",
                    "procesados": 0,
                    "descartados": 0,
                    "errores": 0,
                    "config": CorreoFacturaCompraConfigSerializer(config).data,
                }
            )

        try:
            resumen = CorreoFacturaProcesadorService.procesar_tenant(
                empresa_id=empresa_id,
                user=request.user,
            )
        except Exception:
            logger.exception("Error sincronizando correo factura compra")
            config = CorreoFacturaCompraConfigService.obtener_o_crear()
            return Response(
                {
                    "mensaje": "No se pudo revisar el buzón de correo.",
                    "procesados": 0,
                    "descartados": 0,
                    "errores": 0,
                    "config": CorreoFacturaCompraConfigSerializer(config).data,
                },
                status=500,
            )

        config = CorreoFacturaCompraConfigService.obtener_o_crear()
        return Response(
            {
                "mensaje": "Sincronización completada.",
                "config": CorreoFacturaCompraConfigSerializer(config).data,
                **resumen,
            }
        )

    @action(detail=False, methods=["get"], url_path="logs")
    def logs(self, request):
        items_prefetch = Prefetch(
            "documento__documentos_items",
            queryset=DocumentoItem.objects.select_related("bodega").order_by(
                "numero_item"
            ),
        )
        qs = (
            CorreoFacturaCompraLog.objects.select_related(
                "documento",
                "documento__tipo_de_documento",
                "documento__tercero",
            )
            .prefetch_related(items_prefetch)
            .order_by("-created_at")[:100]
        )
        return Response(CorreoFacturaCompraLogSerializer(qs, many=True).data)
