"""Vistas del módulo Servicio al Cliente."""

import json
import logging

from django.core.validators import EmailValidator
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import AllowAny, DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.middleware import get_current_empresa
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.dynamic_serializers import create_display_serializer
from ewoa.core.utils.viewsets import CustomModelReadViewSet, CustomModelViewSet
from ewoa.marketing.errors.errores_marketing import (
    MarketingError,
    respuesta_error_marketing,
)
from ewoa.marketing.models.base import TIPOS_CAMPANA_MANUALES, TipoCampaniaChoices
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.models.evento import EventoCampaniaMarketing
from ewoa.marketing.models.opt_out import OptOutMarketing
from ewoa.marketing.models.plantilla import PlantillaMensajeMarketing
from ewoa.marketing.models.programa_cupon import ProgramaCuponVisita
from ewoa.marketing.models.regla import ReglaCampania
from ewoa.marketing.models.segmento import SegmentoMarketing
from ewoa.marketing.models.visita import VisitaCliente
from ewoa.marketing.serializers.marketing import (
    CampanaMarketingSerializer,
    ConfiguracionMarketingSerializer,
    CuponSerializer,
    EnvioMarketingSerializer,
    EventoCampaniaMarketingSerializer,
    OptOutMarketingSerializer,
    PlantillaMensajeMarketingSerializer,
    PreviewPlantillaSerializer,
    ProgramaCuponVisitaSerializer,
    RedimirCuponSerializer,
    RegistrarVisitaProgramaSerializer,
    RegistrarVisitaSerializer,
    SegmentoMarketingSerializer,
    ValidarCuponSerializer,
    VisitaClienteSerializer,
)
from ewoa.marketing.services import cupon_service, visita_service
from ewoa.marketing.services.campana_service import (
    listar_campanas_fijas,
    obtener_o_crear_campana,
    resumen_global_campanas,
)
from ewoa.marketing.services.cupon_disponibilidad_pos_service import (
    resolver_cupon_disponibilidad_pos,
)
from ewoa.marketing.services.evento_campania_service import registrar_baja
from ewoa.marketing.services.marketing_config_service import obtener_texto_legal_baja
from ewoa.marketing.services.marketing_cupo_service import obtener_cupo_marketing
from ewoa.marketing.services.motor_campanias_service import (
    ejecutar_campanas_manuales,
    ejecutar_campanias,
)
from ewoa.marketing.services.plantilla_render_service import renderizar_mensaje
from ewoa.marketing.services.programa_cupon_service import (
    listar_participantes,
    registrar_visita_programa_manual,
)
from ewoa.marketing.services.progreso_visitas_pos_service import (
    resolver_progreso_visitas_pos,
)
from ewoa.marketing.services.public_token_service import verificar_enlace_baja
from ewoa.marketing.services.reporte_export_service import (
    exportar_resumen_excel,
    exportar_resumen_pdf,
)
from ewoa.marketing.services.reporte_service import resumen_marketing
from ewoa.marketing.services.sns_webhook_service import webhook_autorizado
from ewoa.marketing.services.tracking_email_service import (
    registrar_apertura,
    registrar_clic,
    registrar_entrega_ses,
)
from ewoa.marketing.views.export_mixin import MarketingExportMixin
from ewoa.utils.permissions import get_dynamic_permissions

logger = logging.getLogger(__name__)


def _empresa_actual():
    """Empresa del request; None si el thread local no la tiene."""
    return get_current_empresa()


def _empresa_id_y_nombre() -> tuple[int | None, str]:
    empresa = _empresa_actual()
    if not empresa:
        return None, ""
    return empresa.id, getattr(empresa, "razon_social", "") or ""


class ConfiguracionMarketingView(APIView):
    """
    GET    /api/marketing/configuracion/
    PUT    /api/marketing/configuracion/
    PATCH  /api/marketing/configuracion/
    """

    permission_classes = [
        get_dynamic_permissions(
            ["marketing.view_configuracionmarketing"],
            methods=["GET"],
        )
    ]

    def get(self, request):
        configuracion = ConfiguracionMarketing.obtener()
        return Response(
            ConfiguracionMarketingSerializer(configuracion).data,
            status=status.HTTP_200_OK,
        )

    def put(self, request):
        return self._actualizar(request)

    def patch(self, request):
        return self._actualizar(request)

    def _actualizar(self, request):
        if not request.user.has_perm("marketing.change_configuracionmarketing"):
            return Response(
                {"detail": "No tiene permiso para modificar la configuración."},
                status=status.HTTP_403_FORBIDDEN,
            )
        configuracion = ConfiguracionMarketing.obtener()
        serializer = ConfiguracionMarketingSerializer(
            configuracion,
            data=request.data,
            partial=(request.method == "PATCH"),
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class PlantillaMensajeMarketingViewSet(
    MarketingExportMixin, SearchableMixin, CustomModelViewSet
):
    """CRUD de plantillas de mensaje."""

    serializer_class = PlantillaMensajeMarketingSerializer
    queryset = PlantillaMensajeMarketing.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    filterset_fields = ["tipo_campania", "activa"]
    search_fields = ["nombre", "codigo", "asunto"]
    search_date_fields = ["created_at"]

    @action(detail=False, methods=["get"], permission_classes=[DjangoModelPermissions])
    def search_display_name(self, request):
        """El modelo no tiene ``descripcion``: se busca por código y nombre."""
        if not request.user.has_perm("marketing.view_plantillamensajemarketing"):
            return Response(
                {"detail": "No tiene permisos para realizar esta acción."},
                status=status.HTTP_403_FORBIDDEN,
            )
        queryset = self.filter_queryset(self.get_queryset())
        termino = (request.query_params.get("search") or "").strip()
        if termino:
            queryset = queryset.filter(
                Q(codigo__icontains=termino) | Q(nombre__icontains=termino)
            )
        display_serializer = create_display_serializer(PlantillaMensajeMarketing)
        return Response(
            display_serializer(queryset[:50], many=True).data,
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {
                    "mensaje": (
                        "La plantilla no puede eliminarse porque está siendo "
                        "utilizada por una campaña o un programa de cupones por visitas."
                    ),
                    "solucion": (
                        "Asigna otra plantilla en la campaña o programa que la usa "
                        "y vuelve a intentar la eliminación."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(detail=True, methods=["post"], url_path="preview")
    def preview(self, request, pk=None):
        """Renderiza asunto, HTML y texto con valores de muestra. No envía correo."""
        plantilla = self.get_object()
        serializer = PreviewPlantillaSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        valores = serializer.validated_data
        config = ConfiguracionMarketing.obtener()
        mensaje = renderizar_mensaje(
            plantilla=plantilla,
            valores=valores,
            empresa_nombre=valores.get("empresa") or "",
            url_baja="https://ejemplo.test/api/marketing/public/baja/?email=preview@test.com",
            texto_legal_baja=obtener_texto_legal_baja(),
            visitas_acumuladas=(
                int(valores["visitas"])
                if str(valores.get("visitas") or "").isdigit()
                else None
            ),
        )
        return Response(
            {
                "asunto": mensaje.asunto,
                "html": mensaje.html,
                "texto": mensaje.texto,
            },
            status=status.HTTP_200_OK,
        )


class CampanasMarketingView(APIView):
    """GET/PATCH de las tres campañas fijas del módulo."""

    permission_classes = [
        get_dynamic_permissions(
            ["marketing.view_reglacampania"],
            methods=["GET"],
        )
    ]

    def get(self, request):
        campanas = listar_campanas_fijas()
        return Response(
            CampanaMarketingSerializer(campanas, many=True).data,
            status=status.HTTP_200_OK,
        )


class CampanasResumenGlobalView(APIView):
    """GET /api/marketing/campanas/resumen-global/ — métricas agregadas por campaña."""

    permission_classes = [
        get_dynamic_permissions(
            ["marketing.view_reglacampania"],
            methods=["GET"],
        )
    ]

    def get(self, request):
        return Response(resumen_global_campanas(), status=status.HTTP_200_OK)


class CampanaMarketingDetailView(APIView):
    """PATCH de una campaña fija por tipo."""

    permission_classes = [
        get_dynamic_permissions(
            ["marketing.view_reglacampania"],
            methods=["GET"],
        )
    ]

    def patch(self, request, tipo: str):
        if not request.user.has_perm("marketing.change_reglacampania"):
            return Response(
                {"detail": "No tiene permiso para modificar campañas."},
                status=status.HTTP_403_FORBIDDEN,
            )
        tipos_validos = {t.value for t in TIPOS_CAMPANA_MANUALES} | {
            TipoCampaniaChoices.CUMPLEANOS
        }
        if tipo not in tipos_validos:
            return Response(
                {"detail": "Tipo de campaña no válido."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        campana = obtener_o_crear_campana(tipo)
        if not campana:
            campana = ReglaCampania.objects.filter(tipo=tipo).first()
        if not campana:
            return Response(
                {
                    "detail": (
                        "Configure una plantilla activa del tipo de campaña "
                        "antes de guardar."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = CampanaMarketingSerializer(
            campana, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        campana_actualizada = ReglaCampania.objects.select_related("plantilla").get(
            pk=serializer.instance.pk
        )
        return Response(
            CampanaMarketingSerializer(campana_actualizada).data,
            status=status.HTTP_200_OK,
        )


class CampanaMarketingEjecutarView(APIView):
    """POST /api/marketing/campanas/<tipo>/ejecutar/ — campañas manuales."""

    permission_classes = [
        get_dynamic_permissions(["marketing.marketing_enviar"], methods=["POST"])
    ]

    def post(self, request, tipo: str):
        if tipo not in {t.value for t in TIPOS_CAMPANA_MANUALES}:
            return Response(
                {
                    "detail": (
                        "Solo se pueden ejecutar manualmente Te extrañamos "
                        "o Fecha especial."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        empresa_id, empresa_nombre = _empresa_id_y_nombre()
        if not empresa_id:
            return Response(
                {"detail": "No se pudo determinar la empresa de la sesión."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        campana = ReglaCampania.objects.filter(tipo=tipo, activa=True).first()
        if not campana:
            return Response(
                {"detail": "No hay campaña activa configurada para este tipo."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        resumen = ejecutar_campanias(
            empresa_id=empresa_id,
            empresa_nombre=empresa_nombre,
            solo_regla_id=campana.id,
        )
        return Response(resumen, status=status.HTTP_200_OK)


class ProgramaCuponVisitaViewSet(
    MarketingExportMixin, SearchableMixin, CustomModelViewSet
):
    """CRUD de programas de cupones por visitas."""

    serializer_class = ProgramaCuponVisitaSerializer
    queryset = ProgramaCuponVisita.objects.select_related("plantilla").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    filterset_fields = ["activo", "registro_automatico"]
    search_fields = ["nombre", "beneficio"]
    search_date_fields = ["created_at"]

    @action(detail=True, methods=["get"], url_path="participantes")
    def participantes(self, request, pk=None):
        programa = self.get_object()
        items = listar_participantes(programa)
        return Response(
            [
                {
                    "tercero_id": p.tercero_id,
                    "cliente": p.cliente,
                    "identificacion": p.identificacion,
                    "visitas_acumuladas": p.visitas_acumuladas,
                    "visitas_requeridas": p.visitas_requeridas,
                    "estado": p.estado,
                    "codigo_cupon": p.codigo_cupon,
                    "documento_asociado": p.documento_asociado,
                    "ultima_visita": p.ultima_visita,
                }
                for p in items
            ],
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="registrar-visita")
    def registrar_visita(self, request, pk=None):
        programa = self.get_object()
        if programa.registro_automatico:
            return Response(
                {
                    "detail": (
                        "Este programa registra visitas automáticamente con cada venta."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = RegistrarVisitaProgramaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        registrar_visita_programa_manual(
            int(pk),
            serializer.validated_data["tercero"],
            usuario=request.user,
        )
        return Response({"ok": True}, status=status.HTTP_201_CREATED)

    @action(
        detail=False,
        methods=["get"],
        url_path="progreso-pos",
        permission_classes=[
            get_dynamic_permissions(["marketing.view_cupon"], methods=["GET"])
        ],
    )
    def progreso_pos(self, request):
        """Progreso del cliente en programas de visitas (POS touchscreen)."""
        tercero_param = request.query_params.get("tercero")
        if not tercero_param:
            return Response(
                {"detail": "Indique el parámetro tercero."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            tercero_id = int(tercero_param)
        except (TypeError, ValueError):
            return Response(
                {"detail": "El parámetro tercero debe ser un número entero."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        empresa_id, _nombre = _empresa_id_y_nombre()
        if not empresa_id:
            return Response(
                {"detail": "No se pudo determinar la empresa de la sesión."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            resolver_progreso_visitas_pos(empresa_id, tercero_id),
            status=status.HTTP_200_OK,
        )


class CuponViewSet(MarketingExportMixin, SearchableMixin, CustomModelReadViewSet):
    """Consulta de cupones y operaciones de validación y redención."""

    serializer_class = CuponSerializer
    queryset = Cupon.objects.select_related("tercero", "regla").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    filterset_fields = ["estado", "tercero", "regla"]
    search_fields = ["codigo", "tercero__descripcion", "tercero__identificacion"]
    search_date_fields = ["created_at"]

    @action(
        detail=False,
        methods=["get"],
        url_path="disponibilidad-pos",
        permission_classes=[
            get_dynamic_permissions(["marketing.view_cupon"], methods=["GET"])
        ],
    )
    def disponibilidad_pos(self, request):
        """Indica si el POS debe mostrar la opción de cupón de marketing."""
        empresa_id, _nombre = _empresa_id_y_nombre()
        if not empresa_id:
            return Response(
                {"detail": "No se pudo determinar la empresa de la sesión."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            resolver_cupon_disponibilidad_pos(empresa_id),
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["post"],
        url_path="validar",
        permission_classes=[
            get_dynamic_permissions(["marketing.view_cupon"], methods=["POST"])
        ],
    )
    def validar(self, request):
        """Comprueba vigencia y titularidad sin consumir el cupón."""
        serializer = ValidarCuponSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            cupon = cupon_service.validar_cupon(
                serializer.validated_data["codigo"],
                tercero_id=serializer.validated_data.get("tercero"),
            )
        except MarketingError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(CuponSerializer(cupon).data, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["post"],
        url_path="redimir",
        permission_classes=[
            get_dynamic_permissions(["marketing.change_cupon"], methods=["POST"])
        ],
    )
    def redimir(self, request):
        """Marca el cupón como redimido y lo asocia al documento de venta."""
        serializer = RedimirCuponSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            cupon = cupon_service.redimir_cupon(
                serializer.validated_data["codigo"],
                documento_id=serializer.validated_data.get("documento"),
                tercero_id=serializer.validated_data.get("tercero"),
            )
        except MarketingError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(CuponSerializer(cupon).data, status=status.HTTP_200_OK)


class VisitaClienteViewSet(MarketingExportMixin, SearchableMixin, CustomModelViewSet):
    """Visitas acumuladas por cliente."""

    serializer_class = VisitaClienteSerializer
    queryset = VisitaCliente.objects.select_related("tercero").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    filterset_fields = ["tercero", "origen"]
    search_fields = ["tercero__descripcion", "tercero__identificacion"]
    search_date_fields = ["fecha", "created_at"]

    def create(self, request, *args, **kwargs):
        """Registra una visita manual (check-in en mostrador)."""
        serializer = RegistrarVisitaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            visita = visita_service.registrar_visita_manual_validando_duplicado(
                tercero_id=serializer.validated_data["tercero"],
                documento_id=serializer.validated_data.get("documento"),
                usuario=request.user,
            )
        except MarketingError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(
            VisitaClienteSerializer(visita).data, status=status.HTTP_201_CREATED
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="disponibles",
        permission_classes=[
            get_dynamic_permissions(["marketing.view_visitacliente"], methods=["GET"])
        ],
    )
    def disponibles(self, request):
        """Visitas sin canjear de un cliente: GET ?tercero=<id>"""
        tercero_id = request.query_params.get("tercero")
        if not tercero_id:
            return Response(
                respuesta_error_marketing(
                    "Indique el parámetro tercero.",
                    field="tercero",
                ),
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            tercero_id_int = int(tercero_id)
        except (TypeError, ValueError):
            return Response(
                respuesta_error_marketing(
                    "El parámetro tercero debe ser un número entero.",
                    field="tercero",
                ),
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                "tercero": tercero_id_int,
                "visitas_disponibles": visita_service.visitas_disponibles(
                    tercero_id_int
                ),
            },
            status=status.HTTP_200_OK,
        )


class EnvioMarketingViewSet(
    MarketingExportMixin, SearchableMixin, CustomModelReadViewSet
):
    """Historial de correos de campaña."""

    serializer_class = EnvioMarketingSerializer
    queryset = EnvioMarketing.objects.select_related("tercero", "regla", "cupon").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    filterset_fields = ["regla", "tercero", "exito"]
    search_fields = ["email", "asunto"]
    search_date_fields = ["created_at"]


class OptOutMarketingViewSet(MarketingExportMixin, SearchableMixin, CustomModelViewSet):
    """Gestión de bajas de comunicaciones comerciales."""

    serializer_class = OptOutMarketingSerializer
    queryset = OptOutMarketing.objects.select_related("tercero").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    filterset_fields = ["tercero"]
    search_fields = ["email"]
    search_date_fields = ["created_at"]


class CupoMarketingView(APIView):
    """GET /api/marketing/cupo/ — límites del plan y consumo del periodo."""

    permission_classes = [
        get_dynamic_permissions(["marketing.view_enviomarketing"], methods=["GET"])
    ]

    def get(self, request):
        empresa_id, _nombre = _empresa_id_y_nombre()
        if not empresa_id:
            return Response(
                {"detail": "No se pudo determinar la empresa de la sesión."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        cupo = obtener_cupo_marketing(empresa_id)
        return Response(
            {
                "activo": cupo.activo,
                "limite": cupo.limite,
                "consumo": cupo.consumo,
                "consumo_dia": cupo.consumo_dia,
                "tope_diario": cupo.tope_diario,
                "disponibles": cupo.disponibles,
                "puede_enviar": cupo.puede_enviar,
                "funcionalidades": cupo.funcionalidades,
                "permitir_excedente": cupo.permitir_excedente,
                "precio_excedente_por_mil": cupo.precio_excedente_por_mil,
                "excedentes_mes": cupo.excedentes_mes,
                "fuente": cupo.consumo_fuente,
                "error": cupo.consumo_error,
            },
            status=status.HTTP_200_OK,
        )


class EjecutarCampaniasView(APIView):
    """POST /api/marketing/ejecutar/ — corrida manual de todas las campañas."""

    permission_classes = [
        get_dynamic_permissions(["marketing.marketing_enviar"], methods=["POST"])
    ]

    def post(self, request):
        empresa_id, empresa_nombre = _empresa_id_y_nombre()
        if not empresa_id:
            return Response(
                {"detail": "No se pudo determinar la empresa de la sesión."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        resumen = ejecutar_campanas_manuales(
            empresa_id=empresa_id, empresa_nombre=empresa_nombre
        )
        return Response(resumen, status=status.HTTP_200_OK)


class ReporteMarketingView(APIView):
    """GET /api/marketing/reportes/resumen/ — métricas del mes calendario."""

    permission_classes = [
        get_dynamic_permissions(["marketing.view_enviomarketing"], methods=["GET"])
    ]

    def get(self, request):
        return Response(resumen_marketing(), status=status.HTTP_200_OK)


class ReporteMarketingExportView(APIView):
    """GET /api/marketing/reportes/export/?formato=excel|pdf"""

    permission_classes = [
        get_dynamic_permissions(["marketing.marketing_export"], methods=["GET"])
    ]

    def get(self, request):
        formato = (request.query_params.get("formato") or "excel").strip().lower()
        if formato == "pdf":
            return exportar_resumen_pdf()
        return exportar_resumen_excel()


class SegmentoMarketingViewSet(
    MarketingExportMixin, SearchableMixin, CustomModelViewSet
):
    """CRUD de segmentos de clientes para campañas."""

    serializer_class = SegmentoMarketingSerializer
    queryset = SegmentoMarketing.objects.prefetch_related("etiquetas").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    filterset_fields = ["activo", "ciudad"]
    search_fields = ["nombre"]
    search_date_fields = ["created_at"]


class EventoCampaniaMarketingViewSet(SearchableMixin, CustomModelReadViewSet):
    """Log de eventos de campaña (envíos, cupones, visitas, bajas)."""

    serializer_class = EventoCampaniaMarketingSerializer
    queryset = EventoCampaniaMarketing.objects.select_related(
        "tercero", "regla", "envio", "cupon"
    ).all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    filterset_fields = ["tipo", "tercero", "regla"]
    search_fields = ["tercero__descripcion", "regla__nombre"]
    search_date_fields = ["created_at"]


class TrackingAperturaPublicView(APIView):
    """GET /api/marketing/public/o/<token>/ — pixel de apertura."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        registrar_apertura(token)
        pixel = (
            b"\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00"
            b"\xff\xff\xff\x00\x00\x00\x21\xf9\x04\x01\x00\x00\x00\x00"
            b"\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02\x44\x01\x00\x3b"
        )
        return HttpResponse(pixel, content_type="image/gif")


class TrackingClicPublicView(APIView):
    """GET /api/marketing/public/r/<token>/ — redirección con conteo de clic."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        destino = (request.query_params.get("url") or "").strip()
        if not destino:
            return Response(
                {"detail": "Indique el parámetro url."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        envio = registrar_clic(token, destino)
        if envio is None:
            return Response(
                {"detail": "Enlace de seguimiento no válido."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not url_has_allowed_host_and_scheme(
            url=destino,
            allowed_hosts=None,
            require_https=request.is_secure(),
        ):
            return Response(
                {"detail": "URL de destino no permitida."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return redirect(destino)


class SesWebhookMarketingView(APIView):
    """POST /api/marketing/webhooks/ses/ — entregas SNS/SES."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        cuerpo = request.data
        if isinstance(cuerpo, str):
            try:
                cuerpo = json.loads(cuerpo)
            except json.JSONDecodeError:
                cuerpo = {}
        if not isinstance(cuerpo, dict):
            cuerpo = {}

        if not webhook_autorizado(request, cuerpo):
            return Response(
                {"detail": "Webhook no autorizado."},
                status=status.HTTP_403_FORBIDDEN,
            )

        tipo = cuerpo.get("Type")
        if tipo == "SubscriptionConfirmation":
            return Response({"detail": "Suscripción SNS confirmada."})

        mensaje = cuerpo.get("Message")
        if isinstance(mensaje, str):
            try:
                mensaje = json.loads(mensaje)
            except json.JSONDecodeError:
                mensaje = {}
        if not isinstance(mensaje, dict):
            mensaje = {}

        evento = mensaje.get("eventType") or mensaje.get("notificationType")
        if evento == "Delivery":
            mail = mensaje.get("mail") or {}
            message_id = mail.get("messageId") or ""
            if message_id:
                registrar_entrega_ses(message_id)

        return Response({"ok": True}, status=status.HTTP_200_OK)


class BajaMarketingPublicView(APIView):
    """
    POST /api/marketing/public/baja/?email=...&empresa=...&token=...

    Enlace firmado del pie de los correos. GET no muta estado.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    _validador_email = EmailValidator()

    def get(self, request):
        return Response(
            {
                "detail": (
                    "Use POST con email, empresa y token firmados para darse de baja."
                )
            },
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def post(self, request):
        email = (request.data or {}).get("email") or request.query_params.get("email")
        token = (request.data or {}).get("token") or request.query_params.get("token")
        empresa_id = getattr(request, "marketing_public_empresa_id", None)
        if empresa_id is None:
            param = request.query_params.get("empresa") or (request.data or {}).get(
                "empresa"
            )
            try:
                empresa_id = int(param) if param else None
            except (TypeError, ValueError):
                empresa_id = None
        return self._registrar(email, token, empresa_id)

    def _registrar(self, email, token, empresa_id):
        correo = (email or "").strip().lower()
        if not correo:
            return Response(
                respuesta_error_marketing(
                    "Indique el correo a dar de baja.",
                    field="email",
                ),
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            self._validador_email(correo)
        except Exception:
            return Response(
                respuesta_error_marketing(
                    "El correo indicado no es válido.",
                    field="email",
                ),
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not empresa_id:
            return Response(
                respuesta_error_marketing(
                    "Indique el parámetro empresa.",
                    field="empresa",
                ),
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not verificar_enlace_baja(correo, int(empresa_id), token):
            return Response(
                respuesta_error_marketing(
                    "El enlace de baja no es válido o expiró.",
                    field="token",
                ),
                status=status.HTTP_400_BAD_REQUEST,
            )

        OptOutMarketing.objects.get_or_create(
            email=correo,
            defaults={"motivo": "Baja solicitada desde el correo"},
        )
        registrar_baja(correo)
        return Response(
            {
                "email": correo,
                "mensaje": "Tu correo fue dado de baja. No recibirás más comunicaciones comerciales.",
            },
            status=status.HTTP_200_OK,
        )
