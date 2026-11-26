from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
)
from ewoa.pos.models.kds import EstadoPreparacionChoices
from ewoa.pos.serializers.documento_comanda import (
    DocumentoComandaPrepararItemSerializer,
    DocumentoComandaPrepararTodosItemsSerializer,
)
from ewoa.pos.services.kds_preparar_item_services import KdsPrepararItemService
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoComandaPrepararItemView(APIView):
    """
    POST /api/pos/documento/{id}/comanda/preparar-item
    Marca una línea como lista o la devuelve a pendiente (``estado_preparacion``).
    """

    permission_classes = [
        get_dynamic_permissions(
            [
                "inventory.view_documento",
                "pos.change_poskdsiteminfo",
            ],
            methods=["POST"],
        )
    ]

    def post(self, request, pk, *args, **kwargs):
        try:
            ser = DocumentoComandaPrepararItemSerializer(data=request.data)
            if not ser.is_valid():
                return Response(ser.errors, status=status.HTTP_400_BAD_REQUEST)
            documento_item_id = ser.validated_data["documento_item_id"]
            estado_prep = ser.validated_data["estado_preparacion"]

            result = KdsPrepararItemService.actualizar_estado_preparacion(
                request.user, int(pk), documento_item_id, estado_prep
            )
            msg = (
                "Producto marcado como pendiente"
                if estado_prep == EstadoPreparacionChoices.PENDIENTE
                else "Producto marcado como preparado"
            )
            return Response(
                {
                    "message": msg,
                    "data": result,
                },
                status=status.HTTP_200_OK,
            )
        except ValidationError as e:
            return Response(e.detail, status=status.HTTP_400_BAD_REQUEST)
        except (DocumentoComandaPermissionError, DocumentoComandaNotFoundError) as e:
            return Response(e.detail, status=e.status_code)


class DocumentoComandaPrepararTodosItemsView(APIView):
    """
    POST /api/pos/documento/{id}/comanda/preparar-todos-items
    Marca todas las líneas KDS pendientes del documento como listas en una sola
    operación (opcionalmente filtradas por sección KDS).
    """

    permission_classes = [
        get_dynamic_permissions(
            [
                "inventory.view_documento",
                "pos.change_poskdsiteminfo",
            ],
            methods=["POST"],
        )
    ]

    def post(self, request, pk, *args, **kwargs):
        try:
            ser = DocumentoComandaPrepararTodosItemsSerializer(data=request.data)
            if not ser.is_valid():
                return Response(ser.errors, status=status.HTTP_400_BAD_REQUEST)

            result = KdsPrepararItemService.marcar_todos_preparados(
                request.user,
                int(pk),
                kds_seccion_id=ser.validated_data.get("kds_seccion_id"),
            )
            actualizados = result["items_actualizados"]
            msg = (
                "No había líneas pendientes por marcar"
                if actualizados == 0
                else f"{actualizados} línea(s) marcada(s) como listas"
            )
            return Response(
                {
                    "message": msg,
                    "data": result,
                },
                status=status.HTTP_200_OK,
            )
        except ValidationError as e:
            return Response(e.detail, status=status.HTTP_400_BAD_REQUEST)
        except (DocumentoComandaPermissionError, DocumentoComandaNotFoundError) as e:
            return Response(e.detail, status=e.status_code)
