"""
Servicio de consulta y reportes PDF de movimiento de cartera CxC.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Sequence, Tuple

from django.db.models import Q
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import DocumentoCxc, ReciboFacturaPagada
from ewoa.cxc.utils.tercero_documento_cxc import (
    q_documento_ciudades_cxc,
    q_documento_terceros_cxc_en,
    tercero_cxc_desde_documento,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.utils.cartera_importacion_externo import (
    extraer_referencia_importacion,
)
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.request_parsers import parse_bool_param

logger = logging.getLogger(__name__)

_MODO_VALIDO = frozenset({"historico", "cartera"})
_ESTADOS_RELACION = (
    "Pagada al día",
    "Pagada atrasada",
    "Pagada anticipadamente",
    "Sin abonos",
    "Pagada parcialmente",
)


@dataclass(frozen=True)
class MovimientoCxcParams:
    fecha_inicial: date
    fecha_final: date
    fecha_inicial_vencimiento: Optional[date]
    fecha_final_vencimiento: Optional[date]
    prefijos: Tuple[str, ...]
    numero: Optional[int]
    terceros: Tuple[int, ...]
    formas_pago: Tuple[int, ...]
    vendedores: Tuple[int, ...]
    ciudades: Tuple[int, ...]
    descripcion: str
    mostrar_facturas: bool
    mostrar_notas_credito: bool
    modo: str


class MovimientoCxcService:
    """
    Consulta de movimientos CxC y generación de informes asociados.
    """

    @staticmethod
    def _validate_permission(user) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm("inventory.view_documento")
        ):
            raise CxcCatalogoError(
                code="DOCINV_001",
                message="No tiene permiso para consultar movimiento de cartera.",
                solution="Solicite permisos al administrador del sistema.",
                field="movimiento_cxc",
                status_code=403,
            )

    @staticmethod
    def _parse_required_date(qp, field: str) -> date:
        raw = (qp.get(field) or "").strip()
        if not raw:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message=f"El campo {field} es obligatorio.",
                solution=f"Envíe {field} en formato YYYY-MM-DD.",
                field=field,
            )
        try:
            return safe_parse_date(raw)
        except ValueError:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message=f"El campo {field} no tiene un formato válido.",
                solution=f"Use formato YYYY-MM-DD para {field}.",
                field=field,
            ) from None

    @staticmethod
    def _parse_optional_date(qp, field: str) -> Optional[date]:
        raw = (qp.get(field) or "").strip()
        if not raw:
            return None
        try:
            return safe_parse_date(raw)
        except ValueError:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message=f"El campo {field} no tiene un formato válido.",
                solution=f"Use formato YYYY-MM-DD para {field}.",
                field=field,
            ) from None

    @staticmethod
    def _parse_int_list(qp, field: str) -> Tuple[int, ...]:
        if hasattr(qp, "getlist"):
            raw_values = qp.getlist(field)
        else:
            raw_single = qp.get(field)
            raw_values = [raw_single] if raw_single not in (None, "") else []

        parsed: List[int] = []
        for raw_value in raw_values:
            for chunk in str(raw_value).split(","):
                chunk = chunk.strip()
                if not chunk:
                    continue
                try:
                    parsed.append(int(chunk))
                except (TypeError, ValueError):
                    raise CxcCatalogoError(
                        code="CXCREC_006",
                        message=f"El campo {field} contiene valores no válidos.",
                        solution=f"Envíe ids enteros en {field} separados por coma.",
                        field=field,
                    ) from None
        return tuple(parsed)

    @staticmethod
    def _parse_str_list(qp, field: str) -> Tuple[str, ...]:
        if hasattr(qp, "getlist"):
            raw_values = qp.getlist(field)
        else:
            raw_single = qp.get(field)
            raw_values = [raw_single] if raw_single not in (None, "") else []

        parsed: List[str] = []
        for raw_value in raw_values:
            for chunk in str(raw_value).split(","):
                chunk = chunk.strip()
                if chunk:
                    parsed.append(chunk)
        return tuple(parsed)

    @classmethod
    def _parse_params(cls, qp) -> MovimientoCxcParams:
        fecha_inicial = cls._parse_required_date(qp, "fecha_inicial")
        fecha_final = cls._parse_required_date(qp, "fecha_final")
        if fecha_inicial > fecha_final:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="fecha_inicial no puede ser mayor a fecha_final.",
                solution="Ajuste el rango de fechas del movimiento.",
                field="fecha_inicial",
            )

        fi_v = cls._parse_optional_date(qp, "fecha_inicial_vencimiento")
        ff_v = cls._parse_optional_date(qp, "fecha_final_vencimiento")
        if fi_v and ff_v and fi_v > ff_v:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="fecha_inicial_vencimiento no puede ser mayor a fecha_final_vencimiento.",
                solution="Ajuste el rango de fechas de vencimiento.",
                field="fecha_inicial_vencimiento",
            )

        numero_raw = (qp.get("numero") or "").strip()
        numero: Optional[int] = None
        if numero_raw:
            try:
                numero = int(numero_raw)
            except (TypeError, ValueError):
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="El campo numero debe ser numérico.",
                    solution="Envíe un número de documento válido.",
                    field="numero",
                ) from None

        modo = ((qp.get("modo") or "historico").strip().lower()).replace("ó", "o")
        if modo not in _MODO_VALIDO:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="El campo modo no es válido.",
                solution="Use modo=historico o modo=cartera.",
                field="modo",
            )

        mostrar_facturas = parse_bool_param(qp, "mostrar_facturas", default=True)
        mostrar_notas_credito = parse_bool_param(
            qp, "mostrar_notas_credito", default=True
        )
        if not mostrar_facturas and not mostrar_notas_credito:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="Debe mostrar al menos facturas o notas crédito.",
                solution=(
                    "Envíe mostrar_facturas=true, mostrar_notas_credito=true "
                    "o ambos."
                ),
                field="mostrar_facturas",
            )

        return MovimientoCxcParams(
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            fecha_inicial_vencimiento=fi_v,
            fecha_final_vencimiento=ff_v,
            prefijos=tuple(x.upper() for x in cls._parse_str_list(qp, "prefijos")),
            numero=numero,
            terceros=cls._parse_int_list(qp, "terceros"),
            formas_pago=cls._parse_int_list(qp, "formas_pago"),
            vendedores=cls._parse_int_list(qp, "vendedores"),
            ciudades=cls._parse_int_list(qp, "ciudades"),
            descripcion=(qp.get("descripcion") or "").strip(),
            mostrar_facturas=mostrar_facturas,
            mostrar_notas_credito=mostrar_notas_credito,
            modo=modo,
        )

    @staticmethod
    def _estado_relacion_tipo(
        doc_cxc: DocumentoCxc, movs_por_doc: Dict[int, List[ReciboFacturaPagada]]
    ) -> str:
        valor = doc_cxc.valor_factura or Decimal("0")
        saldo = doc_cxc.saldo or Decimal("0")
        if saldo >= valor:
            return "Sin abonos"
        if saldo > Decimal("0"):
            return "Pagada parcialmente"

        movimientos = movs_por_doc.get(doc_cxc.documento_id, [])
        if not movimientos:
            return "Pagada al día"

        fecha_pago = max(m.recibo_caja.fecha for m in movimientos)
        if fecha_pago < doc_cxc.fecha_vencimiento:
            return "Pagada anticipadamente"
        if fecha_pago > doc_cxc.fecha_vencimiento:
            return "Pagada atrasada"
        return "Pagada al día"

    @classmethod
    def _query_documentos(cls, p: MovimientoCxcParams) -> List[DocumentoCxc]:
        clases: List[int] = []
        if p.mostrar_facturas:
            clases.append(TipoDocumentoConstants.CLASE_FACTURA_VENTA)
            clases.append(TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC)
        if p.mostrar_notas_credito:
            clases.append(TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA)

        qs = (
            DocumentoCxc.objects.select_related(
                "documento__tipo_de_documento",
                "documento__tercero__ciudad",
                "documento__vendedor",
                "forma_de_pago",
            )
            .filter(
                documento__anulado=False,
                documento__fecha__gte=p.fecha_inicial,
                documento__fecha__lte=p.fecha_final,
                documento__tipo_de_documento__clase_documento__in=clases,
            )
            .order_by(
                "documento__fecha", "documento__prefijo", "documento__numero_documento"
            )
        )
        if p.fecha_inicial_vencimiento:
            qs = qs.filter(fecha_vencimiento__gte=p.fecha_inicial_vencimiento)
        if p.fecha_final_vencimiento:
            qs = qs.filter(fecha_vencimiento__lte=p.fecha_final_vencimiento)
        if p.prefijos:
            pref_q = Q()
            for prefijo in p.prefijos:
                pref_q |= Q(documento__prefijo__iexact=prefijo)
            qs = qs.filter(pref_q)
        if p.numero is not None:
            qs = qs.filter(documento__numero_documento=p.numero)
        if p.terceros:
            qs = qs.filter(q_documento_terceros_cxc_en(p.terceros))
        if p.formas_pago:
            qs = qs.filter(forma_de_pago_id__in=p.formas_pago)
        if p.vendedores:
            qs = qs.filter(documento__vendedor_id__in=p.vendedores)
        if p.ciudades:
            qs = qs.filter(q_documento_ciudades_cxc(p.ciudades))
        if p.descripcion:
            qs = qs.filter(
                Q(documento__observaciones__icontains=p.descripcion)
                | Q(documento__documento_externo__icontains=p.descripcion)
            )
        if p.modo == "cartera":
            qs = qs.filter(saldo__gt=Decimal("0"))
        return list(qs)

    @staticmethod
    def _movs_por_doc(doc_ids: Sequence[int]) -> Dict[int, List[ReciboFacturaPagada]]:
        movs_qs = (
            ReciboFacturaPagada.objects.select_related("recibo_caja")
            .filter(documento_id__in=doc_ids, recibo_caja__anulado=False)
            .order_by("recibo_caja__fecha", "recibo_caja__numero_recibo")
        )
        out: Dict[int, List[ReciboFacturaPagada]] = {}
        for mov in movs_qs:
            out.setdefault(mov.documento_id, []).append(mov)
        return out

    @classmethod
    def _build_rows(
        cls,
        documentos: Sequence[DocumentoCxc],
        *,
        include_internal: bool = False,
    ) -> List[Dict[str, Any]]:
        hoy = timezone.localdate()
        doc_ids = [d.documento_id for d in documentos]
        movs_por_doc = cls._movs_por_doc(doc_ids)
        rows: List[Dict[str, Any]] = []

        for doc_cxc in documentos:
            doc = doc_cxc.documento
            tercero = tercero_cxc_desde_documento(doc)
            vendedor = getattr(doc, "vendedor", None)
            ciudad = getattr(tercero, "ciudad", None) if tercero else None
            dias_emitido = (hoy - doc.fecha).days
            dias_vencido = max((hoy - doc_cxc.fecha_vencimiento).days, 0)
            referencia_importacion = extraer_referencia_importacion(
                doc.documento_externo or ""
            )
            numero_factura = referencia_importacion or (
                f"{doc.prefijo}-{doc.numero_documento}"
            )

            row = {
                "id": doc.id,
                "tipo": getattr(doc.tipo_de_documento, "codigo", ""),
                "numero_factura": numero_factura,
                "fecha": doc.fecha,
                "dias_emitido": dias_emitido,
                "fecha_vencimiento": doc_cxc.fecha_vencimiento,
                "dias_vencido": dias_vencido,
                "nit": getattr(tercero, "identificacion", ""),
                "tercero": getattr(tercero, "descripcion", ""),
                "vendedor": getattr(vendedor, "nombre", ""),
                "forma_pago": getattr(doc_cxc.forma_de_pago, "descripcion", ""),
                "ciudad": getattr(ciudad, "descripcion", ""),
                "descripcion": doc.observaciones or "",
                "valor": doc_cxc.valor_factura,
                "saldo": doc_cxc.saldo,
            }
            if include_internal:
                row["_estado_pago_tipo"] = cls._estado_relacion_tipo(
                    doc_cxc, movs_por_doc
                )
            rows.append(row)

        return rows

    @classmethod
    def consultar(cls, user, query_params) -> Dict[str, Any]:
        cls._validate_permission(user)
        p = cls._parse_params(query_params)
        documentos = cls._query_documentos(p)
        rows = cls._build_rows(documentos)
        return {"message": "Movimiento Cartera", "data": rows}

    @classmethod
    def _base_pdf_context(
        cls, request, p: MovimientoCxcParams, rows: Sequence[Dict[str, Any]]
    ):
        return {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "filtros": {
                "fecha_inicial": p.fecha_inicial,
                "fecha_final": p.fecha_final,
                "modo": p.modo,
            },
            "rows": rows,
            "sin_datos": len(rows) == 0,
        }

    @classmethod
    def _pdf_response(cls, html_string: str, filename: str) -> FileResponse:
        try:
            pdf_bytes = HTML(string=html_string).write_pdf()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error al generar PDF de movimiento CxC")
            raise CxcCatalogoError(
                code="CXCREC_500",
                message="Ocurrió un error al generar el PDF del movimiento de cartera.",
                solution="Intente nuevamente. Si persiste, contacte al administrador.",
                field="pdf",
                status_code=500,
            ) from exc
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{filename}"'
        return resp

    @classmethod
    def _rows_with_estado(cls, p: MovimientoCxcParams) -> List[Dict[str, Any]]:
        documentos = cls._query_documentos(p)
        return cls._build_rows(documentos, include_internal=True)

    @classmethod
    def _group_by_cliente_para_pdf(
        cls, rows: Sequence[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Decimal]]:
        """
        Agrupa filas de movimiento por tercero (misma lógica que el informe en PDF).
        """
        por_cliente: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            key = row["nit"] or f"id-{row['id']}"
            cliente = por_cliente.setdefault(
                key,
                {
                    "nit": row["nit"],
                    "tercero": row["tercero"],
                    "ciudad": row["ciudad"],
                    "vendedor": row["vendedor"],
                    "facturas": [],
                    "total_valor": Decimal("0"),
                    "total_saldo": Decimal("0"),
                },
            )
            cliente["facturas"].append(row)
            cliente["total_valor"] += row["valor"]
            cliente["total_saldo"] += row["saldo"]
        clientes = sorted(
            por_cliente.values(), key=lambda x: (x["tercero"] or "").lower()
        )
        for cliente in clientes:
            cliente["facturas"].sort(key=lambda x: (x["fecha"], x["numero_factura"]))
        totales = {
            "valor": sum((c["total_valor"] for c in clientes), Decimal("0")),
            "saldo": sum((c["total_saldo"] for c in clientes), Decimal("0")),
        }
        return list(clientes), totales

    @classmethod
    def build_bundle_pdf_consulta(cls, request) -> Dict[str, Any]:
        cls._validate_permission(request.user)
        p = cls._parse_params(request.query_params)
        documentos = cls._query_documentos(p)
        rows = cls._build_rows(documentos, include_internal=False)
        clientes, totales = cls._group_by_cliente_para_pdf(rows)
        ctx = {
            **cls._base_pdf_context(request, p, rows),
            "titulo_informe": "Movimiento de cartera",
            "clientes": clientes,
            "totales": totales,
        }
        fname = (
            f"movimiento_cartera_{p.fecha_inicial:%Y%m%d}_{p.fecha_final:%Y%m%d}.pdf"
        )
        return {"ctx": ctx, "filename_pdf": fname}

    @classmethod
    def generar_pdf_consulta(cls, request) -> FileResponse:
        b = cls.build_bundle_pdf_consulta(request)
        html_string = render_to_string(
            "pdf_templates/movimiento_cliente_factura.html", b["ctx"]
        )
        return cls._pdf_response(html_string, b["filename_pdf"])

    @classmethod
    def build_bundle_pdf_total_cliente(cls, request) -> Dict[str, Any]:
        cls._validate_permission(request.user)
        p = cls._parse_params(request.query_params)
        rows = cls._rows_with_estado(p)

        por_cliente: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            key = row["nit"] or f"id-{row['id']}"
            cliente = por_cliente.setdefault(
                key,
                {
                    "nit": row["nit"],
                    "tercero": row["tercero"],
                    "cant_facturas": 0,
                    "valor": Decimal("0"),
                    "saldo": Decimal("0"),
                    "cant_pagadas_dia": 0,
                    "valor_pagadas_dia": Decimal("0"),
                    "cant_pagadas_anticipada": 0,
                    "valor_pagadas_anticipada": Decimal("0"),
                    "cant_pagadas_atrasada": 0,
                    "valor_pagadas_atrasada": Decimal("0"),
                    "cant_sin_abonos": 0,
                },
            )
            cliente["cant_facturas"] += 1
            cliente["valor"] += row["valor"]
            cliente["saldo"] += row["saldo"]
            estado = row["_estado_pago_tipo"]
            if estado == "Pagada al día":
                cliente["cant_pagadas_dia"] += 1
                cliente["valor_pagadas_dia"] += row["valor"]
            elif estado == "Pagada anticipadamente":
                cliente["cant_pagadas_anticipada"] += 1
                cliente["valor_pagadas_anticipada"] += row["valor"]
            elif estado == "Pagada atrasada":
                cliente["cant_pagadas_atrasada"] += 1
                cliente["valor_pagadas_atrasada"] += row["valor"]
            elif estado == "Sin abonos":
                cliente["cant_sin_abonos"] += 1

        clientes = sorted(
            por_cliente.values(), key=lambda x: (x["tercero"] or "").lower()
        )
        totales = {
            "cant_facturas": sum(c["cant_facturas"] for c in clientes),
            "valor": sum((c["valor"] for c in clientes), Decimal("0")),
            "saldo": sum((c["saldo"] for c in clientes), Decimal("0")),
            "cant_pagadas_dia": sum(c["cant_pagadas_dia"] for c in clientes),
            "valor_pagadas_dia": sum(
                (c["valor_pagadas_dia"] for c in clientes), Decimal("0")
            ),
            "cant_pagadas_anticipada": sum(
                c["cant_pagadas_anticipada"] for c in clientes
            ),
            "valor_pagadas_anticipada": sum(
                (c["valor_pagadas_anticipada"] for c in clientes), Decimal("0")
            ),
            "cant_pagadas_atrasada": sum(c["cant_pagadas_atrasada"] for c in clientes),
            "valor_pagadas_atrasada": sum(
                (c["valor_pagadas_atrasada"] for c in clientes), Decimal("0")
            ),
            "cant_sin_abonos": sum(c["cant_sin_abonos"] for c in clientes),
        }
        ctx = {
            **cls._base_pdf_context(request, p, rows),
            "titulo_informe": "HISTORIAL DE CARTERA POR CLIENTE",
            "clientes": clientes,
            "totales": totales,
        }
        fname = f"movimiento_total_cliente_{p.fecha_inicial:%Y%m%d}_{p.fecha_final:%Y%m%d}.pdf"
        return {"ctx": ctx, "filename_pdf": fname}

    @classmethod
    def generar_pdf_total_cliente(cls, request) -> FileResponse:
        b = cls.build_bundle_pdf_total_cliente(request)
        html_string = render_to_string(
            "pdf_templates/movimiento_total_cliente.html", b["ctx"]
        )
        return cls._pdf_response(html_string, b["filename_pdf"])

    @classmethod
    def build_bundle_pdf_cliente_factura(cls, request) -> Dict[str, Any]:
        cls._validate_permission(request.user)
        p = cls._parse_params(request.query_params)
        rows = cls._rows_with_estado(p)
        clientes, totales = cls._group_by_cliente_para_pdf(rows)
        ctx = {
            **cls._base_pdf_context(request, p, rows),
            "titulo_informe": "HISTORIAL DE CARTERA POR CLIENTE - FACTURA",
            "clientes": clientes,
            "totales": totales,
        }
        fname = f"movimiento_cliente_factura_{p.fecha_inicial:%Y%m%d}_{p.fecha_final:%Y%m%d}.pdf"
        return {"ctx": ctx, "filename_pdf": fname}

    @classmethod
    def generar_pdf_cliente_factura(cls, request) -> FileResponse:
        b = cls.build_bundle_pdf_cliente_factura(request)
        html_string = render_to_string(
            "pdf_templates/movimiento_cliente_factura.html", b["ctx"]
        )
        return cls._pdf_response(html_string, b["filename_pdf"])

    @classmethod
    def build_bundle_pdf_relacion_tipo(cls, request) -> Dict[str, Any]:
        cls._validate_permission(request.user)
        p = cls._parse_params(request.query_params)
        rows = cls._rows_with_estado(p)

        grupos: Dict[str, Dict[str, Any]] = {}
        for estado in _ESTADOS_RELACION:
            grupos[estado] = {
                "estado": estado,
                "rows": [],
                "cant": 0,
                "valor": Decimal("0"),
                "saldo": Decimal("0"),
            }
        for row in rows:
            estado = row["_estado_pago_tipo"]
            grp = grupos.setdefault(
                estado,
                {
                    "estado": estado,
                    "rows": [],
                    "cant": 0,
                    "valor": Decimal("0"),
                    "saldo": Decimal("0"),
                },
            )
            grp["rows"].append(row)
            grp["cant"] += 1
            grp["valor"] += row["valor"]
            grp["saldo"] += row["saldo"]

        grupos_ordenados = [
            grupos[e] for e in _ESTADOS_RELACION if grupos[e]["cant"] > 0
        ]
        totales = {
            "cant": sum(g["cant"] for g in grupos_ordenados),
            "valor": sum((g["valor"] for g in grupos_ordenados), Decimal("0")),
            "saldo": sum((g["saldo"] for g in grupos_ordenados), Decimal("0")),
        }
        ctx = {
            **cls._base_pdf_context(request, p, rows),
            "titulo_informe": "HISTORIAL FACTURAS POR TIPO",
            "grupos": grupos_ordenados,
            "totales": totales,
        }
        fname = f"movimiento_relacion_tipo_{p.fecha_inicial:%Y%m%d}_{p.fecha_final:%Y%m%d}.pdf"
        return {"ctx": ctx, "filename_pdf": fname}

    @classmethod
    def generar_pdf_relacion_tipo(cls, request) -> FileResponse:
        b = cls.build_bundle_pdf_relacion_tipo(request)
        html_string = render_to_string(
            "pdf_templates/movimiento_relacion_tipo.html", b["ctx"]
        )
        return cls._pdf_response(html_string, b["filename_pdf"])
