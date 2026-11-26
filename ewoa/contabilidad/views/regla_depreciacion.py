"""API — consulta de tipos de activo (reglas depreciación), solo lectura.

Mantiene la ruta histórica ``/api/contabilidad/tipo-activo-fijo/`` y expone
también ``/api/contabilidad/regla-depreciacion-activo-fijo/`` (mismo ViewSet).
"""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.contabilidad.errors.errores_regla_depreciacion import (
    ReglaDepreciacionNoEncontradaError,
    ReglaDepreciacionPermissionError,
)
from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.services.regla_depreciacion_service import (
    ReglaDepreciacionActivoFijoService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.utils.permissions import get_dynamic_permissions


def _parse_solo_activos(raw: str | None) -> bool:
    if raw is None:
        return True
    return str(raw).strip().lower() in ("1", "true", "t", "yes", "si", "sí")


class ReglaDepreciacionActivoFijoViewSet(GenericViewSet):
    """
    Catálogo de tipos de activo = reglas de depreciación (réplica admin).

    - GET list: por defecto solo ``activo=true``; ``?activo=false`` incluye inactivos.
    - GET retrieve: incluye inactivos (histórico).
    - GET exportar / imprimir: Excel y PDF.
    - Sin create/update/destroy (el alta/edición es en admin SaaS).
    """

    queryset = ReglaDepreciacionActivoFijo.objects.all()
    permission_classes = [DjangoModelPermissions]
    http_method_names = ["get", "head", "options"]

    def list(self, request, *args, **kwargs):
        try:
            solo_activos = _parse_solo_activos(request.query_params.get("activo"))
            resultado = ReglaDepreciacionActivoFijoService.listar(
                request.user,
                solo_activos=solo_activos,
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except ReglaDepreciacionPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = ReglaDepreciacionActivoFijoService.obtener_por_id(
                request.user,
                int(kwargs["pk"]),
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            ReglaDepreciacionPermissionError,
            ReglaDepreciacionNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.regladepreciacionactivofijo_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        ReglaDepreciacionActivoFijoService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            ReglaDepreciacionActivoFijo,
            order_by="descripcion",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.regladepreciacionactivofijo_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        ReglaDepreciacionActivoFijoService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            ReglaDepreciacionActivoFijo,
            order_by="descripcion",
            tipo_export="pdf",
        )


# Alias histórico HU-AF-01
TipoActivoFijoViewSet = ReglaDepreciacionActivoFijoViewSet
