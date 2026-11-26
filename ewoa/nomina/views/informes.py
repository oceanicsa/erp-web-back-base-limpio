import zipfile
from io import BytesIO

from django.http import HttpResponse
from rest_framework.decorators import action
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.services.archivo_bancario_service import ArchivoBancarioService
from ewoa.nomina.services.desprendible_email import DesprendibleEmailService
from ewoa.nomina.services.informe_nomina_service import InformeNominaService
from ewoa.nomina.views.permisos import entero, permisos_descarga


class PdfAceptadoRenderer(BaseRenderer):
    """Deja pasar Accept application/pdf. FileResponse no se renderiza."""

    media_type = "application/pdf"
    format = "pdf"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, (bytes, bytearray)):
            return data
        return JSONRenderer().render(data)


class PlanoAceptadoRenderer(BaseRenderer):
    """Deja pasar Accept text/plain. El archivo no se renderiza."""

    media_type = "text/plain"
    format = "txt"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, (bytes, bytearray)):
            return data
        return JSONRenderer().render(data)


class ZipAceptadoRenderer(BaseRenderer):
    """Deja pasar Accept application/zip. El archivo no se renderiza."""

    media_type = "application/zip"
    format = "zip"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, (bytes, bytearray)):
            return data
        return JSONRenderer().render(data)


class InformeViewSet(ViewSet):
    def get_permissions(self):
        return permisos_descarga()

    @action(
        detail=False,
        methods=["get"],
        url_path="desprendible",
        renderer_classes=[JSONRenderer, PdfAceptadoRenderer],
    )
    def desprendible(self, request):
        encabezado_id = entero(
            request.query_params.get("encabezado"),
            "encabezado",
            obligatorio=True,
        )
        empleado_id = entero(request.query_params.get("empleado"), "empleado")
        try:
            return InformeNominaService.pdf_desprendible(
                request.user,
                encabezado_id=encabezado_id,
                empleado_id=empleado_id,
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(detail=False, methods=["post"], url_path="desprendible/enviar")
    def enviar_desprendible(self, request):
        encabezado_id = entero(
            request.data.get("encabezado"),
            "encabezado",
            obligatorio=True,
        )
        empleado_id = entero(request.data.get("empleado"), "empleado")
        reenviar = _pide_reenvio(request.data.get("reenviar"))
        try:
            return Response(
                DesprendibleEmailService.enviar(
                    request.user,
                    encabezado_id=encabezado_id,
                    empleado_id=empleado_id,
                    reenviar=reenviar,
                )
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="planilla",
        renderer_classes=[JSONRenderer, PdfAceptadoRenderer],
    )
    def planilla(self, request):
        encabezado_id = entero(
            request.query_params.get("encabezado"),
            "encabezado",
            obligatorio=True,
        )
        try:
            return InformeNominaService.pdf_planilla(
                request.user, encabezado_id=encabezado_id
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="certificado",
        renderer_classes=[JSONRenderer, PdfAceptadoRenderer],
    )
    def certificado(self, request):
        empleado_id = entero(
            request.query_params.get("empleado"),
            "empleado",
            obligatorio=True,
        )
        try:
            return InformeNominaService.pdf_certificado(
                request.user, empleado_id=empleado_id
            )
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)


class ArchivoBancarioViewSet(ViewSet):
    renderer_classes = [
        JSONRenderer,
        PlanoAceptadoRenderer,
        ZipAceptadoRenderer,
    ]

    def get_permissions(self):
        return permisos_descarga()

    def list(self, request):
        encabezado_id = entero(
            request.query_params.get("encabezado"),
            "encabezado",
            obligatorio=True,
        )
        try:
            datos = ArchivoBancarioService.armar(request.user, encabezado_id)
        except NominaError as exc:
            return Response(exc.detail, status=exc.status_code)
        if request.query_params.get("descargar") in ("1", "true", "si"):
            return _respuesta_descarga(datos)
        return Response(datos)


def _pide_reenvio(valor) -> bool:
    if valor is True:
        return True
    return str(valor or "").strip().lower() in {"1", "true", "si"}


def _bytes_plano(contenido: str) -> bytes:
    """Un byte por carácter. Lo que no cabe en Latin-1 pasa a '?'."""
    return contenido.encode("latin-1", errors="replace")


def _cuerpo_archivo(item: dict):
    if item["nombre"].endswith(".csv"):
        return item["contenido"], "text/plain; charset=utf-8"
    return _bytes_plano(item["contenido"]), "text/plain; charset=iso-8859-1"


def _respuesta_descarga(datos: dict):
    archivos = datos["archivos"]
    if not archivos:
        return Response(
            {"detail": "No hay pagos para el archivo."},
            status=400,
        )
    if len(archivos) == 1:
        cuerpo, tipo = _cuerpo_archivo(archivos[0])
        response = HttpResponse(cuerpo, content_type=tipo)
        nombre = archivos[0]["nombre"]
        response["Content-Disposition"] = f'attachment; filename="{nombre}"'
        return response
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archivo:
        for item in archivos:
            cuerpo, _tipo = _cuerpo_archivo(item)
            archivo.writestr(item["nombre"], cuerpo)
    response = HttpResponse(buffer.getvalue(), content_type="application/zip")
    nombre = datos["nombre_archivo"]
    response["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return response
