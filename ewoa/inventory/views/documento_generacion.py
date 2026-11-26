"""Views — generación de documentos a partir de otros."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.inventory.errors.errores_documento import DocumentoError
from ewoa.inventory.errors.errores_documento_generacion import (
    DocumentoGeneracionDatosInvalidosError,
    DocumentoGeneracionError,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemError
from ewoa.inventory.serializers.documento_generacion import (
    DocumentoGeneracionBuscarSerializer,
    DocumentoGeneracionGenerarSerializer,
)
from ewoa.inventory.services.documento_generacion_service import (
    DocumentoGeneracionService,
)


def _validation_error_to_docgen_response(exc: ValidationError) -> Response:
    """Unifica ValidationError de DRF al contrato DOCGEN_010."""
    detail = exc.detail
    field = None
    message = "Datos inválidos."
    if isinstance(detail, dict) and detail:
        messages: list[str] = []
        for field_name, val in detail.items():
            if field is None:
                field = field_name
            if isinstance(val, (list, tuple)):
                messages.extend(str(item) for item in val if item)
            elif val:
                messages.append(str(val))
        if messages:
            message = " ".join(dict.fromkeys(messages))
    elif isinstance(detail, (list, tuple)) and detail:
        message = str(detail[0])
    else:
        message = str(detail)
    err = DocumentoGeneracionDatosInvalidosError(message, field=field)
    return Response(err.detail, status=err.status_code)


class DocumentoGeneracionViewSet(viewsets.ViewSet):
    """
    Endpoints:

    - ``GET  /conversiones/`` — mapa de conversiones permitidas
    - ``POST /buscar/`` — documentos origen con ítems pendientes
    - ``GET  /items-pendientes/?documento_origen_id=`` — detalle ítems
    - ``POST /generar/`` — crear/agregar ítems en destino
    """

    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["get"], url_path="conversiones")
    def conversiones(self, request):
        try:
            DocumentoGeneracionService.validate_permissions(request.user, "consultar")
            return Response(
                {
                    "message": "Conversiones permitidas",
                    "data": DocumentoGeneracionService.conversiones_permitidas(),
                },
                status=status.HTTP_200_OK,
            )
        except DocumentoGeneracionError as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=False, methods=["post"], url_path="buscar")
    def buscar(self, request):
        try:
            ser = DocumentoGeneracionBuscarSerializer(data=request.data)
            ser.is_valid(raise_exception=True)
            result = DocumentoGeneracionService.buscar_documentos_origen(
                request.user, **ser.validated_data
            )
            return Response(result, status=status.HTTP_200_OK)
        except DocumentoGeneracionError as e:
            return Response(e.detail, status=e.status_code)
        except ValidationError as e:
            return _validation_error_to_docgen_response(e)

    @action(detail=False, methods=["get"], url_path="items-pendientes")
    def items_pendientes(self, request):
        try:
            result = DocumentoGeneracionService.listar_items_pendientes(
                request.user, request.query_params.get("documento_origen_id")
            )
            return Response(result, status=status.HTTP_200_OK)
        except DocumentoGeneracionError as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=False, methods=["post"], url_path="generar")
    def generar(self, request):
        try:
            ser = DocumentoGeneracionGenerarSerializer(data=request.data)
            ser.is_valid(raise_exception=True)
            data = dict(ser.validated_data)
            if data.get("fecha") is not None:
                data["fecha"] = data["fecha"].isoformat()
            data["items"] = [
                {
                    "item_origen_id": it["item_origen_id"],
                    "cantidad_a_procesar": it["cantidad_a_procesar"],
                }
                for it in data["items"]
            ]
            result = DocumentoGeneracionService.generar(request.user, data)
            return Response(result, status=status.HTTP_201_CREATED)
        except DocumentoGeneracionError as e:
            return Response(e.detail, status=e.status_code)
        except ValidationError as e:
            return _validation_error_to_docgen_response(e)
        except (DocumentoError, DocumentoItemError) as e:
            return Response(e.detail, status=e.status_code)
