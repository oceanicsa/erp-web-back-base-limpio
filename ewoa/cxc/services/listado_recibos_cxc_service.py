"""Listado de recibos CxC en PDF (formato carta, informes estándar)."""

from __future__ import annotations

import logging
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
from ewoa.common.models.vendedor import Vendedores
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import ReciboCaja, ReciboCuentaBancaria, ReciboFacturaPagada
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)

TIPOS_DOC_VALIDOS = frozenset({"recibo", "nota_credito", "nota_debito"})
PRESENTACIONES = frozenset({"relacion", "pagos", "total-tercero"})
ESTADOS = frozenset({"todos", "activos", "anulados"})

TIPO_DOC_ETIQUETA = {
    "recibo": "Recibo",
    "nota_credito": "Nota crédito",
    "nota_debito": "Nota débito",
}

PRESENTACION_TITULO = {
    "relacion": "Listado de recibos — Relación",
    "pagos": "Listado de recibos — Pagos",
    "total-tercero": "Listado de recibos — Total por tercero",
}


@dataclass(frozen=True)
class ListadoRecibosParams:
    tipos_documento: Tuple[str, ...]
    fecha_inicial: date
    fecha_final: date
    prefijo: Optional[str]
    tercero_id: Optional[int]
    estado: str
    vendedores_ids: Tuple[int, ...]
    presentacion: str


class ListadoRecibosCxcService:
    """Genera PDF de listado de recibos según presentación (carta)."""

    @staticmethod
    def _validate_permission(user) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm("cxc.view_recibocaja")
        ):
            raise CxcCatalogoError(
                code="CXCREC_001",
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field="recibo",
                status_code=403,
            )

    @classmethod
    def _parse_lista_str(cls, qp, nombre: str) -> List[str]:
        vals = qp.getlist(nombre)
        if not vals and qp.get(nombre):
            vals = [x.strip() for x in str(qp.get(nombre)).split(",") if x.strip()]
        return [str(v).strip().lower() for v in vals if str(v).strip()]

    @classmethod
    def _parse_vendedores(cls, qp) -> Tuple[int, ...]:
        # No reutilizar _parse_lista_str: con vendedores=1%2C2, getlist devuelve ['1,2'] y habría
        # que partir por comas; si no, int("1,2") falla (H-011 / informes con varios vendedores).
        partes: List[str] = []
        for v in qp.getlist("vendedores"):
            s = str(v).strip()
            if not s:
                continue
            for pedazo in s.split(","):
                pedazo = pedazo.strip()
                if pedazo:
                    partes.append(pedazo)
        if not partes and qp.get("vendedores") not in (None, ""):
            for pedazo in str(qp.get("vendedores")).split(","):
                pedazo = pedazo.strip()
                if pedazo:
                    partes.append(pedazo)
        out: List[int] = []
        for x in partes:
            try:
                out.append(int(x))
            except ValueError:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="El parámetro vendedores debe contener solo números enteros.",
                    solution="Envíe ids de vendedor separados por coma o repitiendo el parámetro.",
                    field="vendedores",
                ) from None
        return tuple(out)

    @classmethod
    def _params_desde_request(cls, request) -> ListadoRecibosParams:
        qp = request.query_params
        tipos = cls._parse_lista_str(qp, "tipo_documento")
        if not tipos:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="Debe indicar al menos un tipo_documento.",
                solution="Use tipo_documento=recibo, nota_credito o nota_debito (repetido o separado por comas).",
                field="tipo_documento",
            )
        for t in tipos:
            if t not in TIPOS_DOC_VALIDOS:
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message=f"tipo_documento inválido: {t}.",
                    solution="Use recibo, nota_credito o nota_debito.",
                    field="tipo_documento",
                )

        fi_raw = qp.get("fecha_inicial")
        ff_raw = qp.get("fecha_final")
        if fi_raw in (None, "") or ff_raw in (None, ""):
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="fecha_inicial y fecha_final son requeridas.",
                solution="Envíe ambas fechas en formato YYYY-MM-DD.",
                field="fecha_inicial",
            )
        try:
            fecha_inicial = safe_parse_date(fi_raw)
            fecha_final = safe_parse_date(ff_raw)
        except ValueError as exc:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="Formato de fecha inválido.",
                solution="Use formato YYYY-MM-DD en fecha_inicial y fecha_final.",
                field="fecha_inicial",
            ) from exc
        if fecha_inicial > fecha_final:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="fecha_inicial no puede ser posterior a fecha_final.",
                solution="Ajuste el rango de fechas.",
                field="fecha_inicial",
            )

        presentacion = (qp.get("presentacion") or "").strip().lower()
        if presentacion == "total_tercero":
            presentacion = "total-tercero"
        if presentacion not in PRESENTACIONES:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="presentacion inválida o requerida.",
                solution="Use presentacion=relacion, pagos o total-tercero.",
                field="presentacion",
            )

        prefijo = qp.get("prefijo")
        if prefijo is not None and prefijo != "":
            prefijo = str(prefijo).strip()
        else:
            prefijo = None

        tercero_id: Optional[int] = None
        tr = qp.get("tercero")
        if tr not in (None, ""):
            try:
                tercero_id = int(tr)
            except (TypeError, ValueError):
                raise CxcCatalogoError(
                    code="TER_003",
                    message="El parámetro tercero debe ser numérico.",
                    solution="Envíe el id del tercero.",
                    field="tercero",
                ) from None

        estado = (qp.get("estado") or "todos").strip().lower()
        if estado not in ESTADOS:
            raise CxcCatalogoError(
                code="CXCREC_006",
                message="estado inválido.",
                solution="Use estado=todos, activos o anulados.",
                field="estado",
            )

        vendedores_ids = cls._parse_vendedores(qp)

        return ListadoRecibosParams(
            tipos_documento=tuple(tipos),
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            prefijo=prefijo,
            tercero_id=tercero_id,
            estado=estado,
            vendedores_ids=vendedores_ids,
            presentacion=presentacion,
        )

    @classmethod
    def _queryset(cls, p: ListadoRecibosParams) -> QuerySet[ReciboCaja]:
        qs = (
            ReciboCaja.objects.filter(
                fecha__gte=p.fecha_inicial,
                fecha__lte=p.fecha_final,
                tipo_documento_recibo__in=p.tipos_documento,
            )
            .select_related("bodega", "tercero")
            .prefetch_related(
                Prefetch(
                    "cuentas_bancarias",
                    queryset=ReciboCuentaBancaria.objects.select_related(
                        "cuenta_bancaria_caja__banco_caja",
                        "forma_pago",
                    ),
                ),
                Prefetch(
                    "facturas_pagadas",
                    queryset=ReciboFacturaPagada.objects.select_related("documento"),
                ),
            )
            .order_by("bodega__prefijo", "numero_recibo")
        )
        if p.prefijo:
            qs = qs.filter(bodega__prefijo__iexact=p.prefijo)
        if p.tercero_id is not None:
            qs = qs.filter(tercero_id=p.tercero_id)
        if p.estado == "activos":
            qs = qs.filter(anulado=False)
        elif p.estado == "anulados":
            qs = qs.filter(anulado=True)
        if p.vendedores_ids:
            qs = qs.filter(
                facturas_pagadas__documento__vendedor_id__in=p.vendedores_ids
            ).distinct()
        return qs

    @staticmethod
    def _valor_recibido_recibo(recibo: ReciboCaja) -> Decimal:
        total = Decimal("0")
        for c in recibo.cuentas_bancarias.all():
            total += c.valor_recibido
        return total

    @staticmethod
    def _etiqueta_linea_cobro(c: ReciboCuentaBancaria) -> Tuple[str, str]:
        cuenta = c.cuenta_bancaria_caja
        if cuenta is not None:
            banco = getattr(cuenta.banco_caja, "descripcion", "") or ""
            num = getattr(cuenta, "numero_cuenta", "") or ""
            return banco, num
        forma = c.forma_pago
        if forma is not None:
            return getattr(forma, "descripcion", "") or "—", ""
        return "—", ""

    @staticmethod
    def _cuentas_texto(recibo: ReciboCaja) -> str:
        partes: List[str] = []
        for c in recibo.cuentas_bancarias.all():
            banco, num = ListadoRecibosCxcService._etiqueta_linea_cobro(c)
            etiqueta = " ".join(v for v in [banco, num] if v).strip() or banco
            partes.append(f"{etiqueta}: {formato_colombiano(c.valor_recibido, 2)}")
        return "; ".join(partes) if partes else "—"

    @staticmethod
    def _cuentas_texto_sin_valor(recibo: ReciboCaja) -> str:
        partes: List[str] = []
        for c in recibo.cuentas_bancarias.all():
            banco, num = ListadoRecibosCxcService._etiqueta_linea_cobro(c)
            partes.append(" ".join(v for v in [banco, num] if v).strip() or banco)
        return "; ".join(partes) if partes else "—"

    @staticmethod
    def _fmt_date(valor: date) -> str:
        return valor.strftime("%d/%m/%Y")

    @classmethod
    def _filtros_display(cls, p: ListadoRecibosParams) -> Dict[str, Any]:
        tipos_txt = ", ".join(TIPO_DOC_ETIQUETA.get(t, t) for t in p.tipos_documento)
        out: Dict[str, Any] = {
            "fecha_inicial": cls._fmt_date(p.fecha_inicial),
            "fecha_final": cls._fmt_date(p.fecha_final),
            "tipos_documento": tipos_txt,
            "presentacion": PRESENTACION_TITULO.get(p.presentacion, p.presentacion),
            "estado": p.estado,
        }
        if p.prefijo:
            out["prefijo"] = p.prefijo
        if p.tercero_id is not None:
            t = (
                Tercero.objects.filter(id=p.tercero_id)
                .only("identificacion", "descripcion")
                .first()
            )
            if t:
                out["tercero"] = f"{t.identificacion} — {t.descripcion}"
            else:
                out["tercero"] = str(p.tercero_id)
        if p.vendedores_ids:
            nombres = list(
                Vendedores.objects.filter(id__in=p.vendedores_ids).values_list(
                    "nombre", flat=True
                )
            )
            out["vendedores"] = (
                ", ".join(str(n) for n in nombres)
                if nombres
                else ", ".join(str(i) for i in p.vendedores_ids)
            )
        return out

    @classmethod
    def _contexto_relacion(cls, recibos: Sequence[ReciboCaja]) -> Dict[str, Any]:
        filas: List[Dict[str, Any]] = []
        total_vr = Decimal("0")
        for r in recibos:
            vr = cls._valor_recibido_recibo(r)
            total_vr += vr
            filas.append(
                {
                    "prefijo": r.bodega.prefijo,
                    "numero": r.numero_recibo,
                    "fecha": r.fecha,
                    "tercero_nit": r.tercero.identificacion,
                    "tercero_desc": r.tercero.descripcion,
                    "valor_recibido": vr,
                    "cuentas": cls._cuentas_texto(r),
                    "tipo_recibo": TIPO_DOC_ETIQUETA.get(
                        r.tipo_documento_recibo, r.tipo_documento_recibo
                    ),
                    "anulado": "Sí" if r.anulado else "",
                }
            )
        return {"filas": filas, "total_valor_recibido": total_vr}

    @classmethod
    def _contexto_pagos(cls, recibos: Sequence[ReciboCaja]) -> Dict[str, Any]:
        formas_map: Dict[str, Dict[str, Any]] = {}
        g_total_pagado = Decimal("0")
        g_total_desc = Decimal("0")
        g_total_rf = Decimal("0")
        g_total_rica = Decimal("0")
        g_total_recibido = Decimal("0")
        g_total_excedente = Decimal("0")

        for r in recibos:
            vr = cls._valor_recibido_recibo(r)
            excedente = r.valor_excedente or Decimal("0")
            g_total_recibido += vr
            g_total_excedente += excedente
            forma_pago = cls._cuentas_texto_sin_valor(r)
            tipo_doc = TIPO_DOC_ETIQUETA.get(
                r.tipo_documento_recibo, r.tipo_documento_recibo
            )

            forma = formas_map.setdefault(
                forma_pago,
                {
                    "forma_pago": forma_pago,
                    "tipos": {},
                    "sub_valor_recibido": Decimal("0"),
                    "sub_excedente": Decimal("0"),
                    "sub_pagado": Decimal("0"),
                    "sub_descuento": Decimal("0"),
                    "sub_retefuente": Decimal("0"),
                    "sub_reteica": Decimal("0"),
                },
            )
            forma["sub_valor_recibido"] += vr
            forma["sub_excedente"] += excedente

            tipo = forma["tipos"].setdefault(
                tipo_doc,
                {
                    "tipo_documento": tipo_doc,
                    "filas": [],
                    "sub_excedente": Decimal("0"),
                    "sub_pagado": Decimal("0"),
                    "sub_descuento": Decimal("0"),
                    "sub_retefuente": Decimal("0"),
                    "sub_reteica": Decimal("0"),
                },
            )
            tipo["sub_excedente"] += excedente

            filas_factura = list(r.facturas_pagadas.all())
            if not filas_factura:
                tipo["filas"].append(
                    {
                        "fecha": r.fecha,
                        "numero": f"{r.bodega.prefijo}-{r.numero_recibo}",
                        "tercero": f"{r.tercero.identificacion} — {r.tercero.descripcion}",
                        "valor_recibido": vr,
                        "excedente": excedente,
                        "valor_pagado": Decimal("0"),
                        "descuento": Decimal("0"),
                        "retefuente": Decimal("0"),
                        "reteica": Decimal("0"),
                        "anulado": r.anulado,
                    }
                )
                continue

            primera = True
            for fp in filas_factura:
                tipo["filas"].append(
                    {
                        "fecha": r.fecha,
                        "numero": f"{r.bodega.prefijo}-{r.numero_recibo}",
                        "tercero": f"{r.tercero.identificacion} — {r.tercero.descripcion}",
                        "valor_recibido": vr if primera else Decimal("0"),
                        "excedente": excedente if primera else Decimal("0"),
                        "valor_pagado": fp.valor_pagado,
                        "descuento": fp.valor_descuento,
                        "retefuente": fp.valor_retefuente,
                        "reteica": fp.valor_reteica,
                        "anulado": r.anulado,
                    }
                )
                primera = False
                tipo["sub_pagado"] += fp.valor_pagado
                tipo["sub_descuento"] += fp.valor_descuento
                tipo["sub_retefuente"] += fp.valor_retefuente
                tipo["sub_reteica"] += fp.valor_reteica
                forma["sub_pagado"] += fp.valor_pagado
                forma["sub_descuento"] += fp.valor_descuento
                forma["sub_retefuente"] += fp.valor_retefuente
                forma["sub_reteica"] += fp.valor_reteica
                g_total_pagado += fp.valor_pagado
                g_total_desc += fp.valor_descuento
                g_total_rf += fp.valor_retefuente
                g_total_rica += fp.valor_reteica

        formas = []
        for key in sorted(formas_map.keys(), key=lambda x: x.lower()):
            forma = formas_map[key]
            tipos = list(forma["tipos"].values())
            tipos.sort(key=lambda x: x["tipo_documento"].lower())
            forma["tipos"] = tipos
            forma["mostrar_subtotal_tipo"] = len(tipos) > 1
            formas.append(forma)

        return {
            "formas": formas,
            "gran_pagado": g_total_pagado,
            "gran_descuento": g_total_desc,
            "gran_retefuente": g_total_rf,
            "gran_reteica": g_total_rica,
            "gran_valor_recibido": g_total_recibido,
            "gran_excedente": g_total_excedente,
        }

    @classmethod
    def _contexto_total_tercero(cls, recibos: Sequence[ReciboCaja]) -> Dict[str, Any]:
        acum: Dict[int, Dict[str, Any]] = {}
        for r in recibos:
            vr = cls._valor_recibido_recibo(r)
            tid = r.tercero_id
            if tid not in acum:
                acum[tid] = {
                    "tercero_nit": r.tercero.identificacion,
                    "tercero_desc": r.tercero.descripcion,
                    "valor_recibido": Decimal("0"),
                }
            acum[tid]["valor_recibido"] += vr
        filas = sorted(acum.values(), key=lambda x: (x["tercero_desc"] or "").lower())
        total = sum((x["valor_recibido"] for x in filas), Decimal("0"))
        return {"filas": filas, "total_valor_recibido": total}

    @classmethod
    def build_informe_bundle(cls, request) -> Dict[str, Any]:
        """
        Contexto y metadatos del listado (PDF / Excel), misma consulta que ``generar_pdf``.

        Returns:
            dict con: ``ctx``, ``template``, ``filename_pdf``, ``presentacion``
        """
        cls._validate_permission(request.user)
        p = cls._params_desde_request(request)
        qs = cls._queryset(p)
        recibos = list(qs)

        filtros = cls._filtros_display(p)
        empresa = DocumentoImpresionService.get_datos_empresa(request)
        logo = DocumentoImpresionService.get_logo(request)
        ctx_base = {
            "empresa": empresa,
            "logo_base64": logo,
            "fecha_generacion": timezone.localtime(timezone.now()),
            "filtros": filtros,
            "titulo_informe": PRESENTACION_TITULO[p.presentacion],
            "sin_datos": len(recibos) == 0,
        }

        if p.presentacion == "relacion":
            tpl = "pdf_templates/listado_recibos_relacion.html"
            ctx = {**ctx_base, **cls._contexto_relacion(recibos)}
        elif p.presentacion == "pagos":
            tpl = "pdf_templates/listado_recibos_pagos.html"
            ctx = {**ctx_base, **cls._contexto_pagos(recibos)}
        else:
            tpl = "pdf_templates/listado_recibos_total_tercero.html"
            ctx = {**ctx_base, **cls._contexto_total_tercero(recibos)}

        fi = p.fecha_inicial.strftime("%Y%m%d")
        ff = p.fecha_final.strftime("%Y%m%d")
        filename_pdf = (
            f"listado_recibos_{p.presentacion.replace('-', '_')}_{fi}_{ff}.pdf"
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
        html_string = render_to_string(b["template"], ctx)
        try:
            pdf_bytes = HTML(string=html_string).write_pdf()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error al generar PDF listado recibos CxC")
            raise CxcCatalogoError(
                code="CXCREC_500",
                message="Ocurrió un error al generar el PDF del listado de recibos.",
                solution=(
                    "Intente nuevamente. Si el problema persiste, "
                    "contacte al administrador del sistema."
                ),
                field="pdf",
                status_code=500,
            ) from exc

        fname = b["filename_pdf"]
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp
