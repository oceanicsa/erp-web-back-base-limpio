import io
import zipfile
from datetime import date
from decimal import Decimal

from django.http import HttpResponse
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloNominaPermission,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp, exportar_informe
from ewoa.nomina.errors.errores_nomina import NominaError, NominaValidationError
from ewoa.nomina.models import NominaEmpresaConfig
from ewoa.nomina.services.listado_export import empleado_filtrado, listado_provisiones
from ewoa.nomina.services.provision_service import (
    ProvisionService,
    fechas_novedad_intereses,
)
from ewoa.nomina.views.exportar_listado import ExportarListadoMixin
from ewoa.utils.permissions import get_dynamic_permissions


def _empleado_pedido(request) -> int | None:
    if request.method != "GET":
        crudo = request.data.get("empleado")
        if crudo not in (None, ""):
            try:
                return int(crudo)
            except (TypeError, ValueError) as exc:
                raise NominaValidationError(
                    _("El empleado no es válido"),
                    field="empleado",
                ) from exc
    return empleado_filtrado(request)


def _permisos():
    return [
        PlanActivoPermission(),
        RequireModuloNominaPermission(),
        get_dynamic_permissions(["nomina.liquidar"])(),
    ]


class ProvisionViewSet(ExportarListadoMixin, ViewSet):
    def get_permissions(self):
        return _permisos()

    def list(self, request):
        return Response(ProvisionService.consultar(empleado_filtrado(request)))

    def columnas_y_filas(self, request):
        return listado_provisiones(empleado_filtrado(request))

    @action(detail=False, methods=["get", "post"], url_path="prima")
    def prima(self, request):
        return self._periodo(
            request,
            codigo="PRIMA",
            con_semestre=True,
        )

    @action(detail=False, methods=["get", "post"], url_path="cesantias")
    def cesantias(self, request):
        return self._periodo(
            request,
            codigo="CESANTIAS",
            con_semestre=False,
        )

    @action(detail=False, methods=["get"], url_path="prima/exportar")
    def prima_exportar(self, request):
        return self._exportar_periodo(request, "PRIMA", True, "excel")

    @action(detail=False, methods=["get"], url_path="prima/imprimir")
    def prima_imprimir(self, request):
        return self._exportar_periodo(request, "PRIMA", True, "pdf")

    @action(detail=False, methods=["get"], url_path="cesantias/exportar")
    def cesantias_exportar(self, request):
        return self._exportar_periodo(request, "CESANTIAS", False, "excel")

    @action(detail=False, methods=["get"], url_path="cesantias/imprimir")
    def cesantias_imprimir(self, request):
        return self._exportar_periodo(request, "CESANTIAS", False, "pdf")

    @action(detail=False, methods=["get", "post"], url_path="intereses")
    def intereses(self, request):
        return self._intereses(request)

    @action(detail=False, methods=["get"], url_path="intereses/exportar")
    def intereses_exportar(self, request):
        return self._exportar_periodo(request, "INT_CESANTIAS", False, "excel")

    @action(detail=False, methods=["get"], url_path="intereses/imprimir")
    def intereses_imprimir(self, request):
        return self._exportar_periodo(request, "INT_CESANTIAS", False, "pdf")

    @action(detail=False, methods=["get"], url_path="cesantias/fondo")
    def cesantias_fondo(self, request):
        try:
            ventana = self._ventana(request, False)
            empleado_id = _empleado_pedido(request)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        anio = ventana[0]
        return _zip_fondos(ProvisionService.filas_fondo(anio, empleado_id))

    def _leer_entero(self, request, nombre: str):
        crudo = request.data.get(nombre)
        if crudo in (None, ""):
            crudo = request.query_params.get(nombre)
        if crudo in (None, ""):
            return None
        return int(crudo)

    def _ventana(self, request, con_semestre: bool):
        hoy = date.today()
        if con_semestre:
            sugerido_anio, sugerido_semestre = ProvisionService.sugerir_prima(hoy)
        else:
            sugerido_anio = ProvisionService.sugerir_cesantias(hoy)
            sugerido_semestre = None
        try:
            anio = self._leer_entero(request, "anio") or sugerido_anio
            semestre = sugerido_semestre
            if con_semestre:
                semestre = self._leer_entero(request, "semestre") or sugerido_semestre
                mes_desde, mes_hasta = ProvisionService.meses_semestre(semestre)
            else:
                mes_desde, mes_hasta = 1, 12
        except (TypeError, ValueError):
            raise NominaValidationError(
                "El año o el semestre no es válido", field="anio"
            ) from None
        return (
            anio,
            semestre,
            mes_desde,
            mes_hasta,
            sugerido_anio,
            sugerido_semestre,
        )

    def _periodo(self, request, codigo: str, con_semestre: bool):
        try:
            ventana = self._ventana(request, con_semestre)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        anio, semestre, mes_desde, mes_hasta, sugerido_anio, sugerido_semestre = (
            ventana
        )
        if request.method == "GET":
            return Response(
                {
                    "anio": anio,
                    "semestre": semestre,
                    "sugerido_anio": sugerido_anio,
                    "sugerido_semestre": sugerido_semestre,
                    "filas": ProvisionService.saldos_ventana(
                        codigo, anio, mes_desde, mes_hasta
                    ),
                }
            )
        try:
            filas = ProvisionService.pagar_ventana(
                codigo=codigo,
                anio=anio,
                mes_desde=mes_desde,
                mes_hasta=mes_hasta,
                observacion=f"Pago {codigo} {anio}",
                empleado_id=_empleado_pedido(request),
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        total = sum((Decimal(fila["saldo"]) for fila in filas), Decimal("0"))
        return Response(
            {"pagos": len(filas), "total": str(total)},
            status=status.HTTP_201_CREATED,
        )

    def _intereses(self, request):  # pylint: disable=too-many-locals
        try:
            pedido = self._leer_entero(request, "anio")
        except (TypeError, ValueError):
            raise NominaValidationError(
                _("El año no es válido"), field="anio"
            ) from None
        anio = pedido or (date.today().year - 1)
        config = NominaEmpresaConfig.obtener()
        quincena = config.quincena_intereses_cesantias or 1
        plazo = date(anio + 1, 1, 31).isoformat()
        if request.method == "GET":
            return Response(
                {
                    "anio": anio,
                    "sugerido_anio": date.today().year - 1,
                    "plazo": plazo,
                    "quincena": quincena,
                    "filas": ProvisionService.saldos_ventana(
                        "INT_CESANTIAS", anio, 1, 12
                    ),
                }
            )
        try:
            filas = ProvisionService.pagar_ventana(
                codigo="INT_CESANTIAS",
                anio=anio,
                mes_desde=1,
                mes_hasta=12,
                observacion=f"Pago INT_CESANTIAS {anio}",
                empleado_id=_empleado_pedido(request),
                fechas_novedad=lambda empleado_id: fechas_novedad_intereses(
                    anio, quincena, empleado_id
                ),
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        total = sum((Decimal(fila["saldo"]) for fila in filas), Decimal("0"))
        return Response(
            {"pagos": len(filas), "total": str(total), "plazo": plazo},
            status=status.HTTP_201_CREATED,
        )

    def _exportar_periodo(  # pylint: disable=too-many-locals
        self, request, codigo: str, con_semestre: bool, tipo: str
    ):
        try:
            ventana = self._ventana(request, con_semestre)
            empleado_id = _empleado_pedido(request)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        anio, _semestre, mes_desde, mes_hasta, _sug_anio, _sug_sem = ventana
        filas = [
            {
                "empleado_nombre": fila["empleado_nombre"],
                "saldo": Decimal(fila["saldo"]),
            }
            for fila in ProvisionService.saldos_ventana(
                codigo,
                anio,
                mes_desde,
                mes_hasta,
                empleado_id,
            )
        ]
        columnas = [
            ExportarColumnaProp(
                llave="empleado_nombre",
                titulo="Empleado",
                ancho_porcentaje=40,
            ),
            ExportarColumnaProp(
                llave="saldo",
                titulo="Saldo",
                es_numero_formateado=True,
                cantidad_decimales=2,
                ancho_porcentaje=20,
            ),
        ]
        return exportar_informe(tipo, codigo, codigo.lower(), columnas, filas)


def _zip_fondos(filas: list[dict]) -> HttpResponse:
    grupos: dict[str, list] = {}
    for fila in filas:
        codigo = str(fila.get("codigo_fondo") or "").strip() or "sin-codigo"
        grupos.setdefault(codigo, []).append(fila)
    if not grupos:
        grupos["sin-codigo"] = []
    buffer = io.BytesIO()
    columnas = _columnas_fondo()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archivo:
        for codigo, grupo in grupos.items():
            seguro = "".join(
                caracter if caracter.isalnum() or caracter in "-_" else "_"
                for caracter in codigo
            )
            libro = exportar_informe(
                "excel",
                "Cesantías",
                f"cesantias-fondo-{seguro}",
                columnas,
                grupo,
            )
            archivo.writestr(f"cesantias-fondo-{seguro}.xlsx", libro.content)
    respuesta = HttpResponse(buffer.getvalue(), content_type="application/zip")
    respuesta["Content-Disposition"] = 'attachment; filename="cesantias-fondos.zip"'
    return respuesta


def _columnas_fondo() -> list[ExportarColumnaProp]:
    return [
        ExportarColumnaProp(llave="tipo_doc", titulo="TipoDoc"),
        ExportarColumnaProp(llave="numero_doc", titulo="No.Doc"),
        ExportarColumnaProp(llave="apellido1", titulo="Primer Apellido"),
        ExportarColumnaProp(llave="apellido2", titulo="Segundo Apellido"),
        ExportarColumnaProp(llave="nombre1", titulo="Primer Nombre"),
        ExportarColumnaProp(llave="nombre2", titulo="Segundo Nombre"),
        ExportarColumnaProp(
            llave="salario_basico",
            titulo="Salario Basico Mensual",
            es_numero_formateado=True,
            cantidad_decimales=2,
        ),
        ExportarColumnaProp(
            llave="dias",
            titulo="Días Laborados",
            es_numero_formateado=True,
        ),
        ExportarColumnaProp(
            llave="salario_base",
            titulo="Salario Base",
            es_numero_formateado=True,
            cantidad_decimales=2,
        ),
        ExportarColumnaProp(
            llave="aporte",
            titulo="Aporte de Cesantias",
            es_numero_formateado=True,
            cantidad_decimales=2,
        ),
        ExportarColumnaProp(llave="codigo_fondo", titulo="Código Fondo"),
    ]
