from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.middleware import set_current_user
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.inventory import ImportarInventoryResoluciones
from ewoa.inventory.api.filters import ResolucionFilter
from ewoa.inventory.errors.errores_faclatam import (
    FaclatamEmpresaRequiredError,
    FaclatamError,
)
from ewoa.inventory.errors.errores_resoluciones import (
    ResolucionesAlreadyExistsError,
    ResolucionesCreateError,
    ResolucionesDeleteError,
    ResolucionesInUseError,
    ResolucionesNotFoundError,
    ResolucionesPermissionError,
    ResolucionesRequiredFieldError,
    ResolucionesUpdateError,
    ResolucionesValidationError,
)
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.serializers.resoluciones import (
    ResolucionesReadSerializer,
    ResolucionesSerializer,
)
from ewoa.inventory.services.resoluciones_services import ResolucionesService
from ewoa.utils.permissions import get_dynamic_permissions


def _normalizar_detail_error(detail, code="error"):
    """
    Devuelve un detalle de error unificado para que el front siempre reciba la misma forma:
    { "message": str, "errors": [ { "code", "message", "field", "solution" } ] }
    (field y solution son null cuando no aplican). Acepta: dict con "message"/"errors",
    dict de serializer.errors (DRF), o str.
    """

    def _item(code_val, message_val, field=None, solution=None):
        return {
            "code": code_val,
            "message": message_val,
            "field": field,
            "solution": solution,
        }

    if isinstance(detail, str):
        return {"message": detail, "errors": [_item(code, detail)]}
    if not isinstance(detail, dict):
        return {"message": str(detail), "errors": [_item(code, str(detail))]}
    # Si ya tiene formato { "message", "errors" }, normalizar manteniendo siempre code, message, field, solution
    message = detail.get("message") or ""
    errors = detail.get("errors")
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        errors_normalized = []
        for err in errors:
            errors_normalized.append(
                _item(
                    err.get("code", code),
                    err.get("message", message),
                    err.get("field"),
                    err.get("solution"),
                )
            )
        if not message and errors_normalized:
            message = errors_normalized[0]["message"] or ""
        return {"message": message, "errors": errors_normalized}
    # serializer.errors: { "campo": ["error1"], ... }
    errors_list = []
    for field, messages in detail.items():
        msg = messages[0] if isinstance(messages, list) and messages else str(messages)
        msg = str(msg)
        if (
            "no puede estar en blanco" in msg.lower()
            or "may not be blank" in msg.lower()
            or "this field may not be blank" in msg.lower()
        ) and field:
            msg = f"El campo {field} no puede estar en blanco."
        errors_list.append(_item(code, msg, field=field, solution=None))
    if not message and errors_list:
        message = errors_list[0]["message"] or "Error de validación"
    elif not message:
        message = "Error de validación"
    if not errors_list:
        errors_list = [_item(code, message)]
    return {"message": message, "errors": errors_list}


class ResolucionesViewSet(
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = ResolucionesSerializer
    queryset = Resolucion.objects.select_related("tipo_documento", "bodega").all()
    read_serializer_class = ResolucionesReadSerializer
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_class = ResolucionFilter
    pagination_class = CustomPageNumberPagination
    search_fields = ["numero_resolucion"]
    search_date_fields = ["created_at"]
    display_serializer_class = ResolucionesReadSerializer
    import_model = ImportarInventoryResoluciones
    service_class = ResolucionesService

    def create(self, request, *args, **kwargs):
        """Crear una nueva Resolución (directa o vía Faclatam según tipo documento)."""
        set_current_user(request.user)
        try:
            data = (
                request.data.copy()
                if hasattr(request.data, "copy")
                else dict(request.data)
            )
            data.setdefault("clave_tecnica", "")
            serializer = ResolucionesSerializer(data=data)
            if not serializer.is_valid():
                detail = _normalizar_detail_error(
                    serializer.errors, code="RESOLUCION_VALIDATION"
                )
                return Response(
                    detail,
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # wait_seconds: opcional, esperar y devolver peticion_consultada (estado, respuesta) desde FaclatamPeticion
            try:
                wait_seconds = int(request.query_params.get("wait_seconds", 0))
            except (ValueError, TypeError):
                wait_seconds = 0
            serializer.context["wait_seconds"] = min(max(0, wait_seconds), 60)

            result = ResolucionesService.create_resolucion(request.user, serializer)
            response_status = (
                status.HTTP_202_ACCEPTED
                if result.get("peticion_id")
                else status.HTTP_201_CREATED
            )
            return Response(
                result,
                status=response_status,
            )
        except (
            ResolucionesPermissionError,
            ResolucionesRequiredFieldError,
            ResolucionesAlreadyExistsError,
            ResolucionesValidationError,
            ResolucionesCreateError,
            FaclatamEmpresaRequiredError,
            FaclatamError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """Actualizar una Resolución existente"""
        try:
            instance = Resolucion.objects.get(pk=kwargs.get("pk"))
            serializer = ResolucionesSerializer(
                instance, data=request.data, partial=False
            )

            if not serializer.is_valid():
                # Capturar errores de validación del serializer y transformarlos
                errors_list = []
                for field, error_messages in serializer.errors.items():
                    for error_message in error_messages:
                        mensaje = str(error_message)

                        # Transformar mensajes de unicidad
                        if (
                            "unique" in str(error_message).lower()
                            or "ya existe" in mensaje.lower()
                        ):
                            if field == "numero_resolucion":
                                numero = request.data.get("numero_resolucion", "")
                                # Verificar si el número es el mismo que el actual (no es realmente un error)
                                if numero and str(instance.numero_resolucion) == str(
                                    numero
                                ):
                                    continue  # Saltar este error si es el mismo número
                                mensaje = f"Ya existe una resolución con el número {numero}. Por favor, use un número diferente."
                            else:
                                mensaje = f"Ya existe una resolución con este {field}. Por favor, use un valor diferente."

                        # Transformar mensajes de campos en blanco
                        elif (
                            "no puede estar en blanco" in mensaje.lower()
                            or "may not be blank" in mensaje.lower()
                        ):
                            mensaje = f"El campo {field} no puede estar en blanco."

                        errors_list.append(
                            {
                                "code": "RESFAC_008",
                                "message": mensaje,
                                "solution": "Verifique los datos e intente nuevamente",
                                "field": field,
                            }
                        )

                if errors_list:
                    return Response(
                        {
                            "message": "Error al modificar resolución",
                            "errors": errors_list,
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            result = ResolucionesService.update_resolucion(
                request.user, kwargs.get("pk"), serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except Resolucion.DoesNotExist:
            raise ResolucionesNotFoundError()
        except (
            ResolucionesPermissionError,
            ResolucionesRequiredFieldError,
            ResolucionesAlreadyExistsError,
            ResolucionesValidationError,
            ResolucionesUpdateError,
            ResolucionesNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """Eliminar una Resolución"""
        try:
            result = ResolucionesService.delete_resolucion(
                request.user, kwargs.get("pk")
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            ResolucionesPermissionError,
            ResolucionesNotFoundError,
            ResolucionesDeleteError,
            ResolucionesInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """Listar resoluciones con validación de permisos"""
        try:
            # Validar permisos antes de listar
            ResolucionesService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except ResolucionesPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener una resolución específica"""
        try:
            result = ResolucionesService.get_resolucion_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            ResolucionesPermissionError,
            ResolucionesNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return self.display_serializer_class
        return self.serializer_class

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_resoluciones"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Resolucion, tipo_export="excel", order_by="numero_resolucion"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_resoluciones"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Resolucion, order_by="numero_resolucion")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_resoluciones"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_resoluciones"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        url_path="crear-varios",
        permission_classes=[
            get_dynamic_permissions(["inventory.add_resoluciones"], methods=["POST"])
        ],
        parser_classes=[JSONParser],
    )
    def crear_varios(self, request):
        """
        Crea varias resoluciones en peticiones separadas a Faclatam (cada una genera
        su propia petición o par numbering-range + config/resolution según el tipo de documento).

        Body: { "resoluciones": [ { "tipo_documento": <id>, "bodega": <id>, "numero_resolucion": "...",
          "fecha_expedicion": "YYYY-MM-DD", "vigencia": 12, "factura_inicial": 1, "factura_final": 1000,
          "prefijo_facturacion": "FE", "tipo": 0 }, ... ] }

        Casos según tipo_documento (clase_documento):
        - Factura venta (clase 1) / Doc. soporte (clase 7): requieren technical_key → 2 peticiones (numbering-range, luego config/resolution).
        - Equivalente POS (clase 20): 1 petición directa a config/resolution.

        Returns: 202 con { "message": "...", "resultados": [ { "index": 0, "numero_resolucion": "...", "peticion_id", "estado", ... } | { "index": 1, "error": "...", "detail": {...} } ] }
        """
        set_current_user(request.user)
        raw = request.data or {}
        items = raw.get("resoluciones")
        if not isinstance(items, list) or len(items) == 0:
            return Response(
                {
                    "message": "Se requiere una lista no vacía en 'resoluciones'.",
                    "errors": [
                        {
                            "field": "resoluciones",
                            "message": "Lista de objetos con los campos de cada resolución.",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(items) > 20:
            return Response(
                {"message": "Máximo 20 resoluciones por solicitud."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        resultados = []
        for idx, data in enumerate(items):
            payload = data.copy() if isinstance(data, dict) else {}
            payload.setdefault("clave_tecnica", "")
            serializer = ResolucionesSerializer(data=payload)
            numero = (payload.get("numero_resolucion") or "").strip() or f"index_{idx}"
            if not serializer.is_valid():
                resultados.append(
                    {
                        "index": idx,
                        "numero_resolucion": numero,
                        "error": "validacion",
                        "detail": _normalizar_detail_error(
                            serializer.errors, "validacion"
                        ),
                    }
                )
                continue
            serializer.context["wait_seconds"] = 0
            try:
                result = ResolucionesService.create_resolucion(request.user, serializer)
                resolucion_id = result.get("data", {}).get("id")
                resultados.append(
                    {
                        "index": idx,
                        "numero_resolucion": numero,
                        "peticion_id": result.get("peticion_id"),
                        "resolucion_id": resolucion_id,
                        "estado": result.get("data", {}).get(
                            "estado",
                            (
                                "CREADA"
                                if resolucion_id and not result.get("peticion_id")
                                else result.get("estado", "PENDIENTE")
                            ),
                        ),
                        "sqs_message_id": result.get("data", {}).get(
                            "sqs_message_id", result.get("sqs_message_id")
                        ),
                        "created_at": result.get("data", {}).get(
                            "created_at", result.get("created_at")
                        ),
                    }
                )
            except (
                ResolucionesPermissionError,
                ResolucionesRequiredFieldError,
                ResolucionesAlreadyExistsError,
                ResolucionesValidationError,
                ResolucionesCreateError,
                FaclatamEmpresaRequiredError,
                FaclatamError,
            ) as e:
                code = getattr(e, "default_code", "error")
                detail_raw = e.detail if hasattr(e, "detail") else str(e)
                resultados.append(
                    {
                        "index": idx,
                        "numero_resolucion": numero,
                        "error": code,
                        "detail": _normalizar_detail_error(detail_raw, code),
                    }
                )
        return Response(
            {
                "message": "Peticiones de creación de resoluciones enviadas (cada una en petición separada).",
                "resultados": resultados,
            },
            status=status.HTTP_202_ACCEPTED,
        )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_resoluciones"], methods=["POST"])
        ],
        parser_classes=[MultiPartParser, FormParser, JSONParser],
    )
    def importar(self, request):
        """
        Importar resoluciones desde archivo Excel.
        El archivo debe enviarse con el nombre de campo 'file' en formato multipart/form-data.
        """
        # Verificar que el archivo esté presente antes de procesar
        if "file" not in request.FILES and "file" not in request.data:
            return Response(
                {
                    "message": "Problemas con el archivo",
                    "errors": [
                        {
                            "code": "IMP_001",
                            "message": "Falta el archivo",
                            "solution": "Proporcione un archivo excel con datos para importar. Asegúrese de enviar el archivo con el nombre de campo 'file' en formato multipart/form-data.",
                            "field": "archivo",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return self._importar(request)
