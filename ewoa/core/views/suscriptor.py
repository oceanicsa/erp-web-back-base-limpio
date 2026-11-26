from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.forms.models import model_to_dict
from django_filters import rest_framework as rf_filters
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.pais import Ciudad
from ewoa.common.models.regimen import Regimen
from ewoa.common.serializers.actividad_economica import (
    ActividadEconomicaDisplaySerializer,
)
from ewoa.common.serializers.pais import (
    CiudadReadSerializer,
    PaisReadSerializer,
    RegionSerializer,
)
from ewoa.common.serializers.regimen import RegimenDisplaySerializer
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.DynamicMixins import DynamicFormViewMixin
from ewoa.core.models.mixins import FormMetadataMixin, SearchableMixin
from ewoa.core.models.suscriptor import (
    Suscriptor,
    SuscriptorContacto,
    SuscriptorEmpresa,
    SuscriptorRestriccion,
)
from ewoa.core.serializers.suscriptor import (
    SuscriptorContactoDisplaySerializer,
    SuscriptorContactoReadSerializer,
    SuscriptorContactoSerializer,
    SuscriptorDisplaySerializer,
    SuscriptorEmpresaDisplaySerializer,
    SuscriptorEmpresaMoverSerializer,
    SuscriptorEmpresaReadSerializer,
    SuscriptorEmpresaSerializer,
    SuscriptorReadSerializer,
    SuscriptorRestriccionDisplaySerializer,
    SuscriptorRestriccionReadSerializer,
    SuscriptorRestriccionSerializer,
    SuscriptorSerializer,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.validators import handle_errors
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.core import (
    ImportarCoreSuscriptor,
    ImportarCoreSuscriptorContacto,
    ImportarCoreSuscriptorEmpresa,
    ImportarCoreSuscriptorRestriccion,
)
from ewoa.utils.permissions import get_dynamic_permissions


class SuscriptorViewSet(
    FormMetadataMixin,
    DynamicFormViewMixin,
    CustomModelViewSet,
    viewsets.ModelViewSet,
    SearchableMixin,
):
    serializer_class = SuscriptorSerializer
    queryset = Suscriptor.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["identificacion", "nombre", "telefono", "email"]
    import_model = ImportarCoreSuscriptor

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return SuscriptorReadSerializer
        return SuscriptorSerializer

    def create(self, request, *args, **kwargs):
        try:
            serializer = self.get_serializer(data=request.data)

            serializer.is_valid(raise_exception=True)
            return super().create(request, *args, **kwargs)

        except DRFValidationError as e:
            # Aquí retornas directamente el detalle del error como diccionario
            return Response(e.detail, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            # Solo aquí capturas errores inesperados
            return Response({"errores": [str(e)]}, status=status.HTTP_400_BAD_REQUEST)

    def destroy(self, request, *args, **kwargs):
        try:
            super().destroy(request, *args, **kwargs)
            return Response(
                {"message": "Suscriptor eliminado"}, status=status.HTTP_200_OK
            )
        except ProtectedError:
            errores = [
                "No se puede eliminar porque está relacionado con otros registros."
            ]
            return Response({"errores": errores}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            errores = [str(e)]
            return Response({"errores": errores}, status=status.HTTP_400_BAD_REQUEST)

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor"], methods=["GET"])
        ],
    )
    def get_data(self, request, pk=None):
        suscriptor = self.get_object()

        ciudad = suscriptor.ciudad
        Region = getattr(ciudad, "Region", None)
        pais = getattr(Region, "pais", None)

        data = {
            "suscriptor": SuscriptorSerializer(suscriptor).data,
            "Region_campo": Region.id if Region else None,
            "pais_campo": pais.id if pais else None,
            "ciudad_item": CiudadReadSerializer(ciudad).data if ciudad else [],
            "Region_item": RegionSerializer(Region).data if Region else [],
            "pais_item": PaisReadSerializer(pais).data if pais else [],
            "regimen_item": (
                RegimenDisplaySerializer(suscriptor.regimen).data
                if suscriptor.regimen
                else []
            ),
            "actividad_economica_item": (
                ActividadEconomicaDisplaySerializer(suscriptor.actividad_economica).data
                if suscriptor.actividad_economica
                else []
            ),
        }

        return Response(data)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor"], methods=["GET"])
        ],
    )
    def suscriptor_display_name(self, request):
        queryset = self.get_queryset().all()
        serializer = SuscriptorDisplaySerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.change_suscriptor_empresa"], methods=["POST"]
            )
        ],
    )
    def suscriptores_fusionar(self, request, pk=None):
        """Fusiona todas las empresas activas de un suscriptor origen a un suscriptor
        destino.

        Elimina el suscriptor origen después de transferir las empresas. El suscriptor
        destino debe estar activo.
        """
        suscriptor_origen_id = pk
        suscriptor_destino_id = request.data.get("suscriptor_destino_id")

        if not suscriptor_origen_id or not suscriptor_destino_id:
            return Response(
                {
                    "error": (
                        "Suscriptor origen no proporcionado o "
                        "suscriptor destino no proporcionado"
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            suscriptor_origen_obj = Suscriptor.objects.prefetch_related("empresas").get(
                id=suscriptor_origen_id
            )
            suscriptor_destino_obj = Suscriptor.objects.get(id=suscriptor_destino_id)
        except Suscriptor.DoesNotExist:
            return Response(
                {"error": "El suscriptor destino o origen no existe"},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            with transaction.atomic():
                suscriptor_origen_obj.fusionar_empresas_en(suscriptor_destino_obj)
                response_data = {
                    "suscriptor_origen": suscriptor_origen_obj,
                    "suscriptor_destino": suscriptor_destino_obj,
                }
                serializer = SuscriptorEmpresaMoverSerializer(response_data)
                return Response(serializer.data, status=status.HTTP_200_OK)
        except ValidationError as e:
            return Response({"error": handle_errors(e)}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, Suscriptor)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_suscriptor"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class SuscriptorEmpresaViewSet(
    FormMetadataMixin,
    DynamicFormViewMixin,
    CustomModelViewSet,
    viewsets.ModelViewSet,
):
    serializer_class = SuscriptorEmpresaSerializer
    queryset = SuscriptorEmpresa.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["nit", "razon_social", "telefono", "email"]
    import_model = ImportarCoreSuscriptorEmpresa

    def get_queryset(self):
        queryset = super().get_queryset()
        suscriptor_id = self.request.query_params.get("suscriptor", None)
        if suscriptor_id:
            queryset = queryset.filter(suscriptor=suscriptor_id)
        return queryset

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return SuscriptorEmpresaReadSerializer
        return SuscriptorEmpresaSerializer

    def create(self, request, *args, **kwargs):
        try:
            serializer = self.get_serializer(data=request.data)
            if not serializer.is_valid():
                return Response(
                    {"error": handle_errors(serializer.errors)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return super().create(request, *args, **kwargs)
        except ValidationError as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )

    def update(self, request, *args, **kwargs):
        try:
            partial = kwargs.pop("partial", False)
            instance = self.get_object()
            serializer = self.get_serializer(
                instance, data=request.data, partial=partial
            )

            if not serializer.is_valid():
                return Response(
                    {"error": handle_errors(serializer.errors)},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            return super().update(request, *args, **kwargs)

        except ValidationError as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )

    def destroy(self, request, *args, **kwargs):
        try:
            super().destroy(request, *args, **kwargs)
            return Response(
                {"message": "Suscriptor empresa eliminado"}, status=status.HTTP_200_OK
            )
        except ProtectedError:
            errores = [
                "No se puede eliminar porque está relacionado con otros registros."
            ]
            return Response({"errores": errores}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            errores = [str(e)]
            return Response({"errores": errores}, status=status.HTTP_400_BAD_REQUEST)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor_empresa"], methods=["GET"])
        ],
    )
    def suscriptor_display_name(self, request):
        queryset = self.get_queryset().all()
        serializer = SuscriptorEmpresaDisplaySerializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.change_suscriptor_empresa"], methods=["POST"]
            )
        ],
    )
    def suscriptor_empresa_transformar(self, request, pk=None):
        suscriptor_empresa_id = pk

        if not suscriptor_empresa_id:
            return Response(
                {"error": "ID de suscriptor empresa no proporcionado"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                empresa = SuscriptorEmpresa.objects.get(id=suscriptor_empresa_id)

                suscriptor = empresa.transformar_empresa()
                serializer = SuscriptorSerializer(suscriptor)

                return Response(serializer.data, status=status.HTTP_200_OK)

        except SuscriptorEmpresa.DoesNotExist:
            return Response(
                {"error": "No se encontró la empresa suscriptora especificada"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValidationError as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.change_suscriptor_empresa"], methods=["POST"]
            )
        ],
    )
    def suscriptor_empresa_mover(self, request, pk=None):
        suscriptor_empresa_id = pk
        suscriptor_destino_id = request.data.get("suscriptor_id")

        if not suscriptor_empresa_id or not suscriptor_destino_id:
            return Response(
                {
                    "error": (
                        "Suscriptor empresa no proporcionado o "
                        "suscriptor destino no proporcionado"
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            suscriptor_destino_obj = Suscriptor.objects.get(id=suscriptor_destino_id)
        except Suscriptor.DoesNotExist:
            return Response(
                {"error": "El suscriptor origen no existe"},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            with transaction.atomic():
                # create_log_manual(
                #     request,
                #     "MOVER_EMPRESA_SUSCRIPTOR",
                #     suscriptor_empresa_id=suscriptor_empresa_id,
                #     suscriptor_origen_id=suscriptor_origen,
                # )
                suscriptor_destino_obj.validar_suscriptor_activo()
                empresa = SuscriptorEmpresa.objects.select_related("suscriptor").get(
                    id=suscriptor_empresa_id
                )

                empresa_creada = empresa.mover_empresa_a_suscriptor(
                    suscriptor_destino_obj
                )

                response_data = {
                    "suscriptor_origen": empresa.suscriptor,
                    "suscriptor_destino": suscriptor_destino_obj,
                    "empresa_creada": empresa_creada,
                    "empresa_eliminada": empresa,
                }

                serializer = SuscriptorEmpresaMoverSerializer(response_data)
                return Response(serializer.data, status=status.HTTP_200_OK)

        except SuscriptorEmpresa.DoesNotExist:
            return Response(
                {"error": "No se encontró la empresa suscriptora especificada"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValidationError as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor_empresa"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, SuscriptorEmpresa)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor_empresa"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor_empresa"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_suscriptor_empresa"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    def obtener_datos_empresa(self, empresa, suscriptor_origen):
        datos_empresa = model_to_dict(empresa)
        datos_empresa["suscriptor"] = suscriptor_origen
        datos_empresa.pop("id", None)
        datos_empresa.pop("bd_host", None)
        datos_empresa.pop("bd_schema", None)
        datos_empresa.pop("bd_port", None)

        # Convertir IDs a objetos para campos relacionados con manejo de errores
        if "ciudad" in datos_empresa and datos_empresa["ciudad"]:
            try:
                datos_empresa["ciudad"] = Ciudad.objects.get(id=datos_empresa["ciudad"])
            except ObjectDoesNotExist:
                datos_empresa["ciudad"] = None

        if "regimen" in datos_empresa and datos_empresa["regimen"]:
            try:
                datos_empresa["regimen"] = Regimen.objects.get(
                    id=datos_empresa["regimen"]
                )
            except ObjectDoesNotExist:
                datos_empresa["regimen"] = None

        if (
            "actividad_economica" in datos_empresa
            and datos_empresa["actividad_economica"]
        ):
            try:
                datos_empresa["actividad_economica"] = ActividadEconomica.objects.get(
                    id=datos_empresa["actividad_economica"]
                )
            except ObjectDoesNotExist:
                datos_empresa["actividad_economica"] = None

        return datos_empresa


class SuscriptorContactoViewSet(
    FormMetadataMixin,
    DynamicFormViewMixin,
    CustomModelViewSet,
    viewsets.ModelViewSet,
):
    serializer_class = SuscriptorContactoSerializer
    queryset = SuscriptorContacto.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["nombre", "email"]
    import_model = ImportarCoreSuscriptorContacto

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return SuscriptorContactoReadSerializer
        return SuscriptorContactoSerializer

    def create(self, request, *args, **kwargs):
        try:
            serializer = self.get_serializer(data=request.data)
            if not serializer.is_valid():
                return Response(
                    {"error": handle_errors(serializer.errors)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return super().create(request, *args, **kwargs)
        except ValidationError as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )

    def update(self, request, *args, **kwargs):
        try:
            partial = kwargs.pop("partial", False)
            instance = self.get_object()
            serializer = self.get_serializer(
                instance, data=request.data, partial=partial
            )

            if not serializer.is_valid():
                return Response(
                    {"error": handle_errors(serializer.errors)},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            return super().update(request, *args, **kwargs)

        except ValidationError as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )

    def destroy(self, request, *args, **kwargs):
        try:
            super().destroy(request, *args, **kwargs)
            return Response(
                {"message": "Suscriptor contacto eliminado"}, status=status.HTTP_200_OK
            )
        except ProtectedError:
            errores = [
                "No se puede eliminar porque está relacionado con otros registros."
            ]
            return Response({"errores": errores}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            errores = [str(e)]
            return Response({"errores": errores}, status=status.HTTP_400_BAD_REQUEST)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor_contacto"], methods=["GET"])
        ],
    )
    def suscriptor_display_name(self, request):
        queryset = self.get_queryset().all()
        serializer = SuscriptorContactoDisplaySerializer(queryset, many=True)
        return Response(serializer.data)

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor_contacto"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, SuscriptorContacto)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor_contacto"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_suscriptor_contacto"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_suscriptor_contacto"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class SuscriptorRestriccionViewSet(
    FormMetadataMixin,
    DynamicFormViewMixin,
    CustomModelViewSet,
    viewsets.ModelViewSet,
):
    serializer_class = SuscriptorRestriccionSerializer
    queryset = SuscriptorRestriccion.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["suscriptor__identificacion"]
    import_model = ImportarCoreSuscriptorRestriccion

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return SuscriptorRestriccionReadSerializer
        return SuscriptorRestriccionSerializer

    def create(self, request, *args, **kwargs):
        try:
            serializer = self.get_serializer(data=request.data)
            if not serializer.is_valid():
                return Response(
                    {"error": handle_errors(serializer.errors)},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return super().create(request, *args, **kwargs)
        except ValidationError as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )

    def update(self, request, *args, **kwargs):
        try:
            partial = kwargs.pop("partial", False)
            instance = self.get_object()
            serializer = self.get_serializer(
                instance, data=request.data, partial=partial
            )

            if not serializer.is_valid():
                return Response(
                    {"error": handle_errors(serializer.errors)},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            return super().update(request, *args, **kwargs)

        except ValidationError as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            return Response(
                {"error": handle_errors(e)}, status=status.HTTP_400_BAD_REQUEST
            )

    def destroy(self, request, *args, **kwargs):
        try:
            super().destroy(request, *args, **kwargs)
            return Response(
                {"message": "Suscriptor restricción eliminado"},
                status=status.HTTP_200_OK,
            )
        except ProtectedError:
            errores = [
                "No se puede eliminar porque está relacionado con otros registros."
            ]
            return Response({"errores": errores}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            errores = [str(e)]
            return Response({"errores": errores}, status=status.HTTP_400_BAD_REQUEST)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.view_suscriptor_restriccion"], methods=["GET"]
            )
        ],
    )
    def suscriptor_display_name(self, request):
        queryset = self.get_queryset().all()
        serializer = SuscriptorRestriccionDisplaySerializer(queryset, many=True)
        return Response(serializer.data)

    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.view_suscriptor_restriccion"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, SuscriptorRestriccion)

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.view_suscriptor_restriccion"], methods=["GET"]
            )
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.view_suscriptor_restriccion"], methods=["GET"]
            )
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["core.add_suscriptor_restriccion"], methods=["POST"]
            )
        ],
    )
    def importar(self, request):
        return self._importar(request)
