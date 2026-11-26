from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.core.utils.validators import clean_error_response
from ewoa.cxc.errors.errores_documento_interfaz_cxc import (
    DocumentoInterfazCxcDocumentoAnuladoError,
    DocumentoInterfazCxcDocumentoNotFoundError,
    DocumentoInterfazCxcEdicionAbiertaError,
    DocumentoInterfazCxcError,
    DocumentoInterfazCxcFormaPagoInvalidaError,
    DocumentoInterfazCxcModoSinInterfazError,
    DocumentoInterfazCxcNoInterfazadoError,
    DocumentoInterfazCxcOperacionInterfazError,
    DocumentoInterfazCxcPagoPendienteError,
    DocumentoInterfazCxcPeriodoCerradoError,
    DocumentoInterfazCxcPermissionError,
    DocumentoInterfazCxcRegistroCarteraDuplicadoError,
    DocumentoInterfazCxcSaldoInicialNoRevertibleError,
    DocumentoInterfazCxcSinCarteraError,
    DocumentoInterfazCxcSinItemsError,
    DocumentoInterfazCxcTerceroInvalidoError,
    DocumentoInterfazCxcTipoDocumentoClaseError,
    DocumentoInterfazCxcYaInterfazadoError,
)
from ewoa.cxc.services.documento_interfaz_cxc_service import DocumentoInterfazCxcService
from ewoa.inventory.models.documentos import Documento
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoInterfazCxcViewSet(GenericViewSet):
    """
    POST ``documento/{id}/interfaz`` y ``documento/{id}/revertir-interfaz``
    (``id`` = documento de inventario). Patrón de acciones tipo ``GrupoViewSet``.
    """

    queryset = Documento.objects.all()
    lookup_field = "pk"
    lookup_value_regex = "[0-9]+"

    def finalize_response(self, request, response, *args, **kwargs):
        if response.status_code >= 400:
            if isinstance(response, Response) and hasattr(response, "data"):
                if isinstance(response.data, dict):
                    response.data = clean_error_response(response.data)
                    if hasattr(response, "_is_rendered"):
                        response._is_rendered = False
        return super().finalize_response(request, response, *args, **kwargs)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxc.add_documentocxc"], methods=["POST"])
        ],
        url_path="interfaz",
    )
    def interfaz(self, request, pk=None):
        try:
            result = DocumentoInterfazCxcService().interfazar(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoInterfazCxcPermissionError,
            DocumentoInterfazCxcDocumentoNotFoundError,
            DocumentoInterfazCxcTipoDocumentoClaseError,
            DocumentoInterfazCxcModoSinInterfazError,
            DocumentoInterfazCxcDocumentoAnuladoError,
            DocumentoInterfazCxcPagoPendienteError,
            DocumentoInterfazCxcYaInterfazadoError,
            DocumentoInterfazCxcEdicionAbiertaError,
            DocumentoInterfazCxcSinItemsError,
            DocumentoInterfazCxcPeriodoCerradoError,
            DocumentoInterfazCxcTerceroInvalidoError,
            DocumentoInterfazCxcFormaPagoInvalidaError,
            DocumentoInterfazCxcRegistroCarteraDuplicadoError,
            DocumentoInterfazCxcSaldoInicialNoRevertibleError,
            DocumentoInterfazCxcOperacionInterfazError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxc.delete_documentocxc"], methods=["POST"])
        ],
        url_path="revertir-interfaz",
    )
    def revertir_interfaz(self, request, pk=None):
        try:
            result = DocumentoInterfazCxcService().revertir_interfaz(
                request.user, int(pk)
            )
            return Response(result, status=status.HTTP_200_OK)
        except DocumentoInterfazCxcError as exc:
            return Response(exc.detail, status=exc.status_code)
