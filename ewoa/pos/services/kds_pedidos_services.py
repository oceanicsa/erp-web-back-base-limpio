"""
Pedidos KDS por sección: documentos del turno POS abierto (fecha_cierre + prefijo) con
ítems comandados filtrados por grupo.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Count, Prefetch
from rest_framework.exceptions import ValidationError

from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    KdsEstadoItemsDocumentoChoices,
)
from ewoa.pos.errors.errores_kds_seccion import (
    KdsSeccionNotFoundError,
    KdsSeccionPermissionError,
    KdsSinTurnoOperativoAbiertoError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionMesa
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.kds import (
    EstadoPreparacionChoices,
    PosKdsGrupoSeccion,
    PosKdsItemEliminado,
    PosKdsItemInfo,
    PosKdsSeccion,
)
from ewoa.pos.serializers.kds_pedidos import KdsPedidosInputSerializer
from ewoa.pos.services.comanda_impresion_cabecera_service import (
    ComandaImpresionCabeceraService,
)
from ewoa.pos.utils.fecha_operativa import (
    construir_q_documentos_por_turnos_pos_abiertos,
)

PERM_VIEW_DOCUMENTO = "inventory.view_documento"
PERM_VIEW_KDS_SECCION = "pos.view_poskdsseccion"


def _validar_permisos(user) -> None:
    if not user.is_authenticated:
        raise KdsSeccionPermissionError()
    if not user.has_perm(PERM_VIEW_DOCUMENTO):
        raise KdsSeccionPermissionError()
    if not user.has_perm(PERM_VIEW_KDS_SECCION):
        raise KdsSeccionPermissionError()


def _primer_kds_item(item: DocumentoItem) -> PosKdsItemInfo | None:
    infos = list(item.documentos_items_info.all())
    return infos[0] if infos else None


def _dt_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat()


# pylint: disable-next=too-many-locals,too-many-branches
def _aggregate_kds_tiempos_documento(
    items_doc: list[DocumentoItem],
    grupo_seccion_ids: set[int],
) -> dict[str, str | None]:
    """
    - hora_ingreso_kds: mínimo ``PosKdsItemInfo.created_at`` en todas las líneas KDS del
      documento.
    - hora_primera_lista / hora_ultima_lista: mínimo y máximo de ``hora_lista`` (o
      ``fin_preparacion`` legada) entre líneas de esta sección; la última solo si todas
      están preparadas.
    """
    ingreso_vals: list[datetime] = []
    filas_seccion: list[tuple[PosKdsItemInfo, DocumentoItem]] = []

    for item in items_doc:
        kds = _primer_kds_item(item)
        if kds is None:
            continue
        ingreso_vals.append(kds.created_at)
        g_id = item.producto.grupo_id if item.producto else None
        if g_id is not None and g_id in grupo_seccion_ids:
            filas_seccion.append((kds, item))

    hora_ingreso_kds = _dt_iso(min(ingreso_vals)) if ingreso_vals else None

    if not filas_seccion:
        return {
            "hora_ingreso_kds": hora_ingreso_kds,
            "hora_primera_lista": None,
            "hora_ultima_lista": None,
        }

    algun_listo = any(
        k.estado_preparacion == EstadoPreparacionChoices.PREPARADO
        for k, _ in filas_seccion
    )
    todos_listos = all(
        k.estado_preparacion == EstadoPreparacionChoices.PREPARADO
        for k, _ in filas_seccion
    )

    hora_primera_lista = None
    hora_ultima_lista = None
    if algun_listo:
        marcas_preparados: list[datetime] = []
        for k, _ in filas_seccion:
            if k.estado_preparacion != EstadoPreparacionChoices.PREPARADO:
                continue
            marca = k.hora_lista or k.fin_preparacion
            if marca:
                marcas_preparados.append(marca)
        if marcas_preparados:
            hora_primera_lista = _dt_iso(min(marcas_preparados))
            if todos_listos:
                todas_marcas: list[datetime] = []
                for k, _ in filas_seccion:
                    marca = k.hora_lista or k.fin_preparacion
                    if marca:
                        todas_marcas.append(marca)
                if todas_marcas:
                    hora_ultima_lista = _dt_iso(max(todas_marcas))

    return {
        "hora_ingreso_kds": hora_ingreso_kds,
        "hora_primera_lista": hora_primera_lista,
        "hora_ultima_lista": hora_ultima_lista,
    }


def _item_eliminado_dict(row: PosKdsItemEliminado) -> dict:
    return {
        "id": row.id,
        "producto_cod": row.producto_cod or "",
        "producto_desc": row.producto_desc or "",
        "cantidad": str(row.cantidad),
        "observaciones": row.observaciones or "",
    }


def _item_dict(item: DocumentoItem, kds: PosKdsItemInfo) -> dict:
    return {
        "id": item.id,
        "numero_item": item.numero_item,
        "bodega": item.bodega_id,
        "bodega_desc": item.bodega.descripcion if item.bodega else "",
        "producto": item.producto_id,
        "producto_desc": item.producto.descripcion if item.producto else "",
        "cantidad": item.cantidad,
        "precio_unitario": item.precio_unitario,
        "precio_total": item.precio_total,
        "tot_gran_total": item.tot_gran_total,
        "observaciones": item.observaciones,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
        "estado_preparacion": kds.estado_preparacion,
        "estado_preparacion_desc": kds.get_estado_preparacion_display(),
        "fin_preparacion": kds.fin_preparacion,
        "hora_lista": kds.hora_lista,
        "hora_completada": kds.hora_completada,
        "kds_item_created_at": kds.created_at,
    }


def _kds_modo_servicio(doc: Documento):
    try:
        return doc.documento_kds.kds_modo_servicio
    except ObjectDoesNotExist:
        return None


def _kds_pedido_completado(doc: Documento) -> bool:
    try:
        return bool(doc.documento_kds.kds_pedido_completado)
    except ObjectDoesNotExist:
        return False


def _kds_hora_completada(doc: Documento) -> str | None:
    try:
        return _dt_iso(doc.documento_kds.hora_completada)
    except ObjectDoesNotExist:
        return None


def _kds_hora_inicio_proceso(doc: Documento) -> str | None:
    """Marca de inicio de preparación a nivel documento.

    Se toma de `DocumentoKds.updated_at` cuando `kds_estado_items=EN_PROCESO`.
    """
    try:
        doc_kds = doc.documento_kds
    except ObjectDoesNotExist:
        return None
    if doc_kds.kds_estado_items != KdsEstadoItemsDocumentoChoices.EN_PROCESO:
        return None
    return _dt_iso(doc_kds.updated_at)


def _kds_estado_items(doc: Documento) -> int:
    try:
        return int(doc.documento_kds.kds_estado_items)
    except ObjectDoesNotExist:
        return int(KdsEstadoItemsDocumentoChoices.PENDIENTE)


def _documento_dict(  # pylint: disable=too-many-arguments
    doc: Documento,
    items_seccion: list[dict],
    items_otra_seccion: list[dict],
    items_eliminados_kds: list[dict],
    mesas_por_id: dict[int, dict],
    kds_tiempos: dict[str, str | None],
) -> dict:
    tercero = doc.tercero
    vendedor = doc.vendedor
    usuario = doc.usuario
    mid = doc.mesa_id
    mesa_row = mesas_por_id.get(mid) if mid else None
    mesa_desc = str((mesa_row or {}).get("descripcion") or "").strip()
    cantidad_personas = int(mesa_row.get("capacidad", 0)) if mesa_row else 0
    seccion_restaurante = ComandaImpresionCabeceraService.resolver(
        doc
    ).seccion_restaurante
    return {
        "id": doc.id,
        "prefijo": doc.prefijo,
        "numero_documento": doc.numero_documento,
        "fecha": doc.fecha,
        "tercero": doc.tercero_id,
        "tercero_nit": (tercero.identificacion if tercero else None),
        "tercero_desc": (tercero.descripcion if tercero else None),
        "vendedor": doc.vendedor_id,
        "vendedor_desc": (vendedor.nombre if vendedor else ""),
        "estado_edicion": doc.estado_edicion,
        "estado_edicion_desc": doc.get_estado_edicion_display(),
        "anulado": doc.anulado,
        "mesa": mid,
        "mesa_desc": mesa_desc,
        "seccion_restaurante_desc": seccion_restaurante,
        "cantidad_personas": cantidad_personas,
        "observaciones": doc.observaciones,
        "usuario_desc": (
            (usuario.get_full_name() or usuario.username) if usuario else ""
        ),
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
        "items": items_seccion,
        "items_otra_seccion": items_otra_seccion,
        "items_eliminados_kds": items_eliminados_kds,
        "kds_modo_servicio": _kds_modo_servicio(doc),
        "kds_estado_items": _kds_estado_items(doc),
        "kds_pedido_completado": _kds_pedido_completado(doc),
        "hora_completada": _kds_hora_completada(doc),
        "hora_inicio_proceso": _kds_hora_inicio_proceso(doc),
        **kds_tiempos,
    }


class KdsPedidosService:
    """
    Lista documentos del día con líneas comandadas para una sección KDS.
    """

    @classmethod
    def listar_pedidos(  # pylint: disable=too-many-locals,too-many-branches
        cls, user, data: dict | None
    ) -> dict:
        _validar_permisos(user)

        payload = data or {}
        ser = KdsPedidosInputSerializer(data=payload)
        if not ser.is_valid():
            raise ValidationError(ser.errors)
        kds_seccion_id = ser.validated_data["kds_seccion"]

        if not PosKdsSeccion.objects.filter(pk=kds_seccion_id).exists():
            raise KdsSeccionNotFoundError()

        grupo_ids = list(
            PosKdsGrupoSeccion.objects.filter(seccion_id=kds_seccion_id).values_list(
                "grupo_id", flat=True
            )
        )
        grupo_set = set(grupo_ids)

        filtro_turno = construir_q_documentos_por_turnos_pos_abiertos(user=user)
        if filtro_turno is None:
            bodega_id = getattr(user, "bodega_id", None)
            filtros_aperturado = {"esta_aperturado": True}
            if bodega_id:
                filtros_aperturado["bodega_id"] = bodega_id
            raise KdsSinTurnoOperativoAbiertoError(
                sin_prefijo_bodega=PosControlDiario.objects.filter(
                    **filtros_aperturado
                ).exists()
            )

        if not grupo_ids:
            return {"documentos": []}

        doc_ids_kds = set(
            Documento.objects.filter(
                filtro_turno,
                documentos_items__documentos_items_info__isnull=False,
                documentos_items__producto__grupo_id__in=grupo_ids,
            )
            .distinct()
            .values_list("id", flat=True)
        )
        doc_ids_elim = set(
            Documento.objects.filter(
                filtro_turno,
                kds_items_eliminados__producto_grupo_id__in=grupo_ids,
            )
            .distinct()
            .values_list("id", flat=True)
        )
        doc_ids_list = sorted(doc_ids_kds | doc_ids_elim)
        if not doc_ids_list:
            return {"documentos": []}

        prefetch_kds = Prefetch(
            "documentos_items_info",
            queryset=PosKdsItemInfo.objects.order_by("id"),
        )
        items_qs = (
            DocumentoItem.objects.filter(documento_id__in=doc_ids_list)
            .annotate(_kds_count=Count("documentos_items_info"))
            .filter(_kds_count__gt=0)
            .select_related("bodega", "producto", "producto__grupo")
            .prefetch_related(prefetch_kds)
            .order_by("documento_id", "numero_item")
        )

        por_documento: dict[int, list[DocumentoItem]] = defaultdict(list)
        for item in items_qs:
            por_documento[item.documento_id].append(item)

        prefetch_eliminados = Prefetch(
            "kds_items_eliminados",
            queryset=PosKdsItemEliminado.objects.filter(
                producto_grupo_id__in=grupo_ids
            ).order_by("id"),
        )
        documentos = (
            Documento.objects.filter(id__in=doc_ids_list)
            .select_related(
                "tercero",
                "vendedor",
                "usuario",
                "mesa",
                "mesa__seccion_bodega",
                "documento_kds",
            )
            .prefetch_related(prefetch_eliminados)
            .order_by("prefijo", "numero_documento", "id")
        )

        mesa_pks = {d.mesa_id for d in documentos if d.mesa_id}
        mesas_por_id: dict[int, dict] = {}
        if mesa_pks:
            for row in PosSeccionMesa.objects.filter(pk__in=mesa_pks).values(
                "id", "descripcion", "capacidad"
            ):
                mesas_por_id[row["id"]] = row

        out: list[dict] = []
        for doc in documentos:
            items_doc = por_documento.get(doc.id, [])
            items_seccion: list[dict] = []
            items_otra: list[dict] = []
            for item in items_doc:
                kds = _primer_kds_item(item)
                if kds is None:
                    continue
                row = _item_dict(item, kds)
                g_id = item.producto.grupo_id if item.producto else None
                if g_id is not None and g_id in grupo_set:
                    items_seccion.append(row)
                else:
                    items_otra.append(row)
            kds_tiempos = _aggregate_kds_tiempos_documento(items_doc, grupo_set)
            items_eliminados_kds = [
                _item_eliminado_dict(r) for r in doc.kds_items_eliminados.all()
            ]
            out.append(
                _documento_dict(
                    doc,
                    items_seccion,
                    items_otra,
                    items_eliminados_kds,
                    mesas_por_id,
                    kds_tiempos,
                )
            )

        return {"documentos": out}
