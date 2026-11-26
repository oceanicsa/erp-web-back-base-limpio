"""Checkout público Wompi para pedidos QR."""

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos_qr.errors.errores_qr_pago import QrPagoError
from ewoa.pos_qr.errors.errores_qr_table_token import QrTableTokenError
from ewoa.pos_qr.serializers.qr_public import (
    QrPublicPagoCallbackSerializer,
    QrPublicPagoIniciarSerializer,
    QrPublicPagoResumenSerializer,
)
from ewoa.pos_qr.services.qr_pago_checkout_service import QrPagoCheckoutService
from ewoa.pos_qr.services.qr_pago_wompi_service import QrPagoWompiService
from ewoa.pos_qr.services.qr_token_resolver import QrTokenResolver


class QrPublicPagoResumenView(APIView):
    """POST /api/public/qr/pago/resumen/ — totales y campos requeridos del tipo doc."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = QrPublicPagoResumenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data["token"]
        documento_id = serializer.validated_data["documento_id"]
        try:
            ctx = QrTokenResolver.resolve(token, bind_tenant=True, public=True)
            data = QrPagoCheckoutService.build_resumen(ctx, documento_id)
            return Response({"message": "Resumen de pago QR", "data": data})
        except (QrPagoError, QrTableTokenError) as exc:
            return Response(exc.detail, status=exc.status_code)


class QrPublicPagoIniciarView(APIView):
    """POST /api/public/qr/pago/iniciar/"""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = QrPublicPagoIniciarSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            vd = serializer.validated_data
            result = QrPagoWompiService.iniciar_checkout(
                vd["token"],
                vd["documento_id"],
                propina=vd.get("propina"),
            )
            return Response(result, status=status.HTTP_200_OK)
        except (QrPagoError, QrTableTokenError) as exc:
            return Response(exc.detail, status=exc.status_code)


class QrPublicPagoEstadoView(APIView):
    """GET/POST /api/public/qr/pago/estado/ — token en cuerpo (POST) evita logs."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def _consultar(self, request):
        if request.method == "POST":
            token = (request.data.get("token") or "").strip()
            referencia = (request.data.get("referencia") or "").strip() or None
            doc_raw = request.data.get("documento_id")
        else:
            token = (request.query_params.get("token") or "").strip()
            referencia = (request.query_params.get("referencia") or "").strip() or None
            doc_raw = request.query_params.get("documento_id")
        documento_id = None
        if doc_raw:
            try:
                documento_id = int(doc_raw)
            except (TypeError, ValueError):
                return Response(
                    {
                        "message": "documento_id inválido",
                        "errors": [
                            {
                                "code": "QRPAGO_002",
                                "message": "documento_id debe ser un número",
                                "field": "documento_id",
                            }
                        ],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
        try:
            sync_raw = (
                request.data.get("sync_wompi")
                if request.method == "POST"
                else request.query_params.get("sync_wompi")
            )
            sync_wompi = str(sync_raw or "").lower() in ("1", "true", "yes")
            result = QrPagoWompiService.consultar_estado(
                token,
                documento_id=documento_id,
                referencia=referencia,
                sync_wompi=sync_wompi,
            )
            return Response(result)
        except (QrPagoError, QrTableTokenError) as exc:
            return Response(exc.detail, status=exc.status_code)

    def get(self, request):
        return self._consultar(request)

    def post(self, request):
        return self._consultar(request)


class QrPublicPagoReciboView(APIView):
    """GET/POST /api/public/qr/pago/recibo/"""

    permission_classes = [AllowAny]
    authentication_classes = []

    def _consultar(self, request):
        if request.method == "POST":
            token = (request.data.get("token") or "").strip()
            doc_raw = request.data.get("documento_id")
        else:
            token = (request.query_params.get("token") or "").strip()
            doc_raw = request.query_params.get("documento_id")
        if not doc_raw:
            return Response(
                {
                    "message": "Falta documento_id",
                    "errors": [
                        {
                            "code": "QRPAGO_002",
                            "message": "Indique documento_id",
                            "field": "documento_id",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            documento_id = int(doc_raw)
        except (TypeError, ValueError):
            return Response(
                {
                    "message": "documento_id inválido",
                    "errors": [
                        {
                            "code": "QRPAGO_002",
                            "message": "documento_id debe ser un número",
                            "field": "documento_id",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            result = QrPagoWompiService.consultar_recibo(token, documento_id)
            return Response(result)
        except (QrPagoError, QrTableTokenError) as exc:
            return Response(exc.detail, status=exc.status_code)

    def get(self, request):
        return self._consultar(request)

    def post(self, request):
        return self._consultar(request)


class QrPublicPagoCallbackView(APIView):
    """POST /api/public/qr/pago/callback/ — widget devuelve transaction.id."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = QrPublicPagoCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = QrPagoWompiService.adjuntar_transaccion(
                serializer.validated_data["token"],
                serializer.validated_data["referencia"],
                serializer.validated_data.get("wompi_transaction_id") or "",
            )
            return Response(result)
        except (QrPagoError, QrTableTokenError) as exc:
            return Response(exc.detail, status=exc.status_code)
