from django.db import models
from django.db.models import Q
from django.utils.translation import gettext as _
from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.dynamic_serializers import create_display_serializer
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.inventory import (
    ImportarInventoryKitComponente,
    ImportarInventoryProducto,
)
from ewoa.inventory.api.filters import ProductoFilter
from ewoa.inventory.errors.errores_datos_predeterminados import (
    DatosPredeterminadosNotFoundError,
    DatosPredeterminadosPermissionError,
    DatosPredeterminadosValidationError,
)
from ewoa.inventory.errors.errores_producto import (
    ProductoError,
    ProductoNotFoundError,
    ProductoPermissionError,
    ProductoValidationError,
)
from ewoa.inventory.errors.errores_producto_kit import (
    KitComponenteAlreadyExistsError,
    KitComponenteCreateError,
    KitComponenteForeignKeyError,
    KitComponenteNotFoundError,
    KitComponentePermissionError,
    KitComponenteRequiredFieldError,
    KitComponenteUpdateError,
    KitComponenteValidationError,
)
from ewoa.inventory.models.productos import (
    KitComponente,
    PrecioEtiqueta,
    Producto,
    ProductoCodigoBarra,
)
from ewoa.inventory.serializers.productos import (
    CodigoBarrasSerializer,
    KitComponenteCreateSerializer,
    KitComponenteReadSerializer,
    KitComponenteSerializer,
    KitComponenteSyncSerializer,
    KitComponenteUpdateSerializer,
    PrecioEtiquetaSerializer,
    ProductoDisplaySerializer,
    ProductoReadSerializer,
    ProductoSerializer,
)
from ewoa.inventory.services.alerta_inventario_service import AlertaInventarioService
from ewoa.inventory.services.datos_predeterminados_services import (
    DatosPredeterminadosService,
)
from ewoa.inventory.services.producto_codigo_barra_helpers import (
    ProductoCodigoBarraHelpers,
)
from ewoa.inventory.services.producto_etiqueta_helpers import ProductoEtiquetaHelpers
from ewoa.inventory.services.producto_kit_services import KitComponenteService
from ewoa.inventory.services.producto_papelera_services import ProductoPapeleraService
from ewoa.inventory.services.producto_saldo_listado_service import (
    ProductoSaldoListadoService,
)
from ewoa.inventory.services.producto_services import ProductoService
from ewoa.inventory.utils.producto_busqueda import q_busqueda_producto_texto
from ewoa.inventory.utils.producto_usar_en_facturacion import (
    aplicar_filtro_usar_en_facturacion_queryset,
    parse_clase_documento_param,
)
from ewoa.utils.permissions import get_dynamic_permissions


class ProductoViewSet(
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = ProductoSerializer
    queryset = (
        Producto.objects.all()
        .select_related(
            "unidad_medida",
            "grupo",
            "subgrupo",
            "tipo_inventario",
            "tarifa_iva",
            "tarifa_inc",
            "tarifa_ibua",
            "tipo_impuesto_licor",
        )
        .prefetch_related("etiquetas", "producto_precio", "producto_codigo_barra")
    )
    read_serializer_class = ProductoReadSerializer
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_class = ProductoFilter
    pagination_class = CustomPageNumberPagination
    search_fields = [
        "descripcion",
        "codigo",
        "referencia",
        "producto_codigo_barra__codigo_barra",
    ]
    search_date_fields = ["created_at"]
    import_model = ImportarInventoryProducto
    service_class = ProductoService

    def get_serializer_class(self):
        if self.action in ["list", "retrieve", "search"]:
            return self.read_serializer_class
        return self.serializer_class

    def get_queryset(self):
        """
        Obtener queryset con filtro por referencia si está presente.
        """
        queryset = super().get_queryset()
        referencia = self.request.query_params.get("referencia")
        if referencia:
            queryset = queryset.filter(referencia=referencia)
        clase_documento = parse_clase_documento_param(
            self.request.query_params.get("clase_documento")
        )
        queryset = aplicar_filtro_usar_en_facturacion_queryset(
            queryset, clase_documento
        )
        if (self.request.query_params.get("search") or "").strip():
            queryset = queryset.distinct()
        return queryset

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["user"] = self.request.user
        if self.action in ["list", "retrieve", "search"]:
            ctx["precio_etiquetas_map"] = {
                e.numero_precio: e.etiqueta for e in PrecioEtiqueta.objects.all()
            }
        return ctx

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Producto, tipo_export="excel", order_by="descripcion"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, Producto, order_by="descripcion")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_producto"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    def create(self, request):
        """
        Crear nuevo producto.
        """
        try:
            data, precios_data, etiquetas_data, codigos_barra_data = (
                ProductoService.extract_request_data(request.data)
            )
            serializer = ProductoSerializer(data=data)
            result = ProductoService.create_producto(
                request.user,
                serializer,
                precios_data,
                etiquetas_data,
                codigos_barra_data,
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except ProductoError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_producto"], methods=["GET"])
        ],
        url_path="siguiente-codigo",
    )
    def siguiente_codigo(self, request):
        """
        Siguiente código sugerido para alta de producto (consecutivo numérico).
        """
        try:
            ProductoService.validate_permissions(request.user, "create")
            return Response(
                {
                    "message": "Código sugerido",
                    "data": {
                        "codigo": ProductoService.obtener_siguiente_codigo_sugerido()
                    },
                },
                status=status.HTTP_200_OK,
            )
        except ProductoError as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, *args, **kwargs):
        """
        Actualizar producto existente.
        """
        try:
            producto = self.get_object()
            (
                data,
                precios_data,
                etiquetas_nuevas,
                etiquetas_removidas,
                codigos_barra_adicionados,
                codigos_barra_removidos,
            ) = ProductoService.extract_update_request_data(request.data)
            serializer = ProductoSerializer(producto, data=data)
            result = ProductoService.update_producto(
                request.user,
                kwargs.get("pk"),
                serializer,
                precios_data,
                etiquetas_nuevas,
                etiquetas_removidas,
                codigos_barra_adicionados,
                codigos_barra_removidos,
            )
            return Response(result, status=status.HTTP_200_OK)
        except ProductoError as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, *args, **kwargs):
        """
        Eliminar producto.
        """
        try:
            result = ProductoService.delete_producto(request.user, kwargs.get("pk"))
            return Response(result, status=status.HTTP_200_OK)
        except ProductoError as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """
        Listar productos con validación de permisos.
        """
        try:
            # Validar permisos antes de listar
            ProductoService.validate_permissions(request.user, "read")
            response = super().list(request, *args, **kwargs)
            results = response.data.get("results")
            if isinstance(results, list):
                ProductoSaldoListadoService.enriquecer_resultados(request.user, results)
                AlertaInventarioService.enriquecer_listado(request.user, results)
            return response
        except ProductoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """
        Obtener producto por ID.
        """
        try:
            # Validar que pk sea numérico
            if pk is not None:
                try:
                    pk = int(pk)
                except (ValueError, TypeError):
                    raise ProductoNotFoundError()

            result = ProductoService.get_producto_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except ProductoError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="search",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def search(self, request):
        """
        Buscar productos usando SearchableMixin.
        """
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def por_etiqueta(self, request):
        """
        Obtener productos que tengan una etiqueta específica.
        """
        try:
            etiqueta = request.query_params.get("etiqueta")

            if not etiqueta:
                raise ProductoValidationError(
                    campo="etiqueta",
                    mensaje="El parámetro 'etiqueta' es requerido",
                    solucion="Proporcione una etiqueta para buscar productos",
                )

            ProductoService.validate_permissions(request.user, "read")

            queryset = self.get_queryset()

            queryset_filtrado = ProductoEtiquetaHelpers.filter_by_etiquetas(
                queryset, [etiqueta]
            )

            # Aplicar paginación
            page = self.paginate_queryset(queryset_filtrado)
            if page is not None:
                serializer = ProductoReadSerializer(
                    page, many=True, context={"request": request}
                )
                return self.get_paginated_response(serializer.data)

            # Si no hay paginación, devolver todos los resultados
            serializer = ProductoReadSerializer(
                queryset_filtrado, many=True, context={"request": request}
            )
            return Response(serializer.data, status=status.HTTP_200_OK)

        except ProductoError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def search_display_name(self, request):
        """Búsqueda por código, descripción, referencia o código de barras.

        Retorna formato simplificado: {"value": id, "display_name": ..., "codigo": ...}
        Paginado: máximo 50 resultados por consulta.
        """
        try:
            ProductoService.validate_permissions(request.user, "read")

            search = (request.query_params.get("search") or "").strip()
            if not search:
                return Response([], status=status.HTTP_200_OK)

            queryset = self.get_queryset()
            clase_documento = parse_clase_documento_param(
                request.query_params.get("clase_documento")
            )
            queryset = aplicar_filtro_usar_en_facturacion_queryset(
                queryset, clase_documento
            )

            from ewoa.core.utils.busqueda_texto import producto_instancia_coincide

            candidatos = list(
                queryset.filter(q_busqueda_producto_texto(search))
                .prefetch_related("producto_codigo_barra")
                .distinct()[:200]
            )
            coincidentes = []
            for producto in candidatos:
                if producto_instancia_coincide(producto, search):
                    coincidentes.append(producto)
                if len(coincidentes) >= 50:
                    break

            serializer = ProductoDisplaySerializer(coincidentes, many=True)
            return Response(serializer.data, status=status.HTTP_200_OK)

        except ProductoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
        url_path="codigo-de-barras/(?P<codigo_barra>[^/.]+)",
    )
    def consultar_codigo_barra(self, request, codigo_barra=None):
        """
        Consultar información de un código de barras por su valor.
        """
        try:
            ProductoService.validate_permissions(request.user, "read")

            if not codigo_barra:
                raise ProductoValidationError(
                    campo="codigo_barra",
                    mensaje="El código de barras es requerido",
                    solucion="Proporcione un código de barras válido",
                )

            data = ProductoCodigoBarraHelpers.get_codigo_barra_info(codigo_barra)

            return Response(
                {
                    "message": "Información de Código de barras",
                    "data": data,
                },
                status=status.HTTP_200_OK,
            )

        except ProductoError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_producto"], methods=["POST"])
        ],
        url_path="papelera/(?P<papelera_id>[0-9]+)/restaurar",
    )
    def restaurar_de_papelera(self, request, papelera_id=None):
        """
        Restaurar producto desde papelera.
        """
        try:
            ProductoService.validate_permissions(request.user, "create")

            if not papelera_id:
                raise ProductoValidationError(
                    campo="papelera_id",
                    mensaje="El parámetro 'papelera_id' es requerido",
                    solucion="Proporcione un ID válido de papelera",
                )

            result = ProductoPapeleraService.restaurar_de_papelera(int(papelera_id))

            return Response(result, status=status.HTTP_200_OK)

        except ProductoError as e:
            return Response(e.detail, status=e.status_code)
        except ValueError:
            raise ProductoValidationError(
                campo="papelera_id",
                mensaje="El ID de papelera debe ser un número válido",
                solucion="Proporcione un ID numérico válido",
            )
        except Exception as e:
            from ewoa.inventory.errors.errores_producto import ProductoDeleteError

            raise ProductoDeleteError(f"Error al restaurar producto: {str(e)}")

    @action(
        detail=False,
        methods=["delete"],
        permission_classes=[
            get_dynamic_permissions(["inventory.delete_producto"], methods=["DELETE"])
        ],
        url_path="papelera/vaciar",
    )
    def vaciar_papelera(self, request):
        """
        Vaciar toda la papelera de productos.
        """
        try:
            ProductoService.validate_permissions(request.user, "delete")

            result = ProductoPapeleraService.vaciar_papelera()

            return Response(result, status=status.HTTP_200_OK)

        except ProductoError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            from ewoa.inventory.errors.errores_producto import ProductoDeleteError

            raise ProductoDeleteError(f"Error al vaciar papelera: {str(e)}")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
        url_path="precios-etiquetas",
    )
    def obtener_precios_etiquetas(self, request):
        """
        Obtener precios y etiquetas de productos.
        """
        try:
            cantidad_precios = 1
            PreciosEtiquetas = PrecioEtiqueta.objects.filter(activo=True).filter(
                numero_precio__lte=cantidad_precios
            )
            serializer = PrecioEtiquetaSerializer(PreciosEtiquetas, many=True)
            return Response(serializer.data, status=status.HTTP_200_OK)
        except Exception as e:
            from ewoa.inventory.errors.errores_producto import ProductoError

            raise ProductoError(f"Error al obtener precios y etiquetas: {str(e)}")

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_producto"], methods=["POST"])
        ],
        url_path="actualizar-precios-etiquetas",
    )
    def actualizar_precios_etiquetas(self, request):
        try:
            precios = request.data  # Se espera una lista

            if not isinstance(precios, list):
                return Response(
                    {"error": "El formato enviado debe ser una lista de objetos."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            resultados = []

            for item in precios:
                numero = item.get("numero_precio")
                etiqueta = item.get("etiqueta", "").strip()

                if not numero or etiqueta == "":
                    return Response(
                        {"error": f"Datos inválidos para item: {item}"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                # Actualizar o crear
                obj, created = PrecioEtiqueta.objects.update_or_create(
                    numero_precio=numero,
                    defaults={"etiqueta": etiqueta, "activo": True},
                )

                resultados.append(
                    {
                        "numero_precio": obj.numero_precio,
                        "etiqueta": obj.etiqueta,
                        "creado": created,
                    }
                )

            return Response(
                {
                    "message": "Precios y etiquetas actualizados correctamente.",
                    "data": resultados,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            from ewoa.inventory.errors.errores_producto import ProductoError

            raise ProductoError(f"Error al actualizar precios y etiquetas: {str(e)}")

    @action(
        detail=False,
        methods=["delete"],
        permission_classes=[
            get_dynamic_permissions(["inventory.delete_producto"], methods=["DELETE"])
        ],
        url_path="papelera/eliminar/(?P<papelera_id>[0-9]+)",
    )
    def eliminar_definitivamente_de_papelera(self, request, papelera_id=None):
        """
        Eliminar definitivamente producto de papelera.
        """
        try:
            ProductoService.validate_permissions(request.user, "delete")

            if not papelera_id:
                raise ProductoValidationError(
                    campo="papelera_id",
                    mensaje="El parámetro 'papelera_id' es requerido",
                    solucion="Proporcione un ID válido de papelera",
                )

            result = ProductoPapeleraService.eliminar_definitivamente(int(papelera_id))

            return Response(result, status=status.HTTP_200_OK)

        except ProductoError as e:
            return Response(e.detail, status=e.status_code)
        except ValueError:
            raise ProductoValidationError(
                campo="papelera_id",
                mensaje="El ID de papelera debe ser un número válido",
                solucion="Proporcione un ID numérico válido",
            )
        except Exception as e:
            from ewoa.inventory.errors.errores_producto import ProductoDeleteError

            raise ProductoDeleteError(f"Error al eliminar definitivamente: {str(e)}")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
        url_path="papelera",
    )
    def listar_papelera(self, request):
        """
        Listar productos en papelera con paginación y filtros.
        """
        try:
            ProductoService.validate_permissions(request.user, "read")

            from ewoa.inventory.models.productos import PapProducto
            from ewoa.inventory.serializers.productos import (
                PapProductoSerializer,
                build_pap_producto_context,
            )

            # Aplicar filtros y búsqueda
            queryset = PapProducto.objects.select_related(
                "unidad_medida",
                "grupo",
                "subgrupo",
                "tipo_inventario",
                "tarifa_iva",
                "tarifa_inc",
                "tarifa_ibua",
            ).order_by("-deleted_at")

            # Búsqueda por código o descripción
            search_query = request.query_params.get("search", None)
            if search_query:
                queryset = queryset.filter(
                    models.Q(codigo__icontains=search_query)
                    | models.Q(descripcion__icontains=search_query)
                )

            # Paginación
            paginator = CustomPageNumberPagination()
            page = paginator.paginate_queryset(queryset, request)

            if page is not None:
                serializer = PapProductoSerializer(
                    page,
                    many=True,
                    context={
                        "request": request,
                        **build_pap_producto_context([o.id for o in page]),
                    },
                )
                return paginator.get_paginated_response(serializer.data)

            rows = list(queryset)
            serializer = PapProductoSerializer(
                rows,
                many=True,
                context={
                    "request": request,
                    **build_pap_producto_context([o.id for o in rows]),
                },
            )
            return Response(
                {
                    "message": "Listado de productos en papelera",
                    "data": serializer.data,
                    "total": queryset.count(),
                },
                status=status.HTTP_200_OK,
            )

        except ProductoError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            from ewoa.inventory.errors.errores_producto import ProductoDeleteError

            raise ProductoDeleteError(f"Error al listar papelera: {str(e)}")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
        url_path="papelera/(?P<papelera_id>[0-9]+)",
    )
    def obtener_de_papelera(self, request, papelera_id=None):
        """
        Obtener un producto específico de la papelera.
        """
        try:
            ProductoService.validate_permissions(request.user, "read")

            if not papelera_id:
                raise ProductoValidationError(
                    campo="papelera_id",
                    mensaje="El parámetro 'papelera_id' es requerido",
                    solucion="Proporcione un ID válido de papelera",
                )

            from ewoa.inventory.models.productos import PapProducto
            from ewoa.inventory.serializers.productos import (
                PapProductoSerializer,
                build_pap_producto_context,
            )

            try:
                pap_producto = PapProducto.objects.select_related(
                    "unidad_medida",
                    "grupo",
                    "subgrupo",
                    "tipo_inventario",
                    "tarifa_iva",
                    "tarifa_inc",
                    "tarifa_ibua",
                ).get(id=int(papelera_id))
            except PapProducto.DoesNotExist:
                raise ProductoNotFoundError(_("Producto no encontrado en papelera"))
            except ValueError:
                raise ProductoValidationError(
                    campo="papelera_id",
                    mensaje="El ID de papelera debe ser un número válido",
                    solucion="Proporcione un ID numérico válido",
                )

            serializer = PapProductoSerializer(
                pap_producto,
                context={
                    "request": request,
                    **build_pap_producto_context([pap_producto.id]),
                },
            )
            return Response(
                {
                    "message": "Producto de papelera obtenido exitosamente",
                    "data": serializer.data,
                },
                status=status.HTTP_200_OK,
            )

        except ProductoError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            from ewoa.inventory.errors.errores_producto import ProductoDeleteError

            raise ProductoDeleteError(
                f"Error al obtener producto de papelera: {str(e)}"
            )

    @action(
        detail=False,
        methods=["put"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_producto"], methods=["PUT"])
        ],
        url_path="datos-predeterminados",
    )
    def datos_predeterminados(self, request):
        """
        Actualizar datos predeterminados de productos.
        """
        try:
            result = DatosPredeterminadosService.update_datos_predeterminados(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            DatosPredeterminadosPermissionError,
            DatosPredeterminadosValidationError,
            DatosPredeterminadosNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
        url_path="datos-predeterminados/mostrar",
    )
    def mostrar_datos_predeterminados(self, request):
        """
        Mostrar datos predeterminados de productos.
        """
        try:
            result = DatosPredeterminadosService.get_datos_predeterminados(request.user)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DatosPredeterminadosPermissionError,
            DatosPredeterminadosValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
        url_path="multiple-display-names",
    )
    def multiple_display_names(self, request):
        """Obtiene múltiples productos por IDs y los devuelve en formato
        ValueDisplayName.

        Query params:
            ids: Lista de IDs separados por comas (ej: ?ids=1,2,3,4,5)

        Returns:
            Array de objetos con formato:
            [
                {
                    "value": 1,
                    "display_name": "Producto 1 - PROD001"
                },
                ...
            ]
        """
        try:
            # Validar permisos
            ProductoService.validate_permissions(request.user, "read")

            # Obtener IDs del query parameter
            ids_param = request.query_params.get("ids", "").strip()

            # Si no hay IDs, devolver array vacío
            if not ids_param:
                return Response([], status=status.HTTP_200_OK)

            # Parsear IDs: separar por comas y limpiar
            ids_str_list = [
                id_str.strip() for id_str in ids_param.split(",") if id_str.strip()
            ]

            # Convertir a enteros y filtrar IDs inválidos
            ids_list = []
            for id_str in ids_str_list:
                try:
                    product_id = int(id_str)
                    if product_id > 0:  # Solo IDs positivos
                        ids_list.append(product_id)
                except (ValueError, TypeError):
                    # Ignorar IDs inválidos
                    continue
            # Eliminar duplicados manteniendo el orden
            seen = set()
            unique_ids = []
            for product_id in ids_list:
                if product_id not in seen:
                    seen.add(product_id)
                    unique_ids.append(product_id)

            # Si no hay IDs válidos, devolver array vacío
            if not unique_ids:
                return Response([], status=status.HTTP_200_OK)

            # Obtener productos en una sola consulta
            productos = Producto.objects.filter(id__in=unique_ids).only(
                "id", "descripcion", "codigo", "referencia"
            )

            # Crear un diccionario para acceso rápido por ID
            productos_dict = {producto.id: producto for producto in productos}

            # Construir respuesta manteniendo el orden de los IDs proporcionados
            result = []
            for product_id in unique_ids:
                if product_id in productos_dict:
                    producto = productos_dict[product_id]
                    result.append(
                        {
                            "value": producto.id,
                            "display_name": producto.display_name,
                        }
                    )

            return Response(result, status=status.HTTP_200_OK)

        except ProductoPermissionError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            # En caso de error inesperado, devolver array vacío en lugar de error
            # para no romper el frontend
            return Response([], status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
        url_path="search-display-name-filter-kit",
    )
    def search_display_name_filter_kit(self, request):
        """Búsqueda de productos por descripción con filtro obligatorio por es_kit.

        Query params:
            search: Texto a buscar en la descripción (opcional)
            es_kit: Filtrar por productos kit (true/false, 1/0, "true"/"false").
                    Parámetro obligatorio.

        Returns:
            Array de objetos con formato:
            [
                {
                    "value": 1,
                    "display_name": "PROD001 - Producto 1"
                },
                ...
            ]
        """
        try:
            # Validar permisos
            ProductoService.validate_permissions(request.user, "read")

            # Obtener parámetros
            search = request.query_params.get("search", None)
            es_kit_param = request.query_params.get("es_kit", None)

            # Validar que es_kit sea obligatorio
            if es_kit_param is None:
                return Response(
                    {
                        "detail": "El parámetro 'es_kit' es obligatorio. Use 'true' para filtrar kits o 'false' para filtrar productos que no son kits."
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Obtener queryset base
            queryset = self.get_queryset()
            clase_documento = parse_clase_documento_param(
                request.query_params.get("clase_documento")
            )
            queryset = aplicar_filtro_usar_en_facturacion_queryset(
                queryset, clase_documento
            )

            # Convertir el parámetro a booleano y filtrar
            es_kit_value = es_kit_param.lower() in ("true", "1", "yes", "si", "sí")
            queryset = queryset.filter(es_kit=es_kit_value)

            # Filtrar por búsqueda si se proporciona
            if search:
                queryset = queryset.filter(q_busqueda_producto_texto(search)).distinct()

            queryset = queryset[:50]

            # Usar el serializador de display dinámico
            SearchSerializer = create_display_serializer(Producto)
            serializer = SearchSerializer(queryset, many=True)

            return Response(serializer.data, status=status.HTTP_200_OK)

        except ProductoPermissionError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            return Response(
                {"detail": f"Error al buscar productos: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class KitComponenteViewSet(
    SearchableMixin,
    CustomModelViewSet,
):
    serializer_class = KitComponenteSerializer
    queryset = KitComponente.objects.all().select_related(
        "producto_kit",
        "producto_componente",
    )
    read_serializer_class = KitComponenteReadSerializer
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = [
        "producto_kit__descripcion",
        "producto_componente__descripcion",
        "producto_kit__codigo",
        "producto_componente__codigo",
    ]
    search_date_fields = ["created_at"]
    import_model = ImportarInventoryKitComponente
    service_class = KitComponenteService

    def get_serializer_class(self):
        if self.action in ["list", "retrieve", "search"]:
            return self.read_serializer_class
        return self.serializer_class

    def create(self, request):
        """
        Crear nuevo kit con componentes.
        """
        try:
            serializer = KitComponenteCreateSerializer(data=request.data)
            result = KitComponenteService.create_producto_kit(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            KitComponentePermissionError,
            KitComponenteRequiredFieldError,
            KitComponenteAlreadyExistsError,
            KitComponenteForeignKeyError,
            KitComponenteValidationError,
            KitComponenteCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["put"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_kitcomponente"], methods=["PUT"])
        ],
        url_path="componentes/(?P<componente_id>[^/.]+)",
    )
    def actualizar_componente(self, request, pk=None, componente_id=None):
        """
        Actualizar componente específico de un kit.
        """
        try:
            serializer = KitComponenteUpdateSerializer(data=request.data)
            result = KitComponenteService.update_componente_kit(
                request.user, componente_id, serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            KitComponentePermissionError,
            KitComponenteRequiredFieldError,
            KitComponenteNotFoundError,
            KitComponenteForeignKeyError,
            KitComponenteValidationError,
            KitComponenteUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["delete"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.delete_kitcomponente"], methods=["DELETE"]
            )
        ],
        url_path="componentes/(?P<componente_id>[^/.]+)",
    )
    def eliminar_componente(self, request, componente_id=None):
        """
        Eliminar componente específico de un kit.
        """
        try:
            result = KitComponenteService.delete_componente_kit(
                request.user, componente_id
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            KitComponentePermissionError,
            KitComponenteNotFoundError,
            KitComponenteUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["put"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_kitcomponente"], methods=["PUT"])
        ],
        url_path="sync-componentes",
    )
    def sync_componentes(self, request, pk=None):
        """
        Sincronizar todos los componentes de un kit (actualizar, crear y eliminar)
        """
        try:
            serializer = KitComponenteSyncSerializer(
                data=request.data.get("componentes", []), many=True
            )
            serializer.is_valid(raise_exception=True)
            result = KitComponenteService.sync_componentes_kit(
                request.user, pk, serializer.validated_data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            KitComponentePermissionError,
            KitComponenteRequiredFieldError,
            KitComponenteNotFoundError,
            KitComponenteForeignKeyError,
            KitComponenteValidationError,
            KitComponenteUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        """
        Obtener información de un kit específico.
        """
        try:
            # Validar que pk sea numérico
            if pk is not None:
                try:
                    pk = int(pk)
                except (ValueError, TypeError):
                    raise KitComponenteNotFoundError()

            result = KitComponenteService.get_kit_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            KitComponentePermissionError,
            KitComponenteNotFoundError,
            KitComponenteValidationError,
            KitComponenteUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        """
        Eliminar kit.
        """
        try:
            result = KitComponenteService.delete_producto_kit(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            KitComponentePermissionError,
            KitComponenteNotFoundError,
            KitComponenteValidationError,
            KitComponenteUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="search",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_kitcomponente"], methods=["GET"])
        ],
    )
    def search(self, request):
        """
        Buscar kits usando SearchableMixin.
        """
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_kitcomponente"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, KitComponente, tipo_export="excel", order_by="cantidad"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_kitcomponente"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, KitComponente, order_by="cantidad")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_kitcomponente"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_kitcomponente"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_kitcomponente"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class CodigoBarrasViewSet(CustomModelViewSet, SearchableMixin):
    serializer_class = CodigoBarrasSerializer
    queryset = ProductoCodigoBarra.objects.select_related("producto").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = [
        "producto__descripcion",
        "codigo_barra",
    ]
    search_date_fields = ["created_at"]
