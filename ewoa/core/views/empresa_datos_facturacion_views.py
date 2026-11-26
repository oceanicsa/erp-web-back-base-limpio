"""
Proxy datos facturación electrónica → admin-back.
"""

import requests
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.errors.admin_api import (
    AdminApiConfigurationError,
    AdminApiInvalidJsonError,
)
from ewoa.core.services.admin_api_client import (
    consultar_dian_datos_facturacion,
    get_datos_facturacion_estado,
    patch_datos_facturacion,
)
from ewoa.core.utils.empresa_usuario import empresa_id_desde_request

MSG_SIN_EMPRESA = "El usuario no tiene empresa asociada."
MSG_SERVICIO = "Servicio de facturación no disponible."
MSG_SIN_PERMISO = (
    "Solo un administrador o un usuario con permiso para editar "
    "los datos de la empresa puede modificar la facturación del plan."
)
PERMISO_EDITAR_EMPRESA = "core.change_suscriptorempresa"


def usuario_puede_editar_datos_facturacion(user) -> bool:
    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        return True
    return user.has_perm(PERMISO_EDITAR_EMPRESA)


class EmpresaDatosFacturacionEstadoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        empresa_id = empresa_id_desde_request(request)
        if empresa_id is None:
            return Response({"detail": MSG_SIN_EMPRESA}, status=400)
        try:
            data = get_datos_facturacion_estado(empresa_id)
        except AdminApiConfigurationError:
            return Response({"detail": MSG_SERVICIO}, status=503)
        except requests.RequestException:
            return Response({"detail": MSG_SERVICIO}, status=503)
        return Response(data, status=200)


class EmpresaDatosFacturacionView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        empresa_id = empresa_id_desde_request(request)
        if empresa_id is None:
            return Response({"detail": MSG_SIN_EMPRESA}, status=400)
        try:
            data = get_datos_facturacion_estado(empresa_id)
        except AdminApiConfigurationError:
            return Response({"detail": MSG_SERVICIO}, status=503)
        except requests.RequestException:
            return Response({"detail": MSG_SERVICIO}, status=503)
        return Response(data, status=200)

    def patch(self, request):
        if not usuario_puede_editar_datos_facturacion(request.user):
            return Response({"detail": MSG_SIN_PERMISO}, status=403)
        empresa_id = empresa_id_desde_request(request)
        if empresa_id is None:
            return Response({"detail": MSG_SIN_EMPRESA}, status=400)
        error_response = None
        data = None
        try:
            data = patch_datos_facturacion(empresa_id, request.data)
        except AdminApiConfigurationError:
            error_response = Response({"detail": MSG_SERVICIO}, status=503)
        except AdminApiInvalidJsonError:
            error_response = Response({"detail": "Respuesta inválida."}, status=502)
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 400:
                try:
                    error_response = Response(exc.response.json(), status=400)
                except ValueError:
                    error_response = Response({"detail": MSG_SERVICIO}, status=502)
            else:
                error_response = Response({"detail": MSG_SERVICIO}, status=502)
        except requests.RequestException:
            error_response = Response({"detail": MSG_SERVICIO}, status=503)
        if error_response is not None:
            return error_response
        return Response(data, status=200)


class EmpresaDatosFacturacionConsultarDianView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not usuario_puede_editar_datos_facturacion(request.user):
            return Response({"detail": MSG_SIN_PERMISO}, status=403)
        empresa_id = empresa_id_desde_request(request)
        if empresa_id is None:
            return Response({"detail": MSG_SIN_EMPRESA}, status=400)
        try:
            data = consultar_dian_datos_facturacion(empresa_id, request.data)
        except AdminApiConfigurationError:
            return Response({"detail": MSG_SERVICIO}, status=503)
        except requests.HTTPError as exc:
            if exc.response is not None:
                try:
                    return Response(
                        exc.response.json(), status=exc.response.status_code
                    )
                except ValueError:
                    pass
            return Response({"detail": MSG_SERVICIO}, status=502)
        except requests.RequestException:
            return Response({"detail": MSG_SERVICIO}, status=503)
        return Response(data, status=200)
