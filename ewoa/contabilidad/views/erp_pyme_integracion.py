"""
Vistas API integración ERP Pyme.
"""

from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_erp_pyme_integracion import (
    ErpPymeEnvioNoEncontradoError,
    ErpPymeIntegracionDatosInvalidosError,
    ErpPymeIntegracionPermissionError,
)
from ewoa.contabilidad.serializers.erp_pyme_envio_masivo import (
    ErpPymeEnvioMasivoEjecutarSerializer,
    ErpPymeEnvioMasivoFiltrosSerializer,
)
from ewoa.contabilidad.services.erp_pyme_envio_historial_service import (
    ErpPymeEnvioHistorialService,
)
from ewoa.contabilidad.services.erp_pyme_envio_masivo_service import (
    ErpPymeEnvioMasivoService,
    FiltrosErpPymeEnvioMasivo,
)
from ewoa.contabilidad.services.erp_pyme_envio_service import ErpPymeEnvioService
from ewoa.contabilidad.services.erp_pyme_integracion_config_service import (
    ErpPymeIntegracionConfigService,
)


class ErpPymeIntegracionLecturaPermission(BasePermission):
    """
    Config general o plan de cuentas (sin exigir módulo contabilidad).
    """

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            raise AuthenticationFailed(
                {
                    "error": (
                        "Usuario no autenticado. "
                        "Se requiere un token de sesión válido."
                    ),
                    "code": "AUTHENTICATION_REQUIRED",
                    "status": 412,
                }
            )
        if not ErpPymeIntegracionConfigService.usuario_puede_ver(request.user):
            raise PermissionDenied(
                {
                    "error": "No tiene permiso para ver la integración ERP Pyme.",
                    "code": "PERMISSION_DENIED",
                    "status": 403,
                }
            )
        return True


class ErpPymeIntegracionEscrituraPermission(BasePermission):
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            raise AuthenticationFailed(
                {
                    "error": (
                        "Usuario no autenticado. "
                        "Se requiere un token de sesión válido."
                    ),
                    "code": "AUTHENTICATION_REQUIRED",
                    "status": 412,
                }
            )
        if not ErpPymeIntegracionConfigService.usuario_puede_modificar(request.user):
            raise PermissionDenied(
                {
                    "error": "No tiene permiso para modificar la integración ERP Pyme.",
                    "code": "PERMISSION_DENIED",
                    "status": 403,
                }
            )
        return True


class ErpPymeIntegracionConfigView(APIView):
    """
    GET/PATCH configuración integración ERP Pyme.
    """

    def get_permissions(self):
        if self.request.method == "PATCH":
            return [ErpPymeIntegracionEscrituraPermission()]
        return [ErpPymeIntegracionLecturaPermission()]

    def get(self, request):
        try:
            result = ErpPymeIntegracionConfigService.obtener_config(request.user)
            return Response(result, status=status.HTTP_200_OK)
        except ErpPymeIntegracionPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)

    def patch(self, request):
        try:
            result = ErpPymeIntegracionConfigService.guardar_config(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            ErpPymeIntegracionPermissionError,
            ErpPymeIntegracionDatosInvalidosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)


class ErpPymeEnvioHistorialView(APIView):
    """
    GET listado historial envíos ERP Pyme.
    """

    permission_classes = [ErpPymeIntegracionLecturaPermission]

    def get(self, request):
        try:
            result = ErpPymeEnvioHistorialService.listar(
                request.user, request.query_params
            )
            return Response(result, status=status.HTTP_200_OK)
        except ErpPymeIntegracionPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)


class ErpPymeEnvioDetalleView(APIView):
    permission_classes = [ErpPymeIntegracionLecturaPermission]

    def get(self, request, envio_id: int):
        try:
            result = ErpPymeEnvioHistorialService.obtener(request.user, envio_id)
            return Response(result, status=status.HTTP_200_OK)
        except (
            ErpPymeIntegracionPermissionError,
            ErpPymeEnvioNoEncontradoError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)


class ErpPymeEnvioReintentarView(APIView):
    permission_classes = [ErpPymeIntegracionEscrituraPermission]

    def post(self, request, envio_id: int):
        try:
            result = ErpPymeEnvioService.reintentar_envio(request.user, envio_id)
            return Response(
                {"message": "Reintento de envío ERP Pyme", "data": result},
                status=status.HTTP_200_OK,
            )
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)


class ErpPymeEnvioConsultarView(APIView):
    """
    POST consulta estado en pasarela Oceanic por UUID guardado.
    """

    permission_classes = [ErpPymeIntegracionLecturaPermission]

    def post(self, request, envio_id: int):
        try:
            result = ErpPymeEnvioService.consultar_estado_envio(request.user, envio_id)
            return Response(
                {"message": "Consulta estado ERP Pyme", "data": result},
                status=status.HTTP_200_OK,
            )
        except ContabilidadError as exc:
            return Response(exc.detail, status=exc.status_code)


class ErpPymeIntegracionGenerarIpcTokenView(APIView):
    """
    Genera o regenera el Bearer token IPC del webhook.
    """

    permission_classes = [ErpPymeIntegracionEscrituraPermission]

    def post(self, request):
        try:
            result = ErpPymeIntegracionConfigService.generar_ipc_token_config(
                request.user
            )
            return Response(result, status=status.HTTP_200_OK)
        except ErpPymeIntegracionPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)


class ErpPymeWebhookView(APIView):
    """
    Recibe notificación IPC webhook de pasarela ERP Pyme.
    """

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def post(self, request, webhook_token):
        from ewoa.contabilidad.models.erp_pyme_integracion_config import (
            ErpPymeIntegracionConfig,
        )
        from ewoa.contabilidad.services.erp_pyme_ipc_token_util import (
            validar_ipc_token_config,
        )

        config = ErpPymeIntegracionConfig.objects.order_by("-id").first()
        if (
            config is None
            or str(config.webhook_token).lower() != str(webhook_token).lower()
        ):
            return Response(
                {
                    "message": "Token de webhook no válido para esta empresa",
                    "errors": [{"code": "ERPPYME_WH_001", "field": "webhook_token"}],
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        valido, codigo = validar_ipc_token_config(
            config, request.META.get("HTTP_AUTHORIZATION")
        )
        if not valido:
            mensajes = {
                "ipc_token_no_configurado": (
                    "Token IPC no configurado para esta empresa"
                ),
                "authorization_requerido": (
                    "Se requiere Authorization Bearer con el token IPC"
                ),
                "ipc_token_invalido": "Token IPC no válido",
            }
            return Response(
                {
                    "message": mensajes.get(codigo, "No autorizado"),
                    "errors": [{"code": "ERPPYME_WH_002", "field": "authorization"}],
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        result = ErpPymeEnvioService.procesar_notificacion_webhook(request.data)
        http_status = (
            status.HTTP_200_OK
            if result.get("procesado")
            else status.HTTP_400_BAD_REQUEST
        )
        return Response(
            {"message": "Notificación ERP Pyme", "data": result},
            status=http_status,
        )


class ErpPymeEnvioMasivoResumenView(APIView):
    """
    POST resumen candidatos envío masivo (utilidad facturación).
    """

    permission_classes = [ErpPymeIntegracionLecturaPermission]

    def post(self, request):
        serializer = ErpPymeEnvioMasivoFiltrosSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            filtros = FiltrosErpPymeEnvioMasivo.from_dict(serializer.validated_data)
            data = ErpPymeEnvioMasivoService.resumen(request.user, filtros)
            return Response(
                {"message": "Resumen envío masivo ERP Pyme", "data": data},
                status=status.HTTP_200_OK,
            )
        except (
            ErpPymeIntegracionPermissionError,
            ErpPymeIntegracionDatosInvalidosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)


class ErpPymeEnvioMasivoEjecutarView(APIView):
    """
    POST ejecutar envío masivo a ERP Pyme.
    """

    permission_classes = [ErpPymeIntegracionEscrituraPermission]

    def post(self, request):
        serializer = ErpPymeEnvioMasivoEjecutarSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            validated = dict(serializer.validated_data)
            ids = tuple(validated.pop("documento_ids"))
            filtros = FiltrosErpPymeEnvioMasivo.from_dict(validated)
            data = ErpPymeEnvioMasivoService.ejecutar(
                request.user, filtros, documento_ids=ids
            )
            return Response(
                {"message": "Envío masivo ERP Pyme", "data": data},
                status=status.HTTP_200_OK,
            )
        except (
            ErpPymeIntegracionPermissionError,
            ErpPymeIntegracionDatosInvalidosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
