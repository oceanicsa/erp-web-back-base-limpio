"""API — config ReteICA (default empresa + overrides gasto/tipo inventario)."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_config_rete_ica import (
    ConfigReteIcaDatoRequeridoError,
    ConfigReteIcaDatosInvalidosError,
    ConfigReteIcaExistenteError,
    ConfigReteIcaNoEncontradaError,
    ConfigReteIcaPermissionError,
)
from ewoa.contabilidad.models.config_rete_ica import ConfigReteIca
from ewoa.contabilidad.serializers.config_rete_ica import ConfigReteIcaSerializer
from ewoa.contabilidad.services.config_rete_ica_service import (
    ConfigReteIcaEmpresaService,
    ConfigReteIcaService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.inventory.errors.errores_gasto import GastoNotFoundError
from ewoa.utils.permissions import get_dynamic_permissions

_ERRORES = (
    ConfigReteIcaPermissionError,
    ConfigReteIcaDatoRequeridoError,
    ConfigReteIcaExistenteError,
    ConfigReteIcaDatosInvalidosError,
    ConfigReteIcaNoEncontradaError,
    GastoNotFoundError,
)


class ConfigReteIcaViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = ConfigReteIcaSerializer
    service_class = ConfigReteIcaService
    permission_error_class = ConfigReteIcaPermissionError
    queryset = ConfigReteIca.objects.all()
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def list(self, request, *args, **kwargs):
        try:
            data = ConfigReteIcaService.listar(
                user=request.user, params=request.query_params
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Listado de overrides ReteICA", "data": data},
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            data = ConfigReteIcaService.obtener(
                user=request.user, registro_id=int(kwargs["pk"])
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Detalle override ReteICA", "data": data},
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            data = ConfigReteIcaService.adicionar(
                user=request.user, payload=request.data
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Override ReteICA creado", "data": data},
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            data = ConfigReteIcaService.modificar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
                payload=request.data,
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Override ReteICA actualizado", "data": data},
            status=status.HTTP_200_OK,
        )

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            data = ConfigReteIcaService.eliminar(
                user=request.user, registro_id=int(kwargs["pk"])
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Override ReteICA eliminado", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get", "put", "patch"],
        url_path="empresa",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_configreteica"],
                methods=["GET"],
            ),
            get_dynamic_permissions(
                ["contabilidad.change_configreteicaempresa"],
                methods=["PUT", "PATCH"],
            ),
        ],
    )
    def empresa(self, request):
        """Default % ICA de la empresa (1% si nunca se configuró)."""
        if request.method == "GET":
            try:
                data = ConfigReteIcaEmpresaService.obtener(user=request.user)
            except _ERRORES as error:
                return Response(error.detail, status=error.status_code)
            return Response(
                {"message": "Configuración ReteICA de la empresa", "data": data},
                status=status.HTTP_200_OK,
            )

        try:
            data = ConfigReteIcaEmpresaService.guardar(
                user=request.user, payload=request.data
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Configuración ReteICA de la empresa actualizada",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="resolver",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_configreteica"],
                methods=["GET"],
            )
        ],
    )
    def resolver(self, request):
        """Diagnóstico: % que aplicaría el motor para una referencia."""
        tipo = request.query_params.get("tipo")
        referencia_raw = request.query_params.get("referencia_id")
        referencia_id = None
        if referencia_raw not in (None, ""):
            try:
                referencia_id = int(referencia_raw)
            except (TypeError, ValueError):
                error = ConfigReteIcaDatosInvalidosError(
                    message="referencia_id inválido.",
                    field="referencia_id",
                )
                return Response(error.detail, status=error.status_code)
        try:
            data = ConfigReteIcaService.resolver(
                user=request.user, tipo=tipo, referencia_id=referencia_id
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Resolución % ICA", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.configreteica_export"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        ConfigReteIcaService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request, ConfigReteIca, order_by="tipo", tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.configreteica_print"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        ConfigReteIcaService.validar_permiso_ver(request.user)
        return exportar_desde_request(request, ConfigReteIca, order_by="tipo")


ConfigReteIcaViewSet.delete_all.url_path = "delete-all"
