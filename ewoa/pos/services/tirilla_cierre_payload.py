"""
Payload tirilla de cierre POS (cuadre + resumen IVA/INC + recibos + ventas por forma de pago).

Mismos filtros de documentos que cuadre de caja (multipago, prefijo bodega, fecha_cierre).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from django.db.models import (
    Case,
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
from django.db.models.expressions import ExpressionWrapper
from django.db.models.functions import Coalesce, NullIf

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    DocumentoPago,
    EstadoPagoChoices,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso
from ewoa.pos.services.cuadre_caja_payload import (
    CuadreCajaContextoOperativo,
    construir_cuadre_caja_payload,
    forma_desc,
)
from ewoa.pos.utils.documento_pos_filtros import (
    q_cuadre_pos_fecha_y_documento,
    q_documento_tiene_items_en_bodega,
    q_documento_tiene_mesa_pos,
)
from ewoa.pos.utils.fecha_operativa import q_fecha_operativa_documento
from ewoa.utils.formatters import formato_colombiano

_CLASES_POS = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
)

_CLASES_NC_ND = (
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
)

_MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

_DIAS_SEMANA = (
    "lunes",
    "martes",
    "miércoles",
    "jueves",
    "viernes",
    "sábado",
    "domingo",
)


def fecha_larga_es(d: date) -> str:
    mes = _MESES[d.month - 1]
    return f"{d.day} de {mes} de {d.year}"


def fecha_larga_es_titulo(d: date) -> str:
    mes = _MESES[d.month - 1].capitalize()
    return f"{d.day} de {mes} de {d.year}"


def fecha_semana_y_larga(d: date) -> str:
    dia = _DIAS_SEMANA[d.weekday()].capitalize()
    return f"{dia}, {fecha_larga_es_titulo(d)}"


def _q_remision_venta_pos_dia(fecha_d: date, prefijo: str, bodega_id: int) -> Q:
    pref = (prefijo or "").strip() or None
    return (
        q_fecha_operativa_documento(fecha_d, prefijo=pref)
        & Q(
            tipo_de_documento__clase_documento=(
                TipoDocumentoConstants.CLASE_REMISION_VENTA
            )
        )
        & q_documento_tiene_items_en_bodega(bodega_id)
        & q_documento_tiene_mesa_pos()
    )


def _qs_base_dia(
    fecha_d: date,
    prefijo: str,
    bodega_id: int,
    *,
    tipos_doc: Optional[tuple[int, ...]] = None,
):
    """
    Documentos del día operativo POS (FV + remisión + NC/ND).

    NC/ND suelen ser ``cab_req_forma_pago=SI_UNICO``; no deben excluirse por
    exigir ``SI_MULTIPLE`` en el tipo de documento.
    """
    q_pos = q_cuadre_pos_fecha_y_documento(
        fecha_d,
        prefijo_caja=prefijo,
        bodega_id=bodega_id,
        tipos_doc=tipos_doc,
    )
    q = q_pos
    if not tipos_doc:
        q_rem = _q_remision_venta_pos_dia(fecha_d, prefijo, bodega_id)
        q = q_pos | q_rem
    return Documento.objects.filter(q, anulado=False).distinct()


def _q_clases_facturacion_pos() -> Q:
    return (
        Q(tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA)
        | Q(
            tipo_de_documento__clase_documento=(
                TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA
            )
        )
        | Q(
            tipo_de_documento__clase_documento=(
                TipoDocumentoConstants.CLASE_REMISION_VENTA
            )
        )
    )


def _rango_documentos_txt(
    qs,
    clase: str,
    prefijo: str,
    codigo_default: str,
    *,
    etiqueta_linea: str | None = None,
) -> str:
    """
    Línea tipo comprobante: «Facturas FVP:  .-122158 al .-122166» (sin duplicar el código).
    """
    agg = qs.filter(
        tipo_de_documento__clase_documento=clase,
    ).aggregate(mn=Min("numero_documento"), mx=Max("numero_documento"))

    cod = (
        qs.filter(tipo_de_documento__clase_documento=clase)
        .values_list("tipo_de_documento__codigo", flat=True)
        .first()
    )
    codigo = (cod or codigo_default).strip()
    pfx = prefijo or "."
    if agg["mn"] is not None and agg["mx"] is not None:
        rango = f"{pfx}-{agg['mn']} al {pfx}-{agg['mx']}"
        if etiqueta_linea:
            return f"{etiqueta_linea}:  {rango}"
        return f"{codigo}:  {rango}"
    if etiqueta_linea:
        return f"{etiqueta_linea}: sin movimientos"
    return f"{codigo}: sin movimientos"


def _bases_desde_items(doc: Documento) -> Tuple[Decimal, Decimal]:
    bi = Decimal("0")
    bc = Decimal("0")
    for it in doc.documentos_items.all():
        tot_iva = Decimal(it.tot_valor_iva or 0)
        tot_inc = Decimal(it.tot_valor_inc or 0)
        if tot_iva > 0:
            base = Decimal(it.tot_base or 0)
            if base <= 0:
                base = Decimal(it.precio_unitario or 0) * Decimal(it.cantidad or 0)
            bi += base
        if tot_inc > 0:
            binc = Decimal(it.tot_base_inc or 0)
            if binc <= 0:
                binc = Decimal(it.precio_unitario or 0) * Decimal(it.cantidad or 0)
            bc += binc
    return bi, bc


def _tarifas_iva_inc_items(
    qs_docs,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Agrega ítems de documentos FV+ND por tarifa IVA / INC."""
    qs_items = DocumentoItem.objects.filter(
        documento__in=qs_docs,
    )
    qs_fv_nd_items = qs_items.filter(
        Q(
            documento__tipo_de_documento__clase_documento=(
                TipoDocumentoConstants.CLASE_FACTURA_VENTA
            )
        )
        | Q(
            documento__tipo_de_documento__clase_documento=(
                TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA
            )
        )
        | Q(
            documento__tipo_de_documento__clase_documento=(
                TipoDocumentoConstants.CLASE_REMISION_VENTA
            )
        )
    )

    iva_rows = []
    for row in (
        qs_fv_nd_items.values("impuesto_iva_porcentaje")
        .annotate(
            base=Coalesce(Sum("tot_base"), Decimal("0")),
            impuesto=Coalesce(Sum("tot_valor_iva"), Decimal("0")),
        )
        .order_by("impuesto_iva_porcentaje")
    ):
        pct = row["impuesto_iva_porcentaje"]
        if pct is None:
            pct = Decimal("0")
        base = Decimal(row["base"] or 0)
        imp = Decimal(row["impuesto"] or 0)
        if imp == 0:
            continue
        pctf = float(pct)
        iva_rows.append(
            {
                "tarifa_pct": pctf,
                "tarifa_txt": f"{pctf:g}",
                "base": base,
                "base_fmt": formato_colombiano(base),
                "impuesto": imp,
                "impuesto_fmt": formato_colombiano(imp),
            }
        )

    inc_rows = []
    for row in (
        qs_fv_nd_items.values("impuesto_inc_porcentaje")
        .annotate(
            base=Coalesce(Sum("tot_base_inc"), Decimal("0")),
            impuesto=Coalesce(Sum("tot_valor_inc"), Decimal("0")),
        )
        .order_by("impuesto_inc_porcentaje")
    ):
        pct = row["impuesto_inc_porcentaje"]
        if pct is None:
            pct = Decimal("0")
        base = Decimal(row["base"] or 0)
        imp = Decimal(row["impuesto"] or 0)
        if imp == 0:
            continue
        pctf = float(pct)
        inc_rows.append(
            {
                "tarifa_pct": pctf,
                "tarifa_txt": f"{pctf:g}",
                "base": base,
                "base_fmt": formato_colombiano(base),
                "impuesto": imp,
                "impuesto_fmt": formato_colombiano(imp),
            }
        )

    return iva_rows, inc_rows


def _sum_base_gravada_desde_documentos(qs_docs) -> Decimal:
    """
    Suma bases gravadas por línea (tot_valor_iva > 0), misma regla que el bucle en Python:
    tot_base si es no nulo y distinto de 0; si no, precio_unitario * cantidad.
    """
    dec = DecimalField(max_digits=28, decimal_places=6)
    brut = ExpressionWrapper(
        F("precio_unitario") * F("cantidad"),
        output_field=dec,
    )
    base_efectiva = Coalesce(
        NullIf(F("tot_base"), Value(0, output_field=dec)),
        brut,
        output_field=dec,
    )
    contrib = Case(
        When(tot_valor_iva__gt=0, then=base_efectiva),
        default=Value(0, output_field=dec),
        output_field=dec,
    )
    row = DocumentoItem.objects.filter(documento__in=qs_docs).aggregate(
        s=Coalesce(Sum(contrib), Value(0, output_field=dec))
    )
    return Decimal(row["s"] or 0)


def _resumen_facturacion_bloque(fecha_d: date, prefijo: str, qs_all) -> Dict[str, Any]:
    qs_fv_nd = qs_all.filter(_q_clases_facturacion_pos())
    qs_nc = qs_all.filter(
        tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        estado_pago=EstadoPagoChoices.PAGADO,
    )

    brut_expr = ExpressionWrapper(
        F("precio_unitario") * F("cantidad"),
        output_field=DecimalField(max_digits=28, decimal_places=6),
    )
    agg_items = DocumentoItem.objects.filter(documento__in=qs_fv_nd).aggregate(
        unidades=Coalesce(Sum("cantidad"), Decimal("0")),
        brut=Coalesce(Sum(brut_expr), Decimal("0")),
        desc=Coalesce(Sum("tot_descuento"), Decimal("0")),
    )
    unidades = int(Decimal(agg_items["unidades"] or 0))
    fact_bruta = Decimal(agg_items["brut"] or 0)
    descuentos = Decimal(agg_items["desc"] or 0)
    fact_neta_lineas = fact_bruta - descuentos

    dec_doc = DecimalField(max_digits=28, decimal_places=6)
    fv_nd_agg = qs_fv_nd.aggregate(
        sum_gran=Coalesce(
            Sum("tot_gran_total"), Value(Decimal("0"), output_field=dec_doc)
        ),
        bol_cant=Coalesce(
            Sum("cantidad_de_bolsas"), Value(0, output_field=IntegerField())
        ),
        bol_val=Coalesce(
            Sum("valor_total_bolsas"), Value(Decimal("0"), output_field=dec_doc)
        ),
        iva_total=Coalesce(
            Sum("tot_valor_iva"), Value(Decimal("0"), output_field=dec_doc)
        ),
    )
    nc_agg = qs_nc.aggregate(
        sum_gran=Coalesce(
            Sum("tot_gran_total"), Value(Decimal("0"), output_field=dec_doc)
        ),
        iva_total=Coalesce(
            Sum("tot_valor_iva"), Value(Decimal("0"), output_field=dec_doc)
        ),
    )
    sum_gran_fv_nd = Decimal(fv_nd_agg["sum_gran"] or 0)
    sum_gran_nc = Decimal(nc_agg["sum_gran"] or 0)
    bol_cant = int(fv_nd_agg["bol_cant"] or 0)
    bol_val = Decimal(fv_nd_agg["bol_val"] or 0)
    iva_fv_nd = Decimal(fv_nd_agg["iva_total"] or 0)
    iva_nc = Decimal(nc_agg["iva_total"] or 0)

    iva_rows, inc_rows = _tarifas_iva_inc_items(qs_fv_nd)

    total_nc = sum_gran_nc
    sum_grav_nc = _sum_base_gravada_desde_documentos(qs_nc)
    nc_grav = sum_grav_nc

    total_ventas = sum_gran_fv_nd - sum_gran_nc
    sum_grav_fv_nd = _sum_base_gravada_desde_documentos(qs_fv_nd)
    venta_gravada = sum_grav_fv_nd - sum_grav_nc

    iva_ventas_neta = iva_fv_nd - iva_nc

    return {
        "unidades_vendidas": unidades,
        "facturacion_bruta": fact_bruta,
        "facturacion_bruta_fmt": formato_colombiano(fact_bruta),
        "descuentos": descuentos,
        "descuentos_fmt": formato_colombiano(descuentos),
        "facturacion_neta": fact_neta_lineas,
        "facturacion_neta_fmt": formato_colombiano(fact_neta_lineas),
        "iva_por_tarifa": iva_rows,
        "impuesto_consumo_por_tarifa": inc_rows,
        "bolsas_cantidad": bol_cant,
        "bolsas_valor": bol_val,
        "bolsas_valor_fmt": formato_colombiano(bol_val),
        "total_notas_credito": total_nc,
        "total_notas_credito_fmt": formato_colombiano(total_nc),
        "notas_credito_gravadas": nc_grav,
        "notas_credito_gravadas_fmt": formato_colombiano(nc_grav),
        "iva_notas_credito": iva_nc,
        "iva_notas_credito_fmt": formato_colombiano(iva_nc),
        "total_ventas": total_ventas,
        "total_ventas_fmt": formato_colombiano(total_ventas),
        "venta_gravada": venta_gravada,
        "venta_gravada_fmt": formato_colombiano(venta_gravada),
        "iva_ventas_netas": iva_ventas_neta,
        "iva_ventas_netas_fmt": formato_colombiano(iva_ventas_neta),
        "suma_gran_fv_nd": sum_gran_fv_nd,
        "suma_gran_nc": sum_gran_nc,
    }


def _recibos_lista(
    bodega: Bodega, fecha_d: date, ingreso: bool
) -> Tuple[List[Dict[str, Any]], Decimal]:
    Model = PosReciboIngreso if ingreso else PosReciboEgreso
    qs = (
        Model.objects.filter(bodega_id=bodega.pk, fecha=fecha_d, anulado=False)
        .select_related("bodega")
        .order_by("numero")
    )
    pfx = (bodega.prefijo or "").strip() or "."
    out: List[Dict[str, Any]] = []
    total = Decimal("0")
    for r in qs:
        val = Decimal(r.valor or 0)
        total += val
        obs = (r.observaciones or "").strip()
        desc = obs[:40] if obs else "—"
        out.append(
            {
                "numero_fmt": f"{pfx}-{r.numero}",
                "fecha": r.fecha.isoformat(),
                "fecha_fmt": r.fecha.strftime("%d/%m/%Y"),
                "descripcion": desc,
                "valor": val,
                "valor_fmt": formato_colombiano(val),
            }
        )
    return out, total


def _ventas_por_forma_prorrateo(
    fecha_d: date,
    prefijo: str,
    *,
    bodega_id: int,
    tipos_doc: Optional[tuple[int, ...]] = None,
) -> Dict[str, Any]:
    pagos_qs = (
        DocumentoPago.objects.filter(
            q_cuadre_pos_fecha_y_documento(
                fecha_d,
                prefijo_caja=prefijo,
                bodega_id=bodega_id,
                field_prefix="documento__",
                solo_notas_pagadas=False,
                incluir_notas_por_fv_origen=False,
                tipos_doc=tipos_doc,
            ),
            documento__anulado=False,
            es_domicilio=False,
        )
        .filter(
            Q(
                documento__tipo_de_documento__clase_documento=(
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA
                )
            )
            | Q(
                documento__tipo_de_documento__clase_documento=(
                    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA
                )
            )
        )
        .select_related("documento", "forma_pago")
        .prefetch_related(
            "documento__documentos_items",
        )
        .distinct()
    )

    pagos_por_doc: Dict[int, List[DocumentoPago]] = defaultdict(list)
    for p in pagos_qs:
        pagos_por_doc[p.documento_id].append(p)

    buckets: Dict[int, Dict[str, Any]] = {}

    def _b(fid: int, desc: str):
        if fid not in buckets:
            buckets[fid] = {
                "forma_pago_id": fid,
                "forma_pago_descripcion": desc,
                "ventas": Decimal("0"),
                "base_iva": Decimal("0"),
                "iva": Decimal("0"),
                "base_impo": Decimal("0"),
                "impo_consumo": Decimal("0"),
                "propina": Decimal("0"),
            }
        return buckets[fid]

    for _doc_id, plist in pagos_por_doc.items():
        doc = plist[0].documento
        total_p = sum(Decimal(x.valor_pago or 0) for x in plist)
        if total_p <= 0:
            continue
        base_iva, base_inc = _bases_desde_items(doc)
        iva_doc = Decimal(doc.tot_valor_iva or 0)
        inc_doc = Decimal(doc.tot_valor_inc or 0)
        for p in plist:
            fp = p.forma_pago
            fid = fp.pk if fp else 0
            desc = forma_desc(fp)
            b = _b(fid, desc)
            vp = Decimal(p.valor_pago or 0)
            ratio = vp / total_p
            b["ventas"] += vp
            b["base_iva"] += ratio * base_iva
            b["iva"] += ratio * iva_doc
            b["base_impo"] += ratio * base_inc
            b["impo_consumo"] += ratio * inc_doc
            b["propina"] += Decimal(p.valor_propina or 0)

    filas: List[Dict[str, Any]] = []
    tot = {
        "ventas": Decimal("0"),
        "base_iva": Decimal("0"),
        "iva": Decimal("0"),
        "base_impo": Decimal("0"),
        "impo_consumo": Decimal("0"),
        "propina": Decimal("0"),
    }
    for fid in sorted(
        buckets.keys(), key=lambda i: buckets[i]["forma_pago_descripcion"].lower()
    ):
        row = buckets[fid]
        ventas = row["ventas"]
        prop = row["propina"]
        sub_con_prop = ventas + prop
        filas.append(
            {
                **row,
                "ventas_fmt": formato_colombiano(ventas),
                "base_iva_fmt": formato_colombiano(row["base_iva"]),
                "iva_fmt": formato_colombiano(row["iva"]),
                "base_impo_fmt": formato_colombiano(row["base_impo"]),
                "impo_consumo_fmt": formato_colombiano(row["impo_consumo"]),
                "propina_fmt": formato_colombiano(prop),
                "subtotal_con_propina": sub_con_prop,
                "subtotal_con_propina_fmt": formato_colombiano(sub_con_prop),
                "tiene_propina": prop != 0,
            }
        )
        tot["ventas"] += ventas
        tot["base_iva"] += row["base_iva"]
        tot["iva"] += row["iva"]
        tot["base_impo"] += row["base_impo"]
        tot["impo_consumo"] += row["impo_consumo"]
        tot["propina"] += prop

    tot_con_prop = tot["ventas"] + tot["propina"]
    return {
        "formas": filas,
        "fecha_semana_larga": fecha_semana_y_larga(fecha_d),
        "totales": {
            **tot,
            "ventas_fmt": formato_colombiano(tot["ventas"]),
            "base_iva_fmt": formato_colombiano(tot["base_iva"]),
            "iva_fmt": formato_colombiano(tot["iva"]),
            "base_impo_fmt": formato_colombiano(tot["base_impo"]),
            "impo_consumo_fmt": formato_colombiano(tot["impo_consumo"]),
            "propina_fmt": formato_colombiano(tot["propina"]),
            "total_con_propina": tot_con_prop,
            "total_con_propina_fmt": formato_colombiano(tot_con_prop),
        },
    }


def _ventas_forma_pago_desde_cuadre(
    cuadre: Dict[str, Any],
    fecha_d: date,
    prefijo: str,
    *,
    bodega_id: int,
    tipos_doc: Optional[tuple[int, ...]] = None,
) -> Dict[str, Any]:
    """
    Sección «por forma de pago»: mismos importes que el cuadre de caja (FV/ND/NC/recibos).

    Neto y propina por forma son los del cuadre. Las bases e impuestos (IVA/INC) se
    prorratean sobre pagos FV/ND (referencia fiscal).
    """
    pr = _ventas_por_forma_prorrateo(
        fecha_d,
        prefijo,
        bodega_id=bodega_id,
        tipos_doc=tipos_doc,
    )
    pr_map: Dict[int, Dict[str, Any]] = {r["forma_pago_id"]: r for r in pr["formas"]}
    filas_cuadre = cuadre.get("formas_cuadre") or []

    formas_out: List[Dict[str, Any]] = []
    tot = {
        "ventas": Decimal("0"),
        "base_iva": Decimal("0"),
        "iva": Decimal("0"),
        "base_impo": Decimal("0"),
        "impo_consumo": Decimal("0"),
        "propina": Decimal("0"),
    }

    for row in filas_cuadre:
        fid = int(row.get("forma_pago_id") or 0)
        tax = pr_map.get(fid, {})
        neto = Decimal(str(row.get("total_forma") or 0))
        fac = Decimal(str(row.get("facturacion") or 0))
        nc = Decimal(str(row.get("notas_credito") or 0))
        ri = Decimal(str(row.get("recibos_ingreso") or 0))
        re = Decimal(str(row.get("recibos_egreso") or 0))
        prop = Decimal(str(row.get("propina") or 0))
        biva = Decimal(str(tax.get("base_iva") or 0))
        iva_v = Decimal(str(tax.get("iva") or 0))
        bimpo = Decimal(str(tax.get("base_impo") or 0))
        impo = Decimal(str(tax.get("impo_consumo") or 0))

        cm = int(row.get("cantidad_movimientos") or 0)
        tiene_algo = cm != 0 or any(
            (
                neto,
                fac,
                nc,
                ri,
                re,
                prop,
                biva,
                iva_v,
                bimpo,
                impo,
            )
        )
        if not tiene_algo:
            continue

        sub_cp = neto + prop
        formas_out.append(
            {
                "forma_pago_id": fid,
                "forma_pago_descripcion": row.get("forma_pago_descripcion") or "—",
                "ventas": neto,
                "ventas_fmt": row.get("total_forma_fmt") or formato_colombiano(neto),
                "facturacion": fac,
                "facturacion_fmt": row.get("facturacion_fmt")
                or formato_colombiano(fac),
                "notas_credito": nc,
                "notas_credito_fmt": row.get("notas_credito_fmt")
                or formato_colombiano(nc),
                "recibos_ingreso": ri,
                "recibos_ingreso_fmt": row.get("recibos_ingreso_fmt")
                or formato_colombiano(ri),
                "recibos_egreso": re,
                "recibos_egreso_fmt": row.get("recibos_egreso_fmt")
                or formato_colombiano(re),
                "base_iva": biva,
                "base_iva_fmt": formato_colombiano(biva),
                "iva": iva_v,
                "iva_fmt": formato_colombiano(iva_v),
                "base_impo": bimpo,
                "base_impo_fmt": formato_colombiano(bimpo),
                "impo_consumo": impo,
                "impo_consumo_fmt": formato_colombiano(impo),
                "propina": prop,
                "propina_fmt": formato_colombiano(prop),
                "subtotal_con_propina": sub_cp,
                "subtotal_con_propina_fmt": formato_colombiano(sub_cp),
                "tiene_propina": prop != 0,
            }
        )
        tot["ventas"] += neto
        tot["base_iva"] += biva
        tot["iva"] += iva_v
        tot["base_impo"] += bimpo
        tot["impo_consumo"] += impo
        tot["propina"] += prop

    tot_cp = tot["ventas"] + tot["propina"]
    return {
        "formas": formas_out,
        "fecha_semana_larga": fecha_semana_y_larga(fecha_d),
        "totales": {
            **tot,
            "ventas_fmt": formato_colombiano(tot["ventas"]),
            "base_iva_fmt": formato_colombiano(tot["base_iva"]),
            "iva_fmt": formato_colombiano(tot["iva"]),
            "base_impo_fmt": formato_colombiano(tot["base_impo"]),
            "impo_consumo_fmt": formato_colombiano(tot["impo_consumo"]),
            "propina_fmt": formato_colombiano(tot["propina"]),
            "total_con_propina": tot_cp,
            "total_con_propina_fmt": formato_colombiano(tot_cp),
        },
    }


def _usuario_txt(u) -> str:
    if not u:
        return "—"
    gfn = getattr(u, "get_full_name", None)
    if callable(gfn):
        name = gfn()
        if name and str(name).strip():
            return str(name).strip()
    return (
        getattr(u, "username_sin_prefijo", None) or getattr(u, "username", None) or "—"
    )


def construir_tirilla_cierre_dia(
    *,
    fecha_d: date,
    bodega: Bodega,
    control: PosControlDiario,
    usuario_impresion,
    cerrado_por_txt: Optional[str],
    tipos_doc: Optional[tuple[int, ...]] = None,
) -> Dict[str, Any]:
    prefijo = (bodega.prefijo or "").strip()
    qs_all = _qs_base_dia(fecha_d, prefijo, bodega.pk, tipos_doc=tipos_doc)

    cuadre = construir_cuadre_caja_payload(
        CuadreCajaContextoOperativo(
            fecha=fecha_d,
            bodega=bodega,
            control=control,
            tipos_doc=tipos_doc,
        )
    )

    # Sin prefijo tipo «Facturas …» / «Nota Cred …»: la etiqueta de la tirilla ya lo dice;
    # aquí solo código de tipo + rango (p. ej. «FE: FE-40 al FE-45»).
    rango_fv = _rango_documentos_txt(
        qs_all,
        TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        prefijo,
        "FV",
        etiqueta_linea=None,
    )
    rango_nc = _rango_documentos_txt(
        qs_all.filter(
            tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
        ),
        TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        prefijo,
        "NC",
        etiqueta_linea=None,
    )

    resumen_fac = _resumen_facturacion_bloque(fecha_d, prefijo, qs_all)
    rec_ing, tot_ing = _recibos_lista(bodega, fecha_d, True)
    rec_egr, tot_egr = _recibos_lista(bodega, fecha_d, False)
    ventas_fp = _ventas_forma_pago_desde_cuadre(
        cuadre,
        fecha_d,
        prefijo,
        bodega_id=bodega.pk,
        tipos_doc=tipos_doc,
    )

    cerrado_por = (cerrado_por_txt or "").strip() or _usuario_txt(control.usuario_cerro)
    conteo_efectivo = _bloque_conteo_efectivo_cierre(control, cuadre)

    return {
        "fecha": fecha_d.isoformat(),
        "jornada_fiscal_corta": fecha_d.strftime("%d/%m/%Y"),
        "jornada_fiscal_larga": fecha_larga_es(fecha_d),
        "jornada_fiscal_titulo": fecha_larga_es_titulo(fecha_d),
        "rango_facturas_txt": rango_fv,
        "rango_notas_credito_txt": rango_nc,
        "cuadre": cuadre,
        "resumen_facturacion": resumen_fac,
        "recibos_ingreso": rec_ing,
        "recibos_ingreso_total": tot_ing,
        "recibos_ingreso_total_fmt": formato_colombiano(tot_ing),
        "recibos_egreso": rec_egr,
        "recibos_egreso_total": tot_egr,
        "recibos_egreso_total_fmt": formato_colombiano(tot_egr),
        "ventas_por_forma_pago": ventas_fp,
        "cerrado_por": cerrado_por,
        "control_diario_id": control.id,
        "fecha_hora_cierre": (
            control.fecha_hora_cerrado.isoformat()
            if control.fecha_hora_cerrado
            else None
        ),
        "usuario_impresion": _usuario_txt(usuario_impresion),
        "conteo_efectivo": conteo_efectivo,
    }


def _bloque_conteo_efectivo_cierre(
    control: PosControlDiario,
    cuadre: Dict[str, Any],
) -> Dict[str, Any]:
    esperado = Decimal(str((cuadre.get("totales_cuadre") or {}).get("base_final") or 0))
    contado = (
        Decimal(str(control.efectivo_contado))
        if control.efectivo_contado is not None
        else None
    )
    diferencia = contado - esperado if contado is not None else None
    filas = []
    for item in control.conteo_denominaciones or []:
        if not isinstance(item, dict):
            continue
        valor = Decimal(str(item.get("valor") or 0))
        cantidad = int(item.get("cantidad") or 0)
        subtotal = Decimal(str(item.get("subtotal") or (valor * cantidad)))
        filas.append(
            {
                "valor": valor,
                "cantidad": cantidad,
                "subtotal": subtotal,
                "subtotal_fmt": formato_colombiano(subtotal),
                "label": (item.get("label") or "").strip() or formato_colombiano(valor),
            }
        )
    return {
        "denominaciones": filas,
        "efectivo_contado": contado,
        "efectivo_contado_fmt": (
            formato_colombiano(contado) if contado is not None else None
        ),
        "efectivo_esperado": esperado,
        "efectivo_esperado_fmt": formato_colombiano(esperado),
        "diferencia": diferencia,
        "diferencia_fmt": (
            formato_colombiano(diferencia) if diferencia is not None else None
        ),
        "base_inicial": Decimal(str(cuadre.get("base_inicial") or 0)),
        "base_inicial_fmt": cuadre.get("base_inicial_fmt") or formato_colombiano(0),
    }
