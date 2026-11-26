from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos_qr.errors.errores_qr_table_token import QrTableTokenError
from ewoa.pos_qr.serializers.qr_table_token import (
    QrTableTokenMesaInputSerializer,
    QrTableTokenValidatePublicSerializer,
)
from ewoa.pos_qr.services.qr_table_token_service import QrTableTokenService


class QrTableTokenGenerateView(APIView):
    """POST /api/qr/generate/ — genera token QR para una mesa (autenticado)."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = QrTableTokenMesaInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = QrTableTokenService.generate(
                request.user, serializer.validated_data
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except QrTableTokenError as exc:
            return Response(exc.detail, status=exc.status_code)


class QrTableTokenLinkView(APIView):
    """POST /api/qr/link/ — enlace firmado para QR impreso (sin token en la URL)."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = QrTableTokenMesaInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = QrTableTokenService.build_mesa_entrada_link(
                request.user, serializer.validated_data
            )
            return Response(result, status=status.HTTP_200_OK)
        except QrTableTokenError as exc:
            return Response(exc.detail, status=exc.status_code)


class QrTableTokenRegenerateView(APIView):
    """POST /api/qr/regenerate/ — invalida token anterior y emite uno nuevo."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = QrTableTokenMesaInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = QrTableTokenService.regenerate(
                request.user, serializer.validated_data
            )
            return Response(result, status=status.HTTP_200_OK)
        except QrTableTokenError as exc:
            return Response(exc.detail, status=exc.status_code)


class QrTableTokenValidateView(APIView):
    """GET /api/qr/<token>/validate/ — validación pública sin login."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token: str):
        try:
            result = QrTableTokenService.validate_public_token(token)
            out = QrTableTokenValidatePublicSerializer(result)
            return Response(
                {"message": "Token válido", "data": out.data},
                status=status.HTTP_200_OK,
            )
        except QrTableTokenError as exc:
            return Response(exc.detail, status=exc.status_code)
