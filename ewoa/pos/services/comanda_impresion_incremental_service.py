"""
Selección incremental de ítems para impresión de comanda POS.

Reglas:
- Primera impresión (sin historial): todos los ítems con su cantidad actual.
- Hay líneas nuevas o cantidades mayores a lo ya impreso: solo el incremento.
- Sin cambios: reimprime el último lote (mismas líneas y cantidades que la vez anterior).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db.models import QuerySet

from ewoa.inventory.models.documentos import DocumentoItem
from ewoa.pos.models.comanda_impresion import PosDocumentoComandaImpresion
from ewoa.pos.models.kds import PosKdsGrupoSeccion, PosKdsSeccion


@dataclass(frozen=True)
class ItemComandaImpresion:
    item: DocumentoItem
    cantidad: Decimal


@dataclass(frozen=True)
class ResolucionComandaImpresion:
    lineas: list[ItemComandaImpresion]
    es_reimpresion_ultimo_lote: bool


class ComandaImpresionIncrementalService:
    @staticmethod
    def _dec(value: Decimal | str | int | float) -> Decimal:
        if isinstance(value, Decimal):
            return value
        return Decimal(str(value))

    @classmethod
    def _parse_cantidades_map(cls, data: Any) -> dict[int, Decimal]:
        if not data:
            return {}
        if isinstance(data, list):
            return {int(item_id): Decimal(0) for item_id in data}
        return {int(k): cls._dec(v) for k, v in data.items()}

    @staticmethod
    def _orden_items(qs: QuerySet[DocumentoItem]) -> QuerySet[DocumentoItem]:
        return qs.select_related("producto", "producto__grupo").order_by(
            "numero_item", "id"
        )

    @classmethod
    def resolver_items_para_impresion(
        cls, documento_id: int
    ) -> ResolucionComandaImpresion:
        todos = list(
            cls._orden_items(DocumentoItem.objects.filter(documento_id=documento_id))
        )
        if not todos:
            return ResolucionComandaImpresion(lineas=[], es_reimpresion_ultimo_lote=False)

        estado = PosDocumentoComandaImpresion.objects.filter(
            documento_id=documento_id
        ).first()
        historico = cls._parse_cantidades_map(
            estado.historico_cantidades_impresas if estado else None
        )
        ultimo_lote = cls._parse_cantidades_map(
            estado.ultimo_lote_cantidades if estado else None
        )
        ids_actuales = {item.id for item in todos}
        historico = {k: v for k, v in historico.items() if k in ids_actuales}
        ultimo_lote = {k: v for k, v in ultimo_lote.items() if k in ids_actuales}

        if not historico and not ultimo_lote:
            return ResolucionComandaImpresion(
                lineas=[
                    ItemComandaImpresion(item=item, cantidad=cls._dec(item.cantidad))
                    for item in todos
                ],
                es_reimpresion_ultimo_lote=False,
            )

        incrementales: list[ItemComandaImpresion] = []
        for item in todos:
            impreso = historico.get(item.id, Decimal(0))
            actual = cls._dec(item.cantidad)
            if actual > impreso:
                incrementales.append(
                    ItemComandaImpresion(item=item, cantidad=actual - impreso)
                )

        if incrementales:
            return ResolucionComandaImpresion(
                lineas=incrementales,
                es_reimpresion_ultimo_lote=False,
            )

        if ultimo_lote:
            por_id = {item.id: item for item in todos}
            return ResolucionComandaImpresion(
                lineas=[
                    ItemComandaImpresion(item=por_id[item_id], cantidad=cantidad)
                    for item_id, cantidad in sorted(
                        ultimo_lote.items(),
                        key=lambda par: (por_id[par[0]].numero_item, par[0]),
                    )
                    if item_id in por_id and cantidad > 0
                ],
                es_reimpresion_ultimo_lote=True,
            )

        return ResolucionComandaImpresion(
            lineas=[
                ItemComandaImpresion(item=item, cantidad=cls._dec(item.cantidad))
                for item in todos
            ],
            es_reimpresion_ultimo_lote=False,
        )

    @classmethod
    def registrar_lote_impreso(
        cls, documento_id: int, lote: list[ItemComandaImpresion]
    ) -> None:
        lote_dict: dict[str, str] = {}
        historico: dict[str, str] = {}

        estado = PosDocumentoComandaImpresion.objects.filter(
            documento_id=documento_id
        ).first()
        if estado:
            historico = {
                str(k): str(v)
                for k, v in (estado.historico_cantidades_impresas or {}).items()
            }

        for linea in lote:
            item_id = linea.item.id
            cantidad = cls._dec(linea.cantidad)
            if cantidad <= 0:
                continue
            key = str(item_id)
            lote_dict[key] = str(cantidad)
            previo = cls._dec(historico.get(key, 0))
            historico[key] = str(previo + cantidad)

        PosDocumentoComandaImpresion.objects.update_or_create(
            documento_id=documento_id,
            defaults={
                "ultimo_lote_cantidades": lote_dict,
                "historico_cantidades_impresas": historico,
            },
        )

    @classmethod
    def agrupar_items_por_seccion_kds(
        cls,
        lineas: list[ItemComandaImpresion],
    ) -> tuple[
        dict[int, list[ItemComandaImpresion]],
        list[ItemComandaImpresion],
        list[dict[str, Any]],
    ]:
        """
        Devuelve (buckets por seccion_id, ítems generales sin sección, omitidos PrintNode).
        """
        grupo_a_seccion: dict[int, PosKdsSeccion] = {}
        for row in PosKdsGrupoSeccion.objects.select_related("seccion").iterator():
            grupo_a_seccion[row.grupo_id] = row.seccion

        buckets: dict[int, list[ItemComandaImpresion]] = defaultdict(list)
        general: list[ItemComandaImpresion] = []
        omitidos: list[dict[str, Any]] = []

        for linea in lineas:
            item = linea.item
            prod = item.producto
            producto_desc = (
                (prod.descripcion or "").strip() if prod else ""
            ) or f"Ítem {item.numero_item}"
            grupo_id = prod.grupo_id if prod else None
            if grupo_id is None:
                general.append(linea)
                omitidos.append(
                    {
                        "motivo": "producto_sin_grupo",
                        "producto_id": prod.pk if prod else None,
                        "producto_desc": producto_desc,
                        "numero_item": item.numero_item,
                    }
                )
                continue
            seccion = grupo_a_seccion.get(grupo_id)
            if seccion is None:
                general.append(linea)
                omitidos.append(
                    {
                        "motivo": "grupo_sin_seccion_kds",
                        "grupo_id": grupo_id,
                        "producto_desc": producto_desc,
                        "numero_item": item.numero_item,
                    }
                )
                continue
            buckets[seccion.id].append(linea)

        return buckets, general, omitidos

    @classmethod
    def item_ids_con_cantidad_impresa(cls, documento_id: int) -> frozenset[int]:
        """DocumentoItem con al menos una cantidad ya impresa en comanda."""
        estado = PosDocumentoComandaImpresion.objects.filter(
            documento_id=documento_id
        ).first()
        if not estado or not estado.historico_cantidades_impresas:
            return frozenset()
        ids: set[int] = set()
        for key, raw in estado.historico_cantidades_impresas.items():
            if cls._dec(raw) > 0:
                ids.add(int(key))
        return frozenset(ids)
