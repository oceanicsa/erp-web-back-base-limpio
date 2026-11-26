from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.agenda.constants import CitaOrigenChoices
from ewoa.agenda.errors.errores_agenda import (
    AgendaAceptaDatosRequeridoError,
    AgendaTokenInvalidoError,
)
from ewoa.agenda.models import AgendaBodegaConfig
from ewoa.agenda.serializers.cita_serializers import (
    CitaSerializer,
    CrearCitaSerializer,
    ReprogramarCitaSerializer,
)
from ewoa.agenda.services.cita_service import AgendaCitaService
from ewoa.agenda.services.config_service import AgendaConfigService
from ewoa.agenda.services.sede_service import AgendaSedeService
from ewoa.agenda.services.servicio_config_service import AgendaServicioConfigService
from ewoa.core.tenant_transaction import ensure_tenant_and_catalog_connections


def _exigir_tenant_publico(request) -> None:
    if not getattr(request, "agenda_public_empresa_id", None):
        raise AgendaTokenInvalidoError()


class AgendaPublicMetaView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        _exigir_tenant_publico(request)
        config = AgendaConfigService.get_or_create()
        sedes = AgendaBodegaConfig.objects.filter(
            activa=True, bodega__activo=True
        ).count()
        return Response(
            {
                "nombre_negocio": config.nombre_negocio_link,
                "multisede": sedes > 1,
                "pedir_profesional": config.pedir_profesional,
                "antelacion_reserva_horas": config.antelacion_reserva_horas,
                "antelacion_cancelar_horas": config.antelacion_cancelar_horas,
                "antelacion_reprogramar_horas": (config.antelacion_reprogramar_horas),
            }
        )


class AgendaPublicSedesView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        _exigir_tenant_publico(request)
        return Response({"sedes": AgendaSedeService.listar(solo_activas=True)})


class AgendaPublicServiciosView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        _exigir_tenant_publico(request)
        return Response(
            {"items": AgendaServicioConfigService.listar(solo_agendables=True)}
        )


class AgendaPublicClientePorDocumentoView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        _exigir_tenant_publico(request)
        from ewoa.agenda.services.tercero_agenda_service import AgendaTerceroService

        documento = request.query_params.get("documento", "")
        tercero = AgendaTerceroService.buscar_por_documento(documento)
        return Response(AgendaTerceroService.resumen_cliente(tercero, documento))


class AgendaPublicDisponibilidadFechasView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        _exigir_tenant_publico(request)
        from ewoa.agenda.utils import disponibilidad_fechas_response

        return disponibilidad_fechas_response(request.query_params)


class AgendaPublicVendedoresView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        _exigir_tenant_publico(request)
        from ewoa.agenda.utils import bodega_id_desde_params

        bodega_id = bodega_id_desde_params(request.query_params) or 0
        return Response(
            {"vendedores": AgendaSedeService.vendedores_por_bodega(bodega_id)}
        )


class AgendaPublicCitasView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, token: str):
        _exigir_tenant_publico(request)
        if not request.data.get("acepta_datos"):
            raise AgendaAceptaDatosRequeridoError()
        ser = CrearCitaSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        ensure_tenant_and_catalog_connections(None)
        resultado = AgendaCitaService.crear(
            origen=CitaOrigenChoices.LINK,
            user=None,
            **dict(data),
        )
        return Response(
            {
                "cita": CitaSerializer(resultado["cita"]).data,
                "gestion_token": resultado["cita"].gestion_token,
            },
            status=status.HTTP_201_CREATED,
        )


class AgendaPublicCitaGestionView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token: str, codigo: str):
        _exigir_tenant_publico(request)
        gestion = request.query_params.get("gestion_token", "")
        det = AgendaCitaService.detalle_por_codigo_gestion(codigo, gestion)
        return Response({"cita": CitaSerializer(det["cita"]).data})


class AgendaPublicCitaCancelarView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, token: str, codigo: str):
        _exigir_tenant_publico(request)
        token_gestion = request.data.get("gestion_token", "")
        cita = AgendaCitaService.cancelar_por_gestion(codigo, token_gestion)
        return Response(CitaSerializer(cita).data)


class AgendaPublicCitaReprogramarView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, token: str, codigo: str):
        _exigir_tenant_publico(request)
        ser = ReprogramarCitaSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        cita = AgendaCitaService.reprogramar_por_gestion(
            codigo,
            data.get("gestion_token") or request.data.get("gestion_token", ""),
            inicio=data["inicio"],
            vendedor_id=data.get("vendedor_id"),
        )
        return Response(CitaSerializer(cita).data)


class AgendaPublicSlotsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token: str):
        _exigir_tenant_publico(request)
        from ewoa.agenda.utils import disponibilidad_slots_response

        return disponibilidad_slots_response(request.query_params)
