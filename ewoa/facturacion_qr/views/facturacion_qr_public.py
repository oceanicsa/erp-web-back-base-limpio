from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.facturacion_qr.errors.errores_facturacion_qr import FacturacionQrError
from ewoa.facturacion_qr.services.facturacion_qr_checkout_opciones_service import (
    FacturacionQrCheckoutOpcionesService,
)
from ewoa.facturacion_qr.services.facturacion_qr_order_service import (
    FacturacionQrOrderService,
)
from ewoa.facturacion_qr.services.facturacion_qr_pago_service import (
    FacturacionQrPagoService,
)
from ewoa.facturacion_qr.services.facturacion_qr_public_menu_service import (
    FacturacionQrPublicMenuService,
)
from ewoa.facturacion_qr.services.facturacion_qr_tercero_service import (
    FacturacionQrTerceroService,
)
from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
    FacturacionQrTokenResolver,
)
from ewoa.facturacion_qr.services.facturacion_qr_token_service import (
    FacturacionQrTokenService,
)
from ewoa.pos_qr.errors.errores_qr_order import QrOrderError
from ewoa.pos_qr.errors.errores_qr_pago import QrPagoError
from ewoa.pos_qr.serializers.qr_public import QrPublicPagoCallbackSerializer
from ewoa.pos_qr.services.qr_pago_checkout_service import QrPagoCheckoutService
from ewoa.pos_qr.services.qr_pago_wompi_service import QrPagoWompiService


class FacturacionQrPublicBootstrapView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        sig = (request.data.get("sig") or "").strip()
        try:
            data = FacturacionQrTokenService.bootstrap_from_sig(sig)
            return Response(
                {"message": "Sesión tienda virtual", "data": data},
                status=status.HTTP_200_OK,
            )
        except FacturacionQrError as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrPublicSessionView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token: str):
        try:
            ctx = getattr(
                request, "fqr_session_context", None
            ) or FacturacionQrTokenResolver.resolve(
                token, bind_tenant=True, public=True
            )
            data = FacturacionQrPublicMenuService.build_session_payload(ctx)
            return Response({"message": "Sesión válida", "data": data})
        except FacturacionQrError as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrPublicMenuView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token: str):
        try:
            ctx = getattr(
                request, "fqr_session_context", None
            ) or FacturacionQrTokenResolver.resolve(
                token, bind_tenant=True, public=True
            )
            data = FacturacionQrPublicMenuService.build_menu_payload(ctx)
            return Response({"message": "Catálogo", "data": data})
        except FacturacionQrError as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrPublicOrderView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = (request.data.get("token") or "").strip()
        try:
            result = FacturacionQrOrderService.create_order(token, request.data)
            return Response(result, status=status.HTTP_200_OK)
        except (FacturacionQrError, QrOrderError) as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrPublicCheckoutDatosView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = (request.data.get("token") or "").strip()
        try:
            documento_id = int(request.data.get("documento_id"))
        except (TypeError, ValueError):
            return Response(
                {"message": "documento_id inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            result = FacturacionQrTerceroService.aplicar_datos_documento(
                token, documento_id, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except FacturacionQrError as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrPublicCheckoutOpcionesView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = (request.data.get("token") or "").strip()
        buscar_ciudad = str(request.data.get("buscar_ciudad") or "")
        try:
            data = FacturacionQrCheckoutOpcionesService.obtener(token, buscar_ciudad)
            return Response({"message": "Opciones del formulario", "data": data})
        except FacturacionQrError as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrPublicPagoResumenView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = (request.data.get("token") or "").strip()
        try:
            documento_id = int(request.data.get("documento_id"))
        except (TypeError, ValueError):
            return Response(
                {"message": "documento_id inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            ctx = FacturacionQrTokenResolver.resolve(
                token, bind_tenant=True, public=True
            )
            wompi_svc = QrPagoWompiService
            # pylint: disable=protected-access
            get_doc_pago = wompi_svc._get_documento_para_pago
            documento = get_doc_pago(
                documento_id=documento_id,
                mesa_id=0,
                token=token,
            )
            from types import SimpleNamespace

            ctx_resumen = SimpleNamespace(
                mesa_id=0,
                mesa=SimpleNamespace(descripcion=ctx.empresa.razon_social),
            )
            data = QrPagoCheckoutService.build_resumen(ctx_resumen, documento.id)
            return Response({"message": "Resumen de pago", "data": data})
        except (FacturacionQrError, QrPagoError) as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrPublicPagoIniciarView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = (request.data.get("token") or "").strip()
        try:
            documento_id = int(request.data.get("documento_id"))
            propina = request.data.get("propina")
        except (TypeError, ValueError):
            return Response(
                {"message": "Datos inválidos"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            result = FacturacionQrPagoService.iniciar_checkout(
                token, documento_id, propina=propina
            )
            return Response(result, status=status.HTTP_200_OK)
        except (FacturacionQrError, QrPagoError) as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrPublicPagoEstadoView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = (request.data.get("token") or "").strip()
        referencia = (request.data.get("referencia") or "").strip() or None
        doc_raw = request.data.get("documento_id")
        try:
            documento_id = int(doc_raw) if doc_raw not in (None, "") else None
            sync_raw = request.data.get("sync_wompi")
            sync_wompi = str(sync_raw or "").lower() in ("1", "true", "yes")
            result = FacturacionQrPagoService.consultar_estado(
                token,
                referencia=referencia,
                documento_id=documento_id,
                sync_wompi=sync_wompi,
            )
            return Response(result, status=status.HTTP_200_OK)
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
        except (FacturacionQrError, QrPagoError) as exc:
            return Response(exc.detail, status=exc.status_code)


class FacturacionQrPublicPagoReciboView(APIView):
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
            result = FacturacionQrPagoService.consultar_recibo(token, documento_id)
            return Response(result, status=status.HTTP_200_OK)
        except (FacturacionQrError, QrPagoError) as exc:
            return Response(exc.detail, status=exc.status_code)

    def get(self, request):
        return self._consultar(request)

    def post(self, request):
        return self._consultar(request)


class FacturacionQrPublicPagoCallbackView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = QrPublicPagoCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = FacturacionQrPagoService.adjuntar_transaccion(
                serializer.validated_data["token"],
                serializer.validated_data["referencia"],
                serializer.validated_data.get("wompi_transaction_id") or "",
            )
            return Response(result, status=status.HTTP_200_OK)
        except (FacturacionQrError, QrPagoError) as exc:
            return Response(exc.detail, status=exc.status_code)
