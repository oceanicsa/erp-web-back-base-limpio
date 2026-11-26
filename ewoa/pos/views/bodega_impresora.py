from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_control_diario import (
    PosControlDiarioDatosError,
    PosControlDiarioPermissionError,
)
from ewoa.pos.services.bodega_impresora_services import BodegaImpresoraService


class BodegaImpresoraListView(APIView):
    """
    GET /api/pos/bodegas-impresoras/
    Lista bodegas activas con impresora PrintNode asignada (monedero).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            data = BodegaImpresoraService.listar_asignaciones(request.user)
            return Response(
                {"message": "Bodegas e impresoras", "data": data},
                status=status.HTTP_200_OK,
            )
        except PosControlDiarioPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)


class BodegaImpresoraGuardarView(APIView):
    """
    PUT /api/pos/bodegas-impresoras/
    Body: { "asignaciones": [ { "bodega_id", "impresora_id", "nombre_impresora" }, ... ] }
    """

    permission_classes = [IsAuthenticated]

    def put(self, request, *args, **kwargs):
        try:
            asignaciones = request.data.get("asignaciones")
            if not isinstance(asignaciones, list):
                raise PosControlDiarioDatosError(
                    mensaje="Se requiere el arreglo asignaciones.",
                    campo="asignaciones",
                    solucion="Envíe asignaciones como lista JSON.",
                )
            payload = BodegaImpresoraService.guardar_asignaciones(
                request.user, asignaciones
            )
            return Response(
                {
                    "message": "Impresoras por bodega guardadas",
                    "data": payload,
                },
                status=status.HTTP_200_OK,
            )
        except (PosControlDiarioPermissionError, PosControlDiarioDatosError) as exc:
            return Response(exc.detail, status=exc.status_code)


class PosControlDiarioAbrirMonederoView(APIView):
    """
    POST /api/pos/control-diario/abrir-monedero/
    Pulso ESC/POS al cajón de la bodega del usuario vía PrintNode.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        try:
            body = request.data if isinstance(request.data, dict) else {}
            bodega_id = body.get("bodega_id")
            if bodega_id is not None:
                bodega_id = int(bodega_id)
            origen = str(body.get("origen") or "apertura_dia").strip()
            data = BodegaImpresoraService.abrir_monedero(
                request.user,
                bodega_id=bodega_id,
                origen=origen,
            )
            return Response(
                {"message": data.get("message", "OK"), "data": data},
                status=status.HTTP_200_OK,
            )
        except PosControlDiarioPermissionError as exc:
            return Response(exc.detail, status=exc.status_code)
        except (ValueError, RuntimeError) as exc:
            return Response(
                {
                    "message": "No se pudo abrir el monedero",
                    "errors": [{"message": str(exc)}],
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )
