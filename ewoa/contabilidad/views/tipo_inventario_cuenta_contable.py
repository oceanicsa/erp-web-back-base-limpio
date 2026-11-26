"""API — tipos inventario / cuentas contables."""

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContableDatoRequeridoError,
    TipoInventarioCuentaContableDatosInvalidosError,
    TipoInventarioCuentaContableEnUsoError,
    TipoInventarioCuentaContableExistenteError,
    TipoInventarioCuentaContableNoEncontradaError,
    TipoInventarioCuentaContablePermissionError,
)
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
)
from ewoa.contabilidad.serializers.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContableSerializer,
)
from ewoa.contabilidad.services.tipo_inventario_cuenta_contable_service import (
    TipoInventarioCuentaContableService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.inventory.errors.errores_tarifa_inc import TarifaIncNotFoundError
from ewoa.inventory.errors.errores_tarifa_iva import TasaImpuestoNotFoundError
from ewoa.inventory.errors.errores_tipo_inventario import (
    TipoInventarioInactiveError,
    TipoInventarioNotFoundError,
)
from ewoa.utils.permissions import get_dynamic_permissions


class TipoInventarioCuentaContableViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = TipoInventarioCuentaContableSerializer
    service_class = TipoInventarioCuentaContableService
    permission_error_class = TipoInventarioCuentaContablePermissionError
    queryset = TipoInventarioCuentaContable.objects.all()
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def get_queryset(self):
        queryset = TipoInventarioCuentaContableService.queryset_listado()
        request = getattr(self, "request", None)
        if request is not None:
            tipo = request.query_params.get("tipo_inventario")
            if tipo not in (None, ""):
                try:
                    queryset = queryset.filter(tipo_inventario_id=int(tipo))
                except (TypeError, ValueError):
                    pass
            if request.query_params.get("ordering"):
                return queryset
        return queryset.order_by(
            "tipo_inventario__descripcion",
            "clase_documento",
        )

    def list(self, request, *args, **kwargs):
        try:
            TipoInventarioCuentaContableService.validar_permiso_ver(user=request.user)
        except TipoInventarioCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)

        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": "Listado de cuentas contables por tipo de inventario",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            registro = TipoInventarioCuentaContableService.obtener(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except TipoInventarioCuentaContablePermissionError as error:
            return Response(error.detail, status=error.status_code)
        except TipoInventarioCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": "Detalle de la configuración contable del tipo de inventario",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            registro = TipoInventarioCuentaContableService.adicionar(
                user=request.user,
                payload=request.data,
            )
        except (
            TipoInventarioCuentaContablePermissionError,
            TipoInventarioCuentaContableDatoRequeridoError,
            TipoInventarioCuentaContableExistenteError,
            TipoInventarioCuentaContableDatosInvalidosError,
            TipoInventarioNotFoundError,
            TipoInventarioInactiveError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
            TasaImpuestoNotFoundError,
            TarifaIncNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": ("La configuración contable se guardó correctamente"),
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            registro = TipoInventarioCuentaContableService.modificar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
                payload=request.data,
            )
        except TipoInventarioCuentaContableNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        except (
            TipoInventarioCuentaContablePermissionError,
            TipoInventarioCuentaContableExistenteError,
            TipoInventarioCuentaContableDatosInvalidosError,
            TipoInventarioCuentaContableDatoRequeridoError,
            TipoInventarioNotFoundError,
            TipoInventarioInactiveError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
            TasaImpuestoNotFoundError,
            TarifaIncNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(registro)
        return Response(
            {
                "message": ("La configuración contable se actualizó correctamente"),
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = TipoInventarioCuentaContableNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = self.get_serializer(registro).data
        try:
            TipoInventarioCuentaContableService.eliminar(
                user=request.user,
                registro=registro,
            )
        except (
            TipoInventarioCuentaContablePermissionError,
            TipoInventarioCuentaContableEnUsoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": ("La configuración contable se eliminó correctamente"),
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="clases-documento",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_tipoinventariocuentacontable"],
                methods=["GET"],
            )
        ],
    )
    def clases_documento(self, request):
        tipo_inventario_id = request.query_params.get("tipo_inventario")
        clasificacion = request.query_params.get("clasificacion")
        try:
            tipo_inventario_id = (
                int(tipo_inventario_id)
                if tipo_inventario_id not in (None, "")
                else None
            )
        except (TypeError, ValueError):
            tipo_inventario_id = None
        try:
            clasificacion = (
                int(clasificacion) if clasificacion not in (None, "") else None
            )
        except (TypeError, ValueError):
            clasificacion = None
        return Response(
            {
                "message": "Tipos de documento disponibles",
                "data": TipoInventarioCuentaContableService.listar_clases_documento(
                    tipo_inventario_id=tipo_inventario_id,
                    clasificacion=clasificacion,
                ),
                "regla_notas_tipo_inventario": (
                    TipoInventarioCuentaContableService.regla_notas_tipo_inventario()
                ),
                "regla_documento_soporte": (
                    TipoInventarioCuentaContableService.regla_documento_soporte()
                ),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.tipoinventariocuentacontable_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        TipoInventarioCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            TipoInventarioCuentaContable,
            order_by="tipo_inventario__descripcion",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.tipoinventariocuentacontable_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        TipoInventarioCuentaContableService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            TipoInventarioCuentaContable,
            order_by="tipo_inventario__descripcion",
            tipo_export="pdf",
        )


TipoInventarioCuentaContableViewSet.delete_all.url_path = "delete-all"
