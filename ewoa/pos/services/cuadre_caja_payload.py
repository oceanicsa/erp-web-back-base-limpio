"""
Payload de cuadre de caja POS (documentos FV/NC/ND multipago, recibos, totales).

Incluye lista ``documentos`` (prefijo, número, vendedor, estado de pago) para UI.
Usado por el informe con tirilla y por el resumen del día abierto.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db.models import (
    Case,
    Count,
    DecimalField,
    F,
    IntegerField,
    Max,
    Min,
    Q,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento, DocumentoPago, EstadoPagoChoices
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso
from ewoa.pos.utils.documento_pos_filtros import (
    etiqueta_clase_documento_cuadre,
    q_cuadre_pos_fecha_y_documento,
    q_factura_venta_cuadre,
)
from ewoa.pos.utils.fecha_operativa import q_fecha_operativa_documento
from ewoa.inventory.services.forma_pago_plazo_utils import (
    map_max_dias_plazo_forma_pago,
)
from ewoa.pos.services.proceso_diario_operacion_service import (
    ProcesoDiarioOperacionService,
)
from ewoa.utils.formatters import formato_colombiano

_CLASES_POS = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
)


@dataclass(frozen=True)
class CuadreCajaContextoOperativo:
    fecha: date
    bodega: Bodega
    control: Optional[PosControlDiario]
    tipos_doc: Optional[tuple[int, ...]] = None


def forma_desc(forma) -> str:
    if not forma:
        return "—"
    desc = (getattr(forma, "descripcion", None) or "").strip()
    cod = (getattr(forma, "codigo_externo", None) or "").strip()
    if cod and desc:
        return f"{cod} — {desc}"[:120]
    return desc or cod or str(getattr(forma, "pk", ""))


def _bucket_es_efectivo_fisico(bucket: Dict[str, Any]) -> bool:
    """Efectivo físico en caja (``es_efectivo``), no todo medio DIAN «contado»."""
    fp = bucket.get("forma_pago_ref")
    if fp is not None and bool(getattr(fp, "es_efectivo", False)):
        return True
    desc = (bucket.get("forma_pago_descripcion") or "").lower()
    return "efectivo" in desc


def _totales_efectivo_fisico_desde_buckets(
    buckets: Dict[int, Dict[str, Any]],
    *,
    forma_pago_efectivo_id: Optional[int] = None,
) -> Dict[str, Decimal]:
    """
    Suma movimientos en efectivo físico. Prioriza formas con ``es_efectivo``;
    si ninguna lo tiene, usa la forma configurada o descripción «efectivo».
    """
    marcados = [
        b
        for b in buckets.values()
        if b.get("forma_pago_ref") is not None
        and bool(getattr(b["forma_pago_ref"], "es_efectivo", False))
    ]
    if marcados:
        seleccion = marcados
    elif forma_pago_efectivo_id is not None and int(forma_pago_efectivo_id) in buckets:
        seleccion = [buckets[int(forma_pago_efectivo_id)]]
    else:
        seleccion = [b for b in buckets.values() if _bucket_es_efectivo_fisico(b)]

    fac = nc = ri = re = Decimal("0")
    for b in seleccion:
        fac += Decimal(b.get("facturacion") or 0)
        nc += Decimal(b.get("notas_credito") or 0)
        ri += Decimal(b.get("recibos_ingreso") or 0)
        re += Decimal(b.get("recibos_egreso") or 0)
    return {
        "facturacion": fac,
        "notas_credito": nc,
        "recibos_ingreso": ri,
        "recibos_egreso": re,
    }


def _categoria_forma_pago_propina(forma) -> str:
    """efectivo | tarjetas — misma regla que el informe de propinas POS."""
    desc = (getattr(forma, "descripcion", None) or "").lower()
    codigo_ext = (getattr(forma, "codigo_externo", None) or "").lower()
    if any(k in desc for k in ("tarjeta", "credito", "crédito", "debito", "débito")):
        return "tarjetas"
    if any(k in codigo_ext for k in ("td", "tc", "card")):
        return "tarjetas"
    return "efectivo"


def _signo_propina_por_clase_documento(clase_documento: int) -> Decimal:
    if clase_documento == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
        return Decimal("-1")
    return Decimal("1")


def _total_informativo(total: Decimal) -> Dict[str, Any]:
    return {
        "total": total,
        "total_fmt": formato_colombiano(total),
    }


def _calcular_totales_informativos(
    *,
    fecha_d: date,
    prefijo: str,
    bodega_id: int,
    qs_docs_no_anul,
    qs_fv_pos_no_anul,
    tot_prop: Decimal,
    tipos_doc: Optional[tuple[int, ...]] = None,
) -> Dict[str, Any]:
    """Totales informativos del día: propina, domicilio, flete y bolsas."""
    dec_doc = DecimalField(max_digits=28, decimal_places=6)

    qs_fv_nd = qs_docs_no_anul.filter(
        Q(tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA)
        | Q(
            tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA
        )
    )
    bol_agg = qs_fv_nd.aggregate(
        cantidad=Coalesce(
            Sum("cantidad_de_bolsas"), Value(0, output_field=IntegerField())
        ),
        valor=Coalesce(
            Sum("valor_total_bolsas"), Value(Decimal("0"), output_field=dec_doc)
        ),
    )
    bol_cant = int(bol_agg["cantidad"] or 0)
    bol_val = Decimal(bol_agg["valor"] or 0)

    flete_expr = Case(
        When(
            tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            then=-F("valor_flete"),
        ),
        default=F("valor_flete"),
        output_field=dec_doc,
    )
    tot_flete = Decimal(
        qs_docs_no_anul.aggregate(
            total=Coalesce(Sum(flete_expr), Value(Decimal("0"), output_field=dec_doc))
        )["total"]
        or 0
    )

    tot_domicilio = Decimal("0")
    docs_legacy_ids: set[int] = set()
    pagos_domicilio = (
        DocumentoPago.objects.filter(
            q_cuadre_pos_fecha_y_documento(
                fecha_d,
                prefijo_caja=prefijo,
                bodega_id=bodega_id,
                field_prefix="documento__",
                solo_notas_pagadas=True,
                incluir_notas_por_fv_origen=False,
                tipos_doc=tipos_doc,
            ),
            documento__anulado=False,
            es_domicilio=True,
        )
        .distinct()
        .select_related("documento__tipo_de_documento")
    )
    for pago in pagos_domicilio:
        monto = Decimal(pago.valor_pago or 0)
        if monto == 0:
            continue
        cls_doc = pago.documento.tipo_de_documento.clase_documento
        signo = _signo_propina_por_clase_documento(cls_doc)
        tot_domicilio += monto * signo
        docs_legacy_ids.add(pago.documento_id)

    docs_domicilio_nuevo = qs_docs_no_anul.filter(
        domicilio_activo=True,
        domicilio_monto__gt=0,
    ).exclude(id__in=docs_legacy_ids)
    for doc in docs_domicilio_nuevo.select_related("tipo_de_documento"):
        monto = Decimal(doc.domicilio_monto or 0)
        if monto == 0:
            continue
        cls_doc = doc.tipo_de_documento.clase_documento
        signo = _signo_propina_por_clase_documento(cls_doc)
        tot_domicilio += monto * signo

    return {
        "propina": _total_informativo(tot_prop),
        "domicilio": _total_informativo(tot_domicilio),
        "flete": _total_informativo(tot_flete),
        "bolsas": {
            "cantidad": bol_cant,
            "total": bol_val,
            "total_fmt": formato_colombiano(bol_val),
        },
    }


def construir_cuadre_caja_payload(
    ctx: CuadreCajaContextoOperativo,
) -> Dict[str, Any]:
    fecha_d = ctx.fecha
    bodega = ctx.bodega
    control = ctx.control
    tipos_doc = ctx.tipos_doc

    prefijo = (bodega.prefijo or "").strip()

    qs_docs = Documento.objects.filter(
        q_cuadre_pos_fecha_y_documento(
            fecha_d,
            prefijo_caja=prefijo,
            bodega_id=bodega.pk,
            tipos_doc=tipos_doc,
        )
    ).distinct()

    qs_fv_pos = qs_docs.filter(
        q_factura_venta_cuadre(bodega_id=bodega.pk, tipos_doc=tipos_doc)
    )
    qs_docs_no_anul = qs_docs.filter(anulado=False)
    qs_fv_pos_no_anul = qs_fv_pos.filter(anulado=False)

    # Conteos sobre TODOS los documentos POS (FV + NC + ND) para que la tarjeta
    # "Documentos" coincida con la lista mostrada en la UI (incluye notas crédito).
    conteos = qs_docs.aggregate(
        total_documentos=Count("id"),
        total_anulados=Count("id", filter=Q(anulado=True)),
        total_pagados=Count(
            "id", filter=Q(anulado=False, estado_pago=EstadoPagoChoices.PAGADO)
        ),
        total_sin_pagar=Count(
            "id", filter=Q(anulado=False, estado_pago=EstadoPagoChoices.SIN_PAGAR)
        ),
    )

    # Valores monetarios se mantienen sobre Facturas de Venta POS (sin cambios).
    valores = qs_fv_pos.aggregate(
        valor_total=Sum("tot_gran_total", filter=Q(anulado=False)),
        valor_pagado=Sum(
            "tot_gran_total",
            filter=Q(anulado=False, estado_pago=EstadoPagoChoices.PAGADO),
        ),
        valor_sin_pagar=Sum(
            "tot_gran_total",
            filter=Q(anulado=False, estado_pago=EstadoPagoChoices.SIN_PAGAR),
        ),
        valor_anulados=Sum("tot_gran_total", filter=Q(anulado=True)),
    )

    agregados = {**conteos, **valores}

    fv_agg = qs_fv_pos_no_anul.aggregate(
        mn=Min("numero_documento"), mx=Max("numero_documento")
    )

    tipo_fv = qs_fv_pos_no_anul.values_list(
        "tipo_de_documento__codigo", flat=True
    ).first()
    codigo_tipo_fv = (tipo_fv or "FV").strip()
    if fv_agg["mn"] is not None and fv_agg["mx"] is not None:
        pfx = prefijo or "."
        rango_facturas_txt = (
            f"{codigo_tipo_fv}: {pfx}-{fv_agg['mn']} al {pfx}-{fv_agg['mx']}"
        )
    else:
        rango_facturas_txt = f"{codigo_tipo_fv}: sin movimientos"

    pagos_qs = (
        DocumentoPago.objects.filter(
            q_cuadre_pos_fecha_y_documento(
                fecha_d,
                prefijo_caja=prefijo,
                bodega_id=bodega.pk,
                field_prefix="documento__",
                solo_notas_pagadas=True,
                incluir_notas_por_fv_origen=False,
                tipos_doc=tipos_doc,
            ),
            documento__anulado=False,
            es_domicilio=False,
        )
        .distinct()
        .select_related("forma_pago", "documento__tipo_de_documento")
    )

    buckets: Dict[int, Dict[str, Any]] = {}

    def _bucket(fid: int, desc: str) -> Dict[str, Any]:
        if fid not in buckets:
            buckets[fid] = {
                "forma_pago_id": fid,
                "forma_pago_descripcion": desc,
                "facturacion": Decimal("0"),
                "notas_credito": Decimal("0"),
                "recibos_ingreso": Decimal("0"),
                "recibos_egreso": Decimal("0"),
                "propina": Decimal("0"),
                "cnt_pagos": 0,
                "cnt_rec_ing": 0,
                "cnt_rec_egr": 0,
            }
        return buckets[fid]

    tot_ventas_credito = Decimal("0")
    plazos_por_forma: dict[int, int] = {}
    if ProcesoDiarioOperacionService.usa_proceso_diario():
        plazos_por_forma = map_max_dias_plazo_forma_pago(
            p.forma_pago_id for p in pagos_qs
        )
    for pago in pagos_qs:
        if getattr(pago, "es_aplicacion_abono_separado", False):
            continue
        fp = pago.forma_pago
        fid = fp.pk if fp else 0
        desc = forma_desc(fp)
        b = _bucket(fid, desc)
        b["cnt_pagos"] += 1
        cls_doc = pago.documento.tipo_de_documento.clase_documento
        vp = Decimal(pago.valor_pago or 0)
        if ProcesoDiarioOperacionService.usa_proceso_diario() and fp:
            if plazos_por_forma.get(fp.pk, 0) > 0:
                if cls_doc in (
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
                    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
                ):
                    tot_ventas_credito += vp
                elif cls_doc == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
                    tot_ventas_credito -= vp
        if cls_doc in (
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        ):
            b["facturacion"] += vp
        elif cls_doc == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
            b["notas_credito"] += vp

        if fp:
            b.setdefault("forma_pago_ref", fp)
        prop = Decimal(pago.valor_propina or 0)
        if prop != 0:
            b["propina"] += prop * _signo_propina_por_clase_documento(cls_doc)

    rec_ing = PosReciboIngreso.objects.filter(
        bodega_id=bodega.pk,
        fecha=fecha_d,
        anulado=False,
    ).select_related("forma_de_pago")
    for r in rec_ing:
        fp = r.forma_de_pago
        if not fp:
            continue
        fid = fp.pk
        b = _bucket(fid, forma_desc(fp))
        b["recibos_ingreso"] += Decimal(r.valor or 0)
        b["cnt_rec_ing"] += 1

    from ewoa.inventory.services.separado_abono_service import SeparadoAbonoService

    for abono_sep in SeparadoAbonoService.abonos_cuadre_por_bodega_fecha(
        bodega.pk, fecha_d
    ):
        fp = abono_sep.forma_pago
        if not fp:
            continue
        fid = fp.pk
        b = _bucket(fid, forma_desc(fp))
        b["recibos_ingreso"] += Decimal(abono_sep.valor or 0)
        b["cnt_rec_ing"] += 1

    rec_egr = PosReciboEgreso.objects.filter(
        bodega_id=bodega.pk,
        fecha=fecha_d,
        anulado=False,
    ).select_related("forma_de_pago")
    for r in rec_egr:
        fp = r.forma_de_pago
        if not fp:
            continue
        fid = fp.pk
        b = _bucket(fid, forma_desc(fp))
        b["recibos_egreso"] += Decimal(r.valor or 0)
        b["cnt_rec_egr"] += 1

    formas_cuadre: List[Dict[str, Any]] = []
    tot_fac = tot_nc = tot_ri = tot_re = tot_prop = Decimal("0")
    prop_efectivo = prop_tarjetas = Decimal("0")
    propinas_por_forma: List[Dict[str, Any]] = []

    for _fid in sorted(buckets.keys()):
        b = buckets[_fid]
        fac = b["facturacion"]
        nc = b["notas_credito"]
        ri = b["recibos_ingreso"]
        re = b["recibos_egreso"]
        prop = b["propina"]
        neto_forma = fac - nc + ri - re
        tot_fac += fac
        tot_nc += nc
        tot_ri += ri
        tot_re += re
        tot_prop += prop
        cantidad_movs = b["cnt_pagos"] + b["cnt_rec_ing"] + b["cnt_rec_egr"]
        if prop != 0:
            cat = _categoria_forma_pago_propina(b.get("forma_pago_ref"))
            if cat == "tarjetas":
                prop_tarjetas += prop
            else:
                prop_efectivo += prop
            propinas_por_forma.append(
                {
                    "forma_pago_id": _fid,
                    "forma_pago_descripcion": b["forma_pago_descripcion"],
                    "categoria": cat,
                    "propina": prop,
                    "propina_fmt": formato_colombiano(prop),
                }
            )
        row = {k: v for k, v in b.items() if k != "forma_pago_ref"}
        formas_cuadre.append(
            {
                **row,
                "total_forma": neto_forma,
                "total_forma_fmt": formato_colombiano(neto_forma),
                "facturacion_fmt": formato_colombiano(fac),
                "notas_credito_fmt": formato_colombiano(nc),
                "recibos_ingreso_fmt": formato_colombiano(ri),
                "recibos_egreso_fmt": formato_colombiano(re),
                "propina_fmt": formato_colombiano(prop),
                "cantidad_movimientos": cantidad_movs,
            }
        )

    base_inicial = Decimal("0")
    estado_dia = "Sin registro"
    if control:
        base_inicial = Decimal(control.base_inicial or 0)
        estado_dia = "Abierto" if control.esta_aperturado else "Cerrado"

    docs_no_anul_count = qs_docs_no_anul.count()
    total_cierre_neto = tot_fac - tot_nc + tot_ri - tot_re
    num_transacciones = docs_no_anul_count + rec_ing.count() + rec_egr.count()

    forma_pago_efectivo_id = ConfiguracionGeneral.get_int(
        "pago_doc_forma_pago_efectivo", default=None
    )
    if forma_pago_efectivo_id is not None and forma_pago_efectivo_id <= 0:
        forma_pago_efectivo_id = None

    tot_ef = _totales_efectivo_fisico_desde_buckets(
        buckets,
        forma_pago_efectivo_id=forma_pago_efectivo_id,
    )
    efectivo_facturacion = tot_ef["facturacion"]
    efectivo_notas_credito = tot_ef["notas_credito"]
    efectivo_recibos_ingreso = tot_ef["recibos_ingreso"]
    efectivo_recibos_egreso = tot_ef["recibos_egreso"]
    base_final = (
        base_inicial
        + efectivo_facturacion
        - efectivo_notas_credito
        + efectivo_recibos_ingreso
        - efectivo_recibos_egreso
    )

    propina_pct = ConfiguracionGeneral.get_int("pos_propina_porcentaje", default=0) or 0
    totales_informativos = _calcular_totales_informativos(
        fecha_d=fecha_d,
        prefijo=prefijo,
        bodega_id=bodega.pk,
        qs_docs_no_anul=qs_docs_no_anul,
        qs_fv_pos_no_anul=qs_fv_pos_no_anul,
        tot_prop=tot_prop,
        tipos_doc=tipos_doc,
    )

    formas_cuadre.sort(key=lambda x: x["forma_pago_descripcion"].lower())
    num_movimientos_cuadre = sum(
        int(row.get("cantidad_movimientos") or 0) for row in formas_cuadre
    )
    pagos_por_forma = [
        {
            "forma_pago_id": row["forma_pago_id"],
            "forma_pago_descripcion": row["forma_pago_descripcion"],
            "cantidad": row["cantidad_movimientos"],
            "total": row["total_forma"],
        }
        for row in formas_cuadre
    ]

    documentos_lista: List[Dict[str, Any]] = []
    for d in qs_docs.select_related(
        "vendedor", "tipo_de_documento", "factura_origen__tipo_de_documento"
    ).order_by("tipo_de_documento_id", "numero_documento"):
        vendedor_str = "—"
        if d.vendedor_id:
            vendedor_str = (getattr(d.vendedor, "nombre", None) or "").strip() or "—"
        if d.anulado:
            estado_txt = "Anulado"
        else:
            estado_txt = EstadoPagoChoices(d.estado_pago).label
        clase_doc = int(d.tipo_de_documento.clase_documento)
        tot_doc = d.tot_gran_total or Decimal("0")
        documentos_lista.append(
            {
                "id": d.pk,
                "prefijo": (d.prefijo or "").strip(),
                "numero_documento": int(d.numero_documento),
                "tipo_codigo": (
                    getattr(d.tipo_de_documento, "codigo", None) or ""
                ).strip(),
                "clase_documento": clase_doc,
                "tipo_documento_label": etiqueta_clase_documento_cuadre(clase_doc),
                "vendedor": vendedor_str,
                "estado_pago": estado_txt,
                "anulado": bool(d.anulado),
                "estado_pago_codigo": int(d.estado_pago),
                "tot_gran_total": float(tot_doc),
                "tot_gran_total_fmt": formato_colombiano(tot_doc),
            }
        )

    return {
        "fecha": fecha_d.isoformat(),
        "jornada_fiscal_txt": fecha_d.strftime("%d/%m/%Y"),
        "bodega_id": bodega.id,
        "bodega_descripcion": bodega.descripcion or "",
        "bodega_prefijo": prefijo,
        "configuracion_propina_porcentaje": propina_pct,
        "propinas": {
            "porcentaje_configurado": propina_pct,
            "total": tot_prop,
            "total_fmt": formato_colombiano(tot_prop),
            "efectivo": prop_efectivo,
            "efectivo_fmt": formato_colombiano(prop_efectivo),
            "tarjetas": prop_tarjetas,
            "tarjetas_fmt": formato_colombiano(prop_tarjetas),
            "por_forma": propinas_por_forma,
        },
        "estado_dia": estado_dia,
        "forma_pago_efectivo_id": forma_pago_efectivo_id,
        "base_inicial": base_inicial,
        "base_inicial_fmt": formato_colombiano(base_inicial),
        "base_final": base_final,
        "base_final_fmt": formato_colombiano(base_final),
        "rango_facturas_txt": rango_facturas_txt,
        "num_transacciones": num_transacciones,
        "num_movimientos_cuadre": num_movimientos_cuadre,
        "formas_cuadre": formas_cuadre,
        "totales_cuadre": {
            "total_facturacion": tot_fac,
            "total_facturacion_fmt": formato_colombiano(tot_fac),
            "total_notas_credito": tot_nc,
            "total_notas_credito_fmt": formato_colombiano(tot_nc),
            "total_recibos_ingreso": tot_ri,
            "total_recibos_ingreso_fmt": formato_colombiano(tot_ri),
            "total_recibos_egreso": tot_re,
            "total_recibos_egreso_fmt": formato_colombiano(tot_re),
            "total_cierre_neto": total_cierre_neto,
            "total_cierre_neto_fmt": formato_colombiano(total_cierre_neto),
            "total_ventas_credito": tot_ventas_credito,
            "total_ventas_credito_fmt": formato_colombiano(tot_ventas_credito),
            "efectivo_facturacion": efectivo_facturacion,
            "efectivo_facturacion_fmt": formato_colombiano(efectivo_facturacion),
            "efectivo_notas_credito": efectivo_notas_credito,
            "efectivo_notas_credito_fmt": formato_colombiano(efectivo_notas_credito),
            "efectivo_recibos_ingreso": efectivo_recibos_ingreso,
            "efectivo_recibos_ingreso_fmt": formato_colombiano(
                efectivo_recibos_ingreso
            ),
            "efectivo_recibos_egreso": efectivo_recibos_egreso,
            "efectivo_recibos_egreso_fmt": formato_colombiano(efectivo_recibos_egreso),
            "base_final": base_final,
            "base_final_fmt": formato_colombiano(base_final),
            "total_propina": tot_prop,
            "total_propina_fmt": formato_colombiano(tot_prop),
        },
        "resumen": {
            "total_documentos": int(agregados["total_documentos"] or 0),
            "total_anulados": int(agregados["total_anulados"] or 0),
            "total_pagados": int(agregados["total_pagados"] or 0),
            "total_sin_pagar": int(agregados["total_sin_pagar"] or 0),
            "valor_total": agregados["valor_total"] or 0,
            "valor_pagado": agregados["valor_pagado"] or 0,
            "valor_sin_pagar": agregados["valor_sin_pagar"] or 0,
            "valor_anulados": agregados["valor_anulados"] or 0,
        },
        "pagos_por_forma": pagos_por_forma,
        "documentos": documentos_lista,
        "totales_informativos": totales_informativos,
    }
