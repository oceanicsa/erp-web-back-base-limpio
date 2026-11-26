"""Servicio de informe PDF de obligaciones por edades CxP."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any, Dict, List, Optional, Sequence, Tuple

from django.db.models import Sum
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.models.tercero import Tercero, TipoTercero
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import DocumentoCxp, EgresoObligacionPagada, SaldoCxp
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.utils.cartera_edades_buckets import (
    PLAZOS_CARTERA_EDADES,
    PLAZOS_CARTERA_EDADES_DISPLAY,
    bucket_index,
    bucket_labels,
)
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.request_parsers import parse_int_param, parse_str_param

PRESENTACIONES_VALIDAS = frozenset({"todo", "sin-vencer", "vencidos"})
PLAZOS_DEFECTO: Tuple[int, ...] = PLAZOS_CARTERA_EDADES
logger = logging.getLogger(__name__)


def _fin_de_mes(valor: date) -> date:
    if valor.month == 12:
        return date(valor.year, 12, 31)
    return date(valor.year, valor.month + 1, 1) - date.resolution


@dataclass(frozen=True)
class _ParamsCxpEdades:
    fecha_corte: date
    presentacion: str
    tercero_id: Optional[int]
    bodega_id: Optional[int]
    tipo_tercero_id: Optional[int]
    plazos: Tuple[int, ...]
    dias_vencidos: Optional[int]
    saldo_mayor_a: Optional[Decimal]

    @property
    def periodo_anio(self) -> int:
        return self.fecha_corte.year

    @property
    def periodo_mes(self) -> int:
        return self.fecha_corte.month

    @property
    def fecha_inicio_mes(self) -> date:
        return date(self.fecha_corte.year, self.fecha_corte.month, 1)

    @property
    def es_cierre_mes(self) -> bool:
        return self.fecha_corte == _fin_de_mes(self.fecha_corte)


class CuentasPorPagarEdadesService:
    @staticmethod
    def _validate_permissions(user) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm("inventory.view_documento")
        ):
            raise CxpError(
                code="DOCINV_001",
                message="No tiene permiso para consultar este informe.",
                solution="Solicite permisos al administrador del sistema.",
                field="cuentas_por_pagar_edades",
                status_code=403,
            )

    @classmethod
    def _parse_required_date(cls, query_params, field: str) -> date:
        raw = (query_params.get(field) or "").strip()
        if not raw:
            raise CxpError(
                code="CXPEGR_006",
                message="Debe indicar la fecha de corte.",
                solution="Envíe la fecha de corte en formato YYYY-MM-DD.",
                field=field,
            )
        try:
            return safe_parse_date(raw)
        except (ValueError, TypeError):
            raise CxpError(
                code="CXPEGR_006",
                message="La fecha de corte no tiene un formato válido.",
                solution="Use el formato YYYY-MM-DD para la fecha de corte.",
                field=field,
            ) from None

    @classmethod
    def _parse_optional_int(cls, query_params, field: str) -> Optional[int]:
        raw = query_params.get(field)
        if raw in (None, ""):
            return None
        value = parse_int_param(query_params, field, default=None)
        if value is None:
            raise CxpError(
                code="CXPEGR_006",
                message=f"El valor de {field} no es válido.",
                solution=f"Envíe un número válido para {field}.",
                field=field,
            )
        return value

    @staticmethod
    def _parse_presentacion(query_params) -> str:
        presentacion = parse_str_param(query_params, "presentacion", default="") or ""
        presentacion = presentacion.lower()
        if presentacion not in PRESENTACIONES_VALIDAS:
            raise CxpError(
                code="CXPEGR_006",
                message="Debe indicar cómo quiere ver las obligaciones.",
                solution="Use presentacion=todo, sin-vencer o vencidos.",
                field="presentacion",
            )
        return presentacion

    @staticmethod
    def _parse_int_list_strict(query_params, field: str) -> Tuple[int, ...]:
        if hasattr(query_params, "getlist"):
            raw_values = query_params.getlist(field)
        else:
            raw_single = query_params.get(field)
            raw_values = [raw_single] if raw_single not in (None, "") else []
        if not raw_values:
            return tuple()
        parsed: List[int] = []
        for raw_value in raw_values:
            for chunk in str(raw_value).split(","):
                chunk = chunk.strip()
                if not chunk:
                    continue
                try:
                    parsed.append(int(chunk))
                except (TypeError, ValueError):
                    raise CxpError(
                        code="CXPEGR_006",
                        message=f"El valor de {field} no es válido.",
                        solution=f"Envíe números enteros separados por coma en {field}.",
                        field=field,
                    ) from None
        return tuple(parsed)

    @classmethod
    def _parse_plazos(cls, query_params) -> Tuple[int, ...]:
        return PLAZOS_DEFECTO

    @staticmethod
    def _parse_saldo_mayor_a(query_params) -> Optional[Decimal]:
        raw = query_params.get("saldo_mayor_a")
        if raw in (None, ""):
            return None
        try:
            valor = Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError):
            raise CxpError(
                code="CXPEGR_006",
                message="El saldo mínimo no es válido.",
                solution="Envíe un número válido en saldo_mayor_a.",
                field="saldo_mayor_a",
            ) from None
        if valor < Decimal("0"):
            raise CxpError(
                code="CXPEGR_006",
                message="El saldo mínimo no puede ser negativo.",
                solution="Envíe un valor mayor o igual a cero en saldo_mayor_a.",
                field="saldo_mayor_a",
            )
        return valor

    @classmethod
    def _parse_params(cls, query_params) -> _ParamsCxpEdades:
        fecha_corte = cls._parse_required_date(query_params, "fecha_corte")
        presentacion = cls._parse_presentacion(query_params)
        dias_vencidos = cls._parse_optional_int(query_params, "dias_vencidos")
        if dias_vencidos is not None and dias_vencidos < 0:
            raise CxpError(
                code="CXPEGR_006",
                message="Los días vencidos no pueden ser negativos.",
                solution="Envíe un valor mayor o igual a cero en días vencidos.",
                field="dias_vencidos",
            )
        return _ParamsCxpEdades(
            fecha_corte=fecha_corte,
            presentacion=presentacion,
            tercero_id=cls._parse_optional_int(query_params, "tercero"),
            bodega_id=cls._parse_optional_int(query_params, "bodega"),
            tipo_tercero_id=cls._parse_optional_int(query_params, "tipo_tercero"),
            plazos=cls._parse_plazos(query_params),
            dias_vencidos=dias_vencidos,
            saldo_mayor_a=cls._parse_saldo_mayor_a(query_params),
        )

    @staticmethod
    def _resolver_prefijo_bodega(bodega_id: Optional[int]) -> Optional[str]:
        if bodega_id is None:
            return None
        bodega = Bodega.objects.filter(id=bodega_id).only("prefijo").first()
        if not bodega:
            raise CxpError(
                code="BOD_003",
                message="La bodega seleccionada no existe.",
                solution="Verifique la bodega e intente nuevamente.",
                field="bodega",
            )
        return bodega.prefijo

    @classmethod
    def _query_documentos(
        cls, p: _ParamsCxpEdades, prefijo_bodega: Optional[str]
    ) -> List[DocumentoCxp]:
        qs = (
            DocumentoCxp.objects.select_related(
                "documento__tercero__tipo_tercero",
                "documento__tercero__ciudad",
                "documento__tipo_de_documento",
            )
            .prefetch_related("documento__tercero__telefonos_tercero")
            .filter(
                documento__anulado=False,
                documento__fecha__lte=p.fecha_corte,
                valor_obligacion__gt=0,
            )
            .order_by(
                "documento__tercero__descripcion",
                "documento__fecha",
                "documento__prefijo",
                "documento__numero_documento",
            )
        )
        if prefijo_bodega:
            qs = qs.filter(documento__prefijo__iexact=prefijo_bodega)
        if p.tercero_id is not None:
            qs = qs.filter(documento__tercero_id=p.tercero_id)
        if p.tipo_tercero_id is not None:
            qs = qs.filter(documento__tercero__tipo_tercero_id=p.tipo_tercero_id)
        return list(qs)

    @staticmethod
    def _periodo_anterior(anio: int, mes: int) -> Tuple[int, int]:
        if mes == 1:
            return anio - 1, 12
        return anio, mes - 1

    @classmethod
    def _build_saldo_map(
        cls, doc_ids: Sequence[int], anio: int, mes: int
    ) -> Dict[int, Decimal]:
        saldos = SaldoCxp.objects.filter(
            documento_id__in=doc_ids, anio=anio, mes=mes
        ).values("documento_id", "saldo")
        return {row["documento_id"]: row["saldo"] for row in saldos}

    @classmethod
    def _build_movs_mes_map(
        cls, doc_ids: Sequence[int], p: _ParamsCxpEdades
    ) -> Dict[int, Decimal]:
        movs = (
            EgresoObligacionPagada.objects.filter(
                documento_id__in=doc_ids,
                egreso_pago__fecha__gte=p.fecha_inicio_mes,
                egreso_pago__fecha__lte=p.fecha_corte,
                egreso_pago__anulado=False,
            )
            .values("documento_id")
            .annotate(total=Sum("valor_pagado"))
        )
        return {row["documento_id"]: row["total"] or Decimal("0") for row in movs}

    @classmethod
    def _calcular_saldo_documento(
        cls,
        doc_cxp: DocumentoCxp,
        p: _ParamsCxpEdades,
        saldo_cierre_map: Dict[int, Decimal],
        saldo_prev_map: Dict[int, Decimal],
        movs_mes_map: Dict[int, Decimal],
    ) -> Decimal:
        doc_id = doc_cxp.documento_id
        if p.es_cierre_mes:
            return saldo_cierre_map.get(doc_id, doc_cxp.saldo)
        if doc_cxp.documento.fecha < p.fecha_inicio_mes:
            base = saldo_prev_map.get(doc_id, Decimal("0"))
        else:
            base = doc_cxp.valor_obligacion
        return base - movs_mes_map.get(doc_id, Decimal("0"))

    @staticmethod
    def _telefono_tercero(tercero) -> str:
        manager = getattr(tercero, "telefonos_tercero", None)
        telefonos = list(manager.all()) if manager is not None else []
        if telefonos:
            return telefonos[0].telefono or ""
        return ""

    @staticmethod
    def _pct_sobre_saldo(parte: Decimal, saldo: Decimal) -> Decimal:
        if saldo is None or saldo <= 0:
            return Decimal("0.00")
        try:
            return (parte / saldo * Decimal("100")).quantize(Decimal("0.01"))
        except (InvalidOperation, ZeroDivisionError, TypeError):
            return Decimal("0.00")

    @classmethod
    def _build_data_context(
        cls,
        documentos: Sequence[DocumentoCxp],
        p: _ParamsCxpEdades,
        saldo_cierre_map: Dict[int, Decimal],
        saldo_prev_map: Dict[int, Decimal],
        movs_mes_map: Dict[int, Decimal],
    ) -> Dict[str, Any]:
        bucket_labels_list = bucket_labels()
        terceros_map: Dict[int, Dict[str, Any]] = {}
        total_general_valor = Decimal("0")
        total_general_saldo = Decimal("0")
        total_general_vencido = Decimal("0")
        total_general_a_vencer = Decimal("0")
        total_general_buckets = [Decimal("0") for _ in bucket_labels_list]

        for doc_cxp in documentos:
            saldo = cls._calcular_saldo_documento(
                doc_cxp,
                p,
                saldo_cierre_map=saldo_cierre_map,
                saldo_prev_map=saldo_prev_map,
                movs_mes_map=movs_mes_map,
            )
            if saldo <= Decimal("0"):
                continue
            if p.saldo_mayor_a is not None and saldo < p.saldo_mayor_a:
                continue

            doc = doc_cxp.documento
            tercero = doc.tercero
            if not tercero:
                continue

            dias_vencido = max((p.fecha_corte - doc_cxp.fecha_vencimiento).days, 0)
            esta_vencido = doc_cxp.fecha_vencimiento < p.fecha_corte
            if p.presentacion == "sin-vencer" and esta_vencido:
                continue
            if p.presentacion == "vencidos" and not esta_vencido:
                continue
            if p.dias_vencidos is not None and (
                not esta_vencido or dias_vencido < p.dias_vencidos
            ):
                continue

            bucket_values = [Decimal("0") for _ in bucket_labels_list]
            valor_vencido = Decimal("0")
            valor_a_vencer = Decimal("0")
            plazo_texto = "A vencer"
            if esta_vencido:
                bucket_idx = bucket_index(dias_vencido)
                bucket_values[bucket_idx] += saldo
                plazo_texto = bucket_labels_list[bucket_idx]
                valor_vencido = saldo
            else:
                valor_a_vencer = saldo

            row = {
                "prefijo": doc.prefijo,
                "numero": doc.numero_documento,
                "fecha": doc.fecha,
                "fecha_vencimiento": doc_cxp.fecha_vencimiento,
                "dias_vencido": dias_vencido,
                "valor": doc_cxp.valor_obligacion,
                "saldo": saldo,
                "plazo": plazo_texto,
                "valor_vencido": valor_vencido,
                "a_vencer": valor_a_vencer,
                "bucket_values": bucket_values,
            }

            ter = terceros_map.get(tercero.id)
            if not ter:
                ter = {
                    "id": tercero.id,
                    "nit": tercero.identificacion,
                    "descripcion": tercero.descripcion,
                    "telefono": cls._telefono_tercero(tercero),
                    "ciudad": getattr(
                        getattr(tercero, "ciudad", None), "descripcion", ""
                    ),
                    "tipo_tercero": getattr(
                        getattr(tercero, "tipo_tercero", None), "descripcion", ""
                    ),
                    "obligaciones": [],
                    "total_valor": Decimal("0"),
                    "total_saldo": Decimal("0"),
                    "total_vencido": Decimal("0"),
                    "total_a_vencer": Decimal("0"),
                    "total_buckets": [Decimal("0") for _ in bucket_labels_list],
                }
                terceros_map[tercero.id] = ter

            ter["obligaciones"].append(row)
            ter["total_valor"] += row["valor"]
            ter["total_saldo"] += row["saldo"]
            ter["total_vencido"] += row["valor_vencido"]
            ter["total_a_vencer"] += row["a_vencer"]
            for idx, val in enumerate(row["bucket_values"]):
                ter["total_buckets"][idx] += val

            total_general_valor += row["valor"]
            total_general_saldo += row["saldo"]
            total_general_vencido += row["valor_vencido"]
            total_general_a_vencer += row["a_vencer"]
            for idx, val in enumerate(row["bucket_values"]):
                total_general_buckets[idx] += val

        terceros = list(terceros_map.values())
        for tercero in terceros:
            tercero["obligaciones"].sort(key=lambda x: x["fecha"])
        terceros.sort(key=lambda x: (x["descripcion"] or "").lower())

        return {
            "bucket_labels": bucket_labels_list,
            "terceros": terceros,
            "sin_datos": len(terceros) == 0,
            "total_general_valor": total_general_valor,
            "total_general_saldo": total_general_saldo,
            "total_general_vencido": total_general_vencido,
            "total_general_a_vencer": total_general_a_vencer,
            "total_general_buckets": total_general_buckets,
            "pct_vencido_sobre_saldo": cls._pct_sobre_saldo(
                total_general_vencido, total_general_saldo
            ),
            "pct_a_vencer_sobre_saldo": cls._pct_sobre_saldo(
                total_general_a_vencer, total_general_saldo
            ),
        }

    @staticmethod
    def _build_filtros_display(p: _ParamsCxpEdades) -> Dict[str, Any]:
        tercero_desc = ""
        bodega_desc = ""
        tipo_tercero_desc = ""
        if p.tercero_id:
            tercero_desc = (
                Tercero.objects.filter(id=p.tercero_id)
                .values_list("descripcion", flat=True)
                .first()
                or ""
            )
        if p.bodega_id:
            bodega_desc = (
                Bodega.objects.filter(id=p.bodega_id)
                .values_list("descripcion", flat=True)
                .first()
                or ""
            )
        if p.tipo_tercero_id:
            tipo_tercero_desc = (
                TipoTercero.objects.filter(id=p.tipo_tercero_id)
                .values_list("descripcion", flat=True)
                .first()
                or ""
            )
        return {
            "fecha_corte": p.fecha_corte.strftime("%d/%m/%Y"),
            "presentacion": {
                "todo": "Todo",
                "sin-vencer": "Sin vencer",
                "vencidos": "Vencidos",
            }[p.presentacion],
            "tercero": tercero_desc,
            "bodega": bodega_desc,
            "tipo_tercero": tipo_tercero_desc,
            "plazos": PLAZOS_CARTERA_EDADES_DISPLAY,
            "dias_vencidos": p.dias_vencidos if p.dias_vencidos is not None else "",
            "saldo_mayor_a": p.saldo_mayor_a if p.saldo_mayor_a is not None else "",
        }

    @classmethod
    def build_report_context(cls, request) -> Dict[str, Any]:
        """
        Contexto completo del informe (mismo que usa el PDF).

        Reutilizable por exportadores (PDF, Excel).
        """
        cls._validate_permissions(request.user)
        p = cls._parse_params(request.query_params)
        prefijo_bodega = cls._resolver_prefijo_bodega(p.bodega_id)
        documentos = cls._query_documentos(p, prefijo_bodega)
        doc_ids = [d.documento_id for d in documentos]
        anio_prev, mes_prev = cls._periodo_anterior(p.periodo_anio, p.periodo_mes)
        saldo_cierre_map = cls._build_saldo_map(doc_ids, p.periodo_anio, p.periodo_mes)
        saldo_prev_map = cls._build_saldo_map(doc_ids, anio_prev, mes_prev)
        movs_mes_map = cls._build_movs_mes_map(doc_ids, p)

        data_ctx = cls._build_data_context(
            documentos,
            p,
            saldo_cierre_map=saldo_cierre_map,
            saldo_prev_map=saldo_prev_map,
            movs_mes_map=movs_mes_map,
        )
        return {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "filtros": cls._build_filtros_display(p),
            "titulo_informe": "Obligaciones por edades",
            "fecha_corte_archivo": p.fecha_corte.strftime("%Y%m%d"),
            **data_ctx,
        }

    @classmethod
    def generar_pdf(cls, request) -> FileResponse:
        ctx = cls.build_report_context(request)
        try:
            html_string = render_to_string(
                "pdf_templates/cxp_cuentas_por_pagar_edades.html", ctx
            )
            pdf_bytes = HTML(string=html_string).write_pdf()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error al generar PDF de obligaciones por edades CxP")
            raise CxpError(
                code="CXPEGR_006",
                message="Ocurrió un error al generar el PDF de obligaciones por edades.",
                solution="Intente nuevamente. Si el problema persiste, contacte al administrador.",
                field="pdf",
                status_code=500,
            ) from exc
        fname = f"cxp_edades_{ctx['fecha_corte_archivo']}.pdf"
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp
