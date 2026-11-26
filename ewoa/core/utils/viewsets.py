from django.db import transaction
from django.db.models.deletion import ProtectedError
from django_filters import rest_framework as rf_filters
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.common.services.delete_many_service import (
    DeleteManyFailedError,
    DeleteManyService,
)
from ewoa.core.models.mixins import (
    obtener_excel_base_de_campos,
    serializar_titulos_campos_importar,
)
from ewoa.core.utils.common_actions import CommonActionsMixin
from ewoa.core.utils.dynamic_serializers import (
    create_display_serializer,
    create_model_serializer,
)
from ewoa.core.utils.validators import clean_error_response
from ewoa.importer.utils import add_or_create_from_excel_handling_exceptions
from ewoa.utils.api_error_sanitizer import (
    sanitize_api_error_payload,
    should_expose_technical_errors,
)


class DeleteMixin(mixins.DestroyModelMixin):
    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            error_message = "El objeto no puede ser eliminado porque está siendo utilizado por otros elementos."
            return Response(
                {"error": error_message},
                status=status.HTTP_400_BAD_REQUEST,
            )


class DeleteAllMixin:
    """
    Mixin que proporciona un endpoint delete-all dinámico para eliminar todos los registros
    de un modelo.

    Requisitos:
    - La vista debe definir 'service_class' apuntando al servicio correspondiente
    - El servicio debe tener un método 'delete_all(request)' implementado

    Uso:
    class MiViewSet(CustomModelViewSet):
        service_class = MiService  # Requerido
        # ... resto de la configuración
    """

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)

        # Registrar dinámicamente el endpoint delete_all si no está ya definido
        if not hasattr(cls, "delete_all") or cls.delete_all.__name__ == "delete_all":
            # Crear el método delete_all dinámicamente
            def delete_all(self, request):
                """Endpoint dinámico para eliminar todos los registros del modelo.

                Utiliza el service_class definido en la vista para ejecutar la lógica de
                negocio.
                """
                try:
                    with transaction.atomic():
                        service_class = self._get_service_class()

                        # Verificar que el servicio tiene el método delete_all
                        if not hasattr(service_class, "delete_all"):
                            return Response(
                                {
                                    "error": f"El servicio {service_class.__name__} no tiene implementado el método delete_all"
                                },
                                status=status.HTTP_501_NOT_IMPLEMENTED,
                            )

                        # Ejecutar el método delete_all del servicio
                        result = service_class.delete_all(request)
                        return Response(result, status=status.HTTP_200_OK)

                except AttributeError as e:
                    return Response(
                        {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
                    )
                except Exception as e:
                    # Capturar errores específicos del servicio si tienen el atributo detail y status_code
                    if hasattr(e, "detail") and hasattr(e, "status_code"):
                        return Response(e.detail, status=e.status_code)

                    # Error genérico
                    return Response(
                        {"error": f"Error interno del servidor: {str(e)}"},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    )

            # Aplicar el decorador @action dinámicamente
            delete_all = action(
                detail=False,
                methods=["post"],
                permission_classes=[DjangoModelPermissions],
            )(delete_all)

            # Asignar el método a la clase
            cls.delete_all = delete_all

    def _get_service_class(self):
        """
        Obtener la clase de servicio correspondiente al modelo.
        """
        if not hasattr(self, "service_class"):
            raise AttributeError(
                f"La vista {self.__class__.__name__} debe definir 'service_class' "
                f"para usar el endpoint delete_all"
            )
        return self.service_class


class DeleteManyMixin:
    """Mixin que expone POST /delete-many/ con body {"ids": [1, 2, 3]}.

    Usa service_class.delete_many(request) si existe; si no, resuelve el método
    delete/delete_* del servicio (p. ej. delete_producto, delete_grupo).
    """

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)

        if not hasattr(cls, "delete_many") or cls.delete_many.__name__ == "delete_many":

            def delete_many(self, request):
                try:
                    service_class = self._get_service_class()

                    if hasattr(service_class, "delete_many"):
                        result = service_class.delete_many(request)
                    else:
                        model_name_plural = None
                        queryset = getattr(self, "queryset", None)
                        if queryset is not None:
                            model_name_plural = queryset.model._meta.verbose_name_plural
                        result = DeleteManyService.delete_many_for_service(
                            request,
                            service_class,
                            model_name_plural=model_name_plural,
                        )

                    status_code = (
                        status.HTTP_200_OK
                        if result.get("data", {}).get("no_eliminados", 0) == 0
                        else status.HTTP_207_MULTI_STATUS
                    )
                    return Response(result, status=status_code)

                except DeleteManyFailedError as exc:
                    return Response(exc.payload, status=exc.status_code)
                except ValueError as exc:
                    return Response(
                        {"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST
                    )
                except AttributeError as exc:
                    return Response(
                        {"error": str(exc)}, status=status.HTTP_501_NOT_IMPLEMENTED
                    )
                except Exception as exc:
                    if hasattr(exc, "detail") and hasattr(exc, "status_code"):
                        return Response(exc.detail, status=exc.status_code)
                    return Response(
                        {"error": f"Error interno del servidor: {str(exc)}"},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    )

            delete_many = action(
                detail=False,
                methods=["post"],
                url_path="delete-many",
                permission_classes=[DjangoModelPermissions],
            )(delete_many)

            cls.delete_many = delete_many


class CustomModelViewSet(
    CommonActionsMixin,
    DeleteAllMixin,
    DeleteManyMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    DeleteMixin,
    mixins.ListModelMixin,
    GenericViewSet,
):
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = "ewoa.common.views.common.CustomPageNumberPagination"
    permission_classes = [DjangoModelPermissions]

    def get_queryset(self):
        """
        Orden por defecto global para listados:
        - Si el cliente NO envía `ordering`, devolver primero lo más reciente.
        - Prioriza `created_at` y usa `id` como respaldo.
        """
        queryset = super().get_queryset()

        request = getattr(self, "request", None)
        ordering_param = None
        if request is not None:
            ordering_param = request.query_params.get("ordering")

        # Respetar orden explícito enviado por el frontend.
        if ordering_param:
            return queryset

        model = getattr(queryset, "model", None)
        if model is None:
            return queryset

        field_names = {field.name for field in model._meta.get_fields()}

        if "created_at" in field_names:
            return queryset.order_by("-created_at", "-id")
        if "id" in field_names:
            return queryset.order_by("-id")

        return queryset

    def finalize_response(self, request, response, *args, **kwargs):
        """
        Finaliza la respuesta y limpia los mensajes de error antes de enviarla.
        """
        # Procesar respuestas de error (status >= 400)
        if response.status_code >= 400:
            if isinstance(response, Response) and hasattr(response, "data"):
                if isinstance(response.data, dict):
                    cleaned_data = clean_error_response(response.data)
                    response.data = sanitize_api_error_payload(
                        cleaned_data,
                        status_code=response.status_code,
                        expose_technical=should_expose_technical_errors(request),
                    )
                    # Forzar re-renderizado
                    if hasattr(response, "_is_rendered"):
                        response._is_rendered = False

        return super().finalize_response(request, response, *args, **kwargs)

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)

        # Si no tiene serializer_class definido, crear uno dinámico
        if not hasattr(cls, "serializer_class") and hasattr(cls, "queryset"):
            cls.serializer_class = create_model_serializer(cls.queryset.model)

        # Si no tiene display_serializer_class definido, crear uno dinámico
        if not hasattr(cls, "display_serializer_class") and hasattr(cls, "queryset"):
            cls.display_serializer_class = create_display_serializer(cls.queryset.model)

    def _get_import_model(self):
        if hasattr(self, "import_table"):
            return self.import_model(table=self.import_table)
        return self.import_model()

    def _get_campos_importar(self, request):
        if self.import_model is None:
            return Response(
                {"error": "No se ha definido el modelo de importación"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        campos = self._get_import_model().destination_model().obtener_campos_importar()
        return Response({"fields": serializar_titulos_campos_importar(campos)})

    def _get_excel_base_importar(self, request):
        if self.import_model is None:
            return Response(
                {"error": "No se ha definido el modelo de importación"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        import_model = self._get_import_model()
        modelo = import_model.destination_model()
        campos = modelo.obtener_campos_importar()
        return obtener_excel_base_de_campos(
            campos,
            modelo._meta.verbose_name,
            modelo_cls=modelo,
            request=request,
        )

    def _importar(self, request):
        if not hasattr(self, "import_model") or self.import_model is None:
            return Response(
                {
                    "message": "Problemas con el archivo",
                    "errors": [
                        {
                            "code": "IMP_000",
                            "message": "No se ha definido el modelo de importación",
                            "solution": "Contacte al administrador del sistema",
                            "field": "configuracion",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        success, error_response, contadores = (
            add_or_create_from_excel_handling_exceptions(
                request=request,
                import_model=self.import_model,
                table=getattr(self, "import_table", None),
            )
        )

        # Si hubo errores de validación del archivo, retornar formato de error
        if not success and error_response:
            return Response(error_response, status=status.HTTP_400_BAD_REQUEST)

        # Si el proceso se completó (con o sin errores), retornar formato de éxito
        response_data = {
            "message": "Proceso de importación finalizada",
            "data": contadores,
        }

        return Response(response_data)


class CustomModelReadViewSet(
    mixins.RetrieveModelMixin,
    mixins.ListModelMixin,
    GenericViewSet,
):
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = "ewoa.common.views.common.CustomPageNumberPagination"
    permission_classes = [DjangoModelPermissions]

    def get_queryset(self):
        """
        Orden por defecto global para listados read-only:
        - Si el cliente NO envía `ordering`, devolver primero lo más reciente.
        - Prioriza `created_at` y usa `id` como respaldo.
        """
        queryset = super().get_queryset()

        request = getattr(self, "request", None)
        ordering_param = None
        if request is not None:
            ordering_param = request.query_params.get("ordering")

        # Respetar orden explícito enviado por el frontend.
        if ordering_param:
            return queryset

        model = getattr(queryset, "model", None)
        if model is None:
            return queryset

        field_names = {field.name for field in model._meta.get_fields()}

        if "created_at" in field_names:
            return queryset.order_by("-created_at", "-id")
        if "id" in field_names:
            return queryset.order_by("-id")

        return queryset


class BadRequest(Exception):
    pass
