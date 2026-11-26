from io import BytesIO

from django.http import FileResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.informes_personalizables.catalogo import listar_tablas
from ewoa.informes_personalizables.serializers.estructura_informe import (
    EstructuraInformePreviewPdfSerializer,
)
from ewoa.informes_personalizables.services import informe_pdf_service
from ewoa.informes_personalizables.utils.archivos_descarga import (
    sanitizar_nombre_archivo,
)
from ewoa.utils.permissions import get_dynamic_permissions


class CatalogoInformesPersonalizablesView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["informes_personalizables.view_estructurainforme"],
            methods=["GET"],
        )
    ]

    def get(self, request):
        return Response({"data": {"tablas": listar_tablas()}})


class PreviewPdfInformeView(APIView):
    permission_classes = [
        get_dynamic_permissions(
            ["informes_personalizables.view_estructurainforme"],
            methods=["POST"],
        )
    ]

    def post(self, request):
        serializer = EstructuraInformePreviewPdfSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pdf_bytes, nombre = informe_pdf_service.generar_pdf_desde_payload_bytes(
            request, serializer.validated_data
        )
        return FileResponse(
            BytesIO(pdf_bytes),
            content_type="application/pdf",
            as_attachment=False,
            filename=sanitizar_nombre_archivo(nombre, "pdf"),
        )
