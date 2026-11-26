"""Proxy moneda/facturación empresa → erp-web-admin-back (HU-03..HU-06).

GET/PATCH /api/empresa/cobro-moneda/
"""

import requests
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.core.errors.admin_api import (
    AdminApiConfigurationError,
    AdminApiInvalidJsonError,
)
from ewoa.core.serializers.empresa_cobro_moneda_serializers import (
    EmpresaCobroMonedaPatchSerializer,
    payload_admin_desde_patch,
)
from ewoa.core.services.admin_api_client import (
    get_empresa_cobro_moneda_config,
    patch_empresa_cobro_moneda_config,
)
from ewoa.core.utils.empresa_usuario import empresa_id_desde_request

MSG_SERVICIO_NO_DISPONIBLE = "Servicio de facturación no disponible."
MSG_RESPUESTA_INVALIDA = "Respuesta inválida del servicio de facturación."
MSG_SIN_EMPRESA = "El usuario no tiene empresa asociada."
MSG_GET_FALLA = "No se pudo obtener la configuración de facturación."
MSG_PATCH_FALLA = "No se pudo guardar la configuración de facturación."
MSG_CONEXION = "No se pudo conectar con el servicio de facturación."

_ADMIN_BUSINESS_HTTP_CODES = frozenset({400, 409, 422})


def _response_http_error_admin(exc: requests.HTTPError) -> Response | None:
    response = exc.response
    if response is None:
        return None
    if response.status_code not in _ADMIN_BUSINESS_HTTP_CODES:
        return None
    try:
        body = response.json()
    except ValueError:
        body = {"detail": "Error de validación."}
    return Response(body, status=response.status_code)


class EmpresaCobroMonedaView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        empresa_id = empresa_id_desde_request(request)
        if empresa_id is None:
            return Response(
                {"detail": MSG_SIN_EMPRESA},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data = get_empresa_cobro_moneda_config(empresa_id)
        except AdminApiConfigurationError:
            return Response(
                {"detail": MSG_SERVICIO_NO_DISPONIBLE},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AdminApiInvalidJsonError:
            return Response(
                {"detail": MSG_RESPUESTA_INVALIDA},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except requests.HTTPError:
            return Response(
                {"detail": MSG_GET_FALLA},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except requests.RequestException:
            return Response(
                {"detail": MSG_CONEXION},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if data is None:
            return Response(
                {"detail": "Empresa no encontrada."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(data, status=status.HTTP_200_OK)

    def patch(self, request):
        empresa_id = empresa_id_desde_request(request)
        if empresa_id is None:
            return Response(
                {"detail": MSG_SIN_EMPRESA},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = EmpresaCobroMonedaPatchSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        payload = payload_admin_desde_patch(serializer)
        if not payload:
            return Response(
                {"detail": "Se requiere un cuerpo JSON con la configuración."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data = patch_empresa_cobro_moneda_config(empresa_id, payload)
        except AdminApiConfigurationError:
            return Response(
                {"detail": MSG_SERVICIO_NO_DISPONIBLE},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except AdminApiInvalidJsonError:
            return Response(
                {"detail": MSG_RESPUESTA_INVALIDA},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except requests.HTTPError as exc:
            business = _response_http_error_admin(exc)
            if business is not None:
                return business
            return Response(
                {"detail": MSG_PATCH_FALLA},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except requests.RequestException:
            return Response(
                {"detail": MSG_CONEXION},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(data, status=status.HTTP_200_OK)
