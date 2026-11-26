import logging

from django.db.models import Q
from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloFacturacionPermission,
)
from ewoa.core.utils.dynamic_serializers import create_display_serializer
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.tenant_schema import (
    empty_list_while_tenant_setup_response,
    is_tenant_inventory_setup_pending,
)
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.inventory import (
    ImportarInventoryTipoDocumento,
    ImportarInventoryTipoDocumentoConsecutivo,
)
from ewoa.inventory.api.filters import TipoDocumentoFilter
from ewoa.inventory.errors.errores_documento import (
    DocumentoTipoDocumentoNoPermitidoUsuarioError,
)
from ewoa.inventory.errors.errores_tipo_documento import (
    TipoDocumentoAlreadyExistsError,
    TipoDocumentoCreateError,
    TipoDocumentoDeleteError,
    TipoDocumentoDuplicateError,
    TipoDocumentoInUseError,
    TipoDocumentoNotFoundError,
    TipoDocumentoPermissionError,
    TipoDocumentoRequiredFieldError,
    TipoDocumentoUpdateError,
    TipoDocumentoValidationError,
)
from ewoa.inventory.errors.errores_tipo_documento_consecutivo import (
    TipoDocumentoConsecutivoAlreadyExistsError,
    TipoDocumentoConsecutivoCreateError,
    TipoDocumentoConsecutivoDeleteError,
    TipoDocumentoConsecutivoInUseError,
    TipoDocumentoConsecutivoNotFoundError,
    TipoDocumentoConsecutivoPermissionError,
    TipoDocumentoConsecutivoRequiredFieldError,
    TipoDocumentoConsecutivoUpdateError,
    TipoDocumentoConsecutivoValidationError,
)
from ewoa.inventory.models.tipo_documento import (
    TipoDocumento,
    TipoDocumentoConfiguracion,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.serializers.tipo_documento import (
    TipoDocumentoConfiguracionSerializer,
    TipoDocumentoConsecutivoReadSerializer,
    TipoDocumentoConsecutivoSerializer,
    TipoDocumentoReadSerializer,
    TipoDocumentoSerializer,
)
from ewoa.inventory.services.tipo_documento_consecutivo_services import (
    TipoDocumentoConsecutivoService,
)
from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService
from ewoa.users.services.usuario_tipo_documento_service import (
    usuario_solo_tipos_factura_venta_compra,
    validar_tipo_documento_permitido_para_usuario,
)
from ewoa.utils.permissions import get_dynamic_permissions

# pylint: disable=too-many-ancestors,too-many-public-methods,broad-exception-caught
# pylint: disable=arguments-differ,raise-missing-from

logger = logging.getLogger(__name__)


class TipoDocumentoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TipoDocumentoSerializer
    read_serializer_class = TipoDocumentoReadSerializer
    queryset = TipoDocumento.objects.select_related("valores_predeterminados").all()
    permission_classes = [DjangoModelPermissions]
    filterset_class = TipoDocumentoFilter
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["codigo", "descripcion"]

    def get_permissions(self):
        """
        Lectura (GET): DjangoModelPermissions; sin bloquear por plan vencido.
        Escritura: plan activo y módulo Facturación.
        """
        perms = super().get_permissions()
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return perms
        return [
            PlanActivoPermission(),
            RequireModuloFacturacionPermission(),
            *perms,
        ]

    def get_serializer_class(self):
        """
        Retorna el serializer apropiado según la acción.
        """
        if self.action in ["list", "retrieve"]:
            return self.read_serializer_class
        return self.serializer_class

    def get_queryset(self):
        queryset = super().get_queryset()
        from ewoa.users.services.usuario_tipo_documento_service import (
            aplicar_filtro_tipos_documento_usuario,
            debe_omitir_restriccion_tipos_documento,
        )

        request = getattr(self, "request", None)
        if request and not debe_omitir_restriccion_tipos_documento(request):
            queryset = aplicar_filtro_tipos_documento_usuario(queryset, request.user)
        return queryset

    search_date_fields = ["created_at"]
    import_model = ImportarInventoryTipoDocumento
    service_class = TipoDocumentoService

    def _tenant_tipo_documento_setup_pending(self, request) -> bool:
        return is_tenant_inventory_setup_pending(request.user)

    def list(self, request, *args, **kwargs):
        """
        Listar tipos de documento con validación de permisos.
        """
        try:
            TipoDocumentoService.validate_permissions(request.user, "read")
            if self._tenant_tipo_documento_setup_pending(request):
                return empty_list_while_tenant_setup_response()
            return super().list(request, *args, **kwargs)
        except TipoDocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, TipoDocumento, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, TipoDocumento)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def search_display_name(self, request):
        """Búsqueda que busca solo por codigo o descripcion.

        Siempre retorna formato simplificado: {"value": id, "display_name": descripcion}
        """
        # Obtener permiso dinámico
        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]

        # Verificar permisos
        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        if self._tenant_tipo_documento_setup_pending(request):
            return empty_list_while_tenant_setup_response()

        search = request.query_params.get("search", None)
        queryset = self.get_queryset()
        if search:
            # Buscar por codigo o descripcion usando icontains (case-insensitive)
            queryset = queryset.filter(
                Q(codigo__icontains=search) | Q(descripcion__icontains=search)
            )
            SearchSerializer = create_display_serializer(self.queryset.model)
            serializer = SearchSerializer(queryset, many=True)
            return Response(serializer.data)

        SearchSerializer = create_display_serializer(self.queryset.model)
        serializer = SearchSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def search_display_name_electronico(self, request):
        """Mismo comportamiento que search_display_name pero solo tipos con
        es_documento_electronico=True (p. ej. resoluciones / documento electrónico).

        Query params:
        - search (opcional): filtra código o descripción.
        """
        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]

        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        if self._tenant_tipo_documento_setup_pending(request):
            return empty_list_while_tenant_setup_response()

        queryset = self.get_queryset().filter(es_documento_electronico=True)

        search = request.query_params.get("search", None)
        if search:
            queryset = queryset.filter(
                Q(codigo__icontains=search) | Q(descripcion__icontains=search)
            )

        SearchSerializer = create_display_serializer(self.queryset.model)
        serializer = SearchSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def search_display_name_resolucion(self, request):
        """Tipos para resoluciones de facturación: solo es_documento_electronico=True.

        Query params:
        - search (opcional): filtra código o descripción.
        """
        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]

        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        queryset = self.get_queryset().filter(es_documento_electronico=True)

        search = request.query_params.get("search", None)
        if search:
            queryset = queryset.filter(
                Q(codigo__icontains=search) | Q(descripcion__icontains=search)
            )

        SearchSerializer = create_display_serializer(self.queryset.model)
        serializer = SearchSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def search_display_name_por_clase(self, request):
        """Búsqueda simplificada por display_name con filtro explícito por
        clase_documento.

        Query params:
        - clase_documento (opcional, entero)
        - search (opcional, texto para buscar en código o descripción)
        """
        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]

        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        queryset = self.get_queryset()
        clase_documento = request.query_params.get("clase_documento")
        search = request.query_params.get("search", "").strip()

        if clase_documento not in (None, ""):
            try:
                clase_documento = int(str(clase_documento).strip())
            except (TypeError, ValueError) as exc:
                raise ValidationError(
                    {
                        "clase_documento": (
                            "Debe ser un entero válido (clase de documento)."
                        )
                    }
                ) from exc

            queryset = queryset.filter(clase_documento=clase_documento)

        queryset = queryset.filter(activo=True)

        if search:
            queryset = queryset.filter(
                Q(codigo__icontains=search) | Q(descripcion__icontains=search)
            )

        SearchSerializer = create_display_serializer(self.queryset.model)
        serializer = SearchSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def search_display_name_especial(self, request):
        """
        Búsqueda especial de tipos de documentos para consumo de kits.
        Solo devuelve tipos de documento que cumplan TODAS las condiciones:
        - naturaleza = 'S' (Salida)
        - activo = True
        - afecta_inventario = True
        - requiere_cantidad = True
        - clase_documento = 10 (Movimiento)

        Retorna formato: {"data": [{"value": id, "display_name": "..."}]}
        """
        try:
            # Validar permisos
            TipoDocumentoService.validate_permissions(request.user, "read")

            # Obtener parámetros de búsqueda
            search_text = request.query_params.get("search", "").strip()
            query_params_recibidos = dict(request.query_params)

            logger.info(
                "search_display_name_especial: query_params=%s search_text=%r "
                "user_id=%s",
                query_params_recibidos,
                search_text,
                getattr(request.user, "id", None),
            )

            # Aplicar filtros obligatorios (independiente de query params)
            queryset = self.get_queryset().filter(
                naturaleza="S",
                activo=True,
                afecta_inventario=True,
                requiere_cantidad=True,
                clase_documento=10,
            )

            # Aplicar búsqueda de texto si existe
            if search_text:
                queryset = queryset.filter(
                    Q(codigo__icontains=search_text)
                    | Q(descripcion__icontains=search_text)
                )

            # Ordenar por descripción y limitar resultados
            queryset = queryset.order_by("descripcion")[:50]
            total = len(queryset)

            logger.info(
                "search_display_name_especial: resultados=%s ids=%s",
                total,
                [doc.id for doc in queryset],
            )

            # Formatear respuesta
            results = [
                {
                    "value": doc.id,
                    "display_name": (
                        f"{doc.codigo} - {doc.descripcion}"
                        if doc.codigo
                        else doc.descripcion
                    ),
                }
                for doc in queryset
            ]

            return Response({"data": results}, status=status.HTTP_200_OK)

        except TipoDocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            return Response(
                {
                    "error": "Error al buscar tipos de documentos",
                    "detail": str(e),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_tipodocumento"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    def create(self, request):
        """
        Crear nuevo tipo documento.
        """
        try:
            serializer = TipoDocumentoSerializer(data=request.data)
            if not serializer.is_valid():
                # Capturar errores de validación del serializer y transformarlos
                errors_list = []
                for field, error_messages in serializer.errors.items():
                    for error_message in error_messages:
                        # Transformar mensajes genéricos a más específicos
                        if "no puede estar en blanco" in str(
                            error_message
                        ) or "This field may not be blank" in str(error_message):
                            mensaje = f"El campo {field} no puede estar en blanco."
                        else:
                            mensaje = str(error_message)

                        errors_list.append(
                            {
                                "code": "TIPDINV_008",
                                "message": mensaje,
                                "solution": "Verifique los datos e intente nuevamente",
                                "field": field,
                            }
                        )

                return Response(
                    {
                        "message": "Error al crear Tipos Documentos INV",
                        "errors": errors_list,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            result = TipoDocumentoService.create_tipo_documento(
                request.user, serializer
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            TipoDocumentoPermissionError,
            TipoDocumentoRequiredFieldError,
            TipoDocumentoAlreadyExistsError,
            TipoDocumentoValidationError,
            TipoDocumentoCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """
        Modificar tipo documento existente.
        """
        try:
            instance = TipoDocumento.objects.get(pk=pk)
        except TipoDocumento.DoesNotExist:
            raise TipoDocumentoNotFoundError()

        try:
            serializer = TipoDocumentoSerializer(
                instance, data=request.data, partial=partial
            )
            if not serializer.is_valid():
                # Capturar errores de validación del serializer y transformarlos
                errors_list = []
                for field, error_messages in serializer.errors.items():
                    for error_message in error_messages:
                        # Transformar mensajes genéricos a más específicos
                        if "no puede estar en blanco" in str(
                            error_message
                        ) or "This field may not be blank" in str(error_message):
                            mensaje = f"El campo {field} no puede estar en blanco."
                        else:
                            mensaje = str(error_message)

                        errors_list.append(
                            {
                                "code": "TIPDINV_007",
                                "message": mensaje,
                                "solution": "Verifique los datos e intente nuevamente",
                                "field": field,
                            }
                        )

                return Response(
                    {
                        "message": "Error al modificar Tipo Documento INV",
                        "errors": errors_list,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            result = TipoDocumentoService.update_tipo_documento(
                request.user, pk, serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoDocumentoPermissionError,
            TipoDocumentoRequiredFieldError,
            TipoDocumentoAlreadyExistsError,
            TipoDocumentoValidationError,
            TipoDocumentoUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        """
        Eliminar tipo documento.
        """
        try:
            result = TipoDocumentoService.delete_tipo_documento(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoDocumentoPermissionError,
            TipoDocumentoNotFoundError,
            TipoDocumentoDeleteError,
            TipoDocumentoInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def todos(self, request):
        """Obtener todos los tipos de documento sin paginación.

        URL: /api/inventario/tipos-documentos-inv/todos/

        Este endpoint devuelve todos los registros sin paginación, aplicando
        los mismos filtros y búsquedas que el endpoint list normal.
        """
        try:
            # Validar permisos
            TipoDocumentoService.validate_permissions(request.user, "read")
            if self._tenant_tipo_documento_setup_pending(request):
                return empty_list_while_tenant_setup_response()

            # Queryset con filtros (incluye búsqueda del SearchableMixin)
            queryset = self.filter_queryset(self.get_queryset())

            from ewoa.users.services.usuario_tipo_documento_service import (
                aplicar_filtro_tipos_documento_usuario,
                debe_omitir_restriccion_tipos_documento,
            )

            if not debe_omitir_restriccion_tipos_documento(request):
                queryset = aplicar_filtro_tipos_documento_usuario(
                    queryset, request.user
                )

            # Serializer de lectura si existe; si no, el de la acción
            serializer_class = (
                getattr(self, "read_serializer_class", None)
                or self.get_serializer_class()
            )
            serializer = serializer_class(queryset, many=True)

            return Response(serializer.data, status=status.HTTP_200_OK)
        except TipoDocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """Obtener información de tipo documento específico.

        Usa get_object() del ViewSet para respetar el mismo queryset/BD que el list
        (evita TIPDINV_003 cuando el registro existe en la BD de la empresa).
        """
        try:
            TipoDocumentoService.validate_permissions(request.user, "read")
            if self._tenant_tipo_documento_setup_pending(request):
                return Response(
                    {"detail": "La empresa aún se está configurando."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                    headers={"X-Tenant-Setup-Pending": "true"},
                )
            if usuario_solo_tipos_factura_venta_compra(request.user):
                if TipoDocumento.objects.filter(pk=pk).exists():
                    validar_tipo_documento_permitido_para_usuario(
                        request.user, pk
                    )
            obj = self.get_object()
            result = TipoDocumentoService.get_response_for_tipo_documento(obj)
            return Response(result, status=status.HTTP_200_OK)
        except NotFound:
            err = TipoDocumentoNotFoundError()
            return Response(err.detail, status=err.status_code)
        except (
            TipoDocumentoPermissionError,
            TipoDocumentoNotFoundError,
            DocumentoTipoDocumentoNoPermitidoUsuarioError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_tipodocumento"], methods=["POST"])
        ],
    )
    def duplicar(self, request):
        """
        Duplicar tipo documento existente.
        """
        try:
            tipo_documento = request.data.get("id")

            if not tipo_documento:
                raise TipoDocumentoRequiredFieldError(campo="id")

            result = TipoDocumentoService.duplicate_tipo_documento(
                request.user, tipo_documento
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoDocumentoPermissionError,
            TipoDocumentoRequiredFieldError,
            TipoDocumentoNotFoundError,
            TipoDocumentoDuplicateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_tipodocumento"], methods=["GET"])
        ],
    )
    def listar_tipos_documentos_inventario(self, request):
        """
        Listar tipos de documentos de inventario.
        """
        if self._tenant_tipo_documento_setup_pending(request):
            return empty_list_while_tenant_setup_response()

        clase_documento = request.query_params.get("clase_documento", None)
        ids_param = request.query_params.get("ids", None)

        tipos_documentos = TipoDocumento.objects.select_related(
            "valores_predeterminados"
        ).filter(activo=True)

        from ewoa.users.services.usuario_tipo_documento_service import (
            aplicar_filtro_tipos_documento_usuario,
            debe_omitir_restriccion_tipos_documento,
        )

        if not debe_omitir_restriccion_tipos_documento(request):
            tipos_documentos = aplicar_filtro_tipos_documento_usuario(
                tipos_documentos, request.user
            )

        if ids_param not in (None, ""):
            id_list: list[int] = []
            for token in str(ids_param).split(","):
                part = token.strip()
                if part.isdigit():
                    id_list.append(int(part))
            if id_list:
                tipos_documentos = tipos_documentos.filter(id__in=id_list)
            else:
                tipos_documentos = tipos_documentos.none()
        elif clase_documento not in (None, ""):
            try:
                clase_int = int(str(clase_documento).strip())
            except (TypeError, ValueError) as exc:
                raise ValidationError(
                    {
                        "clase_documento": (
                            "Debe ser un entero válido (clase de documento)."
                        )
                    }
                ) from exc
            tipos_documentos = tipos_documentos.filter(clase_documento=clase_int)

        tipos_documentos = tipos_documentos.all()
        serializer = TipoDocumentoReadSerializer(tipos_documentos, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class TipoDocumentoConsecutivoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TipoDocumentoConsecutivoSerializer
    read_serializer_class = TipoDocumentoConsecutivoReadSerializer
    queryset = TipoDocumentoConsecutivo.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["tipo_documento__codigo", "bodega__descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarInventoryTipoDocumentoConsecutivo
    service_class = TipoDocumentoConsecutivoService

    def get_queryset(self):
        """
        Optimizar consultas con select_related para relaciones ForeignKey.
        """
        if getattr(self, "action", None) in ("list", "exportar", "imprimir"):
            TipoDocumentoConsecutivoService.asegurar_matriz_consecutivos_faltantes()
        return TipoDocumentoConsecutivo.objects.select_related(
            "tipo_documento", "bodega"
        ).all()

    def get_serializer_class(self):
        """
        Retorna el serializer apropiado según la acción.
        """
        if self.action in ["list", "retrieve"]:
            return self.read_serializer_class
        return self.serializer_class

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_tipodocumentoconsecutivo"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            TipoDocumentoConsecutivo,
            tipo_export="excel",
            order_by="tipo_documento",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_tipodocumentoconsecutivo"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request, TipoDocumentoConsecutivo, order_by="tipo_documento"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_tipodocumentoconsecutivo"], methods=["GET"]
            )
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.view_tipodocumentoconsecutivo"], methods=["GET"]
            )
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.add_tipodocumentoconsecutivo"], methods=["POST"]
            )
        ],
    )
    def importar(self, request):
        return self._importar(request)

    def create(self, request):
        """
        Crear nuevo tipo documento consecutivo.
        """
        try:
            serializer = TipoDocumentoConsecutivoSerializer(data=request.data)
            result = TipoDocumentoConsecutivoService.create_tipo_documento_consecutivo(
                request.user, serializer
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            TipoDocumentoConsecutivoPermissionError,
            TipoDocumentoConsecutivoRequiredFieldError,
            TipoDocumentoConsecutivoAlreadyExistsError,
            TipoDocumentoConsecutivoValidationError,
            TipoDocumentoConsecutivoCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """
        Modificar tipo documento consecutivo existente.
        """
        try:
            instance = TipoDocumentoConsecutivo.objects.get(pk=pk)
        except TipoDocumentoConsecutivo.DoesNotExist:
            raise TipoDocumentoConsecutivoNotFoundError()

        try:
            serializer = TipoDocumentoConsecutivoSerializer(
                instance, data=request.data, partial=partial
            )
            result = TipoDocumentoConsecutivoService.update_tipo_documento_consecutivo(
                request.user, pk, serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoDocumentoConsecutivoPermissionError,
            TipoDocumentoConsecutivoRequiredFieldError,
            TipoDocumentoConsecutivoAlreadyExistsError,
            TipoDocumentoConsecutivoValidationError,
            TipoDocumentoConsecutivoUpdateError,
            TipoDocumentoConsecutivoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        """
        Eliminar tipo documento consecutivo.
        """
        try:
            result = TipoDocumentoConsecutivoService.delete_tipo_documento_consecutivo(
                request.user, pk
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoDocumentoConsecutivoPermissionError,
            TipoDocumentoConsecutivoNotFoundError,
            TipoDocumentoConsecutivoDeleteError,
            TipoDocumentoConsecutivoInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """
        Listar tipos de documento consecutivo con validación de permisos.
        """
        try:
            # Validar permisos antes de listar
            TipoDocumentoConsecutivoService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except TipoDocumentoConsecutivoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """
        Obtener información de tipo documento consecutivo específico.
        """
        try:
            result = TipoDocumentoConsecutivoService.get_tipo_documento_consecutivo_by(
                request.user, pk
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoDocumentoConsecutivoPermissionError,
            TipoDocumentoConsecutivoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)


class TipoDocumentoConfiguracionViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TipoDocumentoConfiguracionSerializer
    queryset = TipoDocumentoConfiguracion.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["tipo_documento__codigo", "configuracion"]
