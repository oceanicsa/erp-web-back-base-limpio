"""Vista configuración funcional contabilidad."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_configuracion_contabilidad import (
    ConfiguracionContabilidadDatosInvalidosError,
    ConfiguracionContabilidadPermissionError,
)
from ewoa.contabilidad.services.configuracion_contabilidad_service import (
    ConfiguracionContabilidadService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class ConfiguracionContabilidadFirmasView(APIView):
    """GET/POST firmas de informes contables."""

    permission_classes = [
        get_dynamic_permissions(["contabilidad.view_plandecuentas"], methods=["GET"]),
        get_dynamic_permissions(
            ["contabilidad.change_plandecuentas"], methods=["POST"]
        ),
    ]

    def get(self, request):
        try:
            result = ConfiguracionContabilidadService.obtener_firmas(request.user)
            return Response(result, status=status.HTTP_200_OK)
        except ConfiguracionContabilidadPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)

    def post(self, request):
        try:
            result = ConfiguracionContabilidadService.registrar_firmas(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            ConfiguracionContabilidadPermissionError,
            ConfiguracionContabilidadDatosInvalidosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)


class ConfiguracionContabilidadFirmasImagenView(APIView):
    """POST/DELETE para subir o eliminar la imagen de firma digitalizada."""

    permission_classes = [
        get_dynamic_permissions(
            ["contabilidad.change_plandecuentas"], methods=["POST", "DELETE"]
        ),
    ]

    def post(self, request):
        slug = (request.data.get("slug") or "").strip()
        imagen = request.FILES.get("imagen")
        try:
            result = ConfiguracionContabilidadService.subir_firma_imagen(
                request.user, slug, imagen
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            ConfiguracionContabilidadPermissionError,
            ConfiguracionContabilidadDatosInvalidosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)

    def delete(self, request):
        slug = (
            request.query_params.get("slug") or request.data.get("slug") or ""
        ).strip()
        try:
            result = ConfiguracionContabilidadService.eliminar_firma_imagen(
                request.user, slug
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            ConfiguracionContabilidadPermissionError,
            ConfiguracionContabilidadDatosInvalidosError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
