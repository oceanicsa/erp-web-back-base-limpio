"""
Reinicia ítems KDS de un documento a pendiente (solo útil en entornos de prueba).
"""

from django.db import transaction
from django.utils import timezone

from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoKds,
    KdsEstadoItemsDocumentoChoices,
)
from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
)
from ewoa.pos.models.kds import EstadoPreparacionChoices, PosKdsItemInfo
from ewoa.pos.services.kds_preparar_item_services import (
    PERM_CHANGE_DOCUMENTO_KDS,
    _validar_permisos,
)


def _permiso_actualizar_documento_kds_si_existe(user, *, existia_doc_kds: bool) -> None:
    if existia_doc_kds and not user.has_perm(PERM_CHANGE_DOCUMENTO_KDS):
        raise DocumentoComandaPermissionError()


class KdsReiniciarPruebasService:
    """Pone todas las líneas KDS del documento en pendiente y alinea DocumentoKds."""

    @classmethod
    def reiniciar_documento(cls, user, documento_id: int) -> dict:
        if not Documento.objects.filter(pk=documento_id).exists():
            raise DocumentoComandaNotFoundError()

        existia_doc_kds = DocumentoKds.objects.filter(
            documento_id=documento_id
        ).exists()
        _validar_permisos(user)
        _permiso_actualizar_documento_kds_si_existe(
            user, existia_doc_kds=existia_doc_kds
        )

        with transaction.atomic():
            actualizados_items = PosKdsItemInfo.objects.filter(
                documento_item__documento_id=documento_id
            ).update(
                estado_preparacion=EstadoPreparacionChoices.PENDIENTE,
                fin_preparacion=None,
                hora_lista=None,
                hora_completada=None,
                updated_at=timezone.now(),
            )

            actualizados_doc = DocumentoKds.objects.filter(
                documento_id=documento_id
            ).update(
                kds_estado_items=KdsEstadoItemsDocumentoChoices.PENDIENTE,
                kds_pedido_completado=False,
                updated_at=timezone.now(),
            )

        return {
            "pos_kds_item_info_actualizados": actualizados_items,
            "documento_kds_actualizados": actualizados_doc,
        }
