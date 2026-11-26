"""
Registro de ítems en KDS y metadatos DocumentoKds al comandar un documento.
"""

import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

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
    DocumentoComandaValidacionError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionMesa
from ewoa.pos.models.kds import EstadoPreparacionChoices, PosKdsItemInfo
from ewoa.pos.serializers.documento_comanda import (
    DocumentoComandaInputSerializer,
    DocumentoComandaItemSerializer,
)
from ewoa.pos.services.comanda_impresion_incremental_service import (
    ComandaImpresionIncrementalService,
    ItemComandaImpresion,
)

PERM_VIEW_DOCUMENTO = "inventory.view_documento"
PERM_ADD_KDS_ITEM = "pos.add_poskdsiteminfo"
PERM_ADD_DOCUMENTO_KDS = "inventory.add_documentokds"
PERM_CHANGE_DOCUMENTO_KDS = "inventory.change_documentokds"
PERM_CHANGE_DOCUMENTO = "inventory.change_documento"

KDS_CAMPOS_OPCIONALES = frozenset(
    {"kds_estado_items", "kds_pedido_completado", "kds_modo_servicio"}
)

logger = logging.getLogger(__name__)


class DocumentoComandaService:
    """Comanda: asegura PosKdsItemInfo por cada línea nueva y registro DocumentoKds."""

    @staticmethod
    def _validate_permissions_base(user) -> None:
        if not user.is_authenticated:
            raise DocumentoComandaPermissionError()
        if not user.has_perm(PERM_VIEW_DOCUMENTO):
            raise DocumentoComandaPermissionError()
        if not user.has_perm(PERM_ADD_KDS_ITEM):
            raise DocumentoComandaPermissionError()

    @staticmethod
    def _validate_permissions_documento_kds(
        user, *, existia: bool, validated: dict
    ) -> None:
        actualiza_kds = bool(KDS_CAMPOS_OPCIONALES & validated.keys())
        if not existia:
            if not user.has_perm(PERM_ADD_DOCUMENTO_KDS):
                raise DocumentoComandaPermissionError()
            return
        if actualiza_kds and not user.has_perm(PERM_CHANGE_DOCUMENTO_KDS):
            raise DocumentoComandaPermissionError()

    @staticmethod
    def _validate_permissions_mesa(user) -> None:
        if not user.has_perm(PERM_CHANGE_DOCUMENTO):
            raise DocumentoComandaPermissionError()

    @classmethod
    def _validar_items_tienen_seccion_kds(cls, item_ids: list[int]) -> None:
        """Bloquea comanda KDS si algún ítem nuevo no tiene grupo → sección KDS."""
        if not item_ids:
            return
        items = list(
            DocumentoItem.objects.filter(id__in=item_ids)
            .select_related("producto", "producto__grupo")
            .order_by("numero_item", "id")
        )
        lineas = [
            ItemComandaImpresion(item=item, cantidad=Decimal("1")) for item in items
        ]
        _buckets, _general, omitidos = (
            ComandaImpresionIncrementalService.agrupar_items_por_seccion_kds(lineas)
        )
        sin_seccion = [
            row
            for row in omitidos
            if row.get("motivo") in ("producto_sin_grupo", "grupo_sin_seccion_kds")
        ]
        if not sin_seccion:
            return
        raise DocumentoComandaValidacionError(
            detail={
                "message": (
                    "No se puede enviar al KDS: hay productos sin sección KDS "
                    "configurada"
                ),
                "errors": [
                    {
                        "code": "POS_KDS_001",
                        "message": (
                            "Configure secciones KDS y asocie el grupo de cada "
                            "producto a una sección."
                        ),
                        "field": "kds_seccion",
                    }
                ],
                "omitidos": sin_seccion,
            }
        )

    @classmethod
    def ejecutar_comanda(cls, user, documento_id: int, data: dict | None) -> dict:
        cls._validate_permissions_base(user)

        payload = data or {}
        ser = DocumentoComandaInputSerializer(data=payload)
        if not ser.is_valid():
            raise DocumentoComandaValidacionError(detail=ser.errors)

        if not Documento.objects.filter(pk=documento_id).exists():
            raise DocumentoComandaNotFoundError()

        validated = ser.validated_data
        existia_doc_kds = DocumentoKds.objects.filter(
            documento_id=documento_id
        ).exists()
        cls._validate_permissions_documento_kds(
            user, existia=existia_doc_kds, validated=validated
        )
        if "mesa_id" in validated:
            cls._validate_permissions_mesa(user)

        with transaction.atomic():
            if "mesa_id" in validated:
                mesa_pk = validated["mesa_id"]
                if (
                    mesa_pk is not None
                    and not PosSeccionMesa.objects.filter(pk=mesa_pk).exists()
                ):
                    raise DocumentoComandaValidacionError(
                        detail={"mesa_id": ["Mesa no encontrada."]}
                    )

                # La FK se llama `mesa` en el modelo; la columna física es `mesa_id`.
                Documento.objects.filter(pk=documento_id).update(
                    mesa_id=mesa_pk,
                    updated_at=timezone.now(),
                )

            items_qs = DocumentoItem.objects.filter(documento_id=documento_id)
            ya_en_kds = PosKdsItemInfo.objects.filter(documento_item_id=OuterRef("pk"))
            items_sin_kds_qs = items_qs.annotate(_tiene_kds=Exists(ya_en_kds)).filter(
                _tiene_kds=False
            )
            ids_sin_kds = list(items_sin_kds_qs.values_list("id", flat=True))
            cls._validar_items_tienen_seccion_kds(ids_sin_kds)

            nuevos = [
                PosKdsItemInfo(
                    documento_item_id=item_id,
                    estado_preparacion=EstadoPreparacionChoices.PENDIENTE,
                )
                for item_id in ids_sin_kds
            ]
            if nuevos:
                PosKdsItemInfo.objects.bulk_create(nuevos)

            defaults_creacion = {
                "kds_estado_items": KdsEstadoItemsDocumentoChoices.PENDIENTE,
                "kds_pedido_completado": False,
                "hora_completada": None,
                "kds_modo_servicio": KdsModoServicioChoices.MESA,
            }
            for campo in (
                "kds_estado_items",
                "kds_pedido_completado",
                "kds_modo_servicio",
            ):
                if campo in validated:
                    defaults_creacion[campo] = validated[campo]
            if defaults_creacion["kds_pedido_completado"] is True:
                defaults_creacion["hora_completada"] = timezone.now()

            doc_kds, _created = DocumentoKds.objects.get_or_create(
                documento_id=documento_id,
                defaults=defaults_creacion,
            )
            if not _created:
                campos_actualizar = []
                cambio_pedido_completado_explicitamente = False
                for campo in (
                    "kds_estado_items",
                    "kds_pedido_completado",
                    "kds_modo_servicio",
                ):
                    if campo in validated:
                        if campo == "kds_pedido_completado":
                            cambio_pedido_completado_explicitamente = True
                        setattr(doc_kds, campo, validated[campo])
                        campos_actualizar.append(campo)
                if cambio_pedido_completado_explicitamente:
                    if doc_kds.kds_pedido_completado:
                        doc_kds.hora_completada = timezone.now()
                    else:
                        doc_kds.hora_completada = None
                    campos_actualizar.append("hora_completada")
                # Si hay nuevas líneas comandadas, el pedido deja de estar completado.
                if ids_sin_kds:
                    if doc_kds.kds_pedido_completado is True:
                        doc_kds.kds_pedido_completado = False
                        campos_actualizar.append("kds_pedido_completado")
                    if doc_kds.hora_completada is not None:
                        doc_kds.hora_completada = None
                        campos_actualizar.append("hora_completada")
                    if (
                        doc_kds.kds_estado_items
                        != KdsEstadoItemsDocumentoChoices.PENDIENTE
                    ):
                        doc_kds.kds_estado_items = (
                            KdsEstadoItemsDocumentoChoices.PENDIENTE
                        )
                        campos_actualizar.append("kds_estado_items")
                if campos_actualizar:
                    doc_kds.save(update_fields=[*set(campos_actualizar), "updated_at"])

        items_payload: list = []
        if ids_sin_kds:
            items_comandados = (
                DocumentoItem.objects.filter(id__in=ids_sin_kds)
                .select_related("bodega", "producto")
                .order_by("numero_item")
            )
            items_payload = DocumentoComandaItemSerializer(
                items_comandados, many=True
            ).data

        ids_para_resaltar_ws = ids_sin_kds if existia_doc_kds and ids_sin_kds else []
        cls._notificar_kds_comanda_websocket(
            user=user,
            documento_id=documento_id,
            items_nuevos_count=len(ids_sin_kds),
            documento_item_ids_nuevos=ids_para_resaltar_ws,
        )

        return {"items": items_payload}

    @classmethod
    def notificar_refresco_kds_pedido(cls, user, documento_id: int) -> None:
        """
        Aviso KDS sin líneas nuevas: la cocina debe recargar el pedido
        (p. ej. observación en una línea ya comandada).
        """
        cls._notificar_kds_comanda_websocket(
            user=user,
            documento_id=documento_id,
            items_nuevos_count=0,
            documento_item_ids_nuevos=[],
        )

    @staticmethod
    def _notificar_kds_comanda_websocket(
        user,
        documento_id: int,
        items_nuevos_count: int,
        documento_item_ids_nuevos: list | None = None,
    ) -> None:
        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id:
            return
        try:
            doc_datos = (
                Documento.objects.filter(pk=documento_id)
                .values("prefijo", "numero_documento")
                .first()
            )
            prefijo = str((doc_datos or {}).get("prefijo") or "")
            numero = int((doc_datos or {}).get("numero_documento") or 0)
            usuario_txt = (user.get_full_name() or "").strip() or user.get_username()
            from ewoa.core.services.notification_service import (
                enviar_kds_comanda_empresa,
            )

            enviar_kds_comanda_empresa(
                empresa_id,
                documento_id=documento_id,
                prefijo=prefijo,
                numero_documento=numero,
                items_nuevos_count=items_nuevos_count,
                usuario_comando=usuario_txt or "",
                documento_item_ids_nuevos=documento_item_ids_nuevos or [],
            )
        except Exception:
            logger.exception(
                "No se pudo enviar WebSocket KDS_COMANDA para documento_id=%s",
                documento_id,
            )
