from django.http import HttpResponseBase
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.common.errors.errores_periodo import PeriodoClosedError
from ewoa.cxc.errors.errores_documento_interfaz_cxc import DocumentoInterfazCxcError
from ewoa.inventory.errors.errores_documento import (
    DocumentoAnuladoError,
    DocumentoCreateError,
    DocumentoDatosNoCuadranError,
    DocumentoDeleteError,
    DocumentoElectronicoNoAnulableError,
    DocumentoEnviadoDianError,
    DocumentoError,
    DocumentoImpresionTirillaError,
    DocumentoInvalidDataError,
    DocumentoNotEditableError,
    DocumentoNotFoundError,
    DocumentoPagadoError,
    DocumentoPagarPermissionError,
    DocumentoPeriodoCerradoError,
    DocumentoPermissionError,
    DocumentoRequiredFieldError,
    DocumentoTarifaBolsaError,
    DocumentoTipoDocumentoInactivoError,
    DocumentoUpdateError,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemSinItemsError
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoInactiveError,
    FormaPagoNotFoundError,
)
from ewoa.inventory.errors.errores_tipo_documento import TipoDocumentoInactiveError
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_documento_pedido import (
    PosPedidoComandadoAdminRequiredError,
    PosPedidoElectronicoAdminRequiredError,
)
from ewoa.pos.errors.errores_seccion_mesa import (
    PosSeccionMesaEnUsoError,
    PosSeccionMesaError,
    PosSeccionMesaInactivaError,
    PosSeccionMesaNotFoundError,
)
from ewoa.pos.permissions import PosFacturacionWritePlanMixin
from ewoa.pos.services.pos_documento_services import PosDocumentoService

_ERRORES_CERRAR_ELIMINAR_POS = (
    DocumentoPermissionError,
    DocumentoNotFoundError,
    DocumentoAnuladoError,
    DocumentoNotEditableError,
    PeriodoClosedError,
    DocumentoUpdateError,
    DocumentoEnviadoDianError,
    DocumentoElectronicoNoAnulableError,
    DocumentoDeleteError,
    DocumentoPeriodoCerradoError,
    DocumentoTipoDocumentoInactivoError,
    DocumentoError,
    PosPedidoComandadoAdminRequiredError,
    PosPedidoElectronicoAdminRequiredError,
)


class PosDocumentoViewSet(PosFacturacionWritePlanMixin, ViewSet):
    """
    Documentos POS: cabecera, consulta y acciones relacionadas.

    Incluye entre otras rutas:
    - GET/PUT/DELETE ``/api/pos/documento/{id}/``
    - POST ``/api/pos/documento/{id}/anular/``
    - GET ``/api/pos/documento/{id}/precuenta/``, ``/imprimir/``,
      ``/imprimir-comprobante-pago/``
    - POST ``/api/pos/documento/{id}/dividir/``, ``/unir/``, ``/mover/``,
      ``/registrar-bolsas/``, ``/pagar/``
    """

    def retrieve(self, request, pk=None, **_kwargs):
        """GET /api/pos/documento/{id}/ — documento con ítems"""
        try:
            result = PosDocumentoService.retrieve_documento_pos(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, **_kwargs):
        try:
            result = PosDocumentoService.update_documento_cabecera_pos(
                request.user, pk, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoError,
            DocumentoNotFoundError,
            DocumentoCreateError,
            DocumentoInvalidDataError,
            DocumentoRequiredFieldError,
            DocumentoUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=True, methods=["post"], url_path="anular")
    def anular(self, request, pk=None, **_kwargs):
        """POST /api/pos/documento/{id}/anular"""
        try:
            result = PosDocumentoService.anular_documento_pos(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except _ERRORES_CERRAR_ELIMINAR_POS as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None, **_kwargs):
        """DELETE /api/pos/documento/{id}/"""
        try:
            motivo = request.data.get("motivo") if hasattr(request, "data") else None
            result = PosDocumentoService.eliminar_documento_pos(
                request.user, pk, motivo
            )
            return Response(result, status=status.HTTP_200_OK)
        except _ERRORES_CERRAR_ELIMINAR_POS as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=True, methods=["get"], url_path="precuenta")
    def precuenta(self, request, pk=None, **_kwargs):
        """
        GET /api/pos/documento/{id}/precuenta
        Acepta `imprimir` opcional en query o (si llega) en body.
        """
        try:
            imprimir = None
            if hasattr(request, "query_params"):
                imprimir = request.query_params.get("imprimir")

            if hasattr(request, "data") and isinstance(request.data, dict):
                if "imprimir" in request.data:
                    imprimir = request.data.get("imprimir")

            result = PosDocumentoService.generar_precuenta_pos(
                request.user, pk, imprimir=imprimir
            )
            if isinstance(result, HttpResponseBase):
                return result
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
            DocumentoUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=True, methods=["post"], url_path="pagar")
    def pagar(self, request, pk=None, **_kwargs):
        """POST /api/pos/documento/{id}/pagar"""
        try:
            result = PosDocumentoService.pagar_documento_pos(
                request.user, pk, request.data, request=request
            )
            if isinstance(result, HttpResponseBase):
                return result
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPagarPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoPagadoError,
            DocumentoItemSinItemsError,
            DocumentoDatosNoCuadranError,
            FormaPagoNotFoundError,
            FormaPagoInactiveError,
            DocumentoInvalidDataError,
            DocumentoCreateError,
            DocumentoUpdateError,
            DocumentoNotEditableError,
            DocumentoTarifaBolsaError,
            DocumentoInterfazCxcError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=True, methods=["get"], url_path="imprimir")
    def imprimir(self, request, pk=None, **_kwargs):
        """
        GET /api/pos/documento/{id}/imprimir
        Query params:
          - formato: tirilla_pdf (default) | tirilla_impresora
        """
        try:
            formato = None
            if hasattr(request, "query_params"):
                formato = request.query_params.get("formato")
            result = PosDocumentoService.imprimir_documento_pos(
                request.user, pk, formato=formato
            )
            if isinstance(result, HttpResponseBase):
                return result
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
            DocumentoImpresionTirillaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["get"],
        url_path="imprimir-comprobante-pago",
    )
    def imprimir_comprobante_pago(self, request, pk=None, **_kwargs):
        """
        GET /api/pos/documento/{id}/imprimir-comprobante-pago/
        PDF comprobante de pago (mismo formato que ``pagar`` con ``imprimir=comprobante-pago``).
        """
        try:
            result = PosDocumentoService.imprimir_comprobante_pago_pos(request.user, pk)
            if isinstance(result, HttpResponseBase):
                return result
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
            DocumentoImpresionTirillaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=True, methods=["post"], url_path="dividir")
    def dividir(self, request, pk=None, **_kwargs):
        """POST /api/pos/documento/{id}/dividir"""
        try:
            result = PosDocumentoService.dividir_documento_pos(
                request.user, pk, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
            DocumentoUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=True, methods=["post"], url_path="unir")
    def unir(self, request, pk=None, **_kwargs):
        """POST /api/pos/documento/{id}/unir"""
        try:
            result = PosDocumentoService.unir_documentos_pos(
                request.user, pk, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
            DocumentoUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=True, methods=["post"], url_path="mover")
    def mover(self, request, pk=None, **_kwargs):
        """POST /api/pos/documento/{id}/mover"""
        try:
            result = PosDocumentoService.mover_documento_pos(
                request.user, pk, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
            DocumentoUpdateError,
            PosSeccionMesaError,
            PosSeccionMesaNotFoundError,
            PosSeccionMesaInactivaError,
            PosSeccionMesaEnUsoError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=True, methods=["post"], url_path="registrar-bolsas")
    def registrar_bolsas(self, request, pk=None, **_kwargs):
        """POST /api/pos/documento/{id}/registrar-bolsas"""
        try:
            cantidad_de_bolsas = request.data.get("cantidad_de_bolsas")
            result = DocumentoService.registrar_bolsas(
                request.user, pk, cantidad_de_bolsas
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            DocumentoCreateError,
            DocumentoUpdateError,
            TipoDocumentoInactiveError,
            DocumentoTarifaBolsaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(detail=True, methods=["post"], url_path="registrar-domicilio")
    def registrar_domicilio(self, request, pk=None, **_kwargs):
        """POST /api/pos/documento/{id}/registrar-domicilio"""
        try:
            from ewoa.common.errors.errores_domiciliario import (
                DomiciliarioInactiveError,
                DomiciliarioNotFoundError,
            )

            result = DocumentoService.registrar_domicilio(
                request.user, pk, request.data or {}
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            DocumentoDatosNoCuadranError,
            DocumentoUpdateError,
            TipoDocumentoInactiveError,
            DomiciliarioNotFoundError,
            DomiciliarioInactiveError,
        ) as e:
            return Response(e.detail, status=e.status_code)
