import io
import zipfile
from datetime import date

from django.http import HttpResponse
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaDescargaPermission,
    RequireModuloNominaPermission,
)
from ewoa.nomina.errors.errores_nomina import NominaError, NominaValidationError
from ewoa.nomina.models import NominaNovedadPila, PilaPlanilla, TipoNovedadPila
from ewoa.nomina.serializers.pila import (
    NovedadPilaSerializer,
    NovedadPilaUpdateSerializer,
    NovedadPilaWriteSerializer,
    PilaCrearSerializer,
    PilaPlanillaSerializer,
    TipoNovedadPilaSerializer,
)
from ewoa.nomina.services.listado_export import listado_novedades_pila
from ewoa.nomina.services.pila.exportar import ExportadorPila
from ewoa.nomina.services.pila.generador import PilaGenerador
from ewoa.nomina.services.pila.novedades import NovedadPilaService
from ewoa.nomina.views.exportar_listado import ExportarListadoMixin
from ewoa.utils.permissions import get_dynamic_permissions


def _permisos_pila():
    return [
        PlanActivoPermission(),
        RequireModuloNominaPermission(),
        get_dynamic_permissions(["nomina.liquidar"])(),
    ]


def _pk(valor) -> int | None:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _filtrar_periodo(qs, request):
    anio = request.query_params.get("anio")
    mes = request.query_params.get("mes")
    if anio not in (None, ""):
        anio_id = _pk(anio)
        if anio_id is None:
            raise NominaValidationError("El año no es válido", field="anio")
        qs = qs.filter(anio=anio_id)
    if mes not in (None, ""):
        mes_id = _pk(mes)
        if mes_id is None or not 1 <= mes_id <= 12:
            raise NominaValidationError("El mes no es válido", field="mes")
        qs = qs.filter(mes=mes_id)
    empleado = request.query_params.get("empleado")
    if empleado not in (None, ""):
        empleado_id = _pk(empleado)
        if empleado_id is None:
            raise NominaValidationError(_("El empleado no es válido"), field="empleado")
        qs = qs.filter(empleado_id=empleado_id)
    tipo = request.query_params.get("tipo")
    if tipo not in (None, ""):
        tipo_id = _pk(tipo)
        if tipo_id is None:
            raise NominaValidationError(_("El tipo no es válido"), field="tipo")
        qs = qs.filter(tipo_id=tipo_id)
    desde = _fecha_param(request, "fecha_desde", _("La fecha desde no es válida"))
    hasta = _fecha_param(request, "fecha_hasta", _("La fecha hasta no es válida"))
    if desde is not None:
        qs = qs.filter(fecha_fin__gte=desde)
    if hasta is not None:
        qs = qs.filter(fecha_inicio__lte=hasta)
    return qs


def _fecha_param(request, nombre: str, mensaje: str) -> date | None:
    valor = request.query_params.get(nombre)
    if valor in (None, ""):
        return None
    try:
        return date.fromisoformat(str(valor))
    except ValueError as exc:
        raise NominaValidationError(mensaje, field=nombre) from exc


class TipoNovedadPilaViewSet(ViewSet):
    def get_permissions(self):
        return _permisos_pila()

    def list(self, request):
        filas = TipoNovedadPila.objects.filter(activo=True).order_by("codigo")
        return Response(TipoNovedadPilaSerializer(filas, many=True).data)


class NovedadPilaViewSet(ExportarListadoMixin, ViewSet):
    def get_permissions(self):
        return _permisos_pila()

    def list(self, request):
        qs = NominaNovedadPila.objects.select_related("tipo", "empleado")
        return Response(
            NovedadPilaSerializer(_filtrar_periodo(qs, request), many=True).data
        )

    def columnas_y_filas(self, request):
        qs = NominaNovedadPila.objects.select_related("tipo", "empleado")
        return listado_novedades_pila(_filtrar_periodo(qs, request))

    def create(self, request):
        serializer = NovedadPilaWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            filas = NovedadPilaService.crear(
                request.user,
                tipo_id=data["tipo"],
                empleado_id=data["empleado"],
                fecha_inicio=data["fecha_inicio"],
                fecha_fin=data["fecha_fin"],
                prorroga_de_id=data.get("prorroga_de"),
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        cargadas = NominaNovedadPila.objects.filter(
            pk__in=[fila.pk for fila in filas]
        ).select_related("tipo", "empleado")
        return Response(
            NovedadPilaSerializer(cargadas, many=True).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, pk=None):
        serializer = NovedadPilaUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        novedad_id = _pk(pk)
        if novedad_id is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        try:
            NovedadPilaService.actualizar(
                request.user,
                novedad_id,
                fecha_inicio=data["fecha_inicio"],
                fecha_fin=data["fecha_fin"],
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        fila = NominaNovedadPila.objects.select_related("tipo", "empleado").get(
            pk=novedad_id
        )
        return Response(NovedadPilaSerializer(fila).data)

    def destroy(self, request, pk=None):
        novedad_id = _pk(pk)
        if novedad_id is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        try:
            NovedadPilaService.eliminar(request.user, novedad_id)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PilaViewSet(ViewSet):
    def get_permissions(self):
        if getattr(self, "action", None) == "archivo":
            return [
                PlanActivoPermission(),
                RequireModuloNominaDescargaPermission(),
                get_dynamic_permissions(["nomina.liquidar"])(),
            ]
        return _permisos_pila()

    def list(self, request):
        qs = PilaPlanilla.objects.prefetch_related(
            "nominas", "detalles__empleado"
        ).order_by("-anio", "-mes", "-version_pila")
        return Response(
            PilaPlanillaSerializer(_filtrar_periodo(qs, request), many=True).data
        )

    def create(self, request):
        serializer = PilaCrearSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            planilla = PilaGenerador.generar(
                request.user,
                anio=data["anio"],
                mes=data["mes"],
                operador=data.get("operador") or "",
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        planilla = self._cargar(planilla.pk)
        return Response(PilaPlanillaSerializer(planilla).data)

    def retrieve(self, request, pk=None):
        planilla_id = _pk(pk)
        if planilla_id is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        try:
            planilla = self._cargar(planilla_id)
        except PilaPlanilla.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(PilaPlanillaSerializer(planilla).data)

    @action(detail=True, methods=["post"], url_path="liquidar")
    def liquidar(self, request, pk=None):
        planilla_id = _pk(pk)
        if planilla_id is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        try:
            planilla = PilaGenerador.liquidar(request.user, planilla_id)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(PilaPlanillaSerializer(self._cargar(planilla.pk)).data)

    @action(detail=True, methods=["post"], url_path="borrador")
    def devolver_borrador(self, request, pk=None):
        planilla_id = _pk(pk)
        if planilla_id is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        try:
            planilla = PilaGenerador.devolver_borrador(request.user, planilla_id)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(PilaPlanillaSerializer(self._cargar(planilla.pk)).data)

    @action(detail=True, methods=["get"], url_path="archivo")
    def archivo(self, request, pk=None):
        planilla_id = _pk(pk)
        if planilla_id is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        try:
            planilla = PilaPlanilla.objects.get(pk=planilla_id)
            tipo1, tipo2 = ExportadorPila.archivos(planilla)
        except PilaPlanilla.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archivo_zip:
            archivo_zip.writestr("tipo1.txt", tipo1 + "\n")
            archivo_zip.writestr("tipo2.txt", tipo2 + "\n")
        nombre = f"pila-{planilla.anio}-{planilla.mes:02d}.zip"
        response = HttpResponse(buffer.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="{nombre}"'
        return response

    @staticmethod
    def _cargar(pk: int) -> PilaPlanilla:
        return PilaPlanilla.objects.prefetch_related(
            "nominas",
            "detalles__empleado",
            "detalles__contrato",
        ).get(pk=pk)
