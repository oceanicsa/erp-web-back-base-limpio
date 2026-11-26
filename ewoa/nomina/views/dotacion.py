from rest_framework import status
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.serializers.dotacion import DotacionSerializer, DotacionWriteSerializer
from ewoa.nomina.services.dotacion_service import DotacionService
from ewoa.nomina.services.listado_export import empleado_filtrado, listado_dotacion
from ewoa.nomina.views.exportar_listado import ExportarListadoMixin
from ewoa.nomina.views.permisos import entero, permisos_liquidar


class DotacionViewSet(ExportarListadoMixin, ViewSet):
    def get_permissions(self):
        return permisos_liquidar()

    def list(self, request):
        empleado_id = entero(request.query_params.get("empleado"), "empleado")
        entregas = DotacionService.listar(empleado_id)
        return Response(DotacionSerializer(entregas, many=True).data)

    def columnas_y_filas(self, request):
        return listado_dotacion(empleado_filtrado(request))

    def create(self, request):
        serializer = DotacionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            entrega = DotacionService.crear(
                empleado_id=data["empleado"],
                fecha=data["fecha"],
                descripcion=data["descripcion"],
                valor=data["valor"],
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(
            DotacionSerializer(entrega).data, status=status.HTTP_201_CREATED
        )

    def partial_update(self, request, pk=None):
        entrega_id = entero(pk, "id", obligatorio=True)
        serializer = DotacionWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            entrega = DotacionService.actualizar(
                entrega_id, serializer.validated_data
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(DotacionSerializer(entrega).data)

    def destroy(self, request, pk=None):
        entrega_id = entero(pk, "id", obligatorio=True)
        try:
            DotacionService.desactivar(entrega_id)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(status=status.HTTP_204_NO_CONTENT)
