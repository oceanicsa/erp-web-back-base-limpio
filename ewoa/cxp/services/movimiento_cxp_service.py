"""Servicio de consulta de movimiento de cuentas por pagar (CxP)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from django.db.models import Q
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import DocumentoCxp
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.utils.cartera_importacion_externo import (
    extraer_referencia_importacion,
)
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.request_parsers import parse_bool_param

_MODO_VALIDO = frozenset({"historico", "saldos-cxp", "saldos_cxp"})
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MovimientoCxpParams:
    fecha_inicial: date
    fecha_final: date
    fecha_inicial_vencimiento: Optional[date]
    fecha_final_vencimiento: Optional[date]
    prefijos: Tuple[str, ...]
    numero: Optional[int]
    terceros: Tuple[int, ...]
    formas_pago: Tuple[int, ...]
    ciudades: Tuple[int, ...]
    descripcion: str
    mostrar_obligaciones: bool
    mostrar_notas_credito: bool
    modo: str


class MovimientoCxpService:
    @staticmethod
    def _validate_permission(user) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm("inventory.view_documento")
        ):
            raise CxpError(
                code="DOCINV_001",
                message="No tiene permiso para consultar movimiento de cuentas por pagar.",
                solution="Solicite permisos al administrador del sistema.",
                field="movimiento_cxp",
                status_code=403,
            )

    @staticmethod
    def _parse_required_date(qp, field: str) -> date:
        raw = (qp.get(field) or "").strip()
        if not raw:
            raise CxpError(
                code="CXPEGR_006",
                message=f"El campo {field} es obligatorio.",
                solution=f"Envíe {field} en formato YYYY-MM-DD.",
                field=field,
            )
        try:
            return safe_parse_date(raw)
        except (ValueError, TypeError):
            raise CxpError(
                code="CXPEGR_006",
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
        except (ValueError, TypeError):
            raise CxpError(
                code="CXPEGR_006",
                message=f"El campo {field} no tiene un formato válido.",
                solution=f"Use formato YYYY-MM-DD para {field}.",
                field=field,
            ) from None

    @staticmethod
    def _parse_int_list(qp, field: str) -> Tuple[int, ...]:
        raw_values = qp.getlist(field) if hasattr(qp, "getlist") else [qp.get(field)]
        parsed: List[int] = []
        for raw_value in raw_values:
            if raw_value in (None, ""):
                continue
            for chunk in str(raw_value).split(","):
                chunk = chunk.strip()
                if not chunk:
                    continue
                try:
                    parsed.append(int(chunk))
                except (TypeError, ValueError):
                    raise CxpError(
                        code="CXPEGR_006",
                        message=f"El campo {field} contiene valores no válidos.",
                        solution=f"Envíe ids enteros en {field} separados por coma.",
                        field=field,
                    ) from None
        return tuple(parsed)

    @staticmethod
    def _parse_str_list(qp, field: str) -> Tuple[str, ...]:
        raw_values = qp.getlist(field) if hasattr(qp, "getlist") else [qp.get(field)]
        parsed: List[str] = []
        for raw_value in raw_values:
            if raw_value in (None, ""):
                continue
            for chunk in str(raw_value).split(","):
                chunk = chunk.strip()
                if chunk:
                    parsed.append(chunk)
        return tuple(parsed)

    @classmethod
    def _parse_params(cls, qp) -> MovimientoCxpParams:
        fecha_inicial = cls._parse_required_date(qp, "fecha_inicial")
        fecha_final = cls._parse_required_date(qp, "fecha_final")
        if fecha_inicial > fecha_final:
            raise CxpError(
                code="CXPEGR_006",
                message="fecha_inicial no puede ser mayor a fecha_final.",
                solution="Ajuste el rango de fechas para la consulta del movimiento.",
                field="fecha_inicial",
            )

        fi_v = cls._parse_optional_date(qp, "fecha_inicial_vencimiento")
        ff_v = cls._parse_optional_date(qp, "fecha_final_vencimiento")
        if fi_v and ff_v and fi_v > ff_v:
            raise CxpError(
                code="CXPEGR_006",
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
                raise CxpError(
                    code="CXPEGR_006",
                    message="El campo numero debe ser numérico.",
                    solution="Envíe un número de documento válido.",
                    field="numero",
                ) from None

        modo = ((qp.get("modo") or "historico").strip().lower()).replace("ó", "o")
        if modo not in _MODO_VALIDO:
            raise CxpError(
                code="CXPEGR_006",
                message="El campo modo no es válido.",
                solution="Use modo=historico o modo=saldos-cxp.",
                field="modo",
            )
        modo = "saldos-cxp" if modo == "saldos_cxp" else modo

        mostrar_obligaciones = parse_bool_param(
            qp, "mostrar_obligaciones", default=True
        )
        mostrar_notas_credito = parse_bool_param(
            qp, "mostrar_notas_credito", default=True
        )
        if not mostrar_obligaciones and not mostrar_notas_credito:
            raise CxpError(
                code="CXPEGR_006",
                message="Debe mostrar al menos obligaciones o notas crédito.",
                solution=(
                    "Envíe mostrar_obligaciones=true, mostrar_notas_credito=true "
                    "o ambos."
                ),
                field="mostrar_obligaciones",
            )

        return MovimientoCxpParams(
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            fecha_inicial_vencimiento=fi_v,
            fecha_final_vencimiento=ff_v,
            prefijos=tuple(x.upper() for x in cls._parse_str_list(qp, "prefijos")),
            numero=numero,
            terceros=cls._parse_int_list(qp, "terceros"),
            formas_pago=cls._parse_int_list(qp, "formas_pago"),
            ciudades=cls._parse_int_list(qp, "ciudades"),
            descripcion=(qp.get("descripcion") or "").strip(),
            mostrar_obligaciones=mostrar_obligaciones,
            mostrar_notas_credito=mostrar_notas_credito,
            modo=modo,
        )

    @classmethod
    def _query_documentos(cls, p: MovimientoCxpParams) -> List[DocumentoCxp]:
        clases: List[int] = []
        if p.mostrar_obligaciones:
            clases.append(TipoDocumentoConstants.CLASE_FACTURA_COMPRA)
            clases.append(TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXP)
        if p.mostrar_notas_credito:
            clases.append(TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA)

        qs = (
            DocumentoCxp.objects.select_related(
                "documento__tipo_de_documento",
                "documento__tercero__ciudad",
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
            qs = qs.filter(documento__tercero_id__in=p.terceros)
        if p.formas_pago:
            qs = qs.filter(forma_de_pago_id__in=p.formas_pago)
        if p.ciudades:
            qs = qs.filter(documento__tercero__ciudad_id__in=p.ciudades)
        if p.descripcion:
            qs = qs.filter(
                Q(documento__observaciones__icontains=p.descripcion)
                | Q(documento__documento_externo__icontains=p.descripcion)
            )
        if p.modo == "saldos-cxp":
            qs = qs.filter(saldo__gt=Decimal("0"))
        return list(qs)

    @staticmethod
    def _build_rows(documentos: List[DocumentoCxp]) -> List[Dict[str, Any]]:
        hoy = timezone.localdate()
        rows: List[Dict[str, Any]] = []
        for doc_cxp in documentos:
            doc = doc_cxp.documento
            tercero = doc.tercero
            ciudad = getattr(tercero, "ciudad", None) if tercero else None
            dias_emitido = (hoy - doc.fecha).days
            dias_vencido = max((hoy - doc_cxp.fecha_vencimiento).days, 0)
            referencia_importacion = extraer_referencia_importacion(
                doc.documento_externo or ""
            )
            numero_obligacion = referencia_importacion or (
                f"{doc.prefijo}-{doc.numero_documento}"
            )
            rows.append(
                {
                    "id": doc.id,
                    "tipo": getattr(doc.tipo_de_documento, "codigo", ""),
                    "numero_obligacion": numero_obligacion,
                    "fecha": doc.fecha,
                    "dias_emitido": dias_emitido,
                    "fecha_vencimiento": doc_cxp.fecha_vencimiento,
                    "dias_vencido": dias_vencido,
                    "nit": getattr(tercero, "identificacion", ""),
                    "tercero": getattr(tercero, "descripcion", ""),
                    "forma_pago": getattr(doc_cxp.forma_de_pago, "descripcion", ""),
                    "ciudad": getattr(ciudad, "descripcion", ""),
                    "descripcion": doc.observaciones or "",
                    "valor": doc_cxp.valor_obligacion,
                    "saldo": doc_cxp.saldo,
                }
            )
        return rows

    @classmethod
    def consultar(cls, user, query_params) -> Dict[str, Any]:
        cls._validate_permission(user)
        params = cls._parse_params(query_params)
        documentos = cls._query_documentos(params)
        rows = cls._build_rows(documentos)
        return {"message": "Movimiento Cuentas Por Pagar", "data": rows}

    @classmethod
    def build_bundle_pdf_consulta(cls, request) -> Dict[str, Any]:
        """
        Contexto del informe de movimiento CxP (PDF / Excel), misma consulta que ``generar_pdf_consulta``.

        Returns:
            dict con ``ctx`` y ``filename_pdf``.
        """
        cls._validate_permission(request.user)
        params = cls._parse_params(request.query_params)
        documentos = cls._query_documentos(params)
        rows = cls._build_rows(documentos)
        totales = {
            "cant": len(rows),
            "valor": sum((r["valor"] for r in rows), Decimal("0")),
            "saldo": sum((r["saldo"] for r in rows), Decimal("0")),
        }
        ctx = {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "titulo_informe": "Movimiento cuentas por pagar",
            "filtros": {
                "fecha_inicial": params.fecha_inicial,
                "fecha_final": params.fecha_final,
                "modo": params.modo,
            },
            "rows": rows,
            "totales": totales,
            "sin_datos": len(rows) == 0,
        }
        filename_pdf = f"movimiento_cxp_{params.fecha_inicial:%Y%m%d}_{params.fecha_final:%Y%m%d}.pdf"
        return {"ctx": ctx, "filename_pdf": filename_pdf}

    @classmethod
    def generar_pdf_consulta(cls, request) -> FileResponse:
        bundle = cls.build_bundle_pdf_consulta(request)
        ctx = bundle["ctx"]
        html_string = render_to_string("pdf_templates/informe_movimiento_cxp.html", ctx)
        try:
            pdf_bytes = HTML(string=html_string).write_pdf()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error al generar PDF de movimiento CxP")
            raise CxpError(
                code="CXPEGR_006",
                message="Ocurrió un error al generar el PDF del movimiento CxP.",
                solution="Intente nuevamente. Si persiste, contacte al administrador.",
                field="pdf",
                status_code=500,
            ) from exc
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{bundle["filename_pdf"]}"'
        return response
