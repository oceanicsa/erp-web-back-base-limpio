"""
API — plan de cuentas.
"""

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.audit.utils import create_log_manual
from ewoa.contabilidad.errors import (
    PlanDeCuentasCuentaExistenteError,
    PlanDeCuentasDatosInvalidosError,
    PlanDeCuentasDatosRequeridosError,
    PlanDeCuentasEnUsoError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasPermissionError,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.serializers.plan_de_cuentas import (
    PlanDeCuentasConvertirMayorSerializer,
    PlanDeCuentasCreateSerializer,
    PlanDeCuentasDeleteSerializer,
    PlanDeCuentasSerializer,
    PlanDeCuentasUpdateSerializer,
)
from ewoa.contabilidad.services.plan_de_cuentas_cache_service import (
    expandir_queryset_con_ancestros,
    invalidar_cache_plan_cuentas,
    listado_tiene_filtros,
    obtener_listado_cacheado,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.utils.puc_cuenta import (
    codigo_puc_para_comparacion,
    expandir_cuentas_arbol,
    filtrar_queryset_rango_puc,
)
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import (
    exportar_desde_request,
    exportar_queryset_desde_request,
)
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.importer.models.contabilidad import ImportarContabilidadPlanDeCuentas
from ewoa.utils.permissions import get_dynamic_permissions


class PlanDeCuentasViewSet(  # pylint: disable=too-many-ancestors
    CustomModelViewSet,
    SearchableMixin,
    viewsets.ModelViewSet,
):
    serializer_class = PlanDeCuentasSerializer
    queryset = PlanDeCuentas.objects.select_related("cuenta_padre").all()
    permission_classes = [DjangoModelPermissions]
    service_class = PlanDeCuentasService
    permission_error_class = PlanDeCuentasPermissionError
    import_model = ImportarContabilidadPlanDeCuentas
    search_fields = ["cuenta_contable", "descripcion"]

    def get_queryset(self):
        queryset = PlanDeCuentas.objects.select_related("cuenta_padre").all()
        request = getattr(self, "request", None)
        if request is None or not request.query_params.get("ordering"):
            queryset = queryset.order_by("cuenta_contable")

        if request is None:
            return queryset

        params = request.query_params

        search_query = (params.get(self.search_param) or "").strip()
        if search_query and self.search_fields:
            from django.db.models import Q

            query = Q()
            if search_query.isdigit():
                query |= Q(cuenta_contable__startswith=search_query)
            else:
                query |= Q(cuenta_contable__istartswith=search_query)
                query |= Q(descripcion__icontains=search_query)
            queryset = queryset.filter(query)

        tipo_cuenta = (params.get("tipo_cuenta") or "").strip().upper()
        if tipo_cuenta:
            queryset = queryset.filter(tipo_cuenta=tipo_cuenta)

        naturaleza = (params.get("naturaleza") or "").strip().upper()
        if naturaleza:
            queryset = queryset.filter(naturaleza=naturaleza)

        activo = params.get("activo")
        if activo not in (None, ""):
            queryset = queryset.filter(
                activo=str(activo).lower() in ("1", "true", "t", "yes")
            )

        nivel = params.get("nivel")
        if nivel not in (None, ""):
            try:
                nivel_int = int(nivel)
            except (TypeError, ValueError):
                nivel_int = None
            if nivel_int in (1, 2, 4, 6, 8):
                queryset = queryset.filter(
                    cuenta_contable__regex=rf"^\d{{{nivel_int}}}$"
                )

        return queryset

    def list(self, request, *args, **kwargs):
        try:
            PlanDeCuentasService.validar_permiso_ver(user=request.user)
        except PlanDeCuentasPermissionError as error:
            return Response(error.detail, status=error.status_code)

        if not listado_tiene_filtros(request.query_params):
            data = obtener_listado_cacheado(
                request.user,
                self.get_queryset,
                serializer_class=self.get_serializer_class(),
            )
            return Response(
                {
                    "message": "Cuentas Contables",
                    "data": data,
                },
                status=status.HTTP_200_OK,
            )

        queryset = self.filter_queryset(self.get_queryset())
        if (request.query_params.get("search") or "").strip():
            queryset = expandir_queryset_con_ancestros(queryset)
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": "Cuentas Contables",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            PlanDeCuentasService.validar_permiso_ver(user=request.user)
        except PlanDeCuentasPermissionError as error:
            return Response(error.detail, status=error.status_code)

        try:
            cuenta = self.get_object()
        except (NotFound, Http404):
            error = PlanDeCuentasNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(cuenta)
        return Response(
            {
                "message": "Información Cuenta Contable",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        create_serializer = PlanDeCuentasCreateSerializer(data=request.data)
        create_serializer.is_valid(raise_exception=True)
        try:
            cuenta = PlanDeCuentasService.adicionar(
                user=request.user,
                payload=create_serializer.validated_data,
            )
        except (
            PlanDeCuentasPermissionError,
            PlanDeCuentasCuentaExistenteError,
            PlanDeCuentasDatosRequeridosError,
            PlanDeCuentasDatosInvalidosError,
        ) as e:
            return Response(e.detail, status=e.status_code)

        response_serializer = self.get_serializer(cuenta)
        return Response(
            {
                "message": "Cuenta Contable registrada exitosamente",
                "data": response_serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            cuenta = self.get_object()
        except (NotFound, Http404):
            error = PlanDeCuentasNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        update_serializer = PlanDeCuentasUpdateSerializer(data=request.data)
        update_serializer.is_valid(raise_exception=True)
        try:
            cuenta = PlanDeCuentasService.modificar(
                user=request.user,
                cuenta=cuenta,
                payload=update_serializer.validated_data,
            )
        except (
            PlanDeCuentasPermissionError,
            PlanDeCuentasCuentaExistenteError,
            PlanDeCuentasDatosRequeridosError,
            PlanDeCuentasDatosInvalidosError,
            PlanDeCuentasEnUsoError,
            PlanDeCuentasInactivaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

        response_serializer = self.get_serializer(cuenta)
        return Response(
            {
                "message": "Cuenta Contable actualizada exitosamente",
                "data": response_serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            cuenta = self.get_object()
        except (NotFound, Http404):
            error = PlanDeCuentasNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        delete_serializer = PlanDeCuentasDeleteSerializer(data=request.data or {})
        delete_serializer.is_valid(raise_exception=True)
        remover_cuentas_hijas = delete_serializer.validated_data.get(
            "remover_cuentas_hijas",
            False,
        )
        datos_respuesta = self.get_serializer(cuenta).data
        try:
            PlanDeCuentasService.eliminar(
                user=request.user,
                cuenta=cuenta,
                remover_cuentas_hijas=remover_cuentas_hijas,
            )
        except (
            PlanDeCuentasPermissionError,
            PlanDeCuentasEnUsoError,
            PlanDeCuentasDatosInvalidosError,
        ) as e:
            return Response(e.detail, status=e.status_code)

        return Response(
            {
                "message": "Cuenta Contable eliminada exitosamente",
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    def _queryset_exportacion(self, request):
        cuenta_raiz_raw = (request.query_params.get("cuenta_raiz_id") or "").strip()
        if not cuenta_raiz_raw:
            return PlanDeCuentas.objects.all().order_by("cuenta_contable")

        try:
            cuenta_raiz_id = int(cuenta_raiz_raw)
        except (TypeError, ValueError) as exc:
            raise PlanDeCuentasDatosInvalidosError(
                message="El identificador de cuenta raíz no es válido.",
                field="cuenta_raiz_id",
            ) from exc

        if not PlanDeCuentas.objects.filter(pk=cuenta_raiz_id).exists():
            raise PlanDeCuentasNoEncontradaError()

        cuentas = expandir_cuentas_arbol([cuenta_raiz_id])
        ids = [cuenta.id for cuenta in cuentas]
        return PlanDeCuentas.objects.filter(id__in=ids).order_by("cuenta_contable")

    def _queryset_impresion(self, request):
        ini_raw = (request.query_params.get("cuenta_inicial_id") or "").strip()
        fin_raw = (request.query_params.get("cuenta_final_id") or "").strip()

        if not ini_raw or not fin_raw:
            return PlanDeCuentas.objects.all().order_by("cuenta_contable")

        try:
            cuenta_inicial_id = int(ini_raw)
            cuenta_final_id = int(fin_raw)
        except (TypeError, ValueError) as exc:
            raise PlanDeCuentasDatosInvalidosError(
                message="Los identificadores de cuenta no son válidos.",
                field="cuenta_inicial_id",
            ) from exc

        cuenta_inicial = PlanDeCuentas.objects.filter(pk=cuenta_inicial_id).first()
        cuenta_final = PlanDeCuentas.objects.filter(pk=cuenta_final_id).first()
        if cuenta_inicial is None or cuenta_final is None:
            raise PlanDeCuentasNoEncontradaError()

        codigo_inicial = cuenta_inicial.cuenta_contable
        codigo_final = cuenta_final.cuenta_contable

        if codigo_puc_para_comparacion(
            codigo_inicial, "0"
        ) > codigo_puc_para_comparacion(codigo_final, "9"):
            raise PlanDeCuentasDatosInvalidosError(
                message="La cuenta inicial no puede ser mayor que la cuenta final.",
                field="cuenta_inicial_id",
            )

        return filtrar_queryset_rango_puc(
            PlanDeCuentas.objects.all(),
            codigo_inicial,
            codigo_final,
        )

    def _exportar_plan_cuentas(self, request, *, tipo_export: str):
        try:
            PlanDeCuentasService.validar_permiso_ver(user=request.user)
        except PlanDeCuentasPermissionError as error:
            return Response(error.detail, status=error.status_code)

        try:
            queryset = self._queryset_exportacion(request)
        except (
            PlanDeCuentasDatosInvalidosError,
            PlanDeCuentasNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        cuenta_raiz_raw = (request.query_params.get("cuenta_raiz_id") or "").strip()
        if cuenta_raiz_raw:
            return exportar_queryset_desde_request(
                request,
                queryset,
                PlanDeCuentas,
                tipo_export=tipo_export,
            )

        return exportar_desde_request(
            request,
            PlanDeCuentas,
            order_by="cuenta_contable",
            tipo_export=tipo_export,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_plandecuentas"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return self._exportar_plan_cuentas(request, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_plandecuentas"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        try:
            PlanDeCuentasService.validar_permiso_ver(user=request.user)
        except PlanDeCuentasPermissionError as error:
            return Response(error.detail, status=error.status_code)

        try:
            queryset = self._queryset_impresion(request)
        except (
            PlanDeCuentasDatosInvalidosError,
            PlanDeCuentasNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return exportar_queryset_desde_request(
            request,
            queryset,
            PlanDeCuentas,
            tipo_export="pdf",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_plandecuentas"], methods=["GET"]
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
                ["contabilidad.view_plandecuentas"], methods=["GET"]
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
                ["contabilidad.add_plandecuentas"], methods=["POST"]
            )
        ],
    )
    def importar(self, request):
        response = self._importar(request)
        invalidar_cache_plan_cuentas(user=request.user)
        return response

    @action(
        detail=True,
        methods=["get"],
        url_path="saldo-total",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_plandecuentas"], methods=["GET"]
            )
        ],
    )
    def saldo_total(self, request, pk=None):
        try:
            PlanDeCuentasService.validar_permiso_ver(user=request.user)
        except PlanDeCuentasPermissionError as error:
            return Response(error.detail, status=error.status_code)

        try:
            cuenta = self.get_object()
        except (NotFound, Http404):
            error = PlanDeCuentasNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        resultado = PlanDeCuentasService.obtener_saldo_total(
            user=request.user,
            cuenta=cuenta,
        )
        data: dict[str, object] = {
            "cuenta_id": resultado["cuenta_id"],
            "cuenta_contable": resultado["cuenta_contable"],
            "anio": resultado["anio"],
            "mes": resultado["mes"],
            "saldo_total": str(resultado["saldo_total"]),
        }
        if "desglose_centros_costo" in resultado:
            data["desglose_centros_costo"] = [
                {
                    "centro_costo_id": item["centro_costo_id"],
                    "descripcion": item["descripcion"],
                    "saldo": str(item["saldo"]),
                }
                for item in resultado["desglose_centros_costo"]
            ]
        return Response(
            {
                "message": "Saldo total de cuenta",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="convertir-a-mayor",
        permission_classes=[
            get_dynamic_permissions(
                [
                    "contabilidad.add_plandecuentas",
                    "contabilidad.change_plandecuentas",
                ],
                methods=["POST"],
            )
        ],
    )
    def convertir_a_mayor(self, request, pk=None):
        try:
            cuenta = self.get_object()
        except (NotFound, Http404):
            error = PlanDeCuentasNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        body = PlanDeCuentasConvertirMayorSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            resultado = PlanDeCuentasService.convertir_detalle_a_mayor(
                user=request.user,
                cuenta=cuenta,
                descripcion_detalle=body.validated_data["descripcion_detalle"],
            )
        except (
            PlanDeCuentasPermissionError,
            PlanDeCuentasDatosRequeridosError,
            PlanDeCuentasDatosInvalidosError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasCuentaExistenteError,
            PlanDeCuentasNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        create_log_manual(
            request=request,
            action_description="Conversión de cuenta Detalle a Mayor",
            additional_data={
                "tipo": "plan_cuentas_convertir_detalle_mayor",
                "cuenta_origen": resultado["cuenta_origen"],
                "cuenta_mayor": resultado["cuenta_mayor"],
                "cuenta_detalle": resultado["cuenta_detalle"],
            },
        )

        return Response(
            {
                "message": "Cuenta convertida a Mayor exitosamente",
                "data": resultado,
            },
            status=status.HTTP_200_OK,
        )


PlanDeCuentasViewSet.delete_all.url_path = "delete-all"
