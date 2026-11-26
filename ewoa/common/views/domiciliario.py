from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_domiciliario import (
    DomiciliarioAlreadyExistsError,
    DomiciliarioCreateError,
    DomiciliarioDeleteError,
    DomiciliarioInUseError,
    DomiciliarioNotFoundError,
    DomiciliarioPermissionError,
    DomiciliarioRequiredFieldError,
    DomiciliarioUpdateError,
    DomiciliarioValidationError,
)
from ewoa.common.models.domiciliario import Domiciliario
from ewoa.common.serializers.domiciliario import (
    DomiciliarioDisplaySerializer,
    DomiciliarioSerializer,
)
from ewoa.common.services.domiciliario_services import DomiciliarioService
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.viewsets import CustomModelViewSet


class DomiciliarioViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = DomiciliarioSerializer
    queryset = Domiciliario.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["nombre", "identificacion", "telefono"]
    search_date_fields = ["created_at"]
    service_class = DomiciliarioService
    display_serializer_class = DomiciliarioDisplaySerializer

    @staticmethod
    def _query_param_truthy(value) -> bool:
        if value is None:
            return False
        return str(value).lower() in ("1", "true", "t", "yes", "y")

    def get_queryset(self):
        qs = super().get_queryset()
        request = getattr(self, "request", None)
        ordering_param = (
            request.query_params.get("ordering") if request is not None else None
        )
        if not ordering_param:
            qs = qs.order_by("nombre")
        if self.action in (
            "search",
            "search_display_name",
            "listar_display_name",
            "all_display_name",
        ):
            params = getattr(self.request, "query_params", {})
            activo_raw = params.get("activo")
            if activo_raw is not None:
                qs = qs.filter(activo=self._query_param_truthy(activo_raw))
            elif not self._query_param_truthy(params.get("include_inactivos")):
                qs = qs.filter(activo=True)
        return qs

    def create(self, request, *args, **kwargs):
        try:
            serializer = DomiciliarioSerializer(data=request.data)
            result = DomiciliarioService.create_domiciliario(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            DomiciliarioPermissionError,
            DomiciliarioRequiredFieldError,
            DomiciliarioAlreadyExistsError,
            DomiciliarioValidationError,
            DomiciliarioCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        try:
            partial = kwargs.pop("partial", False)
            instance = self.get_object()
            serializer = DomiciliarioSerializer(
                instance, data=request.data, partial=partial
            )
            result = DomiciliarioService.update_domiciliario(request.user, serializer)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DomiciliarioPermissionError,
            DomiciliarioNotFoundError,
            DomiciliarioAlreadyExistsError,
            DomiciliarioValidationError,
            DomiciliarioUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        try:
            pk = kwargs.get("pk")
            try:
                pk_int = int(pk)
            except (TypeError, ValueError) as exc:
                raise DomiciliarioNotFoundError(domiciliario_id=pk) from exc
            result = DomiciliarioService.delete_domiciliario(request.user, pk_int)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DomiciliarioPermissionError,
            DomiciliarioNotFoundError,
            DomiciliarioInUseError,
            DomiciliarioDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)
