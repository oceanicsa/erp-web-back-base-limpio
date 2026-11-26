"""
Servicio genérico: generar documentos a partir de otros (cotización/pedido/remisión/OC).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from django.contrib.auth.models import AbstractUser
from django.db.models import Q, Sum
from django.utils.translation import gettext as _

from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_generacion import (
    DocumentoGeneracionBodegaInvalidaError,
    DocumentoGeneracionCantidadInvalidaError,
    DocumentoGeneracionConversionInvalidaError,
    DocumentoGeneracionDatosInvalidosError,
    DocumentoGeneracionDestinoNoEditableError,
    DocumentoGeneracionDocumentoAnuladoError,
    DocumentoGeneracionInconsistenciaRelacionesError,
    DocumentoGeneracionItemBloqueadoError,
    DocumentoGeneracionNotFoundError,
    DocumentoGeneracionOrigenConRelacionesError,
    DocumentoGeneracionPermissionError,
    DocumentoGeneracionSinItemsError,
    DocumentoGeneracionTerceroDistintoError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documento_item_relacion import DocumentoItemRelacion
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoEdicionChoices,
    EstadoProcesamientoItemChoices,
    OrigenChoices,
)
from ewoa.inventory.models.productos import ProductoPrecio
from ewoa.inventory.models.tipo_documento import (
    TipoDocumento,
    TipoDocumentoValorPredeterminado,
)
from ewoa.inventory.serializers.documentos import (
    DocumentoItemReadSerializer,
    DocumentoReadSerializer,
)
from ewoa.inventory.utils.s3_productos import get_producto_foto_presigned_url

_CERO = Decimal("0")

# Origen → destino (clase_documento)
CONVERSIONES_PERMITIDAS: Dict[int, int] = {
    TipoDocumentoConstants.CLASE_COTIZACION_VENTA: TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_PEDIDO_VENTA: TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_REMISION_VENTA: TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_SEPARADO_VENTA: (
        TipoDocumentoConstants.CLASE_FACTURA_VENTA
    ),
    TipoDocumentoConstants.CLASE_ORDEN_COMPRA: TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
}

CLASES_ORIGEN = frozenset(CONVERSIONES_PERMITIDAS.keys())

ORIGEN_OBSERVACION_FRASE: Dict[int, str] = {
    TipoDocumentoConstants.CLASE_COTIZACION_VENTA: "la cotización",
    TipoDocumentoConstants.CLASE_PEDIDO_VENTA: "el pedido",
    TipoDocumentoConstants.CLASE_REMISION_VENTA: "la remisión",
    TipoDocumentoConstants.CLASE_SEPARADO_VENTA: "el separado",
    TipoDocumentoConstants.CLASE_ORDEN_COMPRA: "la orden de compra",
}
CLASES_DESTINO = frozenset(CONVERSIONES_PERMITIDAS.values())

# Solo Remisión exige bodega distinta (movimiento entre bodegas).
CLASES_BODEGA_DISTINTA = frozenset({TipoDocumentoConstants.CLASE_REMISION_VENTA})

BUSCAR_PAGE_SIZE_DEFAULT = 50
BUSCAR_PAGE_SIZE_MAX = 200

ESTADO_PROC_LABEL = {
    EstadoProcesamientoItemChoices.PENDIENTE: "Pendiente",
    EstadoProcesamientoItemChoices.PARCIAL: "Parcial",
    EstadoProcesamientoItemChoices.COMPLETO: "Completo",
}


class _PayloadSerializer:
    """
    Adaptador mínimo para reutilizar DocumentoService / DocumentoItemService.
    """

    def __init__(self, data: Dict[str, Any]):
        self.initial_data = data


class DocumentoGeneracionService:
    """
    Centraliza búsqueda, generación y liberación de cantidades.
    """

    # ------------------------------------------------------------------
    # Permisos / mapa conversiones
    # ------------------------------------------------------------------

    @staticmethod
    def validate_permissions(user: AbstractUser, action: str = "generar") -> None:
        if not user or not user.is_authenticated:
            raise DocumentoGeneracionPermissionError()
        if user.is_superuser:
            return
        action_l = (action or "").lower()
        if action_l.startswith("consultar") or action_l in (
            "buscar",
            "conversiones",
            "leer",
        ):
            if user.has_perm("inventory.view_documento"):
                return
            raise DocumentoGeneracionPermissionError(action)
        if user.has_perm("inventory.add_documento") or user.has_perm(
            "inventory.change_documento"
        ):
            return
        raise DocumentoGeneracionPermissionError(action)

    @classmethod
    def conversiones_permitidas(cls) -> List[Dict[str, Any]]:
        out = []
        for origen, destino in CONVERSIONES_PERMITIDAS.items():
            out.append(
                {
                    "clase_origen": origen,
                    "clase_origen_desc": TipoDocumentoConstants.get_clase_documento_display(
                        origen
                    ),
                    "clase_destino": destino,
                    "clase_destino_desc": TipoDocumentoConstants.get_clase_documento_display(
                        destino
                    ),
                }
            )
        return out

    @classmethod
    def validar_conversion(cls, clase_origen: int, clase_destino: int) -> None:
        origen = int(clase_origen)
        destino = int(clase_destino)
        if origen == TipoDocumentoConstants.CLASE_SEPARADO_VENTA:
            destinos_separado = frozenset(
                {
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
                    TipoDocumentoConstants.CLASE_REMISION_VENTA,
                }
            )
            if destino not in destinos_separado:
                raise DocumentoGeneracionConversionInvalidaError(
                    f"No está permitida la conversión de clase {origen} "
                    f"hacia clase {destino}."
                )
            return
        esperado = CONVERSIONES_PERMITIDAS.get(origen)
        if esperado is None or esperado != destino:
            raise DocumentoGeneracionConversionInvalidaError(
                f"No está permitida la conversión de clase {origen} "
                f"hacia clase {destino}."
            )

    # ------------------------------------------------------------------
    # Recálculo de cantidades / estados
    # ------------------------------------------------------------------

    @classmethod
    def recalcular_procesamiento_item(cls, item_origen: DocumentoItem) -> DocumentoItem:
        total = (
            DocumentoItemRelacion.objects.filter(item_origen_id=item_origen.id)
            .aggregate(s=Sum("cantidad_generada"))
            .get("s")
        ) or _CERO
        total = Decimal(str(total))
        cantidad = Decimal(str(item_origen.cantidad or 0))
        if total < 0:
            total = _CERO
        if total > cantidad:
            raise DocumentoGeneracionInconsistenciaRelacionesError(
                f"La suma de relaciones ({total}) supera la cantidad del ítem "
                f"origen ({cantidad})."
            )

        pendiente = cantidad - total
        if total <= 0:
            estado = EstadoProcesamientoItemChoices.PENDIENTE
        elif pendiente <= 0:
            estado = EstadoProcesamientoItemChoices.COMPLETO
            pendiente = _CERO
        else:
            estado = EstadoProcesamientoItemChoices.PARCIAL

        item_origen.cantidad_procesada = total
        item_origen.cantidad_pendiente = pendiente
        item_origen.estado_procesamiento = estado
        item_origen.save(
            update_fields=[
                "cantidad_procesada",
                "cantidad_pendiente",
                "estado_procesamiento",
                "updated_at",
            ]
        )
        return item_origen

    @classmethod
    def reconciliar_relaciones_huerfanas_documento_origen(
        cls, documento_origen_id: int
    ) -> None:
        """Ítems NC/ND creados por modal (FK item_origen) sin fila en
        DocumentoItemRelacion.

        Repara datos legacy y deja pendientes al día.
        """
        destinos = list(
            DocumentoItem.objects.filter(
                item_origen_id__isnull=False,
                documento__factura_origen_id=documento_origen_id,
                documento__anulado=False,
            )
            .exclude(
                id__in=DocumentoItemRelacion.objects.values_list(
                    "item_destino_id", flat=True
                )
            )
            .select_related("documento", "item_origen")
            .order_by("id")
        )
        origenes_tocados: set[int] = set()
        for dest in destinos:
            if dest.item_origen_id is None:
                continue
            if dest.item_origen.documento_id != documento_origen_id:
                continue
            cantidad = Decimal(str(dest.cantidad or 0))
            if cantidad <= 0:
                continue
            item_origen = cls.recalcular_procesamiento_item(dest.item_origen)
            pendiente = Decimal(str(item_origen.cantidad_pendiente))
            if cantidad > pendiente:
                # Fila legacy inconsistente (p. ej. segunda NC con exceso); omitir.
                continue
            DocumentoItemRelacion.objects.create(
                item_origen=item_origen,
                item_destino=dest,
                cantidad_generada=cantidad,
            )
            origenes_tocados.add(item_origen.id)
        for origen_id in origenes_tocados:
            item_origen = DocumentoItem.objects.filter(id=origen_id).first()
            if item_origen:
                cls.recalcular_procesamiento_item(item_origen)

    @classmethod
    def registrar_item_destino_desde_origen_modal(
        cls, documento_destino: Documento, item_destino: DocumentoItem
    ) -> None:
        """
        Tras crear ítem NC/ND desde modal: relación + recálculo de pendientes.
        """
        origen_doc_id = documento_destino.factura_origen_id
        if not origen_doc_id or not item_destino.item_origen_id:
            return

        cls.reconciliar_relaciones_huerfanas_documento_origen(origen_doc_id)

        if DocumentoItemRelacion.objects.filter(
            item_destino_id=item_destino.id
        ).exists():
            return

        item_origen = (
            DocumentoItem.objects.select_for_update()
            .filter(
                id=item_destino.item_origen_id,
                documento_id=origen_doc_id,
            )
            .first()
        )
        if not item_origen:
            raise DocumentoGeneracionDatosInvalidosError(
                "El ítem origen no pertenece a la factura original.",
                field="item_origen",
            )

        item_origen = cls.recalcular_procesamiento_item(item_origen)
        cantidad = Decimal(str(item_destino.cantidad or 0))
        pendiente = Decimal(str(item_origen.cantidad_pendiente))
        if cantidad <= 0:
            raise DocumentoGeneracionCantidadInvalidaError(
                "La cantidad debe ser mayor a cero.",
                field="cantidad",
            )
        if cantidad > pendiente:
            raise DocumentoGeneracionCantidadInvalidaError(
                f"La cantidad ({cantidad}) supera la pendiente ({pendiente}).",
                field="cantidad",
            )

        DocumentoItemRelacion.objects.create(
            item_origen=item_origen,
            item_destino=item_destino,
            cantidad_generada=cantidad,
        )
        cls.recalcular_procesamiento_item(item_origen)

    @classmethod
    def sincronizar_cantidad_item_destino_generado(
        cls, item_destino: DocumentoItem, nueva_cantidad: Decimal
    ) -> None:
        """
        Actualiza cantidad_generada en la relación y recalcula el origen.
        """
        rel = (
            DocumentoItemRelacion.objects.filter(item_destino_id=item_destino.id)
            .select_related("item_origen")
            .first()
        )
        if not rel:
            return

        cantidad_anterior = Decimal(str(rel.cantidad_generada or 0))
        nueva = Decimal(str(nueva_cantidad or 0))
        if nueva == cantidad_anterior:
            return

        item_origen = cls.recalcular_procesamiento_item(rel.item_origen)
        pendiente_efectiva = (
            Decimal(str(item_origen.cantidad_pendiente)) + cantidad_anterior
        )
        if nueva <= 0:
            raise DocumentoGeneracionCantidadInvalidaError(
                "La cantidad debe ser mayor a cero.",
                field="cantidad",
            )
        if nueva > pendiente_efectiva:
            raise DocumentoGeneracionCantidadInvalidaError(
                f"La cantidad ({nueva}) supera la pendiente ({pendiente_efectiva}).",
                field="cantidad",
            )

        rel.cantidad_generada = nueva
        rel.save(update_fields=["cantidad_generada", "updated_at"])
        cls.recalcular_procesamiento_item(item_origen)

    @classmethod
    def validar_cantidad_no_menor_a_procesada(
        cls, item_id: int, cantidad: Decimal
    ) -> Decimal:
        """
        Falla pronto si la cantidad propuesta es menor a lo ya generado.
        """
        procesada = (
            DocumentoItemRelacion.objects.filter(item_origen_id=item_id)
            .aggregate(s=Sum("cantidad_generada"))
            .get("s")
        ) or _CERO
        procesada = Decimal(str(procesada))
        cantidad = Decimal(str(cantidad or 0))
        if cantidad < procesada:
            raise DocumentoGeneracionCantidadInvalidaError(
                f"No se puede reducir la cantidad ({cantidad}) por debajo de "
                f"lo ya procesado ({procesada}).",
                field="cantidad",
            )
        return procesada

    @classmethod
    def sincronizar_cantidad_item_origen(cls, item: DocumentoItem) -> DocumentoItem:
        """
        Tras cambiar la cantidad de un ítem origen: bloquea bajar por debajo de lo
        procesado y recalcula pendiente/estado.
        """
        cantidad = Decimal(str(item.cantidad or 0))
        procesada = cls.validar_cantidad_no_menor_a_procesada(item.id, cantidad)
        # Sin relaciones: pendiente = cantidad (campos de procesamiento).
        if (
            procesada == _CERO
            and not DocumentoItemRelacion.objects.filter(
                item_origen_id=item.id
            ).exists()
        ):
            item.cantidad_procesada = _CERO
            item.cantidad_pendiente = cantidad
            item.estado_procesamiento = EstadoProcesamientoItemChoices.PENDIENTE
            item.save(
                update_fields=[
                    "cantidad_procesada",
                    "cantidad_pendiente",
                    "estado_procesamiento",
                    "updated_at",
                ]
            )
            return item
        return cls.recalcular_procesamiento_item(item)

    @classmethod
    def validar_origen_sin_relaciones_activas(
        cls,
        *,
        item_id: Optional[int] = None,
        documento_id: Optional[int] = None,
    ) -> None:
        """
        Impide borrar/anular origen si aún hay cantidades generadas en destino.
        """
        if (
            item_id
            and DocumentoItemRelacion.objects.filter(item_origen_id=item_id).exists()
        ):
            raise DocumentoGeneracionOrigenConRelacionesError(
                "No se puede eliminar el ítem origen porque tiene cantidades "
                "generadas en documentos destino."
            )
        if (
            documento_id
            and DocumentoItemRelacion.objects.filter(
                item_origen__documento_id=documento_id
            ).exists()
        ):
            raise DocumentoGeneracionOrigenConRelacionesError()

    @classmethod
    def liberar_relaciones_de_item_destino(cls, item_destino_id: int) -> None:
        """
        Elimina la relación del ítem destino y recalcula el origen (RN-014).
        """
        relaciones = list(
            DocumentoItemRelacion.objects.filter(
                item_destino_id=item_destino_id
            ).select_related("item_origen")
        )
        if not relaciones:
            return
        origenes = {r.item_origen_id: r.item_origen for r in relaciones}
        DocumentoItemRelacion.objects.filter(item_destino_id=item_destino_id).delete()
        for item in origenes.values():
            cls.recalcular_procesamiento_item(item)

    @classmethod
    def liberar_relaciones_de_documento_destino(cls, documento_id: int) -> None:
        """
        Libera todas las relaciones cuyo destino pertenece al documento (RN-015/016).
        """
        relaciones = list(
            DocumentoItemRelacion.objects.filter(
                item_destino__documento_id=documento_id
            ).select_related("item_origen")
        )
        if not relaciones:
            return
        origenes = {r.item_origen_id: r.item_origen for r in relaciones}
        DocumentoItemRelacion.objects.filter(
            item_destino__documento_id=documento_id
        ).delete()
        for item in origenes.values():
            cls.recalcular_procesamiento_item(item)
        from ewoa.inventory.services.separado_documento_service import (
            SeparadoDocumentoService,
        )

        SeparadoDocumentoService.revertir_origen_tras_liberar_factura(documento_id)

    @classmethod
    def _validar_generacion_separado_cubre_todo_pendiente(
        cls,
        origen: Documento,
        items_in: list,
    ) -> None:
        from decimal import Decimal

        from ewoa.inventory.models.documentos import DocumentoItem

        cantidades: dict[int, Decimal] = {}
        for raw in items_in:
            item_id = int(raw["item_origen_id"])
            try:
                cant = Decimal(str(raw.get("cantidad_a_procesar", "0")))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise DocumentoGeneracionCantidadInvalidaError(
                    "cantidad_a_procesar no es un número válido.",
                    field="cantidad_a_procesar",
                ) from exc
            cantidades[item_id] = cantidades.get(item_id, Decimal("0")) + cant

        for item in DocumentoItem.objects.filter(documento_id=origen.id):
            pendiente = Decimal(str(item.cantidad_pendiente or item.cantidad or 0))
            if pendiente <= 0:
                continue
            proc = cantidades.get(item.id, Decimal("0"))
            if proc != pendiente:
                raise DocumentoGeneracionCantidadInvalidaError(
                    "En separado debe facturarse el 100% del pendiente "
                    f"de cada línea (ítem {item.numero_item}: pendiente {pendiente}, "
                    f"enviado {proc}).",
                    field="cantidad_a_procesar",
                )

    @classmethod
    def item_es_generado(cls, item_id: int) -> bool:
        return DocumentoItemRelacion.objects.filter(item_destino_id=item_id).exists()

    @classmethod
    def validar_item_destino_no_modificar_producto_cantidad(
        cls, item: DocumentoItem, data: Dict[str, Any]
    ) -> None:
        """
        RN-013 / RN bloqueo update.
        """
        if not cls.item_es_generado(item.id):
            return
        if "producto" in data and data["producto"] is not None:
            nuevo = int(data["producto"])
            if nuevo != item.producto_id:
                raise DocumentoGeneracionItemBloqueadoError(
                    "No se puede modificar el producto de un ítem generado desde otro documento."
                )
        # La cantidad de ítems generados se sincroniza en DocumentoItemService.update_item
        # (sincronizar_cantidad_item_destino_generado).

    # ------------------------------------------------------------------
    # Búsqueda / ítems pendientes
    # ------------------------------------------------------------------

    @classmethod
    def _normalizar_paginacion_buscar_origen(
        cls, page: Any, page_size: Any
    ) -> Tuple[int, int]:
        try:
            page_norm = max(1, int(page or 1))
        except (TypeError, ValueError):
            page_norm = 1
        try:
            size_norm = int(page_size or BUSCAR_PAGE_SIZE_DEFAULT)
        except (TypeError, ValueError):
            size_norm = BUSCAR_PAGE_SIZE_DEFAULT
        size_norm = max(1, min(size_norm, BUSCAR_PAGE_SIZE_MAX))
        return page_norm, size_norm

    @classmethod
    def _aplicar_filtros_buscar_documentos_origen(
        cls,
        qs,
        *,
        tercero_id: Optional[int],
        prefijo: Optional[str],
        numero: Optional[int],
    ):
        if tercero_id:
            qs = qs.filter(Q(tercero_id=tercero_id) | Q(tercero_id__isnull=True))
        if prefijo:
            qs = qs.filter(prefijo__iexact=str(prefijo).strip())
        if numero is not None and numero != "":
            qs = qs.filter(numero_documento=int(numero))
        return qs

    @classmethod
    def _documento_origen_dict_busqueda(cls, doc: Documento) -> Dict[str, Any]:
        return {
            "id": doc.id,
            "tipo_documento_id": doc.tipo_de_documento_id,
            "tipo_documento_codigo": doc.tipo_de_documento.codigo,
            "tipo_documento_desc": doc.tipo_de_documento.descripcion,
            "clase_documento": doc.tipo_de_documento.clase_documento,
            "prefijo": doc.prefijo,
            "numero_documento": doc.numero_documento,
            "fecha": doc.fecha.isoformat() if doc.fecha else None,
            "tercero_id": doc.tercero_id,
            "tercero_identificacion": getattr(doc.tercero, "identificacion", None),
            "tercero_nombre": (
                (doc.tercero.nombre_persona_o_empresa or "").strip()
                if doc.tercero_id
                else None
            ),
            "observaciones": doc.observaciones,
            "estado_edicion": doc.estado_edicion,
        }

    @classmethod
    def _ids_item_origen_desde_payload_generar(cls, items_in: List) -> List[int]:
        ids_origen: List[int] = []
        for raw in items_in:
            try:
                ids_origen.append(int(raw.get("item_origen_id")))
            except (TypeError, ValueError):
                raise DocumentoGeneracionDatosInvalidosError(
                    "item_origen_id inválido.", field="item_origen_id"
                )
        if len(ids_origen) != len(set(ids_origen)):
            raise DocumentoGeneracionDatosInvalidosError(
                "El payload contiene item_origen_id duplicados. "
                "Consolide las cantidades en una sola línea por ítem.",
                field="items",
            )
        return ids_origen

    @classmethod
    def buscar_documentos_origen(
        cls,
        user: AbstractUser,
        *,
        clase_destino: int,
        clase_origen: int,
        fecha_inicial: date,
        fecha_final: date,
        tercero_id: Optional[int] = None,
        prefijo: Optional[str] = None,
        numero: Optional[int] = None,
        documento_destino_id: Optional[int] = None,
        page: int = 1,
        page_size: int = BUSCAR_PAGE_SIZE_DEFAULT,
    ) -> Dict[str, Any]:
        cls.validate_permissions(user, "consultar orígenes")
        cls.validar_conversion(clase_origen, clase_destino)

        if fecha_inicial > fecha_final:
            raise DocumentoGeneracionDatosInvalidosError(
                "La fecha inicial no puede ser mayor a la fecha final. "
                "La fecha final no puede ser menor a la fecha inicial.",
                field="fecha_inicial",
            )

        page, page_size = cls._normalizar_paginacion_buscar_origen(page, page_size)

        qs = (
            Documento.objects.filter(
                tipo_de_documento__clase_documento=clase_origen,
                anulado=False,
                fecha__gte=fecha_inicial,
                fecha__lte=fecha_final,
            )
            .select_related("tipo_de_documento", "tercero")
            .order_by("-fecha", "-numero_documento")
        )

        qs = cls._aplicar_filtros_buscar_documentos_origen(
            qs,
            tercero_id=tercero_id,
            prefijo=prefijo,
            numero=numero,
        )

        # Solo documentos con al menos un ítem pendiente
        qs = qs.filter(documentos_items__cantidad_pendiente__gt=0).distinct()

        total = qs.count()
        offset = (page - 1) * page_size
        docs = list(qs[offset : offset + page_size])
        has_more = offset + len(docs) < total

        data = [cls._documento_origen_dict_busqueda(doc) for doc in docs]

        return {
            "message": "Documentos origen con ítems pendientes",
            "data": data,
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total": total,
                "has_more": has_more,
                "truncated": has_more,
            },
        }

    @classmethod
    def listar_items_pendientes(
        cls, user: AbstractUser, documento_origen_id: Any
    ) -> Dict[str, Any]:
        cls.validate_permissions(user, "consultar ítems pendientes")
        if documento_origen_id is None or documento_origen_id == "":
            raise DocumentoGeneracionDatosInvalidosError(
                "documento_origen_id es obligatorio.",
                field="documento_origen_id",
            )
        try:
            documento_origen_id = int(documento_origen_id)
        except (TypeError, ValueError) as exc:
            raise DocumentoGeneracionDatosInvalidosError(
                "documento_origen_id inválido.",
                field="documento_origen_id",
            ) from exc
        doc = (
            Documento.objects.select_related("tipo_de_documento", "tercero")
            .filter(id=documento_origen_id)
            .first()
        )
        if not doc:
            raise DocumentoGeneracionNotFoundError(
                "Documento origen no encontrado.", field="documento_origen_id"
            )
        if doc.anulado:
            raise DocumentoGeneracionDocumentoAnuladoError()
        if doc.tipo_de_documento.clase_documento not in CLASES_ORIGEN:
            raise DocumentoGeneracionConversionInvalidaError(
                "El documento no es un tipo origen válido para generación."
            )

        items = (
            DocumentoItem.objects.filter(documento_id=doc.id, cantidad_pendiente__gt=0)
            .select_related("producto", "bodega")
            .order_by("numero_item")
        )
        data = []
        for it in items:
            data.append(
                {
                    "id": it.id,
                    "numero_item": it.numero_item,
                    "producto_id": it.producto_id,
                    "producto_codigo": it.producto.codigo,
                    "producto_descripcion": it.producto.descripcion,
                    "producto_foto_url": get_producto_foto_presigned_url(
                        getattr(it.producto, "foto", None)
                    ),
                    "bodega_id": it.bodega_id,
                    "bodega_descripcion": it.bodega.descripcion,
                    "cantidad_original": str(it.cantidad),
                    "cantidad_procesada": str(it.cantidad_procesada),
                    "cantidad_pendiente": str(it.cantidad_pendiente),
                    "estado_procesamiento": it.estado_procesamiento,
                    "estado_procesamiento_desc": ESTADO_PROC_LABEL.get(
                        it.estado_procesamiento, ""
                    ),
                    "precio_unitario": str(it.precio_unitario),
                    "descuento_porcentaje": str(it.descuento_porcentaje or 0),
                    "descuento_valor": str(it.descuento_valor or 0),
                    "observaciones": it.observaciones,
                }
            )

        return {
            "message": "Ítems pendientes del documento origen",
            "data": {
                "documento": {
                    "id": doc.id,
                    "prefijo": doc.prefijo,
                    "numero_documento": doc.numero_documento,
                    "fecha": doc.fecha.isoformat() if doc.fecha else None,
                    "tercero_id": doc.tercero_id,
                    "tercero_identificacion": getattr(
                        doc.tercero, "identificacion", None
                    ),
                    "clase_documento": doc.tipo_de_documento.clase_documento,
                },
                "items": data,
            },
        }

    # ------------------------------------------------------------------
    # Generación
    # ------------------------------------------------------------------

    @classmethod
    @atomic_tenant
    def generar(
        cls,
        user: AbstractUser,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Payload esperado::

            {
              "documento_origen_id": int,
              "bodega_id": int,
              "crear_nuevo": bool,
              "documento_destino_id": int | null,  # si crear_nuevo=false
              "tipo_documento_destino_id": int,    # requerido si crear_nuevo
              "prefijo": str,                     # requerido si crear_nuevo
              "fecha": "YYYY-MM-DD",              # opcional si crear_nuevo
              "items": [
                {"item_origen_id": int, "cantidad_a_procesar": "10.5"},
                ...
              ]
            }
        """
        cls.validate_permissions(user)

        documento_origen_id = payload.get("documento_origen_id")
        if not documento_origen_id:
            raise DocumentoGeneracionDatosInvalidosError(
                "documento_origen_id es obligatorio.", field="documento_origen_id"
            )

        origen = (
            Documento.objects.select_for_update(of=("self",))
            .select_related("tipo_de_documento", "tercero", "forma_de_pago", "vendedor")
            .filter(id=int(documento_origen_id))
            .first()
        )
        if not origen:
            raise DocumentoGeneracionNotFoundError(
                "Documento origen no encontrado.", field="documento_origen_id"
            )
        if origen.anulado:
            raise DocumentoGeneracionDocumentoAnuladoError()

        clase_origen = origen.tipo_de_documento.clase_documento
        if clase_origen not in CLASES_ORIGEN:
            raise DocumentoGeneracionConversionInvalidaError(
                "El documento origen no es válido para generación."
            )
        if clase_origen == TipoDocumentoConstants.CLASE_SEPARADO_VENTA:
            from ewoa.inventory.errors.errores_separado import (
                SeparadoEstadoInvalidoError,
            )
            from ewoa.inventory.services.separado_documento_service import (
                SeparadoDocumentoService,
            )

            try:
                SeparadoDocumentoService.validar_origen_listo_para_facturar(origen)
            except SeparadoEstadoInvalidoError as exc:
                raise DocumentoGeneracionConversionInvalidaError(str(exc)) from exc

        bodega_id = payload.get("bodega_id")
        if not bodega_id:
            raise DocumentoGeneracionDatosInvalidosError(
                "bodega_id es obligatorio.", field="bodega_id"
            )
        bodega = Bodega.objects.filter(id=int(bodega_id)).first()
        if not bodega:
            raise DocumentoGeneracionBodegaInvalidaError(_("La bodega no existe."))
        if not bodega.activo:
            raise DocumentoGeneracionBodegaInvalidaError(_("La bodega no está activa."))

        items_in = payload.get("items") or []
        if not items_in:
            raise DocumentoGeneracionSinItemsError()

        cls._ids_item_origen_desde_payload_generar(items_in)

        if clase_origen == TipoDocumentoConstants.CLASE_SEPARADO_VENTA:
            cls._validar_generacion_separado_cubre_todo_pendiente(origen, items_in)

        crear_nuevo = bool(payload.get("crear_nuevo", True))
        destino = cls._resolver_documento_destino(
            user=user,
            origen=origen,
            crear_nuevo=crear_nuevo,
            payload=payload,
        )

        clase_destino = destino.tipo_de_documento.clase_documento
        cls.validar_conversion(clase_origen, clase_destino)
        if clase_origen == TipoDocumentoConstants.CLASE_SEPARADO_VENTA:
            from ewoa.inventory.services.separado_documento_service import (
                SeparadoDocumentoService,
            )

            SeparadoDocumentoService.validar_tipo_destino_permitido(
                origen.tipo_de_documento,
                destino.tipo_de_documento_id,
            )
        cls._sincronizar_tercero_destino_desde_origen(
            origen, destino, crear_nuevo=crear_nuevo
        )
        cls._aplicar_tercero_fallback_destino(
            destino, payload.get("tercero_destino_id")
        )
        cls._sincronizar_documento_externo_destino_desde_origen(origen, destino)
        if not crear_nuevo:
            cls._validar_mismo_tercero(origen, destino)
        if not crear_nuevo:
            cls._append_observacion_origen(destino, origen)

        items_creados = []
        for raw in items_in:
            item_destino = cls._procesar_linea(
                user=user,
                origen=origen,
                destino=destino,
                bodega=bodega,
                raw=raw,
            )
            items_creados.append(DocumentoItemReadSerializer(item_destino).data)

        destino.refresh_from_db()
        if clase_origen == TipoDocumentoConstants.CLASE_SEPARADO_VENTA:
            from ewoa.inventory.services.separado_documento_service import (
                SeparadoDocumentoService,
            )

            destino = SeparadoDocumentoService.cerrar_factura_generada_desde_separado(
                user, origen, destino
            )
        return {
            "message": "Documento generado exitosamente a partir del origen",
            "data": {
                "documento_destino": DocumentoReadSerializer(destino).data,
                "documento_origen_id": origen.id,
                "items_generados": items_creados,
                "creado_nuevo": crear_nuevo,
            },
        }

    @classmethod
    def _obtener_documento_destino_existente_generacion(
        cls,
        payload: Dict[str, Any],
    ) -> Documento:
        dest_id = payload.get("documento_destino_id")
        if not dest_id:
            raise DocumentoGeneracionDatosInvalidosError(
                "documento_destino_id es obligatorio cuando crear_nuevo=false.",
                field="documento_destino_id",
            )
        destino = (
            Documento.objects.select_for_update(of=("self",))
            .select_related("tipo_de_documento", "tercero")
            .filter(id=int(dest_id))
            .first()
        )
        if not destino:
            raise DocumentoGeneracionNotFoundError(
                "Documento destino no encontrado.",
                field="documento_destino_id",
            )
        if destino.anulado:
            raise DocumentoGeneracionDestinoNoEditableError(
                "El documento destino está anulado."
            )
        if destino.estado_edicion != EstadoEdicionChoices.EN_EDICION:
            raise DocumentoGeneracionDestinoNoEditableError(
                "El documento destino debe estar en edición."
            )
        if not periodo_esta_abierto(destino.fecha.year, destino.fecha.month):
            raise DocumentoGeneracionDestinoNoEditableError(
                "El periodo del documento destino está cerrado."
            )
        return destino

    @classmethod
    def _crear_documento_destino_nuevo_generacion(
        cls,
        *,
        user: AbstractUser,
        origen: Documento,
        payload: Dict[str, Any],
    ) -> Documento:
        tipo_id = payload.get("tipo_documento_destino_id")
        if not tipo_id:
            raise DocumentoGeneracionDatosInvalidosError(
                "tipo_documento_destino_id es obligatorio al crear documento nuevo.",
                field="tipo_documento_destino_id",
            )
        tipo_destino = TipoDocumento.objects.filter(
            id=int(tipo_id), activo=True
        ).first()
        if not tipo_destino:
            raise DocumentoGeneracionDatosInvalidosError(
                "Tipo de documento destino no existe o está inactivo.",
                field="tipo_documento_destino_id",
            )
        cls.validar_conversion(
            origen.tipo_de_documento.clase_documento, tipo_destino.clase_documento
        )
        prefijo = (payload.get("prefijo") or "").strip()
        if not prefijo:
            raise DocumentoGeneracionDatosInvalidosError(
                "prefijo es obligatorio al crear documento nuevo.",
                field="prefijo",
            )

        fecha_val = payload.get("fecha") or date.today().isoformat()
        if isinstance(fecha_val, date) and not isinstance(fecha_val, datetime):
            fecha_str = fecha_val.isoformat()
        else:
            fecha_str = str(fecha_val)[:10]

        cabecera = cls._construir_cabecera_destino(
            origen=origen,
            tipo_destino=tipo_destino,
            prefijo=prefijo,
            fecha=fecha_str,
            tercero_fallback_id=payload.get("tercero_destino_id"),
            vendedor_override_id=payload.get("vendedor_destino_id"),
            forma_pago_override_id=payload.get("forma_de_pago_destino_id"),
            observaciones_override=payload.get("observaciones"),
        )

        from ewoa.inventory.services.documento_services import DocumentoService

        result = DocumentoService.crear_documento(user, _PayloadSerializer(cabecera))
        data = result.get("data") or {}
        if isinstance(data, list):
            nuevo_id = data[0]["id"] if data else None
        else:
            nuevo_id = data.get("id")
        if not nuevo_id:
            raise DocumentoGeneracionDatosInvalidosError(
                "No se pudo crear el documento destino."
            )
        return (
            Documento.objects.select_for_update(of=("self",))
            .select_related("tipo_de_documento", "tercero")
            .get(id=nuevo_id)
        )

    @classmethod
    def _resolver_documento_destino(
        cls,
        *,
        user: AbstractUser,
        origen: Documento,
        crear_nuevo: bool,
        payload: Dict[str, Any],
    ) -> Documento:
        if not crear_nuevo:
            return cls._obtener_documento_destino_existente_generacion(payload)
        return cls._crear_documento_destino_nuevo_generacion(
            user=user, origen=origen, payload=payload
        )

    @classmethod
    def _referencia_documento(cls, doc: Documento) -> str:
        pref = (doc.prefijo or "").strip()
        num = doc.numero_documento
        if pref and num is not None:
            return f"{pref}-{num}"
        if num is not None:
            return str(num)
        return f"id:{doc.id}"

    @classmethod
    def _etiqueta_tipo_documento(cls, tipo: TipoDocumento) -> str:
        display = (
            TipoDocumentoConstants.get_clase_documento_display(tipo.clase_documento)
            or tipo.descripcion
            or tipo.codigo
            or "Documento"
        )
        return display.split()[0].capitalize()

    @classmethod
    def _participio_generado(cls, etiqueta: str) -> str:
        return "generada" if etiqueta.lower().endswith("a") else "generado"

    @classmethod
    def _frase_origen_observacion(cls, origen: Documento) -> str:
        clase_origen = origen.tipo_de_documento.clase_documento
        frase = ORIGEN_OBSERVACION_FRASE.get(clase_origen)
        if frase:
            return frase
        clase_desc = (
            TipoDocumentoConstants.get_clase_documento_display(clase_origen)
            or origen.tipo_de_documento.descripcion
            or "documento"
        ).lower()
        articulo = "la" if clase_desc.endswith("a") else "el"
        return f"{articulo} {clase_desc}"

    @staticmethod
    def _a_partir_de(frase_articulo: str) -> str:
        if frase_articulo.startswith("el "):
            return f"a partir del {frase_articulo[3:]}"
        if frase_articulo.startswith("la "):
            return f"a partir de la {frase_articulo[3:]}"
        return f"a partir de {frase_articulo}"

    @classmethod
    def _numero_origen_visible(cls, origen: Documento) -> str:
        if origen.numero_documento is not None:
            return str(origen.numero_documento)
        return cls._referencia_documento(origen)

    @classmethod
    def _linea_observacion_generacion(
        cls, *, origen: Documento, tipo_destino: TipoDocumento
    ) -> str:
        etiqueta = cls._etiqueta_tipo_documento(tipo_destino)
        participio = cls._participio_generado(etiqueta)
        frase_origen = cls._frase_origen_observacion(origen)
        numero = cls._numero_origen_visible(origen)
        return f"{etiqueta} {participio} {cls._a_partir_de(frase_origen)} {numero}."

    @classmethod
    def _observacion_generacion(
        cls, origen: Documento, tipo_destino: TipoDocumento
    ) -> str:
        """
        Observación del destino indicando el documento de origen.
        """
        generada = cls._linea_observacion_generacion(
            origen=origen, tipo_destino=tipo_destino
        )
        obs_origen = (origen.observaciones or "").strip()
        if obs_origen:
            return f"{obs_origen}\n{generada}"
        return generada

    @classmethod
    def _append_observacion_origen(cls, destino: Documento, origen: Documento) -> None:
        """
        Agrega referencia al origen en observaciones de un destino existente.
        """
        linea = cls._linea_observacion_generacion(
            origen=origen, tipo_destino=destino.tipo_de_documento
        )
        actual = (destino.observaciones or "").strip()
        if linea in actual:
            return
        destino.observaciones = f"{actual}\n{linea}".strip() if actual else linea
        destino.save(update_fields=["observaciones", "updated_at"])

    @classmethod
    def _resolver_documento_externo(
        cls, origen: Documento, tipo_destino: TipoDocumento
    ) -> Optional[str]:
        """Copia documento_externo del origen; si el destino lo exige y el origen no lo
        tiene (p.

        ej. OC → FC), sintetiza una referencia del origen.
        """
        externo = (origen.documento_externo or "").strip() or None
        if externo:
            return externo
        requerido = (
            tipo_destino.cab_req_documento_externo
            == TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
        )
        if not requerido:
            return None
        return cls._referencia_documento(origen)

    @classmethod
    def _construir_cabecera_destino(
        cls,
        *,
        origen: Documento,
        tipo_destino: TipoDocumento,
        prefijo: str,
        fecha: str,
        tercero_fallback_id: Optional[int] = None,
        vendedor_override_id: Optional[int] = None,
        forma_pago_override_id: Optional[int] = None,
        observaciones_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Copia campos del origen según RN-007 + defaults del tipo destino.

        Prioridad por campo: override del usuario > copia del origen >
        predeterminado del tipo destino.
        """
        observaciones = (
            observaciones_override.strip()
            if isinstance(observaciones_override, str)
            and observaciones_override.strip()
            else cls._observacion_generacion(origen, tipo_destino)
        )
        data: Dict[str, Any] = {
            "tipo_de_documento": tipo_destino.id,
            "prefijo": prefijo,
            "fecha": fecha,
            "origen": OrigenChoices.DIGITADO,
            "observaciones": observaciones,
        }

        pred = cls._valores_predeterminados(tipo_destino.id)

        # Tercero: origen → fallback del documento actual → predeterminado del tipo.
        tercero_id = (
            cls._resolver_tercero_origen(origen)
            or tercero_fallback_id
            or (pred.tercero_id if pred else None)
        )
        if tercero_id:
            data["tercero"] = tercero_id

        # Forma de pago: override > origen > predeterminado.
        fp_id = (
            forma_pago_override_id
            or origen.forma_de_pago_id
            or (pred.forma_de_pago_id if pred else None)
        )
        if fp_id:
            data["forma_de_pago"] = fp_id

        # Vendedor: override > origen > predeterminado.
        vend_id = (
            vendedor_override_id
            or origen.vendedor_id
            or (pred.vendedor_id if pred else None)
        )
        if vend_id:
            data["vendedor"] = vend_id

        documento_externo = cls._resolver_documento_externo(origen, tipo_destino)
        if documento_externo:
            data["documento_externo"] = documento_externo

        return data

    @staticmethod
    def _valores_predeterminados(
        tipo_documento_id: int,
    ) -> Optional[TipoDocumentoValorPredeterminado]:
        return TipoDocumentoValorPredeterminado.objects.filter(
            tipo_documento_id=tipo_documento_id
        ).first()

    @classmethod
    def _resolver_tercero_origen(cls, origen: Documento) -> Optional[int]:
        if origen.tercero_id:
            return origen.tercero_id
        return (
            DocumentoItem.objects.filter(
                documento_id=origen.id, tercero_id__isnull=False
            )
            .values_list("tercero_id", flat=True)
            .first()
        )

    @classmethod
    def _aplicar_tercero_fallback_destino(
        cls, destino: Documento, tercero_fallback_id: Optional[int]
    ) -> None:
        """
        Completa tercero del destino con el de la factura actual si el origen no lo
        aporta.
        """
        if destino.tercero_id or not tercero_fallback_id:
            return
        destino.tercero_id = int(tercero_fallback_id)
        destino.save(update_fields=["tercero_id", "updated_at"])

    @classmethod
    def _sincronizar_documento_externo_destino_desde_origen(
        cls, origen: Documento, destino: Documento
    ) -> None:
        """
        Copia o sintetiza documento_externo cuando el destino lo requiere y está vacío.
        """
        if (destino.documento_externo or "").strip():
            return
        externo = cls._resolver_documento_externo(origen, destino.tipo_de_documento)
        if not externo:
            return
        destino.documento_externo = externo
        destino.save(update_fields=["documento_externo", "updated_at"])

    @classmethod
    def _sincronizar_tercero_destino_desde_origen(
        cls,
        origen: Documento,
        destino: Documento,
        *,
        crear_nuevo: bool,
    ) -> None:
        """Documento nuevo: siempre toma el tercero del origen (cabecera o ítem).

        Agregar al actual: solo completa destino si viene vacío.
        """
        tercero_origen_id = cls._resolver_tercero_origen(origen)
        if not tercero_origen_id:
            return
        if crear_nuevo or not destino.tercero_id:
            if destino.tercero_id == tercero_origen_id:
                return
            destino.tercero_id = tercero_origen_id
            destino.save(update_fields=["tercero_id", "updated_at"])

    @classmethod
    def _validar_mismo_tercero(cls, origen: Documento, destino: Documento) -> None:
        # Origen sin tercero en cabecera ni ítems: usar el del destino (factura).
        tercero_origen_id = cls._resolver_tercero_origen(origen)
        if not tercero_origen_id:
            if not destino.tercero_id:
                raise DocumentoGeneracionDatosInvalidosError(
                    "Ni el documento origen ni el destino tienen tercero asignado.",
                    field="tercero",
                )
            return
        if not destino.tercero_id:
            raise DocumentoGeneracionDatosInvalidosError(
                "El documento destino no tiene tercero asignado.",
                field="tercero",
            )
        if tercero_origen_id == destino.tercero_id:
            return
        tercero_origen = origen.tercero
        if not tercero_origen or tercero_origen.id != tercero_origen_id:
            tercero_origen = (
                DocumentoItem.objects.filter(
                    documento_id=origen.id, tercero_id=tercero_origen_id
                )
                .select_related("tercero")
                .first()
            )
            tercero_origen = getattr(tercero_origen, "tercero", None)
        nit_o = (
            (getattr(tercero_origen, "identificacion", None) or "").strip()
            if tercero_origen
            else ""
        )
        nit_d = (destino.tercero.identificacion or "").strip()
        if nit_o and nit_d and nit_o != nit_d:
            raise DocumentoGeneracionTerceroDistintoError()

    @classmethod
    def _descuentos_linea_destino(
        cls, *, item_origen: DocumentoItem, cantidad: Decimal
    ) -> tuple[Decimal, Decimal]:
        """
        Copia descuentos del origen, proporcional a la cantidad a procesar.
        """
        cantidad_origen = Decimal(str(item_origen.cantidad or 0))
        if cantidad_origen <= 0:
            cantidad_origen = Decimal("1")
        factor = cantidad / cantidad_origen

        descuento_pct = Decimal(str(item_origen.descuento_porcentaje or 0))
        descuento_valor_origen = Decimal(str(item_origen.descuento_valor or 0))

        if descuento_pct > 0 and descuento_valor_origen > 0:
            return Decimal("0"), (descuento_valor_origen * factor).quantize(
                Decimal("0.000001")
            )

        if descuento_pct > 0:
            return descuento_pct, Decimal("0")

        if descuento_valor_origen > 0:
            return Decimal("0"), (descuento_valor_origen * factor).quantize(
                Decimal("0.000001")
            )

        tot_descuento = Decimal(str(item_origen.tot_descuento or 0))
        if tot_descuento > 0:
            return Decimal("0"), (tot_descuento * factor).quantize(Decimal("0.000001"))

        return Decimal("0"), Decimal("0")

    @staticmethod
    def _precio_catalogo_producto(producto_id: int) -> Decimal:
        row = (
            ProductoPrecio.objects.filter(
                producto_id=producto_id, activo=True, precio__gt=0
            )
            .order_by("numero_precio")
            .first()
        )
        if not row:
            return _CERO
        return Decimal(str(row.precio))

    @classmethod
    def _precios_linea_destino(
        cls, *, origen: Documento, destino: Documento, item_origen: DocumentoItem
    ) -> tuple[Decimal, Decimal]:
        """
        Resuelve precio/costo a copiar según clase del destino.
        """
        precio = Decimal(str(item_origen.precio_unitario or 0))
        costo = Decimal(str(item_origen.costo_unitario or 0))

        if precio <= 0:
            cantidad = Decimal(str(item_origen.cantidad or 0))
            tot_base = Decimal(str(item_origen.tot_base or 0))
            tot_descuento = Decimal(str(item_origen.tot_descuento or 0))
            if cantidad > 0 and tot_base > 0:
                # tot_base suele ser neto; reconstruir bruto para conservar descuento.
                bruto_linea = tot_base + tot_descuento
                precio = (bruto_linea / cantidad).quantize(Decimal("0.000001"))

        clase_dest = destino.tipo_de_documento.clase_documento
        if clase_dest in TipoDocumentoConstants.get_clases_compra():
            # OC suele manejar precio como costo de compra.
            if costo <= 0 and precio > 0:
                costo = precio
            if precio <= 0 and costo > 0:
                precio = costo
        else:
            if precio <= 0 and costo > 0:
                precio = costo
            if precio <= 0 and clase_dest in TipoDocumentoConstants.get_clases_venta():
                precio = cls._precio_catalogo_producto(item_origen.producto_id)
        return precio, costo

    @classmethod
    def _procesar_linea(
        cls,
        *,
        user: AbstractUser,
        origen: Documento,
        destino: Documento,
        bodega: Bodega,
        raw: Dict[str, Any],
    ) -> DocumentoItem:
        item_origen_id = raw.get("item_origen_id")
        if not item_origen_id:
            raise DocumentoGeneracionDatosInvalidosError(
                "item_origen_id es obligatorio.", field="item_origen_id"
            )

        item_origen = (
            DocumentoItem.objects.select_for_update(of=("self",))
            .select_related(
                "producto", "bodega", "impuesto_iva", "impuesto_inc", "documento"
            )
            .filter(id=int(item_origen_id), documento_id=origen.id)
            .first()
        )
        if not item_origen:
            raise DocumentoGeneracionNotFoundError(
                f"Ítem origen {item_origen_id} no pertenece al documento origen.",
                field="item_origen_id",
            )

        # Recalcular con el row bloqueado (sin re-fetch).
        item_origen = cls.recalcular_procesamiento_item(item_origen)

        try:
            cantidad = Decimal(str(raw.get("cantidad_a_procesar", "0")))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise DocumentoGeneracionCantidadInvalidaError(
                "cantidad_a_procesar no es un número válido."
            ) from exc

        if cantidad <= 0:
            raise DocumentoGeneracionCantidadInvalidaError(
                "No pueden procesarse cantidades negativas o cero."
            )
        pendiente = Decimal(str(item_origen.cantidad_pendiente))
        if cantidad > pendiente:
            raise DocumentoGeneracionCantidadInvalidaError(
                f"La cantidad a procesar ({cantidad}) supera la pendiente ({pendiente})."
            )

        clase_origen = origen.tipo_de_documento.clase_documento
        if (
            clase_origen in CLASES_BODEGA_DISTINTA
            and bodega.id == item_origen.bodega_id
        ):
            raise DocumentoGeneracionBodegaInvalidaError(
                "En Remisión, la bodega de generación debe ser distinta a la "
                "bodega del ítem origen."
            )

        precio, costo = cls._precios_linea_destino(
            origen=origen, destino=destino, item_origen=item_origen
        )
        clase_dest = destino.tipo_de_documento.clase_documento
        if clase_dest in TipoDocumentoConstants.get_clases_venta() and precio <= 0:
            codigo = (item_origen.producto.codigo or "").strip() or str(
                item_origen.producto_id
            )
            raise DocumentoGeneracionDatosInvalidosError(
                f"El ítem {item_origen.numero_item} ({codigo}) del documento origen "
                "no tiene precio unitario válido para generar la factura.",
                field="precio_unitario",
            )

        descuento_pct, descuento_valor_input = cls._descuentos_linea_destino(
            item_origen=item_origen, cantidad=cantidad
        )

        item_data: Dict[str, Any] = {
            "documento": destino.id,
            "bodega": bodega.id,
            "producto": item_origen.producto_id,
            "cantidad": str(cantidad),
            "precio_unitario": str(precio),
            "costo_unitario": str(costo),
            "descuento_porcentaje": str(descuento_pct),
            "descuento_valor": str(descuento_valor_input),
            "observaciones": item_origen.observaciones,
        }
        if item_origen.impuesto_iva_id:
            item_data["impuesto_iva"] = item_origen.impuesto_iva_id
        if item_origen.impuesto_iva_porcentaje is not None:
            item_data["impuesto_iva_porcentaje"] = str(
                item_origen.impuesto_iva_porcentaje
            )
        if item_origen.impuesto_inc_id:
            item_data["impuesto_inc"] = item_origen.impuesto_inc_id
        if item_origen.impuesto_inc_porcentaje is not None:
            item_data["impuesto_inc_porcentaje"] = str(
                item_origen.impuesto_inc_porcentaje
            )
        if item_origen.centro_costo_id:
            item_data["centro_costo"] = item_origen.centro_costo_id
        if item_origen.tercero_id:
            item_data["tercero"] = item_origen.tercero_id

        if clase_origen == TipoDocumentoConstants.CLASE_SEPARADO_VENTA:
            item_data["_excluir_compromiso_documento_origen_id"] = origen.id

        from ewoa.inventory.services.documento_item_services import DocumentoItemService

        result = DocumentoItemService.crear_item(user, _PayloadSerializer(item_data))
        item_destino_id = result["data"]["id"]
        item_destino = DocumentoItem.objects.get(id=item_destino_id)

        DocumentoItemRelacion.objects.create(
            item_origen=item_origen,
            item_destino=item_destino,
            cantidad_generada=cantidad,
        )
        cls.recalcular_procesamiento_item(item_origen)
        return item_destino
