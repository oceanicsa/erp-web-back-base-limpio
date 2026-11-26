from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaPermission,
)
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.models import SueldoEmpleado
from ewoa.nomina.serializers.sueldo import (
    AumentoMasivoSerializer,
    SueldoEmpleadoSerializer,
)
from ewoa.nomina.services.sueldo_empleado_service import (
    AumentoMasivoService,
    SueldoEmpleadoService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class SueldoEmpleadoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = SueldoEmpleadoSerializer
    queryset = SueldoEmpleado.objects.select_related(
        "contrato", "contrato__empleado"
    ).all()
    permission_classes = [
        PlanActivoPermission,
        RequireModuloNominaPermission,
        DjangoModelPermissions,
    ]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["contrato__numero_contrato", "contrato__empleado__identificacion"]
    filterset_fields = ["contrato", "fecha"]
    service_class = SueldoEmpleadoService

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = SueldoEmpleadoService.crear(request.user, serializer.validated_data)
        out = self.get_serializer(instance)
        return Response(out.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.get("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        sueldo = SueldoEmpleadoService.actualizar(
            request.user, instance.pk, serializer.validated_data
        )
        return Response(self.get_serializer(sueldo).data)

    def destroy(self, request, *args, **kwargs):
        SueldoEmpleadoService.eliminar(request.user, int(kwargs["pk"]))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(
        detail=False,
        methods=["post"],
        url_path="aumento-masivo",
        permission_classes=[
            get_dynamic_permissions(
                [
                    "nomina.add_sueldoempleado",
                    "nomina.change_contratoempleado",
                ],
                methods=["POST"],
            )
        ],
    )
    def aumento_masivo(self, request):
        serializer = AumentoMasivoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        resultado = AumentoMasivoService.aplicar(
            request.user,
            contrato_ids=data["contrato_ids"],
            porcentaje=data.get("porcentaje"),
            monto=data.get("monto"),
            fecha=data.get("fecha"),
        )
        return Response({"data": resultado}, status=status.HTTP_200_OK)

    def handle_exception(self, exc):
        if isinstance(exc, NominaError):
            return Response(exc.detail, status=exc.status_code)
        return super().handle_exception(exc)
