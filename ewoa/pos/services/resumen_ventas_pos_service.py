"""
Resumen de ventas POS (tirilla): facturación del día con IVA/INC y notas crédito.

Solo **factura de venta** y **nota crédito venta** (sin ND). Documentos cerrados,
no anulados, ítems de la **bodega** indicada y **fecha operativa**
(``fecha_cierre`` del turno; si falta, ``fecha`` del documento).

Uso reutilizable::

    payload = ResumenVentasPosService.obtener_resumen(user, fecha, bodega_id)
    payload = ResumenVentasPosService.obtener_resumen_desde_peticion(user, request)
    json_o_pdf = ResumenVentasPosService.respuesta_desde_peticion(user, request)

``fecha`` puede ser ``None`` → se usa :func:`ewoa.pos.utils.fecha_operativa.obtener_fecha_operativa_pos`.

El texto **estado del día** sale de configuración general
``pos_estado_dia_resumen`` (``valor_texto``); si no existe, **Cerrado**.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple, Union

from django.db.models import DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from weasyprint import HTML

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.utils.exporter_excel_pdf import convertir_mes_a_nombre
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoEdicionChoices,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.utils.fecha_operativa import (
    obtener_fecha_operativa_pos,
    q_fecha_operativa_documento,
)
from ewoa.pos.utils.informe_tipos_documento import (
    q_filtro_nc_origen_fv_informe,
    q_filtro_tipo_documento_fv_informe,
    tipos_doc_desde_peticion,
)
from ewoa.utils.formatters import formato_colombiano
from ewoa.utils.request_parsers import parse_bool_param

ESTADO_EDICION_CERRADA = EstadoEdicionChoices.EDICION_CERRADA

CLASES_RESUMEN = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
)

CONFIG_ESTADO_DIA_RESUMEN = "pos_estado_dia_resumen"

# Estimación de renglones fijos en ``resumen_ventas_pos.html`` (cabecera, bloques FV/NC,
# ventas netas, separadores) para ``_calcular_alto_tirilla_pos_mm``.
RESUMEN_PDF_LINEAS_FIJAS_ESTIMADAS = 28
# Margen vertical adicional (mm) bajo el cuerpo: totales legales / pie de tirilla.
RESUMEN_PDF_ALTO_EXTRA_MM = 35


def _formatear_decimal_colombiano(valor: Decimal) -> str:
    return formato_colombiano(valor)


def _formatear_porcentaje_tarifa(porcentaje: Decimal) -> str:
    d = Decimal(str(porcentaje))
    if d == d.to_integral():
        return str(int(d))
    return format(d.normalize(), "f")


def _formatear_texto_jornada_fiscal(fecha: date) -> str:
    """
    Ej.: «1 de Abril de 2026» usando nombres de mes centralizados.
    """
    mes = convertir_mes_a_nombre(fecha.month)
    return f"{fecha.day} de {mes} de {fecha.year}"


@dataclass(frozen=True)
class ResumenVentasPosParams:
    """
    Parámetros del resumen (un día y una bodega).
    """

    fecha: date
    bodega_id: int
    tipos_doc: Optional[tuple[int, ...]] = None


class ResumenVentasPosService:
    """
    Construye el JSON del resumen de ventas y el PDF de tirilla
    (``generar_pdf_tirilla``).
    """

    @classmethod
    def obtener_resumen(
        cls, user: Any, fecha: Optional[date], bodega_id: int
    ) -> Dict[str, Any]:
        """Devuelve el payload completo listo para imprimir o exponer por API.

        Args:
            user: usuario Django (permisos ``inventory.view_documento``).
            fecha: día del resumen; si es ``None``, fecha operativa POS.
            bodega_id: bodega de los ítems.
        """
        DocumentoService.validate_permissions(user, "read")
        fd = fecha if fecha is not None else obtener_fecha_operativa_pos()
        if bodega_id is None:
            raise ValueError(_("Debe indicar bodega"))
        params = ResumenVentasPosParams(fecha=fd, bodega_id=int(bodega_id))
        return cls._construir_payload(user, params)

    @classmethod
    def obtener_resumen_desde_peticion(cls, user: Any, request) -> Dict[str, Any]:
        """
        Misma respuesta que ``obtener_resumen``; parámetros solo en
        ``request.query_params`` (GET).
        """
        fecha, bodega_id = cls._parse_fecha_y_bodega_desde_request(request)
        tipos_doc = tipos_doc_desde_peticion(request.query_params)
        DocumentoService.validate_permissions(user, "read")
        fd = fecha if fecha is not None else obtener_fecha_operativa_pos()
        params = ResumenVentasPosParams(
            fecha=fd, bodega_id=int(bodega_id), tipos_doc=tipos_doc
        )
        return cls._construir_payload(user, params)

    @classmethod
    def respuesta_desde_peticion(
        cls, user: Any, request
    ) -> Union[Dict[str, Any], FileResponse]:
        """Resuelve ``imprimir`` (solo query), valida parámetros y devuelve JSON o PDF.

        La vista solo debe envolver el dict en ``Response`` o devolver el
        ``FileResponse``.
        """
        if cls._imprimir_desde_request(request):
            return cls.generar_pdf_tirilla(user, request)
        return cls.obtener_resumen_desde_peticion(user, request)

    @staticmethod
    def _imprimir_desde_request(request) -> bool:
        qp = getattr(request, "query_params", None) or {}
        return parse_bool_param(qp, "imprimir", default=False)

    @classmethod
    def generar_pdf_tirilla(cls, user: Any, request) -> FileResponse:
        out = cls.obtener_resumen_desde_peticion(user, request)
        payload = out["data"]
        dummy_request = type("R", (), {"user": user})()
        context = cls._contexto_pdf(dummy_request, payload)
        html_string = render_to_string("pdf_templates/resumen_ventas_pos.html", context)
        pdf_bytes = HTML(string=html_string).write_pdf()
        fecha_iso = payload["cabecera"]["fecha"]
        fname = f"resumen_ventas_{fecha_iso.replace('-', '')}.pdf"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{fname}"'
        return response

    @classmethod
    def _contexto_pdf(cls, request: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
        ancho_impresora_pos_mm = ConfiguracionGeneral.pos_ancho_impresora_mm()
        ancho_impresion_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        precuenta_tipografia = DocumentoImpresionService._tipografia_tirilla_pos(
            ancho_impresion_util_mm
        )

        fact = payload.get("facturacion") or {}
        iva_rows = len(fact.get("iva_por_tarifa") or [])
        inc_rows = len(fact.get("impuesto_consumo_por_tarifa") or [])
        items_count = RESUMEN_PDF_LINEAS_FIJAS_ESTIMADAS + iva_rows + inc_rows
        impuestos_count = iva_rows + inc_rows
        alto_tirilla_pos_mm = DocumentoImpresionService._calcular_alto_tirilla_pos_mm(
            items_count=items_count,
            impuestos_count=impuestos_count,
            retenciones_count=0,
            tiene_descuento=True,
        )
        alto_tirilla_pos_mm = alto_tirilla_pos_mm + RESUMEN_PDF_ALTO_EXTRA_MM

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
    def _parse_fecha_y_bodega_desde_request(request) -> Tuple[Optional[date], int]:
        from ewoa.utils.date_utils import safe_parse_date

        q = request.query_params
        v = q.get("bodega")
        if v in (None, "") and q.get("bodega_id") not in (None, ""):
            v = q.get("bodega_id")
        if v in (None, ""):
            raise ValueError(_("El campo 'bodega' es obligatorio"))
        try:
            bodega_id = int(v)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "El campo 'bodega' debe ser un identificador numérico válido"
            ) from exc

        raw_fecha = q.get("fecha")
        if raw_fecha in (None, ""):
            return None, bodega_id
        try:
            return safe_parse_date(str(raw_fecha)), bodega_id
        except ValueError as exc:
            raise ValueError(
                "El campo 'fecha' no tiene un formato de fecha válido"
            ) from exc

    @classmethod
    def _construir_payload(
        cls, user: Any, params: ResumenVentasPosParams
    ) -> Dict[str, Any]:
        dummy_request = type("R", (), {"user": user})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy_request)

        items_todos = cls._obtener_queryset_items_dia(params)
        items_fv = items_todos.filter(
            documento__tipo_de_documento__clase_documento=(
                TipoDocumentoConstants.CLASE_FACTURA_VENTA
            )
        ).filter(
            q_filtro_tipo_documento_fv_informe(
                params.tipos_doc, field_prefix="documento__"
            )
        )
        items_nc = items_todos.filter(
            documento__tipo_de_documento__clase_documento=(
                TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
            )
        ).filter(q_filtro_nc_origen_fv_informe(params.tipos_doc))

        doc_ids = items_todos.values_list("documento_id", flat=True).distinct()
        bolsas_agg = Documento.objects.filter(id__in=doc_ids).aggregate(
            cantidad=Coalesce(Sum("cantidad_de_bolsas"), 0),
            total=Coalesce(Sum("valor_total_bolsas"), Decimal("0")),
        )

        agg_fv = cls._agregar_totales_facturacion(items_fv)
        unidades_fv = agg_fv["unidades"]
        desc_fv = agg_fv["descuento"]
        neta_fv = agg_fv["total"]
        bruta_fv = neta_fv + desc_fv
        base_iva_fv = agg_fv["base_iva"]
        valor_iva_fv = agg_fv["valor_iva"]
        base_inc_fv = agg_fv["base_inc"]
        valor_inc_fv = agg_fv["valor_inc"]

        agg_nc = cls._agregar_totales_notas_credito(items_nc)
        total_nc = agg_nc["total"]
        base_nc = agg_nc["base_iva"]
        iva_nc = agg_nc["valor_iva"]
        base_inc_nc = agg_nc["base_inc"]
        valor_inc_nc = agg_nc["valor_inc"]

        iva_por_tarifa = cls._agrupar_filas_iva_por_tarifa(items_fv)
        inc_por_tarifa = cls._agrupar_filas_inc_por_tarifa(items_fv)

        total_ventas = neta_fv - total_nc
        base_iva_neta = base_iva_fv - base_nc
        iva_neta = valor_iva_fv - iva_nc
        base_inc_neta = base_inc_fv - base_inc_nc
        inc_neta = valor_inc_fv - valor_inc_nc

        bodega_desc = cls._obtener_descripcion_bodega(params.bodega_id)
        estado_dia = ConfiguracionGeneral.get_text(
            CONFIG_ESTADO_DIA_RESUMEN, default="Cerrado"
        )

        fecha = params.fecha
        cabecera = {
            "empresa": empresa.get("razon_social") or "",
            "nit": empresa.get("nit") or "",
            "nit_etiqueta": empresa.get("nit_etiqueta") or "NIT",
            "fecha": fecha.isoformat(),
            "fecha_fmt": f"{fecha:%d/%m/%Y}",
            "jornada_fiscal_fmt": _formatear_texto_jornada_fiscal(fecha),
            "bodega": bodega_desc,
            "bodega_id": params.bodega_id,
            "estado_dia": estado_dia,
        }

        bolsas = {
            "cantidad": int(bolsas_agg["cantidad"] or 0),
            "total_inc": float(bolsas_agg["total"] or 0),
            "total_inc_fmt": _formatear_decimal_colombiano(
                Decimal(str(bolsas_agg["total"] or 0))
            ),
        }

        return {
            "message": "Resumen de ventas generado exitosamente",
            "data": {
                "cabecera": cabecera,
                "facturacion": {
                    "unidades_vendidas": float(unidades_fv),
                    "unidades_vendidas_fmt": formato_colombiano(
                        unidades_fv, decimales=0
                    ),
                    "facturacion_bruta": float(bruta_fv),
                    "facturacion_bruta_fmt": _formatear_decimal_colombiano(bruta_fv),
                    "descuentos": float(desc_fv),
                    "descuentos_fmt": _formatear_decimal_colombiano(desc_fv),
                    "facturacion_neta": float(neta_fv),
                    "facturacion_neta_fmt": _formatear_decimal_colombiano(neta_fv),
                    "iva_por_tarifa": iva_por_tarifa,
                    "impuesto_consumo_por_tarifa": inc_por_tarifa,
                    "bolsas": bolsas,
                },
                "notas_credito": {
                    "total": float(total_nc),
                    "total_fmt": _formatear_decimal_colombiano(total_nc),
                    "notas_credito_gravadas": float(base_nc),
                    "notas_credito_gravadas_fmt": _formatear_decimal_colombiano(
                        base_nc
                    ),
                    "iva": float(iva_nc),
                    "iva_fmt": _formatear_decimal_colombiano(iva_nc),
                },
                "ventas_netas": {
                    "total": float(total_ventas),
                    "total_fmt": _formatear_decimal_colombiano(total_ventas),
                    "base_iva": float(base_iva_neta),
                    "base_iva_fmt": _formatear_decimal_colombiano(base_iva_neta),
                    "iva": float(iva_neta),
                    "iva_fmt": _formatear_decimal_colombiano(iva_neta),
                    "base_inc": float(base_inc_neta),
                    "base_inc_fmt": _formatear_decimal_colombiano(base_inc_neta),
                    "inc": float(inc_neta),
                    "inc_fmt": _formatear_decimal_colombiano(inc_neta),
                    "bolsas": bolsas,
                },
            },
        }

    @staticmethod
    def _obtener_descripcion_bodega(bodega_id: int) -> str:

        d = (
            Bodega.objects.filter(pk=bodega_id)
            .values_list("descripcion", flat=True)
            .first()
        )
        return str(d) if d else "-"

    @classmethod
    def _obtener_queryset_items_dia(cls, params: ResumenVentasPosParams):
        return DocumentoItem.objects.filter(
            q_fecha_operativa_documento(params.fecha, field_prefix="documento__"),
            documento__estado_edicion=ESTADO_EDICION_CERRADA,
            documento__anulado=False,
            documento__tipo_de_documento__clase_documento__in=CLASES_RESUMEN,
            bodega_id=params.bodega_id,
        ).select_related("documento__tipo_de_documento")

    @staticmethod
    def _coerce_decimal_dict(values: Dict[str, Any]) -> Dict[str, Decimal]:
        return {k: (v if v is not None else Decimal("0")) for k, v in values.items()}

    @classmethod
    def _agregar_totales_facturacion(cls, items_qs) -> Dict[str, Decimal]:
        agg = items_qs.aggregate(
            unidades=Coalesce(Sum("cantidad"), Decimal("0")),
            descuento=Coalesce(Sum("tot_descuento"), Decimal("0")),
            total=Coalesce(Sum("tot_gran_total"), Decimal("0")),
            base_iva=Coalesce(Sum("tot_base"), Decimal("0")),
            valor_iva=Coalesce(Sum("tot_valor_iva"), Decimal("0")),
            base_inc=Coalesce(Sum("tot_base_inc"), Decimal("0")),
            valor_inc=Coalesce(Sum("tot_valor_inc"), Decimal("0")),
        )
        return cls._coerce_decimal_dict(agg)

    @classmethod
    def _agregar_totales_notas_credito(cls, items_qs) -> Dict[str, Decimal]:
        agg = items_qs.aggregate(
            total=Coalesce(Sum("tot_gran_total"), Decimal("0")),
            base_iva=Coalesce(Sum("tot_base"), Decimal("0")),
            valor_iva=Coalesce(Sum("tot_valor_iva"), Decimal("0")),
            base_inc=Coalesce(Sum("tot_base_inc"), Decimal("0")),
            valor_inc=Coalesce(Sum("tot_valor_inc"), Decimal("0")),
        )
        return cls._coerce_decimal_dict(agg)

    @staticmethod
    def _agrupar_filas_iva_por_tarifa(items_qs) -> List[Dict[str, Any]]:
        """
        Una fila por tarifa: ``porcentaje``, ``base``, ``iva`` (y *_fmt).
        """
        pct_field = DecimalField(max_digits=7, decimal_places=4)
        rows = (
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
                iva=Coalesce(Sum("tot_valor_iva"), Decimal("0")),
            )
        )
        out: List[Dict[str, Any]] = []
        for r in rows:
            pct = r["_iva_pct"] if r["_iva_pct"] is not None else Decimal("0")
            base = r["base"] or Decimal("0")
            iva = r["iva"] or Decimal("0")
            if base == 0 and iva == 0:
                continue
            p = float(pct)
            out.append(
                {
                    "porcentaje": p,
                    "porcentaje_fmt": _formatear_porcentaje_tarifa(pct),
                    "base": float(base),
                    "base_fmt": _formatear_decimal_colombiano(base),
                    "iva": float(iva),
                    "iva_fmt": _formatear_decimal_colombiano(iva),
                }
            )
        out.sort(key=lambda x: (-x["porcentaje"],))
        return out

    @staticmethod
    def _agrupar_filas_inc_por_tarifa(items_qs) -> List[Dict[str, Any]]:
        pct_field = DecimalField(max_digits=7, decimal_places=4)
        rows = (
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
                inc=Coalesce(Sum("tot_valor_inc"), Decimal("0")),
            )
        )
        out: List[Dict[str, Any]] = []
        for r in rows:
            pct = r["_inc_pct"] if r["_inc_pct"] is not None else Decimal("0")
            base = r["base"] or Decimal("0")
            inc = r["inc"] or Decimal("0")
            if base == 0 and inc == 0:
                continue
            p = float(pct)
            out.append(
                {
                    "porcentaje": p,
                    "porcentaje_fmt": _formatear_porcentaje_tarifa(pct),
                    "base": float(base),
                    "base_fmt": _formatear_decimal_colombiano(base),
                    "inc": float(inc),
                    "inc_fmt": _formatear_decimal_colombiano(inc),
                }
            )
        out.sort(key=lambda x: (-x["porcentaje"],))
        return out
