"""Consulta y registro de vacaciones. No calcula el derecho ni causa."""

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaPermission,
)
from ewoa.nomina.errors.errores_nomina import NominaError, NominaValidationError
from ewoa.nomina.serializers.vacacion import (
    AnularVacacionSerializer,
    DineroVacacionSerializer,
    DisfruteVacacionSerializer,
)
from ewoa.nomina.services.vacacion_service import VacacionService
from ewoa.nomina.views.permisos import entero
from ewoa.utils.permissions import get_dynamic_permissions


def _permiso_ver():
    return get_dynamic_permissions(
        ["nomina.view_nominanovedad"],
        methods=["GET", "HEAD", "OPTIONS"],
    )()


def _permiso_agregar():
    return get_dynamic_permissions(
        ["nomina.add_nominanovedad"],
        methods=["POST"],
    )()


def _datos(serializer):
    if serializer.is_valid():
        return serializer.validated_data
    errores = serializer.errors
    campo = next(iter(errores))
    detalle = errores[campo]
    if isinstance(detalle, list):
        texto = str(detalle[0])
    else:
        texto = str(detalle)
    raise NominaValidationError(texto, field=str(campo))


def _movimiento(movimiento) -> dict:
    return {
        "id": movimiento.pk,
        "tipo": movimiento.tipo,
        "fecha_inicio": movimiento.fecha_inicio,
        "fecha_fin": movimiento.fecha_fin,
        "dias_habiles": movimiento.dias_habiles,
        "dias_calendario": movimiento.dias_calendario,
    }


class VacacionViewSet(ViewSet):
    def get_permissions(self):
        permisos = [
            PlanActivoPermission(),
            RequireModuloNominaPermission(),
        ]
        if self.action == "list":
            permisos.append(_permiso_ver())
        else:
            permisos.append(_permiso_agregar())
        return permisos

    def list(self, request):
        contrato_id = entero(
            request.query_params.get("contrato"),
            "contrato",
            obligatorio=True,
        )
        try:
            datos = VacacionService.consultar(contrato_id)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(datos)

    @action(detail=False, methods=["post"], url_path="disfrute")
    def disfrute(self, request):
        try:
            datos = _datos(DisfruteVacacionSerializer(data=request.data))
            movimiento = VacacionService.disfrutar(
                request.user,
                datos["contrato_id"],
                datos["inicio"],
                datos["dias_habiles"],
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(_movimiento(movimiento), status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], url_path="dinero")
    def dinero(self, request):
        try:
            datos = _datos(DineroVacacionSerializer(data=request.data))
            movimiento = VacacionService.pagar_dinero(
                request.user,
                datos["contrato_id"],
                datos["fecha"],
                datos["dias_habiles"],
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(_movimiento(movimiento), status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], url_path="anular")
    def anular(self, request):
        try:
            datos = _datos(AnularVacacionSerializer(data=request.data))
            VacacionService.anular_disfrute(request.user, datos["movimiento_id"])
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(status=status.HTTP_204_NO_CONTENT)
