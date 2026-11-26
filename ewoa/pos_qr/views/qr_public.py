from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.pos_qr.errors.errores_qr_order import QrOrderError
from ewoa.pos_qr.errors.errores_qr_table_token import QrTableTokenError
from ewoa.pos_qr.serializers.qr_public import (
    QrPublicBootstrapInputSerializer,
    QrPublicOrderInputSerializer,
)
from ewoa.pos_qr.serializers.qr_table_token import QrTableTokenValidatePublicSerializer
from ewoa.pos_qr.services.qr_order_service import QrOrderService
from ewoa.pos_qr.services.qr_public_menu_service import QrPublicMenuService
from ewoa.pos_qr.services.qr_table_token_service import QrTableTokenService
from ewoa.pos_qr.services.qr_token_resolver import QrTokenResolver


class QrPublicBootstrapView(APIView):
    """POST /api/public/qr/bootstrap/ — crea token y devuelve sesión (botón Ver menú)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = QrPublicBootstrapInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            data = QrTableTokenService.bootstrap_from_sig(
                serializer.validated_data["sig"]
            )
            out = QrTableTokenValidatePublicSerializer(data=data)
            out.is_valid(raise_exception=True)
            return Response(
                {"message": "Sesión QR iniciada", "data": out.validated_data},
                status=status.HTTP_200_OK,
            )
        except (QrTableTokenError, QrOrderError) as exc:
            return Response(exc.detail, status=exc.status_code)
        except DocumentoInvalidDataError as exc:
            mapped = QrOrderService._map_documento_error_para_comensal(exc)
            return Response(mapped.detail, status=mapped.status_code)


class QrPublicSessionView(APIView):
    """GET /api/public/qr/session/<token>/"""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token: str):
        try:
            ctx = getattr(
                request, "qr_session_context", None
            ) or QrTokenResolver.resolve(token, bind_tenant=True, public=True)
            data = QrPublicMenuService.build_session_payload(ctx)
            return Response(
                {"message": "Sesión QR válida", "data": data},
                status=status.HTTP_200_OK,
            )
        except (QrTableTokenError, QrOrderError) as exc:
            return Response(exc.detail, status=exc.status_code)
        except DocumentoInvalidDataError as exc:
            mapped = QrOrderService._map_documento_error_para_comensal(exc)
            return Response(mapped.detail, status=mapped.status_code)


class QrPublicMenuView(APIView):
    """GET /api/public/qr/menu/<token>/"""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token: str):
        try:
            ctx = getattr(
                request, "qr_session_context", None
            ) or QrTokenResolver.resolve(token, bind_tenant=True, public=True)
            data = QrPublicMenuService.build_menu_payload(ctx)
            return Response(
                {"message": "Menú QR", "data": data},
                status=status.HTTP_200_OK,
            )
        except (QrTableTokenError, QrOrderError) as exc:
            return Response(exc.detail, status=exc.status_code)
        except DocumentoInvalidDataError as exc:
            mapped = QrOrderService._map_documento_error_para_comensal(exc)
            return Response(mapped.detail, status=mapped.status_code)


class QrPublicOrderView(APIView):
    """POST /api/public/qr/order/"""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = QrPublicOrderInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data["token"]
        try:
            result = QrOrderService.create_order(
                token,
                {
                    "items": serializer.validated_data["items"],
                    "idempotency_key": serializer.validated_data.get("idempotency_key"),
                },
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (QrTableTokenError, QrOrderError) as exc:
            return Response(exc.detail, status=exc.status_code)
        except DocumentoInvalidDataError as exc:
            mapped = QrOrderService._map_documento_error_para_comensal(exc)
            return Response(mapped.detail, status=mapped.status_code)
