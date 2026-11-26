from django.db.models import Q
from django_filters import rest_framework as rf_filters
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.api.filters import TerceroFilter
from ewoa.common.errors.errores_tercero import (
    TerceroAlreadyExistsError,
    TerceroCreateError,
    TerceroDeleteError,
    TerceroInUseError,
    TerceroNotFoundError,
    TerceroPermissionError,
    TerceroRequiredFieldError,
    TerceroUpdateError,
    TerceroValidationError,
)
from ewoa.common.errors.errores_tipo_identificacion import (
    TipoIdentificacionCreateError,
    TipoIdentificacionDeleteError,
    TipoIdentificacionDuplicateError,
    TipoIdentificacionInUseError,
    TipoIdentificacionNotFoundError,
    TipoIdentificacionPermissionError,
    TipoIdentificacionRequiredFieldError,
    TipoIdentificacionUpdateError,
    TipoIdentificacionValidationError,
)
from ewoa.common.errors.errores_tipo_tercero import (
    TipoTerceroAlreadyExistsError,
    TipoTerceroCreateError,
    TipoTerceroDeleteError,
    TipoTerceroInUseError,
    TipoTerceroNotFoundError,
    TipoTerceroPermissionError,
    TipoTerceroRequiredFieldError,
    TipoTerceroUpdateError,
)
from ewoa.common.models.pais import Region
from ewoa.common.models.tercero import (
    DianResponsabilidad,
    DianTipoDeImpuesto,
    Etiqueta,
    NomenclaturaDireccionesDian,
    Tercero,
    TerceroContrato,
    TerceroDato,
    TerceroDireccionDespacho,
    TerceroEmail,
    TerceroResponsabilidadDian,
    TerceroTelefono,
    TerceroTipoDeImpuestoDian,
    TipoDeIdentificacion,
    TipoTercero,
)
from ewoa.common.serializers.tercero import (
    DianResponsabilidadSerializer,
    DianTipoDeImpuestoSerializer,
    EtiquetaDetailSerializer,
    NomenclaturaDireccionesDianSerializer,
    TerceroDatoSerializer,
    TerceroDetailSerializer,
    TerceroDireccionDespachoSerializer,
    TerceroDisplaySerializer,
    TerceroEmailSerializer,
    TerceroReadSerializer,
    TerceroResponsabilidadDianSerializer,
    TerceroSerializer,
    TerceroTelefonoSerializer,
    TerceroTipoDeImpuestoDianSerializer,
    TipoDeIdentificacionSerializer,
    TipoIdentificacionListarFormularioSerializer,
    TipoTerceroSerializer,
)
from ewoa.common.serializers.tercero_contrato import TerceroContratoListSerializer
from ewoa.common.services.tercero_services import TerceroService
from ewoa.common.services.tipo_identificacion_services import TipoIdentificacionService
from ewoa.common.services.tipo_tercero_services import TipoTerceroService
from ewoa.common.views.common import CustomPageNumberPagination, MixinOptionalFields
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import (
    ImportarCoreTercero,
    ImportarCoreTipoDeIdentificacion,
    ImportarCoreTipoTercero,
)
from ewoa.inventory.errors.errores_documento import (
    DocumentoNotFoundError,
    DocumentoRequiredFieldError,
)
from ewoa.inventory.models.documentos import Documento
from ewoa.utils.permissions import get_dynamic_permissions


class TerceroViewSet(
    SearchableMixin, CustomModelViewSet, viewsets.ModelViewSet, MixinOptionalFields
):
    serializer_class = TerceroSerializer
    read_serializer_class = TerceroReadSerializer
    display_serializer_class = TerceroDisplaySerializer
    queryset = (
        Tercero.objects.select_related(
            "tipo_identificacion", "tipo_tercero", "ciudad", "ciudad__region"
        )
        .prefetch_related(
            "telefonos_tercero",
            "emails_tercero",
        )
        .all()
    )
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_class = TerceroFilter
    pagination_class = CustomPageNumberPagination
    modelos_adicionales = [
        Region,
    ]
    search_fields = [
        "identificacion",
        "descripcion",
        "nombre_1",
        "nombre_2",
        "apellido_1",
        "apellido_2",
    ]
    search_date_fields = ["created_at"]
    _search_display_only_fields = (
        "id",
        "identificacion",
        "descripcion",
        "nombre_1",
        "nombre_2",
        "apellido_1",
        "apellido_2",
    )
    import_model = ImportarCoreTercero
    service_class = TerceroService

    _ACCIONES_BUSQUEDA_SOLO_ACTIVOS = frozenset({"search", "search_display_name"})

    def _filtrar_solo_terceros_activos(self, queryset):
        """
        Solo terceros activos en endpoints de búsqueda (no en listados completos).
        """
        return queryset.filter(activo=True)

    def _es_endpoint_busqueda_tercero(self) -> bool:
        action = getattr(self, "action", None)
        if action in self._ACCIONES_BUSQUEDA_SOLO_ACTIVOS:
            return True
        request = getattr(self, "request", None)
        if request is None:
            return False
        path = (request.path or "").rstrip("/").lower()
        return path.endswith("/search") or path.endswith("/search_display_name")

    def get_queryset(self):
        from ewoa.core.utils.busqueda_texto import (
            MIN_CARACTERES_BUSQUEDA_TERCERO,
            filtrar_terceros_queryset,
        )

        search = (self.request.query_params.get(self.search_param) or "").strip()
        action = getattr(self, "action", None)
        if (
            self._es_endpoint_busqueda_tercero()
            and search
            and action in (None, "list", "search")
        ):
            if len(search) < MIN_CARACTERES_BUSQUEDA_TERCERO:
                return Tercero.objects.none()
        queryset = super().get_queryset()
        if self._es_endpoint_busqueda_tercero():
            queryset = self._filtrar_solo_terceros_activos(queryset)
        if (
            search
            and action in (None, "list", "search")
            and len(search) >= MIN_CARACTERES_BUSQUEDA_TERCERO
        ):
            queryset = filtrar_terceros_queryset(queryset, search, limite=500)
        return queryset.select_related("ciudad")

    def get_serializer_class(self):
        """
        Retorna el serializer apropiado según la acción.
        """
        # Obtener la acción actual
        action = getattr(self, "action", None)

        if action == "list":
            return self.read_serializer_class
        elif action == "retrieve":
            return TerceroDetailSerializer

        # Para create, update, partial_update usar el serializer de escritura
        return self.serializer_class

    def _queryset_busqueda_display(self):
        """
        Queryset liviano para autocompletados (evita columnas no usadas en display).
        """
        return Tercero.objects.only(*self._search_display_only_fields)

    def _filtrar_por_search_fields(self, search: str) -> Q:
        query = Q()
        for field in self.search_fields:
            query |= Q(**{f"{field}__icontains": search})
        return query

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def search(self, request):
        """Búsqueda de terceros por múltiples campos.

        Utiliza unaccent para ignorar acentos y tildes. El SearchableMixin ya aplica el
        filtro en get_queryset() cuando hay un parámetro 'search' en query_params.
        """
        queryset = self._filtrar_solo_terceros_activos(self.get_queryset())

        # Aplicar paginación si está configurada
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = TerceroDisplaySerializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = TerceroDisplaySerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def search_display_name(self, request):
        """
        Búsqueda que busca por campos específicos del Tercero.
        """
        from ewoa.core.utils.busqueda_texto import (
            MIN_CARACTERES_BUSQUEDA_TERCERO,
            filtrar_terceros_queryset,
        )

        search = (request.GET.get("search") or "").strip()
        if len(search) < MIN_CARACTERES_BUSQUEDA_TERCERO:
            return Response([])

        base = self._filtrar_solo_terceros_activos(self._queryset_busqueda_display())
        queryset = filtrar_terceros_queryset(base, search, limite=50)

        if hasattr(self, "display_serializer_class"):
            serializer = self.display_serializer_class(queryset, many=True)
        else:
            from ewoa.core.api.serializers import BaseDisplaySerializer

            serializer = BaseDisplaySerializer(queryset, many=True)

        return Response(serializer.data)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_tercero"], methods=["POST"])
        ],
        url_path="validar-operador-crediticio-predeterminado",
    )
    def validar_operador_crediticio_predeterminado(self, request):
        """
        Validar si se puede establecer un tercero como operador crediticio
        predeterminado.
        """
        try:
            from ewoa.common.services.operador_crediticio_service import (
                OperadorCrediticioService,
            )

            # Obtener datos del request
            tercero_id = request.data.get("tercero_id", None)
            es_predeterminado = request.data.get(
                "es_operador_crediticio_predeterminado", False
            )

            # Usar el servicio para validar
            result = OperadorCrediticioService.validar_operador_predeterminado(
                tercero_id=tercero_id, es_predeterminado=es_predeterminado
            )

            return Response(result)

        except Exception as e:
            return Response(
                {
                    "valid": False,
                    "message": f"Error al validar operador crediticio: {str(e)}",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
        url_path="operadores-crediticios",
    )
    def operadores_crediticios(self, request):
        """
        Listar operadores crediticios disponibles.
        """
        try:
            from ewoa.common.models.tercero import TerceroOperadorCrediticio
            from ewoa.common.serializers.tercero import (
                TerceroOperadorCrediticioDisplaySerializer,
            )

            # Filtrar solo operadores crediticios
            operadores = TerceroOperadorCrediticio.objects.filter(
                es_operador_crediticio=True
            ).select_related("tercero")

            serializer = TerceroOperadorCrediticioDisplaySerializer(
                operadores, many=True
            )

            return Response({"operadores_crediticios": serializer.data})

        except Exception as e:
            return Response(
                {"message": f"Error al obtener operadores crediticios: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.change_tercero"], methods=["POST"])
        ],
        url_path="marcar-operador-crediticio-existente",
    )
    def marcar_operador_crediticio_existente(self, request):
        """
        Marca un tercero ya creado (por NIT) como operador crediticio.
        """
        try:
            from ewoa.common.models.tercero import Tercero
            from ewoa.common.services.operador_crediticio_service import (
                OperadorCrediticioService,
            )

            identificacion = str(request.data.get("identificacion", "")).strip()
            if not identificacion:
                return Response(
                    {
                        "success": False,
                        "message": "El campo identificacion es requerido",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            tercero = Tercero.objects.filter(identificacion=identificacion).first()
            if not tercero:
                return Response(
                    {
                        "success": False,
                        "message": (
                            "No existe un tercero con esa identificación. "
                            "Créelo primero o use alta nueva."
                        ),
                        "code": "tercero_no_encontrado",
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )

            result = OperadorCrediticioService.marcar_tercero_como_operador(tercero)
            return Response(result, status=status.HTTP_200_OK)
        except Exception as e:
            return Response(
                {
                    "success": False,
                    "message": f"Error al registrar operador crediticio: {str(e)}",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.change_tercero"], methods=["POST"])
        ],
        url_path="operador-crediticio-predeterminado",
    )
    def actualizar_operador_crediticio_predeterminado(self, request):
        """
        Actualiza el switch de predeterminado para un operador crediticio.
        """
        try:
            from ewoa.common.services.operador_crediticio_service import (
                OperadorCrediticioService,
            )

            tercero_id_raw = request.data.get("tercero_id")
            if tercero_id_raw in (None, ""):
                return Response(
                    {"success": False, "message": "El campo tercero_id es requerido"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                tercero_id = int(tercero_id_raw)
            except (TypeError, ValueError):
                return Response(
                    {
                        "success": False,
                        "message": "El campo tercero_id debe ser un número válido",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            es_predeterminado = bool(
                request.data.get("es_operador_crediticio_predeterminado", False)
            )
            result = OperadorCrediticioService.actualizar_predeterminado_por_tercero_id(
                tercero_id=tercero_id, es_predeterminado=es_predeterminado
            )
            status_code = (
                status.HTTP_200_OK
                if result.get("success")
                else status.HTTP_400_BAD_REQUEST
            )
            return Response(result, status=status_code)

        except Exception as e:
            return Response(
                {
                    "success": False,
                    "message": f"Error al actualizar operador crediticio predeterminado: {str(e)}",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def terceros_activos_por_codigo_o_nombre(self, request):
        value = request.GET.get("value", None)

        if not value:
            return Response(status=status.HTTP_400_BAD_REQUEST)

        queryset = self.get_queryset().filter(
            Q(identificacion__icontains=value)
            | Q(descripcion__icontains=value)
            | Q(nombre_1__icontains=value)
            | Q(nombre_2__icontains=value)
            | Q(apellido_1__icontains=value)
            | Q(apellido_2__icontains=value),
            activo=True,
            es_proveedor=True,
        )[:10]
        serializer = TerceroDisplaySerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def clientes_activos(self, request):
        value = request.GET.get("search", None)

        if not value:
            return Response(
                {"detail": "No se proporcionó un valor de búsqueda."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        queryset = self.get_queryset().filter(
            Q(identificacion__icontains=value)
            | Q(descripcion__icontains=value)
            | Q(nombre_1__icontains=value)
            | Q(nombre_2__icontains=value)
            | Q(apellido_1__icontains=value)
            | Q(apellido_2__icontains=value),
            activo=True,
            es_cliente=True,
        )[:10]
        serializer = TerceroDisplaySerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        url_path="ultimos-clientes-display-name",
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def ultimos_clientes_display_name(self, request):
        """
        Últimos clientes activos creados (sugerencias POS, lista acotada).
        """
        try:
            limit = int(request.GET.get("limit", 20))
        except (TypeError, ValueError):
            limit = 20
        limit = max(1, min(limit, 50))

        queryset = (
            self.get_queryset()
            .filter(activo=True)
            .order_by("-created_at", "-id")[:limit]
        )
        serializer = TerceroDisplaySerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            Tercero,
            tipo_export="excel",
            order_by="ciudad__region__descripcion",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request, Tercero, tipo_export="pdf", order_by="ciudad__region__descripcion"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        campos = self.import_model().destination_model().obtener_campos_importar()
        return Response(
            {
                "fields": [c.titulo for c in campos],
                "validation_hint": (
                    "Tipo de Identificación e Identificación son siempre obligatorios. "
                    "Si el tipo requiere nombre completo: Primer Nombre y Primer Apellido "
                    "son obligatorios; Segundo Nombre y Segundo Apellido son opcionales. "
                    "Si no requiere nombre completo: Razón Social es obligatoria."
                ),
            }
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_tercero"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    def create(self, request):
        """
        Crear un nuevo tercero.
        """
        try:
            import logging

            from ewoa.common.serializers.tercero import TerceroCreateSerializer

            logger = logging.getLogger(__name__)
            serializer = TerceroCreateSerializer(data=request.data)
            result = TerceroService.create_tercero(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            TerceroPermissionError,
            TerceroRequiredFieldError,
            TerceroAlreadyExistsError,
            TerceroCreateError,
            TerceroValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            import logging
            import traceback

            # TerceroError del serializer (Integridad: duplicado identificación/email/tel)
            from ewoa.common.serializers.tercero import (
                TerceroError as SerializerTerceroError,
            )

            if isinstance(e, SerializerTerceroError):
                msg = getattr(e, "message", str(e))
                sol = (
                    getattr(e, "error", None)
                    or "Verifique los datos e intente nuevamente"
                )
                err = {
                    "code": getattr(e, "code", "TER_006"),
                    "message": msg,
                    "solution": sol,
                    "field": getattr(e, "field", "tercero"),
                }
                raw = getattr(e, "raw_error", None)
                if raw:
                    err["detail_interno"] = raw
                detail = {"message": msg, "errors": [err]}
                return Response(detail, status=status.HTTP_400_BAD_REQUEST)
            logger = logging.getLogger(__name__)
            logger.error(f"Error inesperado al crear tercero: {str(e)}")
            logger.error(traceback.format_exc())
            error = TerceroCreateError(
                mensaje=f"Error inesperado: {str(e)}",
                solucion="Verifique los datos e intente nuevamente",
            )
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, pk=None):
        """
        Obtener un tercero completo con todas sus relaciones.
        """
        try:
            result = TerceroService.get_tercero_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            TerceroPermissionError,
            TerceroNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """
        Actualizar un tercero completo con todas sus relaciones.
        """
        try:
            from ewoa.common.serializers.tercero import TerceroCreateSerializer

            instance = Tercero.objects.get(pk=pk)
        except Tercero.DoesNotExist:
            raise TerceroNotFoundError()

        try:
            from ewoa.common.serializers.tercero import TerceroCreateSerializer

            serializer = TerceroCreateSerializer(
                instance, data=request.data, partial=partial
            )
            result = TerceroService.update_tercero(request.user, pk, serializer)
            return Response(result, status=status.HTTP_200_OK)
        except (
            TerceroPermissionError,
            TerceroRequiredFieldError,
            TerceroAlreadyExistsError,
            TerceroUpdateError,
            TerceroValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_tercero"], methods=["POST"])
        ],
    )
    def crear_nuevo_tercero(self, request):
        """
        Endpoint específico para crear terceros desde el frontend.
        """
        try:
            from ewoa.common.serializers.tercero import TerceroCreateSerializer
            from ewoa.common.serializers.tercero import (
                TerceroError as SerializerTerceroError,
            )

            serializer = TerceroCreateSerializer(data=request.data)
            result = TerceroService.create_tercero(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            TerceroPermissionError,
            TerceroRequiredFieldError,
            TerceroAlreadyExistsError,
            TerceroCreateError,
            TerceroValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except SerializerTerceroError as e:
            msg = getattr(e, "message", str(e))
            sol = (
                getattr(e, "error", None) or "Verifique los datos e intente nuevamente"
            )
            err = {
                "code": getattr(e, "code", "TER_006"),
                "message": msg,
                "solution": sol,
                "field": getattr(e, "field", "tercero"),
            }
            raw = getattr(e, "raw_error", None)
            if raw:
                err["detail_interno"] = raw
            detail = {"message": msg, "errors": [err]}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

    @action(
        detail=True,
        methods=["delete"],
        permission_classes=[
            get_dynamic_permissions(["common.delete_tercero"], methods=["DELETE"])
        ],
    )
    def eliminar_a_papelera(self, request, pk=None):
        """
        Eliminar tercero y guardar en papelera.
        """
        try:
            result = TerceroService.delete_tercero(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            TerceroPermissionError,
            TerceroNotFoundError,
            TerceroDeleteError,
            TerceroInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def buscar_etiquetas(self, request):
        """
        Buscar etiquetas existentes para autocompletar.
        """
        try:
            from ewoa.common.models.tercero import Etiqueta

            query = request.GET.get("q", "").strip()
            if not query:
                return Response(
                    {"message": "Parámetro de búsqueda requerido", "data": []},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Buscar etiquetas que contengan el texto
            etiquetas = Etiqueta.objects.filter(descripcion__icontains=query).order_by(
                "descripcion"
            )[:10]

            data = [
                {"id": etiqueta.id, "descripcion": etiqueta.descripcion}
                for etiqueta in etiquetas
            ]

            return Response(
                {"message": "Etiquetas encontradas", "data": data},
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response(
                {"message": "Error al buscar etiquetas", "error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
    )
    def papelera(self, request):
        """
        Listar registros en papelera.
        """
        try:
            from ewoa.common.services.tercero_papelera_services import (
                TerceroPapeleraService,
            )

            page = int(request.GET.get("page", 1))
            page_size = int(request.GET.get("page_size", 20))

            result = TerceroPapeleraService.listar_papelera(page, page_size)

            if result["success"]:
                return Response(result["data"], status=status.HTTP_200_OK)
            else:
                return Response(
                    {
                        "message": result["message"],
                        "error": result.get("error", "TER_006"),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        except Exception as e:
            return Response(
                {"message": "Error al listar papelera", "error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["GET"])
        ],
        url_path="papelera/(?P<papelera_id>[^/.]+)/detalle",
    )
    def detalle_papelera(self, request, papelera_id=None):
        """
        Obtener detalle de un registro en papelera.
        """
        try:
            from ewoa.common.services.tercero_papelera_services import (
                TerceroPapeleraService,
            )

            result = TerceroPapeleraService.obtener_detalle_papelera(papelera_id)

            if result["success"]:
                return Response(result["data"], status=status.HTTP_200_OK)
            else:
                return Response(
                    {
                        "message": result["message"],
                        "error": result.get("error", "TER_006"),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        except Exception as e:
            return Response(
                {"message": "Error al obtener detalle de papelera", "error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_tercero"], methods=["POST"])
        ],
        url_path="papelera/(?P<papelera_id>[^/.]+)/restaurar",
    )
    def restaurar_desde_papelera(self, request, papelera_id=None):
        """
        Restaurar tercero desde papelera.
        """
        try:
            from ewoa.common.services.tercero_papelera_services import (
                TerceroPapeleraService,
            )

            result = TerceroPapeleraService.restaurar_tercero(papelera_id, request.user)

            if result["success"]:
                return Response(
                    {"message": result["message"], "tercero_id": result["tercero_id"]},
                    status=status.HTTP_201_CREATED,
                )
            else:
                return Response(
                    {
                        "message": result["message"],
                        "error": result.get("error", "TER_006"),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        except Exception as e:
            return Response(
                {"message": "Error al restaurar tercero", "error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

    def destroy(self, request, pk=None):
        """
        Eliminar tercero y guardar en papelera automáticamente.
        """
        try:
            result = TerceroService.delete_tercero(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            TerceroPermissionError,
            TerceroNotFoundError,
            TerceroDeleteError,
            TerceroInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tercero"], methods=["POST"])
        ],
        url_path="contratos",
    )
    def contratos(self, request):
        try:
            tercero = request.data.get("tercero_id")
            documento = request.data.get("documento_id")

            if not tercero:
                raise TerceroRequiredFieldError(campo="tercero")

            if not documento:
                raise DocumentoRequiredFieldError(campo="documento_id")

            try:
                documento_obj = Documento.objects.get(id=documento)
            except Documento.DoesNotExist:
                raise DocumentoNotFoundError()

            contratos_obj = TerceroContrato.objects.filter(
                tercero=tercero, activo=True, fecha__lte=documento_obj.fecha
            )

            serializer = TerceroContratoListSerializer(contratos_obj, many=True)
            return Response(
                {"message": "Contratos obtenidos", "data": serializer.data},
                status=status.HTTP_200_OK,
            )

        except (
            TerceroRequiredFieldError,
            TerceroNotFoundError,
            DocumentoRequiredFieldError,
            DocumentoNotFoundError,
        ) as e:
            return Response(
                {"message": "Error al obtener contratos", "error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )


class TipoDeIdentificacionViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TipoDeIdentificacionSerializer
    queryset = TipoDeIdentificacion.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreTipoDeIdentificacion
    service_class = TipoIdentificacionService

    def create(self, request):
        """
        Crear nuevo tipo de identificación.
        """
        try:
            serializer = TipoDeIdentificacionSerializer(data=request.data)
            result = TipoIdentificacionService.create_tipo_identificacion(
                request.user, serializer
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            TipoIdentificacionPermissionError,
            TipoIdentificacionRequiredFieldError,
            TipoIdentificacionDuplicateError,
            TipoIdentificacionCreateError,
            TipoIdentificacionValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """
        Actualizar tipo de identificación existente.
        """
        try:
            instance = TipoDeIdentificacion.objects.get(pk=pk)
        except TipoDeIdentificacion.DoesNotExist:
            raise TipoIdentificacionNotFoundError()

        try:
            serializer = TipoDeIdentificacionSerializer(
                instance, data=request.data, partial=partial
            )
            result = TipoIdentificacionService.update_tipo_identificacion(
                request.user, pk, serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoIdentificacionPermissionError,
            TipoIdentificacionNotFoundError,
            TipoIdentificacionRequiredFieldError,
            TipoIdentificacionDuplicateError,
            TipoIdentificacionUpdateError,
            TipoIdentificacionValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        """
        Eliminar tipo de identificación.
        """
        try:
            result = TipoIdentificacionService.delete_tipo_identificacion(
                request.user, pk
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoIdentificacionPermissionError,
            TipoIdentificacionNotFoundError,
            TipoIdentificacionInUseError,
            TipoIdentificacionDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """
        Listar tipos de identificación con validación de permisos.
        """
        try:
            # Validar permisos antes de listar
            TipoIdentificacionService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except TipoIdentificacionPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """
        Obtener tipo de identificación por ID.
        """
        try:
            result = TipoIdentificacionService.get_tipo_identificacion_by_id(
                request.user, pk
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoIdentificacionPermissionError,
            TipoIdentificacionNotFoundError,
            TipoIdentificacionValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["common.view_tipodeidentificacion"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, TipoDeIdentificacion, tipo_export="excel", order_by="descripcion"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["common.view_tipodeidentificacion"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request, TipoDeIdentificacion, order_by="descripcion"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["common.view_tipodeidentificacion"], methods=["GET"]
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
                ["common.view_tipodeidentificacion"], methods=["GET"]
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
                ["common.add_tipodeidentificacion"], methods=["POST"]
            )
        ],
    )
    def importar(self, request):
        return self._importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["common.view_tipodeidentificacion"], methods=["GET"]
            )
        ],
    )
    def listar_display_name(self, request):
        """Tipos de identificación para formularios (incl.

        codigo_dian).
        """
        queryset = TipoIdentificacionService.queryset_para_listar_formulario()
        serializer = TipoIdentificacionListarFormularioSerializer(queryset, many=True)
        return Response(serializer.data)


class TipoTerceroViewSet(SearchableMixin, CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = TipoTerceroSerializer
    queryset = TipoTercero.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreTipoTercero
    service_class = TipoTerceroService

    def create(self, request, *args, **kwargs):
        """
        Crear un nuevo Tipo de Tercero con validaciones personalizadas.
        """
        try:
            result = TipoTerceroService.create_tipo_tercero(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            TipoTerceroPermissionError,
            TipoTerceroRequiredFieldError,
            TipoTerceroAlreadyExistsError,
            TipoTerceroCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """
        Actualizar un Tipo de Tercero existente.
        """
        try:
            result = TipoTerceroService.update_tipo_tercero(
                request.user, kwargs.get("pk"), request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoTerceroPermissionError,
            TipoTerceroRequiredFieldError,
            TipoTerceroAlreadyExistsError,
            TipoTerceroUpdateError,
            TipoTerceroNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """
        Eliminar un Tipo de Tercero.
        """
        try:
            result = TipoTerceroService.delete_tipo_tercero(
                request.user, kwargs.get("pk")
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TipoTerceroPermissionError,
            TipoTerceroNotFoundError,
            TipoTerceroInUseError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """
        Listar tipos de tercero con validación de permisos.
        """
        try:
            # Validar permisos antes de listar
            TipoTerceroService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except TipoTerceroPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """
        Obtener un tipo de tercero específico.
        """
        try:
            result = TipoTerceroService.get_tipo_tercero_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (TipoTerceroPermissionError, TipoTerceroNotFoundError) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tipotercero"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, TipoTercero, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tipotercero"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, TipoTercero)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tipotercero"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["common.view_tipotercero"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["common.add_tipotercero"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class TerceroTelefonoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TerceroTelefonoSerializer
    queryset = TerceroTelefono.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["telefono"]
    search_date_fields = ["created_at"]
    import_model = ImportarCoreTercero


class TerceroEmailViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TerceroEmailSerializer
    queryset = TerceroEmail.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_fields = ["tercero", "envio_factura_electronica", "notificacion_cartera"]
    pagination_class = CustomPageNumberPagination
    search_fields = ["email"]
    search_date_fields = ["created_at"]


class TerceroDireccionDespachoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TerceroDireccionDespachoSerializer
    queryset = TerceroDireccionDespacho.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["direccion"]
    search_date_fields = ["created_at"]


class TerceroDatoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TerceroDatoSerializer
    queryset = TerceroDato.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["dato"]
    search_date_fields = ["created_at"]


class DianTipoDeImpuestoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = DianTipoDeImpuestoSerializer
    queryset = DianTipoDeImpuesto.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]


class DianResponsabilidadViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = DianResponsabilidadSerializer
    queryset = DianResponsabilidad.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]


class TerceroResponsabilidadDianViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TerceroResponsabilidadDianSerializer
    queryset = TerceroResponsabilidadDian.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]


class TerceroTipoDeImpuestoDianViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = TerceroTipoDeImpuestoDianSerializer
    queryset = TerceroTipoDeImpuestoDian.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]


class EtiquetaViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = EtiquetaDetailSerializer
    queryset = Etiqueta.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]


class NomenclaturaDireccionesDianViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = NomenclaturaDireccionesDianSerializer
    queryset = NomenclaturaDireccionesDian.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = None
    search_fields = ["codigo", "descripcion"]
    search_date_fields = ["created_at"]
