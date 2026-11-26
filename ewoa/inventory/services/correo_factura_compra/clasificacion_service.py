"""Propuesta automática gasto vs inventario (heurística MVP)."""

from __future__ import annotations

from typing import Any, Optional, Tuple

from ewoa.common.models.tercero import Tercero
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import (
    DocumentoNotFoundError,
    DocumentoUpdateError,
)
from ewoa.inventory.models.documentos import (
    ClasificacionCompraEstadoChoices,
    Documento,
    ModoDetalleDocumentoChoices,
    OrigenChoices,
)
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.services.factura_homologacion_service import (
    ESTADO_SIN_HOMOLOGAR,
    TIPO_LINEA_GASTO,
    TIPO_LINEA_PRODUCTO,
)
from ewoa.inventory.services.factura_lectura_ia_service import FacturaLecturaResultado


class ClasificacionCompraService:
    @staticmethod
    def proponer(
        resultado: FacturaLecturaResultado,
        tercero_id: Optional[int],
    ) -> Tuple[int, int]:
        """
        Retorna (modo_detalle, clasificacion_compra_estado).
        """
        items = resultado.items or []
        vinculados = [
            it for it in items if it.estado_homologacion != ESTADO_SIN_HOMOLOGAR
        ]
        sin_homologar = len(items) - len(vinculados)

        if not items or sin_homologar > max(1, len(items) * 0.3):
            return (
                ModoDetalleDocumentoChoices.PRODUCTO,
                ClasificacionCompraEstadoChoices.SIN_CLASIFICAR,
            )

        tipos = {it.tipo_linea for it in vinculados}
        if len(tipos) > 1:
            return (
                ModoDetalleDocumentoChoices.PRODUCTO,
                ClasificacionCompraEstadoChoices.SIN_CLASIFICAR,
            )

        refuerzo_historial = ClasificacionCompraService._historial_tercero(tercero_id)
        refuerzo_proveedor = ClasificacionCompraService._senal_proveedor_inventario(
            tercero_id
        )
        if vinculados and all(it.tipo_linea == TIPO_LINEA_GASTO for it in vinculados):
            if refuerzo_historial == "gasto" or refuerzo_historial is None:
                return (
                    ModoDetalleDocumentoChoices.GASTO,
                    ClasificacionCompraEstadoChoices.PROPUESTA,
                )
        if vinculados and all(
            it.tipo_linea == TIPO_LINEA_PRODUCTO for it in vinculados
        ):
            if (
                refuerzo_historial == "producto"
                or refuerzo_historial is None
                or refuerzo_proveedor == "producto"
            ):
                return (
                    ModoDetalleDocumentoChoices.PRODUCTO,
                    ClasificacionCompraEstadoChoices.PROPUESTA,
                )

        return (
            ModoDetalleDocumentoChoices.PRODUCTO,
            ClasificacionCompraEstadoChoices.SIN_CLASIFICAR,
        )

    @staticmethod
    def _senal_proveedor_inventario(tercero_id: Optional[int]) -> Optional[str]:
        if not tercero_id:
            return None
        tercero = Tercero.objects.filter(pk=tercero_id, es_proveedor=True).first()
        if not tercero:
            return None
        historial = ClasificacionCompraService._historial_tercero(tercero_id)
        return historial

    @staticmethod
    @atomic_tenant
    def confirmar(
        user: Any,
        *,
        documento_id: int,
        modo_detalle: int,
    ) -> Documento:
        from ewoa.inventory.services.documento_services import DocumentoService

        DocumentoService.validate_permissions(user, "update")
        try:
            documento = Documento.objects.select_for_update().get(pk=documento_id)
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        if int(documento.origen or 0) != OrigenChoices.EMAIL:
            raise DocumentoUpdateError(
                mensaje="Solo aplica a facturas recibidas por correo.",
                solucion="Verifique el origen del documento.",
            )
        if not documento.en_estado_edicion():
            raise DocumentoUpdateError(
                mensaje="El documento no está en edición.",
                solucion="Solo se puede confirmar clasificación en documentos abiertos.",
            )
        if modo_detalle not in (
            ModoDetalleDocumentoChoices.PRODUCTO,
            ModoDetalleDocumentoChoices.GASTO,
        ):
            raise DocumentoUpdateError(
                mensaje="Tipo de compra inválido.",
                solucion="Elija producto (inventario) o gasto.",
            )

        ClasificacionCompraService._validar_modo_detalle_alineado_con_lineas(
            documento, modo_detalle
        )

        documento.modo_detalle = modo_detalle
        documento.clasificacion_compra_estado = (
            ClasificacionCompraEstadoChoices.CONFIRMADA
        )
        documento.requiere_revision_correo = False
        documento.save(
            update_fields=[
                "modo_detalle",
                "clasificacion_compra_estado",
                "requiere_revision_correo",
                "updated_at",
            ]
        )
        return documento

    @staticmethod
    def _tiene_lineas_producto_o_activo(documento: Documento) -> bool:
        if documento.documentos_items.exists():
            return True
        activos = getattr(documento, "activos_fijos_documento", None)
        return activos is not None and activos.exists()

    @staticmethod
    def _tiene_lineas_gasto(documento: Documento) -> bool:
        return GastoDocumento.objects.filter(documento_id=documento.id).exists()

    @staticmethod
    def _validar_modo_detalle_alineado_con_lineas(
        documento: Documento, modo_detalle: int
    ) -> None:
        tiene_producto = ClasificacionCompraService._tiene_lineas_producto_o_activo(
            documento
        )
        tiene_gasto = ClasificacionCompraService._tiene_lineas_gasto(documento)

        if modo_detalle == ModoDetalleDocumentoChoices.GASTO and tiene_producto:
            raise DocumentoUpdateError(
                mensaje=(
                    "La factura tiene líneas de producto o activo fijo y no puede "
                    "confirmarse como gasto."
                ),
                solucion=(
                    "Elimine las líneas de inventario o elija «Productos» como "
                    "tipo de compra."
                ),
            )
        if modo_detalle == ModoDetalleDocumentoChoices.PRODUCTO and tiene_gasto:
            raise DocumentoUpdateError(
                mensaje=(
                    "La factura tiene líneas de gasto y no puede confirmarse "
                    "como inventario."
                ),
                solucion=(
                    "Elimine las líneas de gasto o elija «Gastos» como "
                    "tipo de compra."
                ),
            )

    @staticmethod
    def _historial_tercero(tercero_id: Optional[int]) -> Optional[str]:
        if not tercero_id:
            return None
        docs = Documento.objects.filter(
            tercero_id=tercero_id,
            tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        ).order_by("-id")[:20]
        if not docs:
            return None
        gastos = sum(
            1 for d in docs if d.modo_detalle == ModoDetalleDocumentoChoices.GASTO
        )
        productos = len(docs) - gastos
        if gastos > productos:
            return "gasto"
        if productos > gastos:
            return "producto"
        return None
