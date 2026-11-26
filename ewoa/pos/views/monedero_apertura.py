from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_control_diario import (
    PosControlDiarioDatosError,
    PosControlDiarioPermissionError,
)
from ewoa.pos.services.monedero_apertura_services import MonederoAperturaService


class PosMonederoAperturaListView(APIView):
    """
    GET /api/pos/monedero-aperturas/
    Query: fecha_desde, fecha_hasta, bodega_id, origen, limite
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            limite = request.query_params.get("limite", 100)
            filtros = {
                "fecha_desde": request.query_params.get("fecha_desde"),
                "fecha_hasta": request.query_params.get("fecha_hasta"),
                "bodega_id": request.query_params.get("bodega_id"),
                "origen": request.query_params.get("origen"),
                "limite": int(limite) if str(limite).isdigit() else 100,
            }
            formato = (request.query_params.get("formato") or "").lower()
            if formato == "pdf":
                return MonederoAperturaService.generar_pdf(
                    request.user,
                    request,
                    **filtros,
                )
            data = MonederoAperturaService.listar(request.user, **filtros)
            return Response(
                {"message": "Aperturas de monedero", "data": data},
                status=status.HTTP_200_OK,
            )
        except (PosControlDiarioPermissionError, PosControlDiarioDatosError) as exc:
            return Response(exc.detail, status=exc.status_code)


class PosMonederoAperturaRegistrarView(APIView):
    """
    POST /api/pos/monedero-aperturas/registrar/
    Registra apertura cuando el front envía por PrintNode (modo prueba / wizard).
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        try:
            body = request.data if isinstance(request.data, dict) else {}
            bodega_id = body.get("bodega_id")
            if bodega_id is not None:
                bodega_id = int(bodega_id)
            impresora_id = body.get("impresora_id")
            if impresora_id is not None:
                impresora_id = int(impresora_id)
            monedero_pin = body.get("monedero_pin")
            if monedero_pin is not None:
                monedero_pin = int(monedero_pin)

            row = MonederoAperturaService.registrar(
                request.user,
                bodega_id=bodega_id,
                origen=str(body.get("origen") or "").strip(),
                enviado=bool(body.get("enviado")),
                motivo=str(body.get("motivo") or ""),
                modo_envio=str(body.get("modo_envio") or "pulso").strip(),
                impresora_id=impresora_id,
                monedero_pin=monedero_pin,
                print_job_id=body.get("print_job_id"),
                detalle=body.get("detalle"),
            )
            return Response(
                {"message": "Apertura de monedero registrada", "data": row},
                status=status.HTTP_201_CREATED,
            )
        except (PosControlDiarioPermissionError, PosControlDiarioDatosError) as exc:
            return Response(exc.detail, status=exc.status_code)
