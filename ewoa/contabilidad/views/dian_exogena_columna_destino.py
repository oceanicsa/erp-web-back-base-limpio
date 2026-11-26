"""API — columnas destino exógena (tenant, solo lectura)."""

from rest_framework import status
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_exogena_columna_destino import (
    ExogenaColumnaDestinoPermissionError,
)
from ewoa.contabilidad.models.dian_exogena import DianExogenaColumnaDestino
from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
    DianExogenaColumnaDestinoService,
)


class DianExogenaColumnaDestinoListView(APIView):
    permission_classes = [DjangoModelPermissions]
    queryset = DianExogenaColumnaDestino.objects.all()

    def get(self, request):
        formato_id = request.query_params.get("formato_id")
        codigo_formato = request.query_params.get("formato")
        if not request.user.has_perm("contabilidad.view_dianexogenacolumnadestino"):
            error = ExogenaColumnaDestinoPermissionError()
            return Response(error.detail, status=error.status_code)

        data = DianExogenaColumnaDestinoService.listar_por_formato(
            formato_id=int(formato_id) if formato_id else None,
            codigo_formato=int(codigo_formato) if codigo_formato else None,
        )
        return Response(
            {"message": "Columnas destino exógena", "data": data},
            status=status.HTTP_200_OK,
        )
