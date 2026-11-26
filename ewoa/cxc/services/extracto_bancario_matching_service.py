"""
Matching de créditos del extracto contra facturas CxC pendientes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple

from django.db.models import F, OuterRef, Q, QuerySet, Subquery

from ewoa.cxc.models.documento_saldo import DocumentoCxc, SaldoCxc
from ewoa.cxc.services.extracto_bancario_parser_service import MovimientoExtractoRaw
from ewoa.cxc.utils.tercero_documento_cxc import tercero_cxc_desde_documento
from ewoa.inventory.services.notas_cartera_origen import (
    ajuste_saldo_notas_hijas,
    notas_hijas_por_origen,
    se_lista_como_fila_cartera,
)


def _normalizar_valor(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class MatchResult:
    estado: str
    documento_cxc_id: Optional[int]
    candidatos: List[Dict[str, Any]]


class ExtractoBancarioMatchingService:
    """
    Compara fecha + valor de créditos contra cartera pendiente.
    """

    ESTADO_PROPUESTA = "propuesta"
    ESTADO_SIN_COINCIDENCIA = "sin_coincidencia"
    ESTADO_AMBIGUA = "ambigua"

    @classmethod
    def matchear_movimientos(
        cls,
        movimientos: List[MovimientoExtractoRaw],
        *,
        db_alias: Optional[str] = None,
    ) -> List[MatchResult]:
        if not movimientos:
            return []

        fechas = {m.fecha for m in movimientos}
        indice = cls._construir_indice(fechas, db_alias=db_alias)

        resultados: List[MatchResult] = []
        usadas: set[int] = set()
        for mov in movimientos:
            key = (mov.fecha, _normalizar_valor(mov.valor))
            candidatos = [
                c for c in indice.get(key, []) if c["documento_cxc_id"] not in usadas
            ]
            if len(candidatos) == 1:
                doc_id = candidatos[0]["documento_cxc_id"]
                usadas.add(doc_id)
                resultados.append(
                    MatchResult(
                        estado=cls.ESTADO_PROPUESTA,
                        documento_cxc_id=doc_id,
                        candidatos=candidatos,
                    )
                )
            elif len(candidatos) > 1:
                resultados.append(
                    MatchResult(
                        estado=cls.ESTADO_AMBIGUA,
                        documento_cxc_id=None,
                        candidatos=candidatos,
                    )
                )
            else:
                resultados.append(
                    MatchResult(
                        estado=cls.ESTADO_SIN_COINCIDENCIA,
                        documento_cxc_id=None,
                        candidatos=[],
                    )
                )
        return resultados

    @classmethod
    def _construir_indice(
        cls,
        fechas: set,
        *,
        db_alias: Optional[str] = None,
    ) -> Dict[Tuple[date, Decimal], List[Dict[str, Any]]]:
        indice: Dict[Tuple[date, Decimal], List[Dict[str, Any]]] = {}
        for fecha_ref in sorted(fechas):
            for candidato in cls._facturas_pendientes_en_fecha(
                fecha_ref, db_alias=db_alias
            ):
                saldo_key = _normalizar_valor(
                    Decimal(str(candidato["saldo_normalizado"]))
                )
                key = (fecha_ref, saldo_key)
                indice.setdefault(key, []).append(candidato)
        return indice

    @classmethod
    def _facturas_pendientes_en_fecha(
        cls,
        fecha_ref: date,
        *,
        db_alias: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        latest_pk_subq = (
            SaldoCxc.objects.filter(documento_id=OuterRef("documento_id"))
            .filter(
                Q(anio__lt=fecha_ref.year)
                | Q(anio=fecha_ref.year, mes__lte=fecha_ref.month)
            )
            .order_by("-anio", "-mes")
            .values("pk")[:1]
        )
        qs: QuerySet = (
            SaldoCxc.objects.select_related(
                "documento__tercero",
                "documento__operador_crediticio",
                "documento__tipo_de_documento",
                "documento__cxc_documento",
            )
            .filter(
                documento__fecha=fecha_ref,
                documento__anulado=False,
            )
            .annotate(latest_pk=Subquery(latest_pk_subq))
            .filter(pk=F("latest_pk"), saldo__gt=0)
        )
        if db_alias:
            qs = qs.using(db_alias)

        items = list(qs)
        if not items:
            return []

        notas_map = notas_hijas_por_origen(
            [item.documento_id for item in items],
            "cxc_documento",
            fecha_hasta=fecha_ref,
        )

        candidatos: List[Dict[str, Any]] = []
        for item in items:
            documento_cxc = getattr(item.documento, "cxc_documento", None)
            if not documento_cxc:
                continue
            doc = item.documento
            clase = doc.tipo_de_documento.clase_documento
            if not se_lista_como_fila_cartera(clase, doc.factura_origen_id):
                continue
            hijas = notas_map.get(doc.id, [])
            saldo = item.saldo + ajuste_saldo_notas_hijas(hijas, "cxc_documento")
            if saldo <= 0:
                continue
            saldo_norm = _normalizar_valor(saldo)
            tercero = tercero_cxc_desde_documento(doc)
            candidatos.append(
                {
                    "documento_cxc_id": documento_cxc.id,
                    "documento_id": doc.id,
                    "prefijo": doc.prefijo,
                    "numero_documento": doc.numero_documento,
                    "fecha_documento": doc.fecha.isoformat(),
                    "saldo": float(saldo_norm),
                    "saldo_normalizado": float(saldo_norm),
                    "tercero_id": tercero.id if tercero else None,
                    "tercero_desc": tercero.descripcion if tercero else "",
                    "label": (
                        f"{doc.prefijo}-{doc.numero_documento} · "
                        f"{tercero.descripcion if tercero else ''} · ${saldo_norm:,.2f}"
                    ),
                }
            )
        return candidatos
