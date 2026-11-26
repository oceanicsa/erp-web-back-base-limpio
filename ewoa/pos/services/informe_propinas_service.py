"""
Informe de propinas POS (tirilla) en modos detallado/totalizado y opcional por vendedor.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from math import ceil
from typing import Any, Dict, List, Optional

from django.db.models import Q
from django.http import FileResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import DocumentoPago
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_informe_propinas import InformePropinasValidationError
from ewoa.pos.utils.documento_fmt import numero_documento_prefijo_guion
from ewoa.pos.utils.fecha_operativa import (
    fecha_operativa_de_documento,
    q_fecha_operativa_documento_rango,
)
from ewoa.pos.utils.informe_tipos_documento import tipos_doc_desde_peticion
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.formatters import formato_colombiano
from ewoa.utils.request_parsers import parse_bool_param

MODO_DETALLADO = "detallado"
MODO_TOTALIZADO = "totalizado"


@dataclass(frozen=True)
class InformePropinasParams:
    fecha_inicial: date
    fecha_final: date
    bodega_id: int
    modo: str
    por_vendedor: bool
    tipos_doc: Optional[tuple[int, ...]] = None


@dataclass
class FilaPropina:
    fecha_fmt: str
    factura_fmt: str
    forma_codigo: str
    propina: Decimal
    propina_fmt: str
    vendedor: str
    categoria: str  # "efectivo" | "tarjetas"


def _categoria_forma_pago(forma) -> str:
    desc = (getattr(forma, "descripcion", None) or "").lower()
    codigo_ext = (getattr(forma, "codigo_externo", None) or "").lower()
    if any(k in desc for k in ("tarjeta", "credito", "crédito", "debito", "débito")):
        return "tarjetas"
    if any(k in codigo_ext for k in ("td", "tc", "card")):
        return "tarjetas"
    return "efectivo"


def _descripcion_forma_pago(forma) -> str:
    desc = (getattr(forma, "descripcion", None) or "").strip()
    if desc:
        return desc
    return (getattr(forma, "codigo_externo", None) or "").strip() or "--"


def _resumen_forma_pago_desde_filas(filas: List[FilaPropina]) -> List[Dict[str, str]]:
    """
    Totalizado por forma de pago (descripción), no solo efectivo/tarjetas.
    """
    totales: Dict[str, Decimal] = {}
    orden: List[str] = []
    for f in filas:
        lbl = (f.forma_codigo or "").strip() or "--"
        if lbl not in totales:
            orden.append(lbl)
            totales[lbl] = Decimal("0")
        totales[lbl] += f.propina
    return [
        {"label": lbl, "valor_fmt": formato_colombiano(totales[lbl])}
        for lbl in orden
        if totales[lbl] != 0
    ]


def _vendedor_txt(doc) -> str:
    ven = getattr(doc, "vendedor", None)
    if not ven:
        return "SIN VENDEDOR"
    nombre = (getattr(ven, "nombre", None) or "").strip()
    codigo = str(getattr(ven, "id", "") or "")
    return (
        f"{nombre} ({codigo})"
        if codigo and nombre
        else (nombre or f"VENDEDOR {codigo}")
    )


class InformePropinasService:
    @staticmethod
    def _parse_pt(raw: Any, default_pt: float) -> float:
        s = str(raw or "").strip().lower().replace("pt", "")
        try:
            return float(s) if s else default_pt
        except (TypeError, ValueError):
            return default_pt

    @staticmethod
    def _lineas_texto(texto: Any, max_chars: int) -> int:
        txt = str(texto or "")
        if max_chars <= 0:
            return 1
        return max(1, ceil(len(txt) / max_chars))

    @classmethod
    def _estimar_lineas_payload(
        cls, payload: Dict[str, Any], chars_por_linea: int
    ) -> int:
        """
        Estima renglones reales incluyendo quiebres de texto por longitud.
        """
        cab = payload.get("cabecera") or {}
        por_vendedor = bool(cab.get("por_vendedor"))
        modo = cab.get("modo")

        # Cabecera base (logo/empresa/nit/titulo/rango + separador)
        lineas = 8

        if not por_vendedor:
            if modo == MODO_DETALLADO:
                # Encabezado tabla
                lineas += 2
                # Anchos aproximados: fecha(10), factura(14), fp(4), propina(10)
                cap_fecha = max(6, int(chars_por_linea * 0.22))
                cap_factura = max(8, int(chars_por_linea * 0.38))
                cap_fp = max(2, int(chars_por_linea * 0.12))
                cap_propina = max(6, int(chars_por_linea * 0.28))
                for f in payload.get("filas") or []:
                    lineas += max(
                        cls._lineas_texto(getattr(f, "fecha_fmt", ""), cap_fecha),
                        cls._lineas_texto(getattr(f, "factura_fmt", ""), cap_factura),
                        cls._lineas_texto(getattr(f, "forma_codigo", ""), cap_fp),
                        cls._lineas_texto(getattr(f, "propina_fmt", ""), cap_propina),
                    )
            # Resumen general efectivo/tarjetas
            lineas += len(payload.get("resumen_forma_pago") or [])
        else:
            grupos = payload.get("grupos_vendedor") or []
            for g in grupos:
                # Título vendedor + bloque resumen vendedor + separador
                lineas += 4 + cls._lineas_texto(g.get("vendedor", ""), chars_por_linea)
                if modo == MODO_DETALLADO:
                    lineas += 2
                    cap_fecha = max(6, int(chars_por_linea * 0.22))
                    cap_factura = max(8, int(chars_por_linea * 0.38))
                    cap_fp = max(2, int(chars_por_linea * 0.12))
                    cap_propina = max(6, int(chars_por_linea * 0.28))
                    for f in g.get("filas") or []:
                        lineas += max(
                            cls._lineas_texto(getattr(f, "fecha_fmt", ""), cap_fecha),
                            cls._lineas_texto(
                                getattr(f, "factura_fmt", ""), cap_factura
                            ),
                            cls._lineas_texto(getattr(f, "forma_codigo", ""), cap_fp),
                            cls._lineas_texto(
                                getattr(f, "propina_fmt", ""), cap_propina
                            ),
                        )

        # Bloque final no fragmentable: separador + totales + footer (3 líneas)
        lineas += 7
        return max(lineas, 10)

    @classmethod
    def respuesta_desde_peticion(cls, user: Any, request) -> FileResponse:
        params = cls.params_desde_query(request.query_params)
        return cls.generar_pdf(user, params)

    @classmethod
    def params_desde_query(cls, qp) -> InformePropinasParams:
        fi_raw = qp.get("fecha_inicial") or qp.get("fecha_desde")
        ff_raw = qp.get("fecha_final") or qp.get("fecha_hasta")
        if not fi_raw:
            raise InformePropinasValidationError(
                mensaje="El valor de fecha_inicial es obligatorio.",
                solucion="Envíe fecha_inicial en formato YYYY-MM-DD.",
                campo="fecha_inicial",
                error_code="POSPRO_002",
            )
        if not ff_raw:
            raise InformePropinasValidationError(
                mensaje="El valor de fecha_final es obligatorio.",
                solucion="Envíe fecha_final en formato YYYY-MM-DD.",
                campo="fecha_final",
                error_code="POSPRO_003",
            )
        try:
            fi = safe_parse_date(str(fi_raw))
            ff = safe_parse_date(str(ff_raw))
        except ValueError as exc:
            raise InformePropinasValidationError(
                mensaje="Las fechas no tienen un formato válido.",
                solucion="Use formato YYYY-MM-DD.",
                campo="fecha",
                error_code="POSPRO_004",
            ) from exc
        if ff < fi:
            raise InformePropinasValidationError(
                mensaje="El valor de fecha final no puede ser anterior a fecha inicial.",
                solucion="Ajuste el rango de fechas.",
                campo="fecha_final",
                error_code="POSPRO_005",
            )

        raw_b = qp.get("bodega") or qp.get("bodega_id")
        if not raw_b:
            raise InformePropinasValidationError(
                mensaje="El valor de bodega es obligatorio.",
                solucion="Envíe bodega o bodega_id.",
                campo="bodega",
                error_code="POSPRO_006",
            )
        try:
            bodega_id = int(str(raw_b).strip())
        except (TypeError, ValueError) as exc:
            raise InformePropinasValidationError(
                mensaje="El valor de bodega debe ser numérico.",
                solucion="Envíe un id de bodega válido.",
                campo="bodega",
                error_code="POSPRO_006",
            ) from exc

        modo = (qp.get("modo") or "").strip().lower()
        if not modo:
            raise InformePropinasValidationError(
                mensaje="El valor de modo es obligatorio.",
                solucion="Use modo=detallado o modo=totalizado.",
                campo="modo",
                error_code="POSPRO_007",
            )
        if modo not in (MODO_DETALLADO, MODO_TOTALIZADO):
            raise InformePropinasValidationError(
                mensaje="El valor de modo no es válido.",
                solucion="Use modo=detallado o modo=totalizado.",
                campo="modo",
                error_code="POSPRO_007",
            )

        por_vendedor = parse_bool_param(qp, "por_vendedor", default=False)
        return InformePropinasParams(
            fecha_inicial=fi,
            fecha_final=ff,
            bodega_id=bodega_id,
            modo=modo,
            por_vendedor=bool(por_vendedor),
            tipos_doc=tipos_doc_desde_peticion(qp),
        )

    @classmethod
    def generar_pdf(cls, user: Any, params: InformePropinasParams) -> FileResponse:
        DocumentoService.validate_permissions(user, "read")
        payload = cls._build_payload(user, params)
        ctx = cls._contexto_pdf(user, payload)
        html = render_to_string("pdf_templates/informe_propinas_80mm.html", ctx)
        pdf_bytes = HTML(string=html).write_pdf()
        fname = f"informe_propinas_{params.fecha_inicial:%Y%m%d}_{params.fecha_final:%Y%m%d}.pdf"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{fname}"'
        return response

    @classmethod
    def _build_payload(cls, user: Any, params: InformePropinasParams) -> Dict[str, Any]:
        dummy_r = type("R", (), {"user": user})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy_r)
        bodega = (
            Bodega.objects.filter(pk=params.bodega_id)
            .values("prefijo", "descripcion")
            .first()
        )
        if not bodega:
            raise InformePropinasValidationError(
                mensaje="La bodega indicada no existe",
                solucion="Verifique la bodega.",
                campo="bodega",
                error_code="POSPRO_008",
            )
        prefijo = (bodega.get("prefijo") or "").strip()

        q_fv_tipos = Q()
        if params.tipos_doc:
            q_fv_tipos = ~Q(
                documento__tipo_de_documento__clase_documento=(
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA
                )
            ) | Q(documento__tipo_de_documento_id__in=params.tipos_doc)

        pagos = (
            DocumentoPago.objects.filter(
                q_fecha_operativa_documento_rango(
                    params.fecha_inicial,
                    params.fecha_final,
                    field_prefix="documento__",
                ),
                documento__prefijo__iexact=prefijo,
                documento__anulado=False,
                documento__tipo_de_documento__clase_documento__in=[
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
                    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
                ],
                documento__tipo_de_documento__cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
                es_domicilio=False,
            )
            .filter(q_fv_tipos)
            .select_related(
                "forma_pago",
                "documento",
                "documento__tipo_de_documento",
                "documento__vendedor",
            )
            .order_by(
                "documento__vendedor_id",
                "documento__fecha",
                "documento__prefijo",
                "documento__numero_documento",
                "forma_pago_id",
            )
        )

        filas: List[FilaPropina] = []
        for p in pagos:
            prop = Decimal(str(p.valor_propina or 0))
            if prop == 0:
                continue
            doc = p.documento
            es_nc = (
                doc.tipo_de_documento.clase_documento
                == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
            )
            signo = Decimal("-1") if es_nc else Decimal("1")
            valor = prop * signo
            tipo = (doc.tipo_de_documento.codigo or "").strip()
            pref_nro = numero_documento_prefijo_guion(
                (doc.prefijo or "").strip(), doc.numero_documento
            )
            factura_fmt = f"{tipo} {pref_nro}" if es_nc else pref_nro
            filas.append(
                FilaPropina(
                    fecha_fmt=f"{(fecha_operativa_de_documento(doc) or doc.fecha):%d/%m/%Y}",
                    factura_fmt=factura_fmt,
                    forma_codigo=_descripcion_forma_pago(p.forma_pago),
                    propina=valor,
                    propina_fmt=formato_colombiano(valor),
                    vendedor=_vendedor_txt(doc),
                    categoria=_categoria_forma_pago(p.forma_pago),
                )
            )

        total_efectivo = sum(
            (f.propina for f in filas if f.categoria == "efectivo"), Decimal("0")
        )
        total_tarjetas = sum(
            (f.propina for f in filas if f.categoria == "tarjetas"), Decimal("0")
        )
        total_general = total_efectivo + total_tarjetas
        resumen_totales = []
        if total_efectivo != 0:
            resumen_totales.append(
                {
                    "label": "En efectivo",
                    "valor_fmt": formato_colombiano(total_efectivo),
                }
            )
        if total_tarjetas != 0:
            resumen_totales.append(
                {
                    "label": "En tarjetas",
                    "valor_fmt": formato_colombiano(total_tarjetas),
                }
            )

        data: Dict[str, Any] = {
            "cabecera": {
                "empresa": empresa.get("razon_social") or "",
                "nit": empresa.get("nit") or "",
                "nit_etiqueta": empresa.get("nit_etiqueta") or "NIT",
                "bodega": bodega.get("descripcion") or "",
                "fecha_desde": f"{params.fecha_inicial:%d/%m/%Y}",
                "fecha_hasta": f"{params.fecha_final:%d/%m/%Y}",
                "modo": params.modo,
                "por_vendedor": params.por_vendedor,
            },
            "totales": {
                "efectivo": total_efectivo,
                "tarjetas": total_tarjetas,
                "general": total_general,
                "efectivo_fmt": formato_colombiano(total_efectivo),
                "tarjetas_fmt": formato_colombiano(total_tarjetas),
                "general_fmt": formato_colombiano(total_general),
            },
            "resumen_totales": resumen_totales,
        }

        if not params.por_vendedor:
            data["filas"] = filas if params.modo == MODO_DETALLADO else []
            data["resumen_forma_pago"] = _resumen_forma_pago_desde_filas(filas)
            return data

        vendedores: Dict[str, Dict[str, Any]] = {}
        for f in filas:
            if f.vendedor not in vendedores:
                vendedores[f.vendedor] = {
                    "vendedor": f.vendedor,
                    "filas": [],
                    "efectivo": Decimal("0"),
                    "tarjetas": Decimal("0"),
                    "total": Decimal("0"),
                }
            g = vendedores[f.vendedor]
            g["filas"].append(f)
            if f.categoria == "efectivo":
                g["efectivo"] += f.propina
            else:
                g["tarjetas"] += f.propina
            g["total"] += f.propina

        grupos = []
        for k in sorted(vendedores.keys()):
            g = vendedores[k]
            resumen_vendedor = _resumen_forma_pago_desde_filas(g["filas"])
            grupos.append(
                {
                    "vendedor": g["vendedor"],
                    "filas": g["filas"] if params.modo == MODO_DETALLADO else [],
                    "resumen_forma_pago": resumen_vendedor,
                    "efectivo_fmt": formato_colombiano(g["efectivo"]),
                    "tarjetas_fmt": formato_colombiano(g["tarjetas"]),
                    "total_fmt": formato_colombiano(g["total"]),
                }
            )
        data["grupos_vendedor"] = grupos
        return data

    @classmethod
    def _contexto_pdf(cls, user: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
        dummy_r = type("R", (), {"user": user})()
        ancho_impresora_pos_mm = ConfiguracionGeneral.pos_ancho_impresora_mm()
        ancho_impresion_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        tipografia = DocumentoImpresionService._tipografia_tirilla_pos(
            ancho_impresion_util_mm
        )
        body_pt = cls._parse_pt(tipografia.get("body"), 8.0)
        # Aproximación de ancho promedio de carácter en mm (Arial).
        char_mm = max(0.35, body_pt * 0.18)
        chars_por_linea = max(18, int(ancho_impresion_util_mm / char_mm))
        lineas = cls._estimar_lineas_payload(payload, chars_por_linea)

        # Conversión tipográfica: 1pt = 0.3528mm. Colchón: márgenes @page verticales,
        # logo, bordes de tabla y separadores (si @page queda corto, WeasyPrint abre 2.ª página).
        line_height_mm = body_pt * 0.3528 * 1.35
        margenes_verticales_mm = 6  # margin 3mm arriba/abajo en plantilla
        colchon_bloques_mm = 20
        alto = int(
            ceil(
                (lineas * line_height_mm) + margenes_verticales_mm + colchon_bloques_mm
            )
        )

        # Mínimo razonable para cabecera + totales sin hemorragia al final.
        alto = max(alto, 95)
        return {
            "payload": payload,
            "empresa": DocumentoImpresionService.get_datos_empresa(dummy_r),
            "logo_base64": DocumentoImpresionService.get_logo(dummy_r),
            "ancho_impresora_pos_mm": ancho_impresora_pos_mm,
            "ancho_impresion_util_mm": ancho_impresion_util_mm,
            "precuenta_tipografia": tipografia,
            "alto_tirilla_pos_mm": alto,
        }
