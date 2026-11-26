import logging

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.pos.errors.errores_seccion_bodega import (
    PosSeccionBodegaDatoInvalidoError,
    PosSeccionBodegaNotFoundError,
    PosSeccionBodegaPermissionError,
    PosSeccionBodegaRequiredFieldError,
)
from ewoa.pos.services.mesas_bodega_services import MesasBodegaService
from ewoa.utils.permissions import get_dynamic_permissions

logger = logging.getLogger(__name__)


class MesasBodegaView(ViewSet):
    """
    GET /api/pos/mesas-bodega/?bodega=<id>
    Retorna sección predeterminada + secciones y sus mesas.

    GET /api/pos/mesas-bodega/estado/?bodega=<id>
    Retorna estado de ocupación de las mesas (documentos abiertos).
    """

    permission_classes = [
        get_dynamic_permissions(
            ["pos.view_posseccionbodega", "pos.view_posseccionmesa"],
            methods=["GET", "POST"],
        ),
    ]

    def list(self, request, *args, **kwargs):
        bodega_id = request.query_params.get("bodega") or request.data.get("bodega")

        try:
            result = MesasBodegaService.get_secciones_con_mesas(request.user, bodega_id)
            return Response(
                {"message": "Secciones/Mesas para bodega", "data": result},
                status=status.HTTP_200_OK,
            )
        except (
            PosSeccionBodegaPermissionError,
            PosSeccionBodegaRequiredFieldError,
            PosSeccionBodegaDatoInvalidoError,
            PosSeccionBodegaNotFoundError,
            BodegaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except Exception:
            logger.exception("Error inesperado listando secciones/mesas POS")
            return Response(
                {
                    "message": "No se pudo consultar las mesas de la bodega.",
                    "errors": [
                        {
                            "code": "POS_MESAS_LIST_001",
                            "message": "Error interno al consultar mesas",
                        }
                    ],
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="estado")
    def estado(self, request, *args, **kwargs):
        """Retorna las mesas con documentos abiertos (EN_EDICION) para la bodega."""
        bodega_id = request.query_params.get("bodega")

        try:
            result = MesasBodegaService.get_estado_mesas(request.user, bodega_id)
            return Response(
                {"message": "Estado de mesas", "data": result},
                status=status.HTTP_200_OK,
                headers={
                    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                    "Pragma": "no-cache",
                },
            )
        except (
            PosSeccionBodegaPermissionError,
            PosSeccionBodegaRequiredFieldError,
            PosSeccionBodegaDatoInvalidoError,
            PosSeccionBodegaNotFoundError,
            BodegaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=False, methods=["post"], url_path="dismiss-qr")
    def dismiss_qr(self, request, *args, **kwargs):
        """
        Cerrar pedido QR pagado en Touch: quita resalte, cierra edición
        y libera la mesa para que el comensal pueda abrir cuenta nueva.
        """
        mesa_id = request.data.get("mesa_id")
        bodega_id = request.data.get("bodega") or request.data.get("bodega_id")

        try:
            result = MesasBodegaService.dismiss_qr_resalte(
                request.user,
                mesa_id=mesa_id,
                bodega_id=bodega_id,
            )
            return Response(
                {"message": "Pedido QR cerrado", "data": result},
                status=status.HTTP_200_OK,
            )
        except (
            PosSeccionBodegaPermissionError,
            PosSeccionBodegaRequiredFieldError,
            PosSeccionBodegaDatoInvalidoError,
            PosSeccionBodegaNotFoundError,
            BodegaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)
