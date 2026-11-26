from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.nomina.errors.errores_nomina import NominaError, NominaValidationError
from ewoa.nomina.serializers.liquidacion_contrato import (
    LiquidacionContratoMotivoSerializer,
    LiquidacionContratoSerializer,
    LiquidacionContratoWriteSerializer,
)
from ewoa.nomina.services.liquidacion_contrato_service import LiquidacionContratoService
from ewoa.nomina.views.permisos import entero, permisos_liquidar

_CAMPOS_PAGADOS = (
    "empleado",
    "fecha_retiro",
    "liquidar_indemnizacion",
    "neto_pendiente",
    "provision_pagada",
    "valor_indemnizacion",
)


class LiquidacionContratoViewSet(ViewSet):
    def get_permissions(self):
        return permisos_liquidar()

    def list(self, request):
        empleado_id = entero(request.query_params.get("empleado"), "empleado")
        filas = LiquidacionContratoService.listar(empleado_id)
        return Response(LiquidacionContratoSerializer(filas, many=True).data)

    def partial_update(self, request, pk=None):
        if any(campo in request.data for campo in _CAMPOS_PAGADOS):
            raise NominaValidationError(
                _("Los valores ya pagados no se pueden modificar."),
                field="retiro_motivo",
                solution=_("Solo puede corregir el motivo de retiro."),
            )
        liquidacion_id = entero(pk, "id", obligatorio=True)
        serializer = LiquidacionContratoMotivoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            liquidacion = LiquidacionContratoService.actualizar_motivo(
                request.user,
                liquidacion_id,
                serializer.validated_data["retiro_motivo"],
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(LiquidacionContratoSerializer(liquidacion).data)

    def create(self, request):
        serializer = LiquidacionContratoWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            resultado = LiquidacionContratoService.ejecutar(
                request.user,
                empleado_id=data["empleado"],
                fecha_retiro=data["fecha_retiro"],
                retiro_motivo_id=data["retiro_motivo"],
                liquidar_indemnizacion=data["liquidar_indemnizacion"],
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(resultado, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="deshacer")
    def deshacer(self, request, pk=None):
        liquidacion_id = entero(pk, "id", obligatorio=True)
        try:
            resultado = LiquidacionContratoService.deshacer(
                request.user, liquidacion_id
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(resultado)
