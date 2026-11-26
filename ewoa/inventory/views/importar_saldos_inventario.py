"""
API: importación de saldos iniciales de inventario (SINV).
"""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.core.models.mixins import serializar_titulos_campos_importar
from ewoa.inventory.constants.importar_saldos_inventario_constants import (
    MODO_PRIMERA_CARGA,
)
from ewoa.inventory.services.importar_saldos_inventario_campos import (
    obtener_campos_plantilla_saldos_inventario,
)
from ewoa.inventory.services.importar_saldos_inventario_service import (
    ImportarSaldosInventarioError,
    ImportarSaldosInventarioService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class ImportarSaldosInventarioViewSet(GenericViewSet):
    """
    Plantilla, contexto e importación síncrona de saldos por bodega.
    """

    parser_classes = [MultiPartParser, FormParser]

    @action(
        detail=False,
        methods=["get"],
        url_path="campos-importar",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def campos_importar(self, request):
        campos = obtener_campos_plantilla_saldos_inventario()
        return Response({"fields": serializar_titulos_campos_importar(campos)})

    @action(
        detail=False,
        methods=["get"],
        url_path="contexto-bodega",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def contexto_bodega(self, request):
        bodega_id = request.query_params.get("bodega_id")
        if not bodega_id:
            return Response(
                {"message": "Falta bodega_id"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data = ImportarSaldosInventarioService.contexto_bodega(
                request.user, bodega_id
            )
        except ImportarSaldosInventarioError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response({"data": data})

    @action(
        detail=False,
        methods=["get"],
        url_path="plantilla-excel",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def plantilla_excel(self, request):
        bodega_id = request.query_params.get("bodega_id")
        if not bodega_id:
            return Response(
                {"message": "Falta bodega_id"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            response = ImportarSaldosInventarioService.plantilla_excel(
                request.user, bodega_id
            )
        except ImportarSaldosInventarioError as exc:
            return Response(exc.detail, status=exc.status_code)
        return response

    def _archivo_desde_request(self, request):
        return request.FILES.get("archivo") or request.FILES.get("file")

    @action(
        detail=False,
        methods=["post"],
        url_path="importar",
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
    )
    def importar(self, request):
        try:
            archivo = self._archivo_desde_request(request)
            bodega_id = request.data.get("bodega_id") or request.data.get("bodega")
            fecha_corte = request.data.get("fecha_corte")
            modo = request.data.get("modo") or MODO_PRIMERA_CARGA
            if not archivo:
                raise ImportarSaldosInventarioError(
                    message="Falta el archivo Excel.",
                    solution="Adjunte un archivo .xlsx generado desde la plantilla.",
                )
            resultado = ImportarSaldosInventarioService.procesar_archivo(
                request.user,
                bodega_id=bodega_id,
                fecha_corte_raw=fecha_corte,
                modo=modo,
                archivo=archivo,
            )
            return Response(
                {"message": "Importación completada", "data": resultado},
                status=status.HTTP_200_OK,
            )
        except ImportarSaldosInventarioError as exc:
            return Response(exc.detail, status=exc.status_code)
