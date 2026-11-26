"""
API envío electrónico nómina DIAN (FacLatam).
"""

from django.utils.translation import gettext as _
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaPermission,
)
from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.models import NominaElectronica
from ewoa.nomina.serializers.nomina_electronica import (
    EnvioElectronicoDocumentoIdSerializer,
    EnvioElectronicoEnviarSerializer,
    EnvioElectronicoPeriodoSerializer,
    EnvioElectronicoPeticionIdSerializer,
)
from ewoa.nomina.services.nomina_electronica_service import NominaElectronicaService
from ewoa.utils.permissions import get_dynamic_permissions


def _company_id_desde_request(request) -> int:
    user = request.user
    if getattr(user, "empresa", None) and user.empresa:
        return int(user.empresa.id)
    from ewoa.core.middleware import get_current_empresa

    empresa = get_current_empresa()
    if empresa is not None:
        return int(empresa.id)
    raise NominaError(
        code="NEL_005",
        message=_("Usuario sin empresa asociada"),
        solution=_("Inicie sesión con un usuario de empresa"),
        field="empresa",
        status_code=status.HTTP_403_FORBIDDEN,
    )


class NominaEnvioElectronicoViewSet(viewsets.ViewSet):
    """
    Envío electrónico de nómina a la DIAN vía FacLatam.
    """

    permission_classes = [DjangoModelPermissions]
    queryset = NominaElectronica.objects.all()

    def get_permissions(self):
        if self.action in (
            "preview",
            "documentos",
            "enviar",
            "reintentar",
            "reajustar",
            "nota_eliminacion",
            "preview_payload",
            "consultar_dian",
            "estado_peticion",
        ):
            return [
                PlanActivoPermission(),
                RequireModuloNominaPermission(),
                get_dynamic_permissions(["nomina.liquidar"], methods=["GET", "POST"])(),
            ]
        return super().get_permissions()

    @action(detail=False, methods=["get"], url_path="preview")
    def preview(self, request):
        ser = EnvioElectronicoPeriodoSerializer(data=request.query_params)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        payload = NominaElectronicaService.preview_periodo(
            mes=data["mes"],
            anio=data["anio"],
        )
        return Response(payload)

    @action(detail=False, methods=["get"], url_path="documentos")
    def documentos(self, request):
        ser = EnvioElectronicoPeriodoSerializer(data=request.query_params)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        items = NominaElectronicaService.listar_documentos_periodo(
            mes=data["mes"],
            anio=data["anio"],
        )
        return Response({"documentos": items})

    @action(detail=False, methods=["post"], url_path="enviar")
    def enviar(self, request):
        ser = EnvioElectronicoEnviarSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        company_id = _company_id_desde_request(request)
        result = NominaElectronicaService.enviar_periodo(
            company_id=company_id,
            mes=data["mes"],
            anio=data["anio"],
            encabezado_ids=data.get("encabezado_ids") or None,
            user=request.user,
        )
        return Response(result, status=status.HTTP_202_ACCEPTED)

    @action(detail=False, methods=["post"], url_path="reintentar")
    def reintentar(self, request):
        ser = EnvioElectronicoDocumentoIdSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        company_id = _company_id_desde_request(request)
        result = NominaElectronicaService.reintentar_documento(
            company_id=company_id,
            nomina_electronica_id=ser.validated_data["nomina_electronica_id"],
            user=request.user,
        )
        return Response(result, status=status.HTTP_202_ACCEPTED)

    @action(detail=False, methods=["post"], url_path="reajustar")
    def reajustar(self, request):
        ser = EnvioElectronicoDocumentoIdSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        company_id = _company_id_desde_request(request)
        result = NominaElectronicaService.reajustar_documento(
            company_id=company_id,
            nomina_electronica_id=ser.validated_data["nomina_electronica_id"],
            user=request.user,
        )
        return Response(result, status=status.HTTP_202_ACCEPTED)

    @action(detail=False, methods=["post"], url_path="nota-eliminacion")
    def nota_eliminacion(self, request):
        ser = EnvioElectronicoDocumentoIdSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        company_id = _company_id_desde_request(request)
        result = NominaElectronicaService.nota_eliminacion_documento(
            company_id=company_id,
            nomina_electronica_id=ser.validated_data["nomina_electronica_id"],
            user=request.user,
        )
        return Response(result, status=status.HTTP_202_ACCEPTED)

    @action(detail=False, methods=["get"], url_path="preview-payload")
    def preview_payload(self, request):
        ser = EnvioElectronicoDocumentoIdSerializer(data=request.query_params)
        ser.is_valid(raise_exception=True)
        company_id = _company_id_desde_request(request)
        payload = NominaElectronicaService.preview_payload(
            company_id=company_id,
            nomina_electronica_id=ser.validated_data["nomina_electronica_id"],
        )
        return Response({"payload": payload})

    @action(detail=False, methods=["post"], url_path="consultar-dian")
    def consultar_dian(self, request):
        ser = EnvioElectronicoDocumentoIdSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        company_id = _company_id_desde_request(request)
        result = NominaElectronicaService.consultar_dian(
            company_id=company_id,
            nomina_electronica_id=ser.validated_data["nomina_electronica_id"],
        )
        return Response(result, status=status.HTTP_202_ACCEPTED)

    @action(detail=False, methods=["get"], url_path="estado-peticion")
    def estado_peticion(self, request):
        ser = EnvioElectronicoPeticionIdSerializer(data=request.query_params)
        ser.is_valid(raise_exception=True)
        result = NominaElectronicaService.estado_peticion(
            peticion_id=ser.validated_data["peticion_id"],
        )
        return Response(result)
