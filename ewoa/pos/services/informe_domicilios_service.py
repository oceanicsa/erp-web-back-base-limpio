"""
Informe de domicilios POS (tirilla) en modos detallado/totalizado y opcional por
vendedor.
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
from ewoa.inventory.models.documentos import Documento, DocumentoPago
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_informe_domicilios import InformeDomiciliosValidationError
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
class InformeDomiciliosParams:
    fecha_inicial: date
    fecha_final: date
    bodega_id: int
    modo: str
    por_vendedor: bool
    tipos_doc: Optional[tuple[int, ...]] = None


@dataclass
class FilaDomicilio:
    fecha_fmt: str
    factura_fmt: str
    forma_codigo: str
    domicilio: Decimal
    domicilio_fmt: str
    vendedor: str
    domiciliario_fmt: str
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


def _domiciliario_txt(doc) -> str:
    dom = getattr(doc, "domiciliario", None)
    if not dom:
        return "--"
    nombre = (getattr(dom, "nombre", None) or "").strip()
    return nombre or "--"


def _resumen_por_forma_pago(filas: List[FilaDomicilio]) -> List[Dict[str, Any]]:
    acumulado: Dict[str, Decimal] = {}
    for fila in filas:
        clave = (fila.forma_codigo or "").strip() or "Sin forma de pago"
        acumulado[clave] = acumulado.get(clave, Decimal("0")) + fila.domicilio
    return [
        {"label": etiqueta, "valor_fmt": formato_colombiano(valor)}
        for etiqueta, valor in sorted(
            acumulado.items(), key=lambda item: item[0].lower()
        )
        if valor != 0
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


class InformeDomiciliosService:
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
                # Anchos aproximados: fecha, factura, domiciliario, valor domicilio
                cap_fecha = max(6, int(chars_por_linea * 0.22))
                cap_factura = max(8, int(chars_por_linea * 0.28))
                cap_domiciliario = max(6, int(chars_por_linea * 0.28))
                cap_domicilio = max(6, int(chars_por_linea * 0.22))
                for f in payload.get("filas") or []:
                    lineas += max(
                        cls._lineas_texto(getattr(f, "fecha_fmt", ""), cap_fecha),
                        cls._lineas_texto(getattr(f, "factura_fmt", ""), cap_factura),
                        cls._lineas_texto(
                            getattr(f, "domiciliario_fmt", ""), cap_domiciliario
                        ),
                        cls._lineas_texto(
                            getattr(f, "domicilio_fmt", ""), cap_domicilio
                        ),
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
                    cap_factura = max(8, int(chars_por_linea * 0.28))
                    cap_domiciliario = max(6, int(chars_por_linea * 0.28))
                    cap_domicilio = max(6, int(chars_por_linea * 0.22))
                    for f in g.get("filas") or []:
                        lineas += max(
                            cls._lineas_texto(getattr(f, "fecha_fmt", ""), cap_fecha),
                            cls._lineas_texto(
                                getattr(f, "factura_fmt", ""), cap_factura
                            ),
                            cls._lineas_texto(
                                getattr(f, "domiciliario_fmt", ""), cap_domiciliario
                            ),
                            cls._lineas_texto(
                                getattr(f, "domicilio_fmt", ""), cap_domicilio
                            ),
                        )
                    lineas += len(g.get("resumen_forma_pago") or [])

        # Bloque final no fragmentable: separador + totales + footer (3 líneas)
        lineas += 7
        return max(lineas, 10)

    @classmethod
    def respuesta_desde_peticion(cls, user: Any, request) -> FileResponse:
        params = cls.params_desde_query(request.query_params)
        return cls.generar_pdf(user, params)

    @classmethod
    def params_desde_query(cls, qp) -> InformeDomiciliosParams:
        fi_raw = qp.get("fecha_inicial") or qp.get("fecha_desde")
        ff_raw = qp.get("fecha_final") or qp.get("fecha_hasta")
        if not fi_raw:
            raise InformeDomiciliosValidationError(
                mensaje="El valor de fecha_inicial es obligatorio.",
                solucion="Envíe fecha_inicial en formato YYYY-MM-DD.",
                campo="fecha_inicial",
                error_code="POSDOM_002",
            )
        if not ff_raw:
            raise InformeDomiciliosValidationError(
                mensaje="El valor de fecha_final es obligatorio.",
                solucion="Envíe fecha_final en formato YYYY-MM-DD.",
                campo="fecha_final",
                error_code="POSDOM_003",
            )
        try:
            fi = safe_parse_date(str(fi_raw))
            ff = safe_parse_date(str(ff_raw))
        except ValueError as exc:
            raise InformeDomiciliosValidationError(
                mensaje="Las fechas no tienen un formato válido.",
                solucion="Use formato YYYY-MM-DD.",
                campo="fecha",
                error_code="POSDOM_004",
            ) from exc
        if ff < fi:
            raise InformeDomiciliosValidationError(
                mensaje="El valor de fecha final no puede ser anterior a fecha inicial.",
                solucion="Ajuste el rango de fechas.",
                campo="fecha_final",
                error_code="POSDOM_005",
            )

        raw_b = qp.get("bodega") or qp.get("bodega_id")
        if not raw_b:
            raise InformeDomiciliosValidationError(
                mensaje="El valor de bodega es obligatorio.",
                solucion="Envíe bodega o bodega_id.",
                campo="bodega",
                error_code="POSDOM_006",
            )
        try:
            bodega_id = int(str(raw_b).strip())
        except (TypeError, ValueError) as exc:
            raise InformeDomiciliosValidationError(
                mensaje="El valor de bodega debe ser numérico.",
                solucion="Envíe un id de bodega válido.",
                campo="bodega",
                error_code="POSDOM_006",
            ) from exc

        modo = (qp.get("modo") or "").strip().lower()
        if not modo:
            raise InformeDomiciliosValidationError(
                mensaje="El valor de modo es obligatorio.",
                solucion="Use modo=detallado o modo=totalizado.",
                campo="modo",
                error_code="POSDOM_007",
            )
        if modo not in (MODO_DETALLADO, MODO_TOTALIZADO):
            raise InformeDomiciliosValidationError(
                mensaje="El valor de modo no es válido.",
                solucion="Use modo=detallado o modo=totalizado.",
                campo="modo",
                error_code="POSDOM_007",
            )

        por_vendedor = parse_bool_param(qp, "por_vendedor", default=False)
        return InformeDomiciliosParams(
            fecha_inicial=fi,
            fecha_final=ff,
            bodega_id=bodega_id,
            modo=modo,
            por_vendedor=bool(por_vendedor),
            tipos_doc=tipos_doc_desde_peticion(qp),
        )

    @classmethod
    def generar_pdf(cls, user: Any, params: InformeDomiciliosParams) -> FileResponse:
        DocumentoService.validate_permissions(user, "read")
        payload = cls._build_payload(user, params)
        ctx = cls._contexto_pdf(user, payload)
        html = render_to_string("pdf_templates/informe_domicilios_80mm.html", ctx)
        pdf_bytes = HTML(string=html).write_pdf()
        fname = f"informe_domicilios_{params.fecha_inicial:%Y%m%d}_{params.fecha_final:%Y%m%d}.pdf"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{fname}"'
        return response

    @classmethod
    def _build_payload(
        cls, user: Any, params: InformeDomiciliosParams
    ) -> Dict[str, Any]:
        dummy_r = type("R", (), {"user": user})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy_r)
        bodega = (
            Bodega.objects.filter(pk=params.bodega_id)
            .values("prefijo", "descripcion")
            .first()
        )
        if not bodega:
            raise InformeDomiciliosValidationError(
                mensaje="La bodega indicada no existe",
                solucion="Verifique la bodega.",
                campo="bodega",
                error_code="POSDOM_008",
            )
        prefijo = (bodega.get("prefijo") or "").strip()

        q_fv_tipos = Q()
        if params.tipos_doc:
            q_fv_tipos = ~Q(
                documento__tipo_de_documento__clase_documento=(
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA
                )
            ) | Q(documento__tipo_de_documento_id__in=params.tipos_doc)
        q_fv_tipos_doc = Q()
        if params.tipos_doc:
            q_fv_tipos_doc = ~Q(
                tipo_de_documento__clase_documento=(
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA
                )
            ) | Q(tipo_de_documento_id__in=params.tipos_doc)

        pagos = (
            DocumentoPago.objects.filter(
                es_domicilio=True,
                documento__prefijo__iexact=prefijo,
                documento__anulado=False,
                documento__tipo_de_documento__clase_documento__in=[
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
                    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
                ],
                documento__tipo_de_documento__cab_req_forma_pago__in=[
                    CabReqFormaPagoChoices.SI_UNICO,
                    CabReqFormaPagoChoices.SI_MULTIPLE,
                ],
            )
            .filter(q_fv_tipos)
            .filter(
                q_fecha_operativa_documento_rango(
                    params.fecha_inicial,
                    params.fecha_final,
                    field_prefix="documento__",
                )
            )
            .select_related(
                "forma_pago",
                "documento",
                "documento__tipo_de_documento",
                "documento__vendedor",
                "documento__domiciliario",
            )
            .order_by(
                "documento__vendedor_id",
                "documento__fecha",
                "documento__prefijo",
                "documento__numero_documento",
                "forma_pago_id",
            )
        )

        # Flujo nuevo: monto en Documento.domicilio_monto (no crea DocumentoPago es_domicilio)
        docs_nuevo = (
            Documento.objects.filter(
                prefijo__iexact=prefijo,
                anulado=False,
                domicilio_activo=True,
                domicilio_monto__gt=0,
                tipo_de_documento__clase_documento__in=[
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
                    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
                ],
                tipo_de_documento__cab_req_forma_pago__in=[
                    CabReqFormaPagoChoices.SI_UNICO,
                    CabReqFormaPagoChoices.SI_MULTIPLE,
                ],
            )
            .filter(q_fv_tipos_doc)
            .filter(
                q_fecha_operativa_documento_rango(
                    params.fecha_inicial,
                    params.fecha_final,
                )
            )
            .select_related(
                "tipo_de_documento", "vendedor", "forma_de_pago", "domiciliario"
            )
            .order_by(
                "vendedor_id",
                "fecha",
                "prefijo",
                "numero_documento",
            )
        )

        filas: List[FilaDomicilio] = []
        docs_legacy_ids: set[int] = set()
        for p in pagos:
            monto = Decimal(str(p.valor_pago or 0))
            if monto == 0:
                continue
            doc = p.documento
            docs_legacy_ids.add(doc.id)
            es_nc = (
                doc.tipo_de_documento.clase_documento
                == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
            )
            signo = Decimal("-1") if es_nc else Decimal("1")
            valor = monto * signo
            tipo = (doc.tipo_de_documento.codigo or "").strip()
            pref_nro = numero_documento_prefijo_guion(
                (doc.prefijo or "").strip(), doc.numero_documento
            )
            factura_fmt = f"{tipo} {pref_nro}" if es_nc else pref_nro
            filas.append(
                FilaDomicilio(
                    fecha_fmt=f"{(fecha_operativa_de_documento(doc) or doc.fecha):%d/%m/%Y}",
                    factura_fmt=factura_fmt,
                    forma_codigo=_descripcion_forma_pago(p.forma_pago),
                    domicilio=valor,
                    domicilio_fmt=formato_colombiano(valor),
                    vendedor=_vendedor_txt(doc),
                    domiciliario_fmt=_domiciliario_txt(doc),
                    categoria=_categoria_forma_pago(p.forma_pago),
                )
            )

        for doc in docs_nuevo:
            if doc.id in docs_legacy_ids:
                continue
            monto = Decimal(str(doc.domicilio_monto or 0))
            if monto == 0:
                continue
            es_nc = (
                doc.tipo_de_documento.clase_documento
                == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
            )
            signo = Decimal("-1") if es_nc else Decimal("1")
            valor = monto * signo
            tipo = (doc.tipo_de_documento.codigo or "").strip()
            pref_nro = numero_documento_prefijo_guion(
                (doc.prefijo or "").strip(), doc.numero_documento
            )
            factura_fmt = f"{tipo} {pref_nro}" if es_nc else pref_nro
            pago_real = (
                DocumentoPago.objects.filter(documento=doc, es_domicilio=False)
                .select_related("forma_pago")
                .order_by("id")
                .first()
            )
            forma = (
                pago_real.forma_pago
                if pago_real and pago_real.forma_pago_id
                else getattr(doc, "forma_de_pago", None)
            )
            categoria = _categoria_forma_pago(forma) if forma else "sin_clasificar"
            filas.append(
                FilaDomicilio(
                    fecha_fmt=f"{(fecha_operativa_de_documento(doc) or doc.fecha):%d/%m/%Y}",
                    factura_fmt=factura_fmt,
                    forma_codigo=(
                        _descripcion_forma_pago(forma) if forma else "Domicilio"
                    ),
                    domicilio=valor,
                    domicilio_fmt=formato_colombiano(valor),
                    vendedor=_vendedor_txt(doc),
                    domiciliario_fmt=_domiciliario_txt(doc),
                    categoria=categoria,
                )
            )

        total_efectivo = sum(
            (f.domicilio for f in filas if f.categoria == "efectivo"), Decimal("0")
        )
        total_tarjetas = sum(
            (f.domicilio for f in filas if f.categoria == "tarjetas"), Decimal("0")
        )
        total_sin_clasificar = sum(
            (f.domicilio for f in filas if f.categoria == "sin_clasificar"),
            Decimal("0"),
        )
        total_general = sum((f.domicilio for f in filas), Decimal("0"))
        resumen_totales = _resumen_por_forma_pago(filas)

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
                "sin_clasificar": total_sin_clasificar,
                "general": total_general,
                "efectivo_fmt": formato_colombiano(total_efectivo),
                "tarjetas_fmt": formato_colombiano(total_tarjetas),
                "sin_clasificar_fmt": formato_colombiano(total_sin_clasificar),
                "general_fmt": formato_colombiano(total_general),
            },
            "resumen_totales": resumen_totales,
        }

        if not params.por_vendedor:
            data["filas"] = filas if params.modo == MODO_DETALLADO else []
            data["resumen_forma_pago"] = resumen_totales
            return data

        vendedores: Dict[str, Dict[str, Any]] = {}
        for f in filas:
            if f.vendedor not in vendedores:
                vendedores[f.vendedor] = {
                    "vendedor": f.vendedor,
                    "filas": [],
                    "total": Decimal("0"),
                }
            g = vendedores[f.vendedor]
            g["filas"].append(f)
            g["total"] += f.domicilio

        grupos = []
        for k in sorted(vendedores.keys()):
            g = vendedores[k]
            grupos.append(
                {
                    "vendedor": g["vendedor"],
                    "filas": g["filas"] if params.modo == MODO_DETALLADO else [],
                    "resumen_forma_pago": _resumen_por_forma_pago(g["filas"]),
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
