"""
API REST — facturación masiva.
"""

from django.http import HttpResponse
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloFacturacionPermission,
)
from ewoa.inventory.errors.errores_facturacion_masiva import FacturacionMasivaError
from ewoa.inventory.services.facturacion_masiva_config_service import (
    FacturacionMasivaConfigService,
)
from ewoa.inventory.services.facturacion_masiva_ejecucion_service import (
    FacturacionMasivaEjecucionService,
    serializar_ejecucion,
)
from ewoa.inventory.services.facturacion_masiva_export_service import (
    FacturacionMasivaExportService,
)
from ewoa.inventory.services.facturacion_masiva_import_service import (
    FacturacionMasivaImportService,
    generar_plantilla_excel,
)
from ewoa.utils.permissions import get_dynamic_permissions


def _entero_requerido(body, campo: str) -> int:
    if campo not in body or body[campo] in (None, ""):
        raise FacturacionMasivaError(
            message=_("El campo %(campo)s es obligatorio.") % {"campo": campo},
            field=campo,
            code="FMAS_001",
        )
    try:
        return int(body[campo])
    except (TypeError, ValueError) as exc:
        raise FacturacionMasivaError(
            message=_("El campo %(campo)s debe ser numérico.") % {"campo": campo},
            field=campo,
            code="FMAS_001",
        ) from exc


class FacturacionMasivaViewSet(
    GenericViewSet
):  # pylint: disable=too-many-public-methods
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        base = [
            PlanActivoPermission(),
            RequireModuloFacturacionPermission(),
        ]
        if self.action in (
            "parametros",
            "terceros",
            "copiar_tercero",
            "eliminar_terceros",
            "actualizar_activo_masivo",
            "agregar_producto_masivo",
            "plantilla_importacion",
            "validar_importacion",
            "importar_configuracion",
        ):
            return base + [
                get_dynamic_permissions(
                    ["inventory.gestionar_facturacion_masiva"],
                    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                )()
            ]
        return base + [
            get_dynamic_permissions(
                ["inventory.generar_facturacion_masiva"],
                methods=["GET", "POST"],
            )()
        ]

    @action(detail=False, methods=["get", "put"], url_path="parametros")
    def parametros(self, request):
        if request.method == "GET":
            data = FacturacionMasivaConfigService.obtener_parametros(request.user)
        else:
            data = FacturacionMasivaConfigService.guardar_parametros(
                request.user, request.data
            )
        return Response({"data": data})

    @action(detail=False, methods=["get", "post"], url_path="terceros")
    def terceros(self, request):
        if request.method == "GET":
            activo_raw = request.query_params.get("activo")
            activo = None if activo_raw is None else activo_raw.lower() in (
                "1",
                "true",
            )
            data = FacturacionMasivaConfigService.listar_terceros_config(
                request.user,
                activo=activo,
                buscar=request.query_params.get("buscar", ""),
            )
            return Response({"data": data})
        body = request.data
        data = FacturacionMasivaConfigService.guardar_tercero_config(
            request.user,
            tercero_id=_entero_requerido(body, "tercero_id"),
            activo=bool(body.get("activo", True)),
            productos=body.get("productos") or [],
        )
        return Response({"data": data})

    @action(detail=False, methods=["post"], url_path="terceros/copiar")
    def copiar_tercero(self, request):
        body = request.data
        data = FacturacionMasivaConfigService.copiar_config(
            request.user,
            origen_config_id=_entero_requerido(body, "origen_config_id"),
            destino_tercero_id=_entero_requerido(body, "destino_tercero_id"),
        )
        return Response({"data": data})

    @action(detail=False, methods=["post"], url_path="terceros/eliminar-masivo")
    def eliminar_terceros(self, request):
        ids = request.data.get("config_ids") or []
        data = FacturacionMasivaConfigService.eliminar_masivo(request.user, ids)
        return Response({"data": data})

    @action(detail=False, methods=["post"], url_path="terceros/activo-masivo")
    def actualizar_activo_masivo(self, request):
        body = request.data
        data = FacturacionMasivaConfigService.actualizar_activo_masivo(
            request.user,
            config_ids=body.get("config_ids") or [],
            activo=bool(body.get("activo", True)),
        )
        return Response({"data": data})

    @action(detail=False, methods=["post"], url_path="terceros/agregar-producto")
    def agregar_producto_masivo(self, request):
        body = request.data
        data = FacturacionMasivaConfigService.agregar_producto_masivo(
            request.user,
            config_ids=body.get("config_ids") or [],
            producto_id=_entero_requerido(body, "producto_id"),
            cantidad=body.get("cantidad"),
            precio_unitario=body.get("precio_unitario"),
        )
        return Response({"data": data})

    @action(detail=False, methods=["get"], url_path="terceros/plantilla-importacion")
    def plantilla_importacion(self, request):
        FacturacionMasivaConfigService.obtener_parametros(request.user)
        contenido = generar_plantilla_excel()
        response = HttpResponse(
            contenido,
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        response["Content-Disposition"] = (
            'attachment; filename="plantilla_facturacion_masiva.xlsx"'
        )
        return response

    @action(
        detail=False,
        methods=["post"],
        url_path="terceros/validar-importacion",
        parser_classes=[MultiPartParser, FormParser],
    )
    def validar_importacion(self, request):
        archivo = request.FILES.get("archivo")
        if not archivo:
            raise FacturacionMasivaError(
                message=_("Falta el archivo Excel."),
                field="archivo",
                code="FMAS_032",
            )
        data = FacturacionMasivaImportService.procesar_archivo(
            request.user, archivo, solo_validar=True
        )
        return Response({"data": data})

    @action(
        detail=False,
        methods=["post"],
        url_path="terceros/importar",
        parser_classes=[MultiPartParser, FormParser],
    )
    def importar_configuracion(self, request):
        archivo = request.FILES.get("archivo")
        if not archivo:
            raise FacturacionMasivaError(
                message=_("Falta el archivo Excel."),
                field="archivo",
                code="FMAS_032",
            )
        data = FacturacionMasivaImportService.procesar_archivo(
            request.user, archivo, solo_validar=False
        )
        return Response({"data": data})

    @action(detail=False, methods=["post"], url_path="preview")
    def preview(self, request):
        data = FacturacionMasivaEjecucionService.preview(request.user, request.data)
        return Response({"data": data})

    @action(detail=False, methods=["post"], url_path="generar")
    def generar(self, request):
        ejecucion = FacturacionMasivaEjecucionService.encolar_generacion(
            request.user, request.data
        )
        return Response(
            {
                "message": _("Generación de facturación masiva en cola"),
                "data": serializar_ejecucion(ejecucion),
            },
            status=status.HTTP_202_ACCEPTED,
        )

    @action(detail=False, methods=["get"], url_path="ejecuciones")
    def listar_ejecuciones(self, request):
        data = FacturacionMasivaEjecucionService.listar_historial(
            request.user,
            anio=request.query_params.get("anio"),
            estado=request.query_params.get("estado"),
        )
        return Response({"data": data})

    @action(detail=True, methods=["get"], url_path="estado")
    def estado(self, request, pk=None):
        payload = FacturacionMasivaEjecucionService.obtener_ejecucion(
            request.user, int(pk)
        )
        return Response(payload)

    @action(detail=True, methods=["get"], url_path="detalles")
    def detalles(self, request, pk=None):
        data = FacturacionMasivaEjecucionService.listar_detalles(
            request.user,
            int(pk),
            estado=request.query_params.get("estado"),
            buscar=request.query_params.get("buscar", ""),
        )
        return Response({"data": data})

    @action(detail=False, methods=["get"], url_path="ejecuciones/export/excel")
    def export_historial_excel(self, request):
        return FacturacionMasivaExportService.exportar_historial(request, "excel")

    @action(detail=False, methods=["get"], url_path="ejecuciones/export/pdf")
    def export_historial_pdf(self, request):
        return FacturacionMasivaExportService.exportar_historial(request, "pdf")

    @action(detail=True, methods=["get"], url_path="export/excel")
    def export_excel(self, request, pk=None):
        return FacturacionMasivaExportService.exportar_detalle(
            request, int(pk), "excel"
        )

    @action(detail=True, methods=["get"], url_path="export/pdf")
    def export_pdf(self, request, pk=None):
        return FacturacionMasivaExportService.exportar_detalle(
            request, int(pk), "pdf"
        )

    def handle_exception(self, exc):
        if isinstance(exc, FacturacionMasivaError):
            return Response(exc.detail, status=exc.status_code)
        return super().handle_exception(exc)
