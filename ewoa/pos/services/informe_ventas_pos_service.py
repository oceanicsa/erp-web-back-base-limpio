"""Informe de ventas POS: mismas ideas que precuenta (JSON para el front, PDF tirilla
opcional).

Incluye todos los tipos de documento cuya **clase** sea de venta (factura de venta,
nota crédito venta, nota débito venta), según ``TipoDocumento.clase_documento``.
Solo documentos cerrados, no anulados, en rango de fechas y bodega. No se expone filtro
por código de tipo ni por prefijo en la API.

- Agrupación: producto, grupo (familia), forma de pago.
- En **forma de pago**, los documentos de cada bloque se ordenan por **clase de documento**
  en el mismo criterio que el procedimiento de ventas: factura de venta, luego nota
  crédito venta, luego nota débito venta (valores 1, 2, 3 en ``TipoDocumento``);
  a igual clase, por fecha y número de documento.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Union

from django.db.models import (
    DecimalField,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from weasyprint import HTML

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    DocumentoPago,
    EstadoEdicionChoices,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.utils.documento_fmt import numero_documento_prefijo_guion
from ewoa.pos.utils.fecha_operativa import (
    fecha_operativa_de_documento,
    q_fecha_operativa_documento_rango,
)
from ewoa.pos.utils.informe_tipos_documento import tipos_doc_desde_peticion
from ewoa.utils.formatters import formato_colombiano

ESTADO_EDICION_CERRADA = EstadoEdicionChoices.EDICION_CERRADA

INFORME_POR_PRODUCTO = "producto"
INFORME_POR_GRUPO = "grupo"
INFORME_POR_FORMA_PAGO = "forma_pago"

# Productos sin ``grupo`` asignado (H-007).
ETIQUETA_SIN_GRUPO = "Sin grupo"

INFORMES_POR_VALIDOS = {
    INFORME_POR_PRODUCTO,
    INFORME_POR_GRUPO,
    INFORME_POR_FORMA_PAGO,
}

TITULOS_INFORME = {
    INFORME_POR_PRODUCTO: "Facturación por producto",
    INFORME_POR_GRUPO: "Facturación por grupo",
    INFORME_POR_FORMA_PAGO: "Resumen de ventas por forma de pago",
}


def agrupacion_en_respuesta(informe_por: str) -> str:
    """
    Valor de ``agrupacion`` en JSON según especificación (guión en forma-pago).
    """
    if informe_por == INFORME_POR_FORMA_PAGO:
        return "forma-pago-tipo-doc"
    return informe_por


def agrupacion_legible(informe_por: str) -> str:
    """
    Texto de agrupación para PDF y lectura humana (no la clave API).
    """
    return {
        INFORME_POR_PRODUCTO: "Productos",
        INFORME_POR_GRUPO: "Grupos",
        INFORME_POR_FORMA_PAGO: "Forma de pago y tipo de documento",
    }.get(informe_por, informe_por)


def normalizar_informe_por(raw: Any) -> str:
    s = str(raw or INFORME_POR_PRODUCTO).strip().lower().replace("-", "_")
    if s == "forma_pago_tipo_doc":
        return INFORME_POR_FORMA_PAGO
    if s in INFORMES_POR_VALIDOS:
        return s
    return INFORME_POR_PRODUCTO


@dataclass
class InformeVentasPosParams:
    fecha_desde: date
    fecha_hasta: date
    informe_por: str
    sin_iva: bool = False
    grupo_id_desde: Optional[int] = None
    grupo_id_hasta: Optional[int] = None
    bodega_id: Optional[int] = None
    tipos_doc: Optional[tuple[int, ...]] = None


class InformeVentasPosService:
    """
    Construye el JSON del informe y opcionalmente el PDF de tirilla.
    """

    @classmethod
    def generar(cls, user: Any, params: InformeVentasPosParams) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "read")
        cls._validar_params(params)
        payload = cls._build_payload(user, params)
        return {
            "message": "Informe de ventas generado exitosamente",
            "data": payload,
        }

    @classmethod
    def generar_pdf_tirilla(
        cls, user: Any, params: InformeVentasPosParams
    ) -> FileResponse:
        DocumentoService.validate_permissions(user, "read")
        cls._validar_params(params)
        payload = cls._build_payload(user, params)
        dummy_request = type("R", (), {"user": user})()
        context = cls._contexto_pdf_precuenta_style(dummy_request, payload)
        html_string = render_to_string(
            "pdf_templates/informe_ventas_pos_80mm.html", context
        )
        pdf_bytes = HTML(string=html_string).write_pdf()
        fname = f"informe_ventas_{params.fecha_desde:%Y%m%d}_{params.fecha_hasta:%Y%m%d}.pdf"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{fname}"'
        return response

    @classmethod
    def _contexto_pdf_precuenta_style(
        cls, request: Any, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Contexto ajustado a ``precuenta_pos_80mm.html`` (tipografía, anchos, alto
        @page).
        """
        ancho_impresora_pos_mm = ConfiguracionGeneral.pos_ancho_impresora_mm()
        ancho_impresion_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        precuenta_tipografia = DocumentoImpresionService._tipografia_tirilla_pos(
            ancho_impresion_util_mm
        )

        cab = payload["cabecera"]
        registros = payload["registros"]
        if cab["informe_por"] == INFORME_POR_FORMA_PAGO:
            items_count = (
                sum(len(b.get("documentos") or []) for b in registros)
                + max(1, len(registros)) * 2
            )
        else:
            # Dos renglones por ítem (código/descr. + cant × precio) en producto/grupo.
            items_count = max(1, len(registros) * 2)

        impuestos_count = len(payload.get("tributario") or [])
        alto_tirilla_pos_mm = DocumentoImpresionService._calcular_alto_tirilla_pos_mm(
            items_count=items_count,
            impuestos_count=impuestos_count,
            retenciones_count=0,
            tiene_descuento=False,
        )
        alto_tirilla_pos_mm = (
            alto_tirilla_pos_mm + 30 + (4 if cab.get("sin_iva") else 0)
        )

        empresa = DocumentoImpresionService.get_datos_empresa(request)
        logo_base64 = DocumentoImpresionService.get_logo(request)

        return {
            "payload": payload,
            "empresa": empresa,
            "logo_base64": logo_base64,
            "ancho_impresora_pos_mm": ancho_impresora_pos_mm,
            "ancho_impresion_util_mm": ancho_impresion_util_mm,
            "precuenta_tipografia": precuenta_tipografia,
            "alto_tirilla_pos_mm": alto_tirilla_pos_mm,
        }

    @staticmethod
    def _validar_params(params: InformeVentasPosParams) -> None:
        if params.fecha_hasta < params.fecha_desde:
            raise ValueError(_("La fecha Desde no puede ser mayor que Hasta"))
        if params.informe_por not in INFORMES_POR_VALIDOS:
            raise ValueError(
                f"informe_por debe ser uno de: {', '.join(sorted(INFORMES_POR_VALIDOS))}"
            )
        if params.bodega_id is None:
            raise ValueError(_("Debe indicar bodega"))

    @classmethod
    def _build_payload(
        cls, user: Any, params: InformeVentasPosParams
    ) -> Dict[str, Any]:
        items_base = cls._items_filtrados(params)

        dummy_request = type("R", (), {"user": user})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy_request)
        razon = empresa.get("razon_social") or ""
        nit = empresa.get("nit") or ""

        bodega_desc = cls._bodega_cabecera_desde_items(items_base, params.bodega_id)

        doc_ids = items_base.values_list("documento_id", flat=True).distinct()
        tipos_doc_cabecera = cls._tipos_documento_cabecera(doc_ids)

        cabecera = {
            "empresa": razon,
            "nit": nit,
            "nit_etiqueta": empresa.get("nit_etiqueta") or "NIT",
            "bodega": bodega_desc,
            "bodega_id": params.bodega_id,
            # Códigos de tipo de documento presentes en el conjunto (no es prefijo DIAN).
            "tipos_documento": tipos_doc_cabecera,
            # Compatibilidad: mismo valor que ``tipos_documento`` (nombre histórico incorrecto).
            "prefijo_documento": tipos_doc_cabecera,
            "prefijo_bodega": tipos_doc_cabecera,
            "periodo_desde": params.fecha_desde.isoformat(),
            "periodo_hasta": params.fecha_hasta.isoformat(),
            "fecha_inicial": params.fecha_desde.isoformat(),
            "fecha_final": params.fecha_hasta.isoformat(),
            "periodo_fmt": (
                f"{params.fecha_desde:%d/%m/%Y} a {params.fecha_hasta:%d/%m/%Y}"
            ),
            "periodo_fmt_corto": (
                f"Desde: {params.fecha_desde:%d/%m/%Y} Hasta: "
                f"{params.fecha_hasta:%d/%m/%Y}"
            ),
            "informe_por": params.informe_por,
            "agrupacion": agrupacion_en_respuesta(params.informe_por),
            "agrupacion_legible": agrupacion_legible(params.informe_por),
            "titulo": TITULOS_INFORME.get(params.informe_por, "Informe de venta"),
            "sin_iva": params.sin_iva,
        }

        bolsas_agg = Documento.objects.filter(id__in=doc_ids).aggregate(
            cantidad=Coalesce(Sum("cantidad_de_bolsas"), 0),
            total=Coalesce(Sum("valor_total_bolsas"), Decimal("0")),
        )

        if params.informe_por == INFORME_POR_FORMA_PAGO:
            doc_ids_fp = cls._doc_ids_sin_lineas_fuera_de_bodega(
                doc_ids, params.bodega_id
            )
            registros, tot_cant, tot_val = cls._agrupar_forma_pago(doc_ids_fp, params)
        else:
            registros, tot_cant, tot_val = cls._agrupar_items(
                items_base, params.informe_por, params.sin_iva
            )

        if params.informe_por == INFORME_POR_FORMA_PAGO:
            texto_resumen = f"TOTAL {formato_colombiano(tot_val)}"
        else:
            texto_resumen = (
                f"{formato_colombiano(tot_cant, decimales=0)} Unidades por "
                f"{formato_colombiano(tot_val)}"
            )
        totales = {
            "total_cantidad": float(tot_cant),
            "total_cantidad_fmt": formato_colombiano(tot_cant, decimales=0),
            "total_valor": float(tot_val),
            "total_valor_fmt": formato_colombiano(tot_val),
            "texto_resumen": texto_resumen,
        }

        tributario = cls._resumen_tributario(items_base)

        return {
            "cabecera": cabecera,
            "registros": registros,
            "totales": totales,
            "tributario": tributario,
            "bolsas": {
                "cantidad": int(bolsas_agg["cantidad"] or 0),
                "total_inc": float(bolsas_agg["total"] or 0),
                "total_inc_fmt": formato_colombiano(
                    Decimal(str(bolsas_agg["total"] or 0)), decimales=0
                ),
            },
        }

    @staticmethod
    def _bodega_cabecera_desde_items(items_qs, bodega_id: Optional[int]) -> str:
        """
        Nombre de bodega: por id de filtro si viene; si no, primer ítem.
        """
        if bodega_id is not None:
            from ewoa.inventory.models.bodega import Bodega

            desc = (
                Bodega.objects.filter(pk=bodega_id)
                .values_list("descripcion", flat=True)
                .first()
            )
            if desc:
                return str(desc)
        first = (
            items_qs.select_related("bodega_destino", "bodega")
            .only(
                "id",
                "bodega_destino_id",
                "bodega_id",
                "bodega_destino__descripcion",
                "bodega__descripcion",
            )
            .first()
        )
        if not first:
            return "-"
        if first.bodega_destino_id and getattr(first, "bodega_destino", None):
            return first.bodega_destino.descripcion
        if first.bodega_id and getattr(first, "bodega", None):
            return first.bodega.descripcion
        return "-"

    @staticmethod
    def _doc_ids_sin_lineas_fuera_de_bodega(doc_ids, bodega_id: Optional[int]):
        """
        Para informe por forma de pago: excluye documentos con al menos una línea en
        otra bodega, para no sumar ``DocumentoPago.valor_pago`` (nivel documento) cuando
        solo parte del documento corresponde a la bodega filtrada.
        """
        if bodega_id is None:
            return doc_ids
        return (
            Documento.objects.filter(id__in=doc_ids)
            .annotate(
                _linea_fuera_bodega=Exists(
                    DocumentoItem.objects.filter(documento_id=OuterRef("pk")).exclude(
                        bodega_id=bodega_id
                    )
                )
            )
            .filter(_linea_fuera_bodega=False)
            .values_list("id", flat=True)
        )

    @staticmethod
    def _tipos_documento_cabecera(doc_ids) -> str:
        """
        Códigos distintos de tipo de documento en el conjunto del informe.
        """
        if hasattr(doc_ids, "exists"):
            if not doc_ids.exists():
                return "."
            id_filter = doc_ids
        else:
            id_filter = list(doc_ids) if doc_ids is not None else []
            if not id_filter:
                return "."
        raw = (
            Documento.objects.filter(id__in=id_filter)
            .values_list("tipo_de_documento__codigo", flat=True)
            .distinct()
        )
        seen: List[str] = []
        for p in raw:
            s = (p or "").strip()
            if s and s not in seen:
                seen.append(s)
        if not seen:
            return "."
        seen.sort()
        return ", ".join(seen) if len(seen) > 1 else seen[0]

    @classmethod
    def _items_filtrados(cls, params: InformeVentasPosParams):
        filtro = Q(
            documento__estado_edicion=ESTADO_EDICION_CERRADA,
            documento__anulado=False,
            documento__tipo_de_documento__clase_documento__in=(
                TipoDocumentoConstants.get_clases_venta()
            ),
        )
        filtro &= q_fecha_operativa_documento_rango(
            params.fecha_desde,
            params.fecha_hasta,
            field_prefix="documento__",
        )
        filtro &= Q(bodega_id=params.bodega_id)

        if params.grupo_id_desde is not None:
            filtro &= Q(producto__grupo_id__gte=params.grupo_id_desde)
        if params.grupo_id_hasta is not None:
            filtro &= Q(producto__grupo_id__lte=params.grupo_id_hasta)

        if params.tipos_doc:
            filtro &= ~Q(
                documento__tipo_de_documento__clase_documento=(
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA
                )
            ) | Q(documento__tipo_de_documento_id__in=params.tipos_doc)

        return DocumentoItem.objects.filter(filtro).select_related(
            "documento__tipo_de_documento",
            "producto__grupo",
        )

    @classmethod
    def _campo_total(cls, sin_iva: bool) -> str:
        return "tot_valor_total" if sin_iva else "tot_gran_total"

    @classmethod
    def _agrupar_items(cls, items_qs, informe_por: str, sin_iva: bool):
        campo_total = cls._campo_total(sin_iva)
        # Pre-anotar precio×cantidad para luego sumar el campo anotado
        items_qs = items_qs.annotate(
            _precio_x_cant=ExpressionWrapper(
                F("precio_unitario") * F("cantidad"),
                output_field=DecimalField(max_digits=24, decimal_places=6),
            )
        )
        base_aggr = {
            "cantidad": Coalesce(Sum("cantidad"), Decimal("0")),
            "descuento": Coalesce(Sum("tot_descuento"), Decimal("0")),
            "total": Coalesce(Sum(campo_total), Decimal("0")),
            "monto_precio": Coalesce(Sum("_precio_x_cant"), Decimal("0")),
        }

        if informe_por == INFORME_POR_PRODUCTO:
            rows = (
                items_qs.values(
                    "producto_id",
                    "producto__codigo",
                    "producto__descripcion",
                )
                .annotate(**base_aggr)
                .order_by("producto__descripcion")
            )
            clave = "producto"
        else:
            rows = (
                items_qs.values(
                    "producto__grupo_id",
                    "producto__grupo__descripcion",
                )
                .annotate(**base_aggr)
                .order_by("producto__grupo__descripcion")
            )
            clave = "grupo"

        registros: List[Dict[str, Any]] = []
        tot_cant = Decimal("0")
        tot_val = Decimal("0")
        for r in rows:
            cant = r["cantidad"] or Decimal("0")
            total = r["total"] or Decimal("0")
            monto_p = r["monto_precio"] or Decimal("0")
            desc = r["descuento"] or Decimal("0")
            precio_pond = (monto_p / cant) if cant else Decimal("0")
            tot_cant += cant
            tot_val += total

            if clave == "producto":
                etiqueta = f'{r.get("producto__codigo") or ""} {r.get("producto__descripcion") or ""}'.strip()
            else:
                desc_grupo = (r.get("producto__grupo__descripcion") or "").strip()
                etiqueta = desc_grupo if desc_grupo else ETIQUETA_SIN_GRUPO

            fila: Dict[str, Any] = {
                "clave": clave,
                "etiqueta": etiqueta,
                "codigo": r.get("producto__codigo"),
                "descripcion": r.get("producto__descripcion"),
                "cantidad": float(cant),
                "cantidad_fmt": formato_colombiano(cant, decimales=2),
                "precio_unitario": float(precio_pond),
                "precio_unitario_fmt": formato_colombiano(precio_pond),
                "descuento": float(desc),
                "descuento_fmt": formato_colombiano(desc),
                "total": float(total),
                "total_fmt": formato_colombiano(total),
                "detalle_registro_fmt": (
                    f"{formato_plano_num(cant)}   X  {formato_colombiano(precio_pond)}"
                ),
            }
            if clave == "grupo":
                fila["grupo_etiqueta"] = etiqueta
            registros.append(fila)

        return registros, tot_cant, tot_val

    @classmethod
    def _forma_pago_etiqueta(cls, forma) -> str:
        cod = (getattr(forma, "codigo_externo", None) or "").strip()
        desc = getattr(forma, "descripcion", "") or ""
        if cod:
            return f"{cod}-{desc}"[:120]
        return desc or str(forma.pk)

    @classmethod
    def _agrupar_forma_pago(cls, doc_ids, params: InformeVentasPosParams):
        """
        Agrupa pagos por forma; incluye cabecera si no hay filas en DocumentoPago.
        """
        if hasattr(doc_ids, "exists"):
            if not doc_ids.exists():
                return [], Decimal("0"), Decimal("0")
            ids_filter = doc_ids
        else:
            ids_filter = list(doc_ids)
            if not ids_filter:
                return [], Decimal("0"), Decimal("0")

        pagos_qs = (
            DocumentoPago.objects.filter(
                documento_id__in=ids_filter,
                es_domicilio=False,
            )
            .select_related(
                "forma_pago",
                "documento",
                "documento__tipo_de_documento",
            )
            .order_by(
                "forma_pago_id",
                "documento__tipo_de_documento__clase_documento",
                "documento__fecha",
                "documento__prefijo",
                "documento__numero_documento",
                "id",
            )
        )

        grupos: Dict[int, Dict[str, Any]] = {}
        tot_val = Decimal("0")

        pagos = list(pagos_qs)
        if pagos:
            for p in pagos:
                fp = p.forma_pago
                fid = fp.pk
                if fid not in grupos:
                    grupos[fid] = {
                        "forma_pago_id": fid,
                        "forma_pago_etiqueta": cls._forma_pago_etiqueta(fp),
                        "documentos": [],
                        "subtotal": Decimal("0"),
                    }
                valor = p.valor_pago or Decimal("0")
                doc = p.documento
                tipo = doc.tipo_de_documento.codigo if doc.tipo_de_documento else ""
                fecha = fecha_operativa_de_documento(doc) or doc.fecha
                pref_doc = (doc.prefijo or "").strip() or "."
                grupos[fid]["documentos"].append(
                    {
                        "tipo_documento": tipo,
                        "prefijo_documento": pref_doc,
                        "numero": doc.numero_documento,
                        "numero_fmt": str(doc.numero_documento),
                        "numero_documento_fmt": numero_documento_prefijo_guion(
                            pref_doc, doc.numero_documento
                        ),
                        "fecha": fecha.isoformat() if fecha else "",
                        "fecha_fmt": f"{fecha:%d/%m/%Y}" if fecha else "",
                        "valor": float(valor),
                        "valor_fmt": formato_colombiano(valor),
                    }
                )
                grupos[fid]["subtotal"] += valor
                tot_val += valor
        else:
            docs = (
                Documento.objects.filter(id__in=ids_filter)
                .select_related("forma_de_pago", "tipo_de_documento")
                .order_by(
                    "tipo_de_documento__clase_documento",
                    "fecha",
                    "prefijo",
                    "numero_documento",
                )
            )
            campo_total = cls._campo_total(params.sin_iva)
            item_f = Q(documento_id__in=ids_filter)
            if params.bodega_id is not None:
                item_f &= Q(bodega_id=params.bodega_id)
            totals_map = {
                row["documento_id"]: row["t"] or Decimal("0")
                for row in DocumentoItem.objects.filter(item_f)
                .values("documento_id")
                .annotate(t=Coalesce(Sum(campo_total), Decimal("0")))
            }
            for doc in docs:
                if not doc.forma_de_pago_id:
                    continue
                fp = doc.forma_de_pago
                fid = fp.pk
                if fid not in grupos:
                    grupos[fid] = {
                        "forma_pago_id": fid,
                        "forma_pago_etiqueta": cls._forma_pago_etiqueta(fp),
                        "documentos": [],
                        "subtotal": Decimal("0"),
                    }
                valor = totals_map.get(doc.pk, Decimal("0"))
                fecha = fecha_operativa_de_documento(doc) or doc.fecha
                tipo = doc.tipo_de_documento.codigo if doc.tipo_de_documento else ""
                pref_doc = (doc.prefijo or "").strip() or "."
                grupos[fid]["documentos"].append(
                    {
                        "tipo_documento": tipo,
                        "prefijo_documento": pref_doc,
                        "numero": doc.numero_documento,
                        "numero_fmt": str(doc.numero_documento),
                        "numero_documento_fmt": numero_documento_prefijo_guion(
                            pref_doc, doc.numero_documento
                        ),
                        "fecha": fecha.isoformat() if fecha else "",
                        "fecha_fmt": f"{fecha:%d/%m/%Y}" if fecha else "",
                        "valor": float(valor),
                        "valor_fmt": formato_colombiano(valor),
                    }
                )
                grupos[fid]["subtotal"] += valor
                tot_val += valor

        ordered_groups = sorted(grupos.values(), key=lambda x: x["forma_pago_etiqueta"])
        tot_cant = sum(
            (Decimal(len(g["documentos"])) for g in ordered_groups),
            Decimal("0"),
        )
        registros: List[Dict[str, Any]] = []
        for g in ordered_groups:
            sub = g["subtotal"]
            registros.append(
                {
                    "clave": "forma_pago",
                    "forma_pago_etiqueta": g["forma_pago_etiqueta"],
                    "documentos": g["documentos"],
                    "subtotal": float(sub),
                    "subtotal_fmt": formato_colombiano(sub),
                }
            )

        return registros, tot_cant, tot_val

    @classmethod
    def _resumen_tributario(cls, items_qs) -> List[Dict[str, Any]]:
        """Totales por tarifa IVA e ICO/INC (consumo), como en la especificación de
        tirilla.

        Se agrupa solo por **porcentaje** mostrado, no por ``impuesto_iva_id`` /
        ``impuesto_inc_id``, para no duplicar filas cuando varios registros DIAN
        comparten el mismo porcentaje. ``NULL`` y 0 en porcentaje se unifican en una
        sola fila al 0 %.
        """
        pct_field = DecimalField(max_digits=7, decimal_places=4)
        out: List[Dict[str, Any]] = []
        rows_iva = (
            items_qs.annotate(
                _iva_pct=Coalesce(
                    F("impuesto_iva_porcentaje"),
                    Value(Decimal("0")),
                    output_field=pct_field,
                )
            )
            .values("_iva_pct")
            .annotate(
                base=Coalesce(Sum("tot_base"), Decimal("0")),
                valor_tax=Coalesce(Sum("tot_valor_iva"), Decimal("0")),
            )
        )
        for r in rows_iva:
            pct = r["_iva_pct"] if r["_iva_pct"] is not None else Decimal("0")
            base = r["base"] or Decimal("0")
            val = r["valor_tax"] or Decimal("0")
            if base == 0 and val == 0:
                continue
            tarifa_txt = f"IVA {formato_plano_num(pct)} %"
            out.append(
                {
                    "tipo": "IVA",
                    "base": float(base),
                    "base_fmt": formato_colombiano(base),
                    "tarifa": tarifa_txt,
                    "porcentaje": float(pct),
                    "valor": float(val),
                    "valor_fmt": formato_colombiano(val),
                }
            )

        rows_inc = (
            items_qs.annotate(
                _inc_pct=Coalesce(
                    F("impuesto_inc_porcentaje"),
                    Value(Decimal("0")),
                    output_field=pct_field,
                )
            )
            .values("_inc_pct")
            .annotate(
                base=Coalesce(Sum("tot_base_inc"), Decimal("0")),
                valor_tax=Coalesce(Sum("tot_valor_inc"), Decimal("0")),
            )
        )
        for r in rows_inc:
            pct = r["_inc_pct"] if r["_inc_pct"] is not None else Decimal("0")
            base = r["base"] or Decimal("0")
            val = r["valor_tax"] or Decimal("0")
            if base == 0 and val == 0:
                continue
            tarifa_txt = f"ICO {formato_plano_num(pct)} %"
            out.append(
                {
                    "tipo": "ICO",
                    "base": float(base),
                    "base_fmt": formato_colombiano(base),
                    "tarifa": tarifa_txt,
                    "porcentaje": float(pct),
                    "valor": float(val),
                    "valor_fmt": formato_colombiano(val),
                }
            )

        def _sort_key(row: Dict[str, Any]):
            tipo_ord = 0 if row["tipo"] == "IVA" else 1
            return (tipo_ord, -row["porcentaje"])

        out.sort(key=_sort_key)
        return out


def formato_plano_num(d: Union[Decimal, float, int]) -> str:
    """
    Número sin separador de miles (estilo ticket).
    """
    dec = Decimal(str(d))
    if dec == dec.to_integral():
        return str(int(dec))
    return format(dec.normalize(), "f")


def build_params_from_dict(data: Dict[str, Any], qp=None) -> InformeVentasPosParams:
    from ewoa.utils.date_utils import safe_parse_date

    def _bool(v: Any) -> bool:
        if isinstance(v, bool):
            return v
        if v in (None, "", "0", 0):
            return False
        return str(v).strip().lower() in ("1", "true", "si", "sí", "yes")

    def _int_opt(key: str) -> Optional[int]:
        v = data.get(key)
        if v in (None, ""):
            return None
        return int(v)

    def _parse_bodega() -> Optional[int]:
        v = data.get("bodega")
        if v in (None, ""):
            v = data.get("bodega_id")
        if v in (None, ""):
            return None
        return int(v)

    if data.get("fecha_inicial") not in (None, ""):
        if data.get("fecha_final") in (None, ""):
            raise ValueError(_("El campo 'fecha_final' es obligatorio"))
        fd = safe_parse_date(data["fecha_inicial"])
        fh = safe_parse_date(data["fecha_final"])
    elif data.get("fecha_desde") not in (None, ""):
        if data.get("fecha_hasta") in (None, ""):
            raise ValueError(_("El campo 'fecha_hasta' es obligatorio"))
        fd = safe_parse_date(data["fecha_desde"])
        fh = safe_parse_date(data["fecha_hasta"])
    else:
        raise ValueError(
            "Debe enviar fecha_inicial y fecha_final, o fecha_desde y fecha_hasta"
        )

    bodega_id = _parse_bodega()

    informe_raw = (
        data.get("agrupacion")
        or data.get("informe_por")
        or data.get("agrupar_por")
        or "producto"
    )
    informe = normalizar_informe_por(informe_raw)

    if bodega_id is None:
        raise ValueError(_("El campo 'bodega' es obligatorio"))

    if "sin_iva" in data:
        sin_iva_raw = data["sin_iva"]
    else:
        sin_iva_raw = data.get("precios_sin_iva")

    tipos_doc = tipos_doc_desde_peticion(qp) if qp is not None else None

    return InformeVentasPosParams(
        fecha_desde=fd,
        fecha_hasta=fh,
        informe_por=informe,
        sin_iva=_bool(sin_iva_raw),
        grupo_id_desde=_int_opt("grupo_id_desde"),
        grupo_id_hasta=_int_opt("grupo_id_hasta"),
        bodega_id=bodega_id,
        tipos_doc=tipos_doc,
    )
