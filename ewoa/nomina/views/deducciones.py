from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaPermission,
)
from ewoa.nomina.errors.errores_nomina import NominaError, NominaValidationError
from ewoa.nomina.models import Embargo, Prestamo, PrestamoPeriodo
from ewoa.nomina.serializers.deducciones import (
    EmbargoSerializer,
    PrestamoPeriodoSerializer,
    PrestamoSerializer,
    anotar_pagado,
    pagado_de_embargo,
)
from ewoa.nomina.services.costo_empleador_service import CostoEmpleadorService
from ewoa.nomina.services.deducciones_service import eliminar_excepcion_prestamo
from ewoa.nomina.services.listado_export import (
    anio_mes,
    empleado_filtrado,
    listado_costo,
    listado_embargos,
    listado_prestamos,
)
from ewoa.nomina.views.exportar_listado import ExportarListadoMixin
from ewoa.utils.permissions import get_dynamic_permissions


def _permisos():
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


class PrestamoViewSet(ExportarListadoMixin, ViewSet):
    def get_permissions(self):
        return _permisos()

    def list(self, request):
        qs = Prestamo.objects.select_related("empleado").order_by("id")
        empleado = request.query_params.get("empleado")
        if empleado not in (None, ""):
            empleado_id = _pk(empleado)
            if empleado_id is None:
                raise NominaValidationError(
                    "El empleado no es válido", field="empleado"
                )
            qs = qs.filter(empleado_id=empleado_id)
        return Response(PrestamoSerializer(qs, many=True).data)

    def create(self, request):
        serializer = PrestamoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        prestamo = serializer.save()
        return Response(
            PrestamoSerializer(prestamo).data, status=status.HTTP_201_CREATED
        )

    def partial_update(self, request, pk=None):
        prestamo = self._cargar(pk)
        if prestamo is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        serializer = PrestamoSerializer(prestamo, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(PrestamoSerializer(prestamo).data)

    def destroy(self, request, pk=None):
        prestamo = self._cargar(pk)
        if prestamo is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        prestamo.activo = False
        prestamo.save(update_fields=["activo", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get", "post"], url_path="excepciones")
    def excepciones(self, request, pk=None):
        prestamo = self._cargar(pk)
        if prestamo is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if request.method == "GET":
            filas = prestamo.excepciones.order_by("anio", "mes")
            return Response(PrestamoPeriodoSerializer(filas, many=True).data)
        serializer = PrestamoPeriodoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        fila, _ = PrestamoPeriodo.objects.update_or_create(
            prestamo=prestamo,
            anio=data["anio"],
            mes=data["mes"],
            defaults={
                "tipo": data["tipo"],
                "valor": data.get("valor"),
            },
        )
        return Response(
            PrestamoPeriodoSerializer(fila).data, status=status.HTTP_201_CREATED
        )

    @action(
        detail=True,
        methods=["delete"],
        url_path=r"excepciones/(?P<excepcion_id>[^/.]+)",
    )
    def eliminar_excepcion(self, request, pk=None, excepcion_id=None):
        prestamo = self._cargar(pk)
        if prestamo is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if not eliminar_excepcion_prestamo(prestamo, _pk(excepcion_id)):
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def columnas_y_filas(self, request):
        return listado_prestamos(empleado_filtrado(request))

    @staticmethod
    def _cargar(pk) -> Prestamo | None:
        prestamo_id = _pk(pk)
        if prestamo_id is None:
            return None
        return (
            Prestamo.objects.filter(pk=prestamo_id).select_related("empleado").first()
        )


class EmbargoViewSet(ExportarListadoMixin, ViewSet):
    def get_permissions(self):
        return _permisos()

    def list(self, request):
        qs = anotar_pagado(
            Embargo.objects.select_related("empleado", "beneficiario").order_by(
                "prioridad", "id"
            )
        )
        empleado = request.query_params.get("empleado")
        if empleado not in (None, ""):
            empleado_id = _pk(empleado)
            if empleado_id is None:
                raise NominaValidationError(
                    "El empleado no es válido", field="empleado"
                )
            qs = qs.filter(empleado_id=empleado_id)
        return Response(EmbargoSerializer(qs, many=True).data)

    def create(self, request):
        serializer = EmbargoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        embargo = serializer.save()
        return Response(EmbargoSerializer(embargo).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        embargo = self._cargar(pk)
        if embargo is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        serializer = EmbargoSerializer(embargo, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(EmbargoSerializer(embargo).data)

    def destroy(self, request, pk=None):
        embargo = self._cargar(pk)
        if embargo is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if pagado_de_embargo(embargo) > 0:
            raise NominaValidationError(
                _("No se puede eliminar un embargo con pagos."),
                field="id",
                solution=_("Desactívelo si debe dejar de descontarse."),
            )
        embargo.activo = False
        embargo.save(update_fields=["activo", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"], url_path="beneficiarios")
    def beneficiarios(self, request):
        identificacion = str(request.data.get("identificacion") or "").strip()
        nombre = str(request.data.get("nombre") or "").strip()
        tipo_id = request.data.get("tipo_identificacion")
        if not identificacion or not nombre or tipo_id in (None, ""):
            raise NominaValidationError(
                _("La identificación, el nombre y el tipo son obligatorios."),
                field="identificacion",
            )
        try:
            tipo = TipoDeIdentificacion.objects.get(pk=int(tipo_id))
        except (TipoDeIdentificacion.DoesNotExist, TypeError, ValueError) as exc:
            raise NominaValidationError(
                _("El tipo de identificación no existe."),
                field="tipo_identificacion",
            ) from exc
        existente = Tercero.objects.filter(identificacion=identificacion).first()
        if existente is not None:
            if existente.tipo_identificacion_id != tipo.pk:
                raise NominaValidationError(
                    _("Ya existe un tercero con esa identificación."),
                    field="identificacion",
                )
            return Response({"id": existente.pk, "display_name": str(existente)})
        partes = nombre.split()
        apellido = " ".join(partes[1:]) if len(partes) > 1 else partes[0]
        descripcion = f"{nombre} {identificacion}"[:250]
        tercero = Tercero.objects.create(
            identificacion=identificacion[:20],
            descripcion=descripcion,
            nombre_1=partes[0][:30],
            apellido_1=apellido[:30],
            tipo_identificacion=tipo,
            es_proveedor=True,
        )
        return Response(
            {"id": tercero.pk, "display_name": str(tercero)},
            status=status.HTTP_201_CREATED,
        )

    def columnas_y_filas(self, request):
        return listado_embargos(empleado_filtrado(request))

    @staticmethod
    def _cargar(pk) -> Embargo | None:
        embargo_id = _pk(pk)
        if embargo_id is None:
            return None
        return (
            Embargo.objects.filter(pk=embargo_id)
            .select_related("empleado", "beneficiario")
            .first()
        )


class CostoEmpleadorViewSet(ExportarListadoMixin, ViewSet):
    def get_permissions(self):
        return _permisos()

    def list(self, request):
        anio, mes = anio_mes(request)
        try:
            filas = CostoEmpleadorService.consultar(anio, mes)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        for fila in filas:
            fila["ibc_empleador"] = str(fila["ibc_empleador"])
            fila["lineas"] = {
                codigo: str(valor) for codigo, valor in fila["lineas"].items()
            }
        return Response(filas)

    def columnas_y_filas(self, request):
        anio, mes = anio_mes(request)
        return listado_costo(anio, mes)
