"""API — generación Excel información exógena DIAN."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_exogena_generar import (
    ExogenaGenerarCuantiaMinimaInvalidaError,
    ExogenaGenerarDatoRequeridoError,
)
from ewoa.contabilidad.serializers.dian_exogena_generar import (
    DianExogenaGenerarFormatoSerializer,
    DianExogenaGenerarTodosSerializer,
)
from ewoa.contabilidad.services.dian_exogena_generar_service import (
    DianExogenaGenerarService,
)
from ewoa.utils.permissions import get_dynamic_permissions


def _validar_serializer_generar(serializer) -> Response | None:
    if serializer.is_valid():
        return None
    if "cuantia_minina_uvts" in serializer.errors:
        return Response(
            ExogenaGenerarCuantiaMinimaInvalidaError().detail,
            status=status.HTTP_400_BAD_REQUEST,
        )
    first_field = next(iter(serializer.errors))
    return Response(
        ExogenaGenerarDatoRequeridoError(first_field).detail,
        status=status.HTTP_400_BAD_REQUEST,
    )


class DianExogenaGenerarFormatoView(APIView):
    """POST generar-formato — devuelve Excel .xls de un formato."""

    permission_classes = [
        get_dynamic_permissions(
            ["contabilidad.dianexogenaformato_generate"],
            methods=["POST"],
        )
    ]

    def post(self, request):
        serializer = DianExogenaGenerarFormatoSerializer(data=request.data)
        error_response = _validar_serializer_generar(serializer)
        if error_response is not None:
            return error_response
        try:
            return DianExogenaGenerarService.generar_formato(
                request.user,
                serializer.validated_data,
                request=request,
            )
        except ContabilidadError as error:
            return Response(error.detail, status=error.status_code)


class DianExogenaGenerarTodosView(APIView):
    """POST generar-todos — devuelve un Excel .xls con todas las hojas generadas."""

    permission_classes = [
        get_dynamic_permissions(
            ["contabilidad.dianexogenaformato_generate"],
            methods=["POST"],
        )
    ]

    def post(self, request):
        serializer = DianExogenaGenerarTodosSerializer(data=request.data)
        error_response = _validar_serializer_generar(serializer)
        if error_response is not None:
            return error_response
        try:
            return DianExogenaGenerarService.generar_todos(
                request.user,
                serializer.validated_data,
                request=request,
            )
        except ContabilidadError as error:
            return Response(error.detail, status=error.status_code)
