from django.db.models import F
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaPermission,
)
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.models import NominaEncabezado
from ewoa.nomina.serializers.liquidacion import (
    CrearBorradorSerializer,
    LiquidarEmpleadoSerializer,
    NominaDetalleSerializer,
    NominaEncabezadoDisplaySerializer,
    NominaEncabezadoProcesoSerializer,
    NominaEncabezadoSerializer,
    PreviewEmpleadosSerializer,
)
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.utils.permissions import get_dynamic_permissions


class LiquidacionViewSet(CustomModelViewSet):
    serializer_class = NominaEncabezadoSerializer
    display_serializer_class = NominaEncabezadoDisplaySerializer
    queryset = NominaEncabezado.objects.select_related(
        "tipo_nomina"
    ).prefetch_related(
        "detalles__empleado__tipo_identificacion",
        "detalles__conceptos_calculados",
    )
    permission_classes = [DjangoModelPermissions]
    pagination_class = CustomPageNumberPagination
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        queryset = super().get_queryset()
        request = getattr(self, "request", None)
        orden = request.query_params.get("orden") if request else None
        if self.action == "list" and orden == "fecha_pago":
            return queryset.order_by(
                F("fecha_pago").desc(nulls_last=True),
                "-fecha_fin",
                "-id",
            )
        return queryset

    def get_permissions(self):
        if self.action == "devolver_borrador":
            return [
                PlanActivoPermission(),
                RequireModuloNominaPermission(),
                get_dynamic_permissions(["nomina.reabrir"], methods=["POST"])(),
            ]
        if self.action in (
            "create",
            "preview",
            "liquidar_empleado",
            "liquidar_lote",
            "liquidar_pendientes",
            "liquidar_siguiente",
            "reliquidar_detalle",
        ):
            return [
                PlanActivoPermission(),
                RequireModuloNominaPermission(),
                get_dynamic_permissions(["nomina.liquidar"], methods=["POST"])(),
            ]
        return super().get_permissions()

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        return Response(NominaEncabezadoProcesoSerializer(instance).data)

    def create(self, request, *args, **kwargs):
        serializer = CrearBorradorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        encabezado = LiquidacionService.crear_borrador(
            request.user,
            tipo_nomina_id=data["tipo_nomina_id"],
            anio=data["anio"],
            mes=data["mes"],
            quincena=data.get("quincena"),
            nombre=data.get("nombre") or None,
            fecha_pago=data.get("fecha_pago"),
            descripcion=data.get("descripcion"),
        )
        encabezado = self.get_queryset().get(pk=encabezado.pk)
        return Response(
            NominaEncabezadoProcesoSerializer(encabezado).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["post"],
        url_path="preview",
    )
    def preview(self, request):
        serializer = PreviewEmpleadosSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        resultado = LiquidacionService.previsualizar_empleados(
            request.user,
            tipo_nomina_id=data["tipo_nomina_id"],
            anio=data["anio"],
            mes=data["mes"],
            quincena=data.get("quincena"),
            encabezado_id=data.get("encabezado_id"),
        )
        return Response(resultado, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["post"],
        url_path="empleado",
    )
    def liquidar_empleado(self, request):
        serializer = LiquidarEmpleadoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        detalle = LiquidacionService.liquidar_empleado(
            request.user,
            empleado_id=data["empleado_id"],
            fecha_inicio=data["fecha_inicio"],
            fecha_fin=data["fecha_fin"],
            tipo_nomina_id=data.get("tipo_nomina_id"),
        )
        detalle = (
            detalle.__class__.objects.select_related("empleado", "encabezado")
            .prefetch_related("conceptos_calculados")
            .get(pk=detalle.pk)
        )
        return Response(
            NominaDetalleSerializer(detalle).data, status=status.HTTP_200_OK
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="borrador",
    )
    def devolver_borrador(self, request, pk=None):
        encabezado = LiquidacionService.devolver_borrador(request.user, int(pk))
        return Response(self.get_serializer(encabezado).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="liquidar",
    )
    def liquidar_lote(self, request, pk=None):
        encabezado = LiquidacionService.liquidar_lote(request.user, int(pk))
        encabezado = self.get_queryset().get(pk=encabezado.pk)
        return Response(NominaEncabezadoProcesoSerializer(encabezado).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="liquidar-pendientes",
    )
    def liquidar_pendientes(self, request, pk=None):
        encabezado = LiquidacionService.liquidar_pendientes(request.user, int(pk))
        encabezado = self.get_queryset().get(pk=encabezado.pk)
        return Response(NominaEncabezadoProcesoSerializer(encabezado).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="liquidar-siguiente",
    )
    def liquidar_siguiente(self, request, pk=None):
        payload = request.data if isinstance(request.data, dict) else {}
        reintentar = bool(payload.get("reintentar_errores"))
        resultado = LiquidacionService.liquidar_siguiente(
            request.user,
            int(pk),
            reintentar_errores=reintentar,
        )
        encabezado = self.get_queryset().get(pk=resultado.encabezado.pk)
        data = dict(NominaEncabezadoProcesoSerializer(encabezado).data)
        data["progreso"] = {
            "hecho": resultado.hecho,
            "total": resultado.total,
            "empleado_nombre": resultado.empleado_nombre,
        }
        return Response(data)

    @action(
        detail=True,
        methods=["post"],
        url_path=r"detalles/(?P<detalle_id>[^/.]+)/reliquidar",
    )
    def reliquidar_detalle(self, request, pk=None, detalle_id=None):
        detalle = LiquidacionService.reliquidar_detalle(
            request.user, int(pk), int(detalle_id)
        )
        detalle = (
            detalle.__class__.objects.select_related("empleado", "encabezado")
            .prefetch_related("conceptos_calculados")
            .get(pk=detalle.pk)
        )
        data = dict(NominaDetalleSerializer(detalle).data)
        aviso = getattr(detalle, "pila_aviso", "") or ""
        if aviso:
            data["pila_aviso"] = aviso
        return Response(data)

    def handle_exception(self, exc):
        if isinstance(exc, NominaError):
            return Response(exc.detail, status=exc.status_code)
        return super().handle_exception(exc)
