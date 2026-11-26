from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.core.utils.validators import clean_error_response
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.services.documento_interfaz_cxp_service import DocumentoInterfazCxpService
from ewoa.inventory.models.documentos import Documento
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoInterfazCxpViewSet(GenericViewSet):
    queryset = Documento.objects.all()
    lookup_field = "pk"
    lookup_value_regex = "[0-9]+"

    def finalize_response(self, request, response, *args, **kwargs):
        if response.status_code >= 400:
            if isinstance(response, Response) and hasattr(response, "data"):
                if isinstance(response.data, dict):
                    try:
                        response.data = clean_error_response(response.data)
                        if hasattr(response, "_is_rendered"):
                            response._is_rendered = False
                    except Exception:  # noqa: BLE001
                        pass
        return super().finalize_response(request, response, *args, **kwargs)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxp.add_documentocxp"], methods=["POST"])
        ],
        url_path="interfaz",
    )
    def interfaz(self, request, pk=None):
        try:
            result = DocumentoInterfazCxpService().interfazar(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxp.delete_documentocxp"], methods=["POST"])
        ],
        url_path="revertir-interfaz",
    )
    def revertir_interfaz(self, request, pk=None):
        try:
            result = DocumentoInterfazCxpService().revertir_interfaz(
                request.user, int(pk)
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)
