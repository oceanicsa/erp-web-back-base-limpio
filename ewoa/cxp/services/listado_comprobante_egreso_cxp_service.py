"""Listado de comprobantes de egreso CxP en PDF (formato carta)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Sequence, Tuple

from django.db.models import Prefetch, QuerySet
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.models.tercero import Tercero
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import (
    EgresoCuentaBancaria,
    EgresoObligacionPagada,
    EgresoPago,
    TipoDocumentoEgresoChoices,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.formatters import formato_colombiano

TIPOS_DOC_VALIDOS = frozenset({"comprobante-egreso", "nota_credito"})
PRESENTACIONES = frozenset({"relacion", "pagos", "total-tercero"})
ESTADOS = frozenset({"todos", "activos", "anulados"})

TIPO_DOC_ETIQUETA = {
    "comprobante-egreso": "Comprobante egreso",
    "nota_credito": "Nota crédito",
}

PRESENTACION_TITULO = {
    "relacion": "Listado de comprobantes — Relación",
    "pagos": "Listado de comprobantes — Pagos",
    "total-tercero": "Listado de comprobantes — Total por tercero",
}


@dataclass(frozen=True)
class ListadoComprobanteParams:
    tipos_documento: Tuple[str, ...]
    fecha_inicial: date
    fecha_final: date
    prefijo: Optional[str]
    tercero_id: Optional[int]
    estado: str
    presentacion: str


class ListadoComprobanteEgresoCxpService:
    @staticmethod
    def _validate_permission(user) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm("cxp.view_egresopago")
        ):
            raise CxpError(
                code="CXPEGR_001",
                message="No tiene permiso para listar comprobantes de egreso.",
                solution="Solicite permisos al administrador del sistema.",
                field="comprobante_egreso",
                status_code=403,
            )

    @staticmethod
    def _parse_lista_str(qp, nombre: str) -> List[str]:
        vals = qp.getlist(nombre)
        if not vals and qp.get(nombre):
            vals = [x.strip() for x in str(qp.get(nombre)).split(",") if x.strip()]
        return [str(v).strip().lower() for v in vals if str(v).strip()]

    @classmethod
    def _params_desde_request(cls, request) -> ListadoComprobanteParams:
        qp = (
            getattr(request, "query_params", None)
            or getattr(request, "GET", None)
            or {}
        )
        tipos = cls._parse_lista_str(qp, "tipo_documento")
        if not tipos:
            raise CxpError(
                code="CXPEGR_006",
                message="Debe indicar al menos un tipo_documento.",
                solution="Use tipo_documento=comprobante-egreso o nota_credito.",
                field="tipo_documento",
            )
        for t in tipos:
            if t not in TIPOS_DOC_VALIDOS:
                raise CxpError(
                    code="CXPEGR_006",
                    message=f"tipo_documento inválido: {t}.",
                    solution="Use comprobante-egreso o nota_credito.",
                    field="tipo_documento",
                )

        fi_raw = qp.get("fecha_inicial")
        ff_raw = qp.get("fecha_final")
        if fi_raw in (None, "") or ff_raw in (None, ""):
            raise CxpError(
                code="CXPEGR_006",
                message="fecha_inicial y fecha_final son requeridas.",
                solution="Envíe ambas fechas en formato YYYY-MM-DD.",
                field="fecha_inicial",
            )
        try:
            fecha_inicial = safe_parse_date(fi_raw)
            fecha_final = safe_parse_date(ff_raw)
        except ValueError as exc:
            raise CxpError(
                code="CXPEGR_006",
                message="Formato de fecha inválido.",
                solution="Use formato YYYY-MM-DD en fecha_inicial y fecha_final.",
                field="fecha_inicial",
            ) from exc
        if fecha_inicial > fecha_final:
            raise CxpError(
                code="CXPEGR_006",
                message="fecha_inicial no puede ser posterior a fecha_final.",
                solution="Ajuste el rango de fechas.",
                field="fecha_inicial",
            )

        presentacion = (qp.get("presentacion") or "").strip().lower()
        if presentacion == "total_tercero":
            presentacion = "total-tercero"
        if presentacion not in PRESENTACIONES:
            raise CxpError(
                code="CXPEGR_006",
                message="presentacion inválida o requerida.",
                solution="Use presentacion=relacion, pagos o total-tercero.",
                field="presentacion",
            )

        prefijo = qp.get("prefijo")
        prefijo = str(prefijo).strip() if prefijo not in (None, "") else None

        tercero_id: Optional[int] = None
        tr = qp.get("tercero")
        if tr not in (None, ""):
            try:
                tercero_id = int(tr)
            except (TypeError, ValueError):
                raise CxpError(
                    code="TER_003",
                    message="El parámetro tercero debe ser numérico.",
                    solution="Envíe el id del tercero.",
                    field="tercero",
                ) from None

        estado = (qp.get("estado") or "todos").strip().lower()
        if estado not in ESTADOS:
            raise CxpError(
                code="CXPEGR_006",
                message="estado inválido.",
                solution="Use estado=todos, activos o anulados.",
                field="estado",
            )

        return ListadoComprobanteParams(
            tipos_documento=tuple(tipos),
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            prefijo=prefijo,
            tercero_id=tercero_id,
            estado=estado,
            presentacion=presentacion,
        )

    @staticmethod
    def _tipos_enum(tipos: Sequence[str]) -> List[int]:
        out: List[int] = []
        for t in tipos:
            if t == "comprobante-egreso":
                out.append(TipoDocumentoEgresoChoices.PAGO_EGRESO)
            elif t == "nota_credito":
                out.append(TipoDocumentoEgresoChoices.NOTA_CREDITO)
        return out

    @classmethod
    def _queryset(cls, p: ListadoComprobanteParams) -> QuerySet[EgresoPago]:
        qs = (
            EgresoPago.objects.filter(
                fecha__gte=p.fecha_inicial,
                fecha__lte=p.fecha_final,
                tipo_documento_egreso__in=cls._tipos_enum(p.tipos_documento),
            )
            .select_related("bodega", "tercero")
            .prefetch_related(
                Prefetch(
                    "cuentas_bancarias",
                    queryset=EgresoCuentaBancaria.objects.select_related(
                        "cuenta_bancaria_caja__banco_caja"
                    ),
                ),
                Prefetch(
                    "obligaciones_pagadas",
                    queryset=EgresoObligacionPagada.objects.select_related("documento"),
                ),
            )
            .order_by("bodega__prefijo", "numero_egreso")
        )
        if p.prefijo:
            qs = qs.filter(bodega__prefijo__iexact=p.prefijo)
        if p.tercero_id is not None:
            qs = qs.filter(tercero_id=p.tercero_id)
        if p.estado == "activos":
            qs = qs.filter(anulado=False)
        elif p.estado == "anulados":
            qs = qs.filter(anulado=True)
        return qs

    @staticmethod
    def _tipo_recibo_texto(egreso: EgresoPago) -> str:
        if egreso.tipo_documento_egreso == TipoDocumentoEgresoChoices.NOTA_CREDITO:
            return "Nota crédito"
        return "Comprobante egreso"

    @staticmethod
    def _valor_pagado(egreso: EgresoPago) -> Decimal:
        return sum(
            (Decimal(str(o.valor_pagado)) for o in egreso.obligaciones_pagadas.all()),
            Decimal("0"),
        )

    @staticmethod
    def _cuentas_texto(egreso: EgresoPago) -> str:
        partes: List[str] = []
        for c in egreso.cuentas_bancarias.all():
            banco = getattr(c.cuenta_bancaria_caja.banco_caja, "descripcion", "") or ""
            num = getattr(c.cuenta_bancaria_caja, "numero_cuenta", "") or ""
            partes.append(f"{banco} {num}: {formato_colombiano(c.valor_pagado, 2)}")
        return "; ".join(partes) if partes else "—"

    @classmethod
    def _filas_relacion(
        cls, comprobantes: Sequence[EgresoPago]
    ) -> List[Dict[str, Any]]:
        filas: List[Dict[str, Any]] = []
        for e in comprobantes:
            ter: Optional[Tercero] = e.tercero
            filas.append(
                {
                    "prefijo": getattr(e.bodega, "prefijo", "") or "",
                    "numero": e.numero_egreso,
                    "fecha": e.fecha,
                    "tercero_nit": getattr(ter, "identificacion", "") or "",
                    "tercero_desc": getattr(ter, "descripcion", "") or "",
                    "valor_pagado": cls._valor_pagado(e),
                    "cuentas": cls._cuentas_texto(e),
                    "tipo": cls._tipo_recibo_texto(e),
                    "anulado": "Si" if e.anulado else "No",
                }
            )
        return filas

    @classmethod
    def _filas_total_tercero(
        cls, comprobantes: Sequence[EgresoPago]
    ) -> List[Dict[str, Any]]:
        agg: Dict[int, Dict[str, Any]] = {}
        for e in comprobantes:
            ter = e.tercero
            if not ter:
                continue
            row = agg.setdefault(
                ter.id,
                {
                    "tercero_nit": ter.identificacion or "",
                    "tercero_desc": ter.descripcion or "",
                    "valor_pagado": Decimal("0"),
                },
            )
            row["valor_pagado"] += cls._valor_pagado(e)
        filas = list(agg.values())
        filas.sort(key=lambda x: (x["tercero_desc"] or "").lower())
        return filas

    @classmethod
    def _filas_pagos(cls, comprobantes: Sequence[EgresoPago]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for e in comprobantes:
            ter = e.tercero
            obligaciones = []
            for o in e.obligaciones_pagadas.all():
                doc = o.documento
                obligaciones.append(
                    {
                        "prefijo": getattr(doc, "prefijo", "") or "",
                        "numero": getattr(doc, "numero_documento", None),
                        "valor_pagado": o.valor_pagado,
                        "descuento": o.valor_descuento,
                        "retefuente": o.valor_retefuente,
                        "reteica": o.valor_reteica,
                    }
                )
            out.append(
                {
                    "prefijo": getattr(e.bodega, "prefijo", "") or "",
                    "numero": e.numero_egreso,
                    "fecha": e.fecha,
                    "tercero_nit": getattr(ter, "identificacion", "") or "",
                    "tercero_desc": getattr(ter, "descripcion", "") or "",
                    "valor_pagado": cls._valor_pagado(e),
                    "tipo": cls._tipo_recibo_texto(e),
                    "cuentas": cls._cuentas_texto(e),
                    "anulado": "Si" if e.anulado else "No",
                    "obligaciones": obligaciones,
                    "total_descuento": sum(
                        (Decimal(str(x["descuento"])) for x in obligaciones),
                        Decimal("0"),
                    ),
                    "total_retefuente": sum(
                        (Decimal(str(x["retefuente"])) for x in obligaciones),
                        Decimal("0"),
                    ),
                    "total_reteica": sum(
                        (Decimal(str(x["reteica"])) for x in obligaciones), Decimal("0")
                    ),
                }
            )
        return out

    @classmethod
    def _filtros_display(cls, p: ListadoComprobanteParams) -> Dict[str, Any]:
        tipos_txt = ", ".join(TIPO_DOC_ETIQUETA.get(t, t) for t in p.tipos_documento)
        ter = None
        if p.tercero_id:
            t = Tercero.objects.filter(id=p.tercero_id).first()
            ter = (
                f"{getattr(t, 'identificacion', '')} — {getattr(t, 'descripcion', '')}"
                if t
                else str(p.tercero_id)
            )
        return {
            "tipos_documento": tipos_txt,
            "presentacion": PRESENTACION_TITULO.get(p.presentacion, p.presentacion),
            "estado": p.estado,
            "fecha_inicial": p.fecha_inicial.strftime("%d/%m/%Y"),
            "fecha_final": p.fecha_final.strftime("%d/%m/%Y"),
            "prefijo": p.prefijo or "",
            "tercero": ter or "",
        }

    @classmethod
    def build_informe_bundle(cls, request) -> Dict[str, Any]:
        """
        Contexto del listado (PDF / Excel), misma consulta que ``generar_pdf``.

        Returns:
            dict con: ``ctx``, ``template``, ``filename_pdf``, ``presentacion``
        """
        cls._validate_permission(request.user)
        p = cls._params_desde_request(request)
        comprobantes = list(cls._queryset(p))
        filtros = cls._filtros_display(p)
        ctx: Dict[str, Any] = {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "filtros": filtros,
            "titulo_informe": PRESENTACION_TITULO[p.presentacion],
            "sin_datos": len(comprobantes) == 0,
        }

        if p.presentacion == "relacion":
            filas = cls._filas_relacion(comprobantes)
            ctx["filas"] = filas
            ctx["total_valor_pagado"] = sum(
                (x["valor_pagado"] for x in filas), Decimal("0")
            )
            tpl = "pdf_templates/listado_comprobantes_relacion.html"
        elif p.presentacion == "pagos":
            filas = cls._filas_pagos(comprobantes)
            ctx["filas"] = filas
            ctx["total_valor_pagado"] = sum(
                (x["valor_pagado"] for x in filas), Decimal("0")
            )
            ctx["total_descuento"] = sum(
                (x["total_descuento"] for x in filas), Decimal("0")
            )
            ctx["total_retefuente"] = sum(
                (x["total_retefuente"] for x in filas), Decimal("0")
            )
            ctx["total_reteica"] = sum(
                (x["total_reteica"] for x in filas), Decimal("0")
            )
            tpl = "pdf_templates/listado_comprobantes_pagos.html"
        else:
            filas = cls._filas_total_tercero(comprobantes)
            ctx["filas"] = filas
            ctx["total_valor_pagado"] = sum(
                (x["valor_pagado"] for x in filas), Decimal("0")
            )
            tpl = "pdf_templates/listado_comprobantes_total_tercero.html"

        fi = p.fecha_inicial.strftime("%Y%m%d")
        ff = p.fecha_final.strftime("%Y%m%d")
        filename_pdf = (
            f"listado_comprobantes_{p.presentacion.replace('-', '_')}_{fi}_{ff}.pdf"
        )
        return {
            "ctx": ctx,
            "template": tpl,
            "filename_pdf": filename_pdf,
            "presentacion": p.presentacion,
        }

    @classmethod
    def generar_pdf(cls, request) -> FileResponse:
        b = cls.build_informe_bundle(request)
        ctx = b["ctx"]
        tpl = b["template"]
        html_string = render_to_string(tpl, ctx)
        try:
            pdf_bytes = HTML(string=html_string).write_pdf()
        except Exception as exc:  # noqa: BLE001
            raise CxpError(
                code="CXPEGR_006",
                message="No fue posible generar el informe en PDF.",
                solution="Intente nuevamente. Si el problema continúa, contacte al administrador.",
                field="pdf",
                status_code=500,
            ) from exc

        fname = b["filename_pdf"]
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp
