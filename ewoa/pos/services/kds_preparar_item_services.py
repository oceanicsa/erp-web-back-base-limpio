"""
Estado de producto en KDS (pendiente ↔ preparado) y alineación de DocumentoKds.kds_estado_items.
"""

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    DocumentoKds,
    KdsEstadoItemsDocumentoChoices,
    KdsModoServicioChoices,
)
from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
)
from ewoa.pos.models.kds import (
    EstadoPreparacionChoices,
    PosKdsGrupoSeccion,
    PosKdsItemInfo,
    PosKdsSeccion,
)

PERM_VIEW_DOCUMENTO = "inventory.view_documento"
PERM_CHANGE_KDS_ITEM = "pos.change_poskdsiteminfo"
PERM_CHANGE_DOCUMENTO_KDS = "inventory.change_documentokds"
PERM_ADD_DOCUMENTO_KDS = "inventory.add_documentokds"


def _validar_permisos(user) -> None:
    if not user.is_authenticated:
        raise DocumentoComandaPermissionError()
    if not user.has_perm(PERM_VIEW_DOCUMENTO):
        raise DocumentoComandaPermissionError()
    if not user.has_perm(PERM_CHANGE_KDS_ITEM):
        raise DocumentoComandaPermissionError()


def _asegurar_permiso_documento_kds(user, *, existia: bool) -> None:
    if existia:
        if not user.has_perm(PERM_CHANGE_DOCUMENTO_KDS):
            raise DocumentoComandaPermissionError()
    else:
        if not user.has_perm(PERM_ADD_DOCUMENTO_KDS):
            raise DocumentoComandaPermissionError()


def _sincronizar_kds_estado_documento(documento_id: int) -> int:
    """
    Recalcula kds_estado_items según PosKdsItemInfo del documento.
    Devuelve el valor numérico guardado.
    """
    qs = PosKdsItemInfo.objects.filter(documento_item__documento_id=documento_id)
    if not qs.exists():
        return KdsEstadoItemsDocumentoChoices.PENDIENTE

    lista = list(qs.only("estado_preparacion"))
    all_prep = all(
        k.estado_preparacion == EstadoPreparacionChoices.PREPARADO for k in lista
    )
    alguno_prep = any(
        k.estado_preparacion == EstadoPreparacionChoices.PREPARADO for k in lista
    )

    if all_prep:
        nuevo = KdsEstadoItemsDocumentoChoices.LISTOS
    elif alguno_prep:
        nuevo = KdsEstadoItemsDocumentoChoices.EN_PROCESO
    else:
        nuevo = KdsEstadoItemsDocumentoChoices.PENDIENTE

    existia = DocumentoKds.objects.filter(documento_id=documento_id).exists()
    doc_kds, created = DocumentoKds.objects.get_or_create(
        documento_id=documento_id,
        defaults={
            "kds_estado_items": nuevo,
            "kds_pedido_completado": False,
            "kds_modo_servicio": KdsModoServicioChoices.MESA,
        },
    )
    if created:
        return nuevo

    if doc_kds.kds_estado_items != nuevo:
        doc_kds.kds_estado_items = nuevo
        doc_kds.save(update_fields=["kds_estado_items", "updated_at"])
    return nuevo


def _notificar_kds_item_estado_websocket(
    user,
    *,
    documento_id: int,
    documento_item_id: int,
    estado_preparacion: int,
) -> None:
    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        return
    doc = (
        Documento.objects.filter(pk=documento_id)
        .only("prefijo", "numero_documento")
        .first()
    )
    if doc is None:
        return
    nombre = ""
    if callable(getattr(user, "get_full_name", None)):
        nombre = user.get_full_name() or ""
    if not str(nombre).strip():
        nombre = getattr(user, "username", "") or ""

    from ewoa.core.services.notification_service import enviar_kds_item_estado_empresa

    enviar_kds_item_estado_empresa(
        empresa_id,
        documento_id=documento_id,
        documento_item_id=documento_item_id,
        estado_preparacion=estado_preparacion,
        prefijo=doc.prefijo or "",
        numero_documento=doc.numero_documento,
        usuario=str(nombre).strip(),
    )


def _notificar_kds_items_estado_bulk_websocket(
    user,
    *,
    documento_id: int,
    documento_item_ids: list[int],
    estado_preparacion: int,
) -> None:
    if not documento_item_ids:
        return
    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        return
    doc = (
        Documento.objects.filter(pk=documento_id)
        .only("prefijo", "numero_documento")
        .first()
    )
    if doc is None:
        return
    nombre = ""
    if callable(getattr(user, "get_full_name", None)):
        nombre = user.get_full_name() or ""
    if not str(nombre).strip():
        nombre = getattr(user, "username", "") or ""

    from ewoa.core.services.notification_service import (
        enviar_kds_items_estado_bulk_empresa,
    )

    enviar_kds_items_estado_bulk_empresa(
        empresa_id,
        documento_id=documento_id,
        documento_item_ids=documento_item_ids,
        estado_preparacion=estado_preparacion,
        prefijo=doc.prefijo or "",
        numero_documento=doc.numero_documento,
        usuario=str(nombre).strip(),
    )


class KdsPrepararItemService:
    """Actualiza estado de preparación de una línea KDS (pendiente o preparado)."""

    @classmethod
    def actualizar_estado_preparacion(
        cls,
        user,
        documento_id: int,
        documento_item_id: int,
        estado_preparacion: int,
    ) -> dict:
        _validar_permisos(user)

        if not Documento.objects.filter(pk=documento_id).exists():
            raise DocumentoComandaNotFoundError()

        item = DocumentoItem.objects.filter(
            pk=documento_item_id, documento_id=documento_id
        ).first()
        if item is None:
            raise ValidationError(
                {"documento_item_id": ["El producto no pertenece al documento."]}
            )

        kds_info = PosKdsItemInfo.objects.filter(
            documento_item_id=documento_item_id
        ).first()
        if kds_info is None:
            raise ValidationError(
                {"documento_item_id": ["El producto no está registrado en KDS."]}
            )

        existia_doc_kds = DocumentoKds.objects.filter(
            documento_id=documento_id
        ).exists()
        _asegurar_permiso_documento_kds(user, existia=existia_doc_kds)

        cambio_kds = False
        with transaction.atomic():
            if estado_preparacion == EstadoPreparacionChoices.PREPARADO:
                if kds_info.estado_preparacion != EstadoPreparacionChoices.PREPARADO:
                    ahora = timezone.now()
                    kds_info.estado_preparacion = EstadoPreparacionChoices.PREPARADO
                    kds_info.fin_preparacion = ahora
                    kds_info.hora_lista = ahora
                    kds_info.save(
                        update_fields=[
                            "estado_preparacion",
                            "fin_preparacion",
                            "hora_lista",
                            "updated_at",
                        ]
                    )
                    cambio_kds = True
            elif estado_preparacion == EstadoPreparacionChoices.PENDIENTE:
                if kds_info.estado_preparacion != EstadoPreparacionChoices.PENDIENTE:
                    kds_info.estado_preparacion = EstadoPreparacionChoices.PENDIENTE
                    kds_info.fin_preparacion = None
                    kds_info.hora_lista = None
                    kds_info.save(
                        update_fields=[
                            "estado_preparacion",
                            "fin_preparacion",
                            "hora_lista",
                            "updated_at",
                        ]
                    )
                    cambio_kds = True
            else:
                raise ValidationError(
                    {"estado_preparacion": ["Estado de preparación no soportado."]}
                )

            kds_estado = _sincronizar_kds_estado_documento(documento_id)

        if cambio_kds:
            _notificar_kds_item_estado_websocket(
                user,
                documento_id=documento_id,
                documento_item_id=documento_item_id,
                estado_preparacion=estado_preparacion,
            )

        return {
            "documento_item_id": documento_item_id,
            "kds_estado_items": kds_estado,
            "estado_preparacion": kds_info.estado_preparacion,
        }

    @classmethod
    def marcar_preparado(cls, user, documento_id: int, documento_item_id: int) -> dict:
        """Compatibilidad: equivale a preparado (listo)."""
        return cls.actualizar_estado_preparacion(
            user,
            documento_id,
            documento_item_id,
            EstadoPreparacionChoices.PREPARADO,
        )

    @classmethod
    def marcar_todos_preparados(
        cls,
        user,
        documento_id: int,
        *,
        kds_seccion_id: int | None = None,
    ) -> dict:
        """
        Marca como preparadas todas las líneas KDS pendientes del documento
        (opcionalmente solo las de una sección).
        """
        _validar_permisos(user)

        if not Documento.objects.filter(pk=documento_id).exists():
            raise DocumentoComandaNotFoundError()

        existia_doc_kds = DocumentoKds.objects.filter(
            documento_id=documento_id
        ).exists()
        _asegurar_permiso_documento_kds(user, existia=existia_doc_kds)

        grupo_ids: set[int] | None = None
        if kds_seccion_id is not None:
            if not PosKdsSeccion.objects.filter(pk=kds_seccion_id).exists():
                raise ValidationError(
                    {"kds_seccion_id": ["Sección KDS no encontrada."]}
                )
            grupo_ids = set(
                PosKdsGrupoSeccion.objects.filter(
                    seccion_id=kds_seccion_id
                ).values_list("grupo_id", flat=True)
            )

        qs = PosKdsItemInfo.objects.filter(
            documento_item__documento_id=documento_id,
            estado_preparacion=EstadoPreparacionChoices.PENDIENTE,
        )
        if grupo_ids is not None:
            qs = qs.filter(documento_item__producto__grupo_id__in=grupo_ids)

        pendientes = list(qs.only("id", "documento_item_id"))
        if not pendientes:
            kds_estado = _sincronizar_kds_estado_documento(documento_id)
            return {
                "items_actualizados": 0,
                "documento_item_ids": [],
                "kds_estado_items": kds_estado,
            }

        ahora = timezone.now()
        info_ids = [row.id for row in pendientes]
        item_ids = [row.documento_item_id for row in pendientes]

        with transaction.atomic():
            PosKdsItemInfo.objects.filter(pk__in=info_ids).update(
                estado_preparacion=EstadoPreparacionChoices.PREPARADO,
                fin_preparacion=ahora,
                hora_lista=ahora,
                updated_at=ahora,
            )
            kds_estado = _sincronizar_kds_estado_documento(documento_id)

        _notificar_kds_items_estado_bulk_websocket(
            user,
            documento_id=documento_id,
            documento_item_ids=item_ids,
            estado_preparacion=EstadoPreparacionChoices.PREPARADO,
        )

        return {
            "items_actualizados": len(item_ids),
            "documento_item_ids": item_ids,
            "kds_estado_items": kds_estado,
        }
