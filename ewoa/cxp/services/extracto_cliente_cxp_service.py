"""Servicio de consulta de extracto de proveedores CxP."""

from __future__ import annotations

from collections import defaultdict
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
from ewoa.cxp.models import DocumentoCxp, EgresoObligacionPagada, SaldoCxp
from ewoa.cxp.models.egreso_pago import TipoDocumentoEgresoChoices
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.utils.cartera_importacion_externo import (
    extraer_referencia_importacion,
)
from ewoa.utils.request_parsers import parse_int_param

PRESENTACIONES_VALIDAS = frozenset(
    {"clientes", "cliente-factura", "pagos-abonos", "completo"}
)


@dataclass(frozen=True)
class _ParamsExtractoCxp:
    anio_inicial: int
    mes_inicial: int
    anio_final: int
    mes_final: int
    tercero_id: Optional[int]
    bodega_id: Optional[int]
    tipo_tercero_id: Optional[int]

    @property
    def fecha_inicial(self) -> date:
        return date(self.anio_inicial, self.mes_inicial, 1)

    @property
    def fecha_final(self) -> date:
        if self.mes_final == 12:
            return date(self.anio_final, 12, 31)
        return date(self.anio_final, self.mes_final + 1, 1) - date.resolution


class ExtractoClienteCxpService:
    _FIELD_LABELS = {
        "anio_inicial": "año inicial del extracto",
        "mes_inicial": "mes inicial del extracto",
        "anio_final": "año final del extracto",
        "mes_final": "mes final del extracto",
        "tercero": "proveedor (tercero)",
        "bodega": "bodega",
        "tipo_tercero": "tipo de tercero",
    }

    @classmethod
    def _field_label(cls, field: str) -> str:
        return cls._FIELD_LABELS.get(field, field.replace("_", " "))

    @staticmethod
    def _validate_permissions(user) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm("inventory.view_documento")
        ):
            raise CxpError(
                code="DOCINV_001",
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field="extracto_proveedor",
                status_code=403,
            )

    @classmethod
    def _parse_required_int(cls, query_params, field: str) -> int:
        raw = query_params.get(field)
        value = parse_int_param(query_params, field, default=None)
        field_label = cls._field_label(field)
        if raw in (None, ""):
            raise CxpError(
                code="CXPEGR_006",
                message=f"Debe indicar el {field_label}.",
                solution=f"Envíe un número válido para el {field_label}.",
                field=field,
            )
        if value is None:
            raise CxpError(
                code="CXPEGR_006",
                message=f"El valor de {field_label} no es válido.",
                solution=f"Envíe un número válido para el {field_label}.",
                field=field,
            )
        return value

    @classmethod
    def _parse_optional_int(cls, query_params, field: str) -> Optional[int]:
        raw = query_params.get(field)
        if raw in (None, ""):
            return None
        value = parse_int_param(query_params, field, default=None)
        if value is None:
            raise CxpError(
                code="CXPEGR_006",
                message=f"El valor de {cls._field_label(field)} no es válido.",
                solution=f"Envíe un número válido para el {cls._field_label(field)}.",
                field=field,
            )
        return value

    @classmethod
    def _parse_params(cls, query_params) -> _ParamsExtractoCxp:
        anio_inicial = cls._parse_required_int(query_params, "anio_inicial")
        mes_inicial = cls._parse_required_int(query_params, "mes_inicial")
        anio_final = cls._parse_required_int(query_params, "anio_final")
        mes_final = cls._parse_required_int(query_params, "mes_final")
        if mes_inicial < 1 or mes_inicial > 12:
            raise CxpError(
                code="CXPEGR_006",
                message="El mes inicial del extracto debe estar entre 1 y 12.",
                solution="Envíe un mes inicial válido (de enero=1 a diciembre=12).",
                field="mes_inicial",
            )
        if mes_final < 1 or mes_final > 12:
            raise CxpError(
                code="CXPEGR_006",
                message="El mes final del extracto debe estar entre 1 y 12.",
                solution="Envíe un mes final válido (de enero=1 a diciembre=12).",
                field="mes_final",
            )
        p = _ParamsExtractoCxp(
            anio_inicial=anio_inicial,
            mes_inicial=mes_inicial,
            anio_final=anio_final,
            mes_final=mes_final,
            tercero_id=cls._parse_optional_int(query_params, "tercero"),
            bodega_id=cls._parse_optional_int(query_params, "bodega"),
            tipo_tercero_id=cls._parse_optional_int(query_params, "tipo_tercero"),
        )
        if p.fecha_inicial > p.fecha_final:
            raise CxpError(
                code="CXPEGR_006",
                message="La fecha inicial del extracto no puede ser posterior a la fecha final.",
                solution="Revise el rango del extracto y use una fecha inicial menor o igual a la final.",
                field="anio_inicial",
            )
        return p

    @staticmethod
    def _periodo_anterior(anio: int, mes: int) -> Tuple[int, int]:
        if mes == 1:
            return anio - 1, 12
        return anio, mes - 1

    @staticmethod
    def _resolver_prefijo_bodega(bodega_id: Optional[int]) -> Optional[str]:
        if bodega_id is None:
            return None
        bodega = Bodega.objects.filter(id=bodega_id).only("prefijo").first()
        if not bodega:
            raise CxpError(
                code="BOD_003",
                message="Bodega no existe.",
                solution="Verifique la bodega enviada e intente nuevamente.",
                field="bodega",
            )
        return bodega.prefijo

    @staticmethod
    def _empty_response() -> Dict[str, Any]:
        return {"message": "Extracto de proveedores", "data": {"terceros": []}}

    @staticmethod
    def _build_response(terceros: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {"message": "Extracto de proveedores", "data": {"terceros": terceros}}

    @staticmethod
    def _query_documentos(p: _ParamsExtractoCxp, prefijo_bodega: Optional[str]):
        docs_qs = (
            DocumentoCxp.objects.select_related(
                "documento__tipo_de_documento",
                "documento__tercero",
                "forma_de_pago",
            )
            .filter(
                documento__anulado=False,
                documento__fecha__lte=p.fecha_final,
            )
            .order_by(
                "documento__tercero__descripcion",
                "documento__fecha",
                "documento__prefijo",
                "documento__numero_documento",
            )
        )
        if prefijo_bodega:
            docs_qs = docs_qs.filter(documento__prefijo__iexact=prefijo_bodega)
        if p.tercero_id is not None:
            docs_qs = docs_qs.filter(documento__tercero_id=p.tercero_id)
        if p.tipo_tercero_id is not None:
            docs_qs = docs_qs.filter(
                documento__tercero__tipo_tercero_id=p.tipo_tercero_id
            )
        return list(docs_qs)

    @staticmethod
    def _build_saldo_map(
        doc_ids: List[int], p: _ParamsExtractoCxp, anio_prev: int, mes_prev: int
    ) -> Dict[Tuple[int, int, int], Decimal]:
        saldos = (
            SaldoCxp.objects.filter(documento_id__in=doc_ids)
            .filter(
                Q(anio=anio_prev, mes=mes_prev) | Q(anio=p.anio_final, mes=p.mes_final)
            )
            .values("documento_id", "anio", "mes", "saldo")
        )
        out: Dict[Tuple[int, int, int], Decimal] = {}
        for s in saldos:
            out[(s["documento_id"], s["anio"], s["mes"])] = s["saldo"]
        return out

    @staticmethod
    def _build_movs_por_doc(
        doc_ids: List[int], p: _ParamsExtractoCxp
    ) -> Dict[int, List[EgresoObligacionPagada]]:
        movs = (
            EgresoObligacionPagada.objects.select_related("egreso_pago__bodega")
            .filter(
                documento_id__in=doc_ids,
                egreso_pago__fecha__gte=p.fecha_inicial,
                egreso_pago__fecha__lte=p.fecha_final,
            )
            .order_by("egreso_pago__fecha", "egreso_pago__numero_egreso")
        )
        out: Dict[int, List[EgresoObligacionPagada]] = defaultdict(list)
        for m in movs:
            out[m.documento_id].append(m)
        return out

    @staticmethod
    def _build_egresos_notas(
        movimientos: List[EgresoObligacionPagada],
    ) -> List[Dict[str, Any]]:
        return [
            {
                "id": x.egreso_pago_id,
                "bodega": x.egreso_pago.bodega_id,
                "bodega_desc": x.egreso_pago.bodega.descripcion,
                "prefijo": x.egreso_pago.bodega.prefijo,
                "numero_egreso": x.egreso_pago.numero_egreso,
                "numero_recibo": x.egreso_pago.numero_egreso,  # compatibilidad con template CxC
                "fecha": x.egreso_pago.fecha,
                "descripcion": x.egreso_pago.descripcion,
                "anulado": x.egreso_pago.anulado,
                "tipo_movimiento": (
                    "Nota crédito"
                    if x.egreso_pago.tipo_documento_egreso
                    == TipoDocumentoEgresoChoices.NOTA_CREDITO
                    else "Comprobante egreso"
                ),
                "valor_pagado": x.valor_pagado,
            }
            for x in movimientos
        ]

    @classmethod
    def _build_factura_payload(
        cls,
        documento_cxp: DocumentoCxp,
        p: _ParamsExtractoCxp,
        anio_prev: int,
        mes_prev: int,
        saldo_map: Dict[Tuple[int, int, int], Decimal],
        movimientos: List[EgresoObligacionPagada],
    ) -> Optional[Dict[str, Any]]:
        doc = documento_cxp.documento
        saldo_prev = saldo_map.get((doc.id, anio_prev, mes_prev), Decimal("0"))
        saldo_fin = saldo_map.get(
            (doc.id, p.anio_final, p.mes_final), documento_cxp.saldo
        )
        nuevos_creditos = (
            documento_cxp.valor_obligacion
            if p.fecha_inicial <= doc.fecha <= p.fecha_final
            else Decimal("0")
        )
        abonos = sum(
            (
                x.valor_pagado
                for x in movimientos
                if not getattr(x.egreso_pago, "anulado", False)
            ),
            Decimal("0"),
        )
        if (
            saldo_prev == Decimal("0")
            and nuevos_creditos == Decimal("0")
            and abonos == Decimal("0")
            and saldo_fin == Decimal("0")
        ):
            return None
        referencia_importacion = extraer_referencia_importacion(
            doc.documento_externo or ""
        )
        return {
            "id": documento_cxp.id,
            "tipo_documento_cod": getattr(doc.tipo_de_documento, "codigo", ""),
            "tipo_documento_desc": getattr(doc.tipo_de_documento, "descripcion", ""),
            "prefijo": "" if referencia_importacion else doc.prefijo,
            "numero": referencia_importacion or doc.numero_documento,
            "fecha": doc.fecha,
            "fecha_vencimiento": documento_cxp.fecha_vencimiento,
            "forma_pago_desc": getattr(documento_cxp.forma_de_pago, "descripcion", ""),
            "saldo_anterior": saldo_prev,
            "nuevos_creditos": nuevos_creditos,
            "abonos": abonos,
            "saldo_final": saldo_fin,
            "egresos_notas": cls._build_egresos_notas(movimientos),
            "recibos_notas": cls._build_egresos_notas(
                movimientos
            ),  # compatibilidad con template CxC
        }

    @staticmethod
    def _init_tercero_payload(tercero) -> Dict[str, Any]:
        descripcion = getattr(tercero, "descripcion", None) or getattr(
            tercero, "nombre_persona_o_empresa", ""
        )
        return {
            "id": tercero.id,
            "nit": tercero.identificacion,
            "descripcion": descripcion,
            "saldo_anterior": Decimal("0"),
            "nuevos_creditos": Decimal("0"),
            "abonos": Decimal("0"),
            "saldo_final": Decimal("0"),
            "facturas": [],
        }

    @staticmethod
    def _append_factura_to_tercero(
        ter: Dict[str, Any], factura: Dict[str, Any]
    ) -> None:
        ter["saldo_anterior"] += factura["saldo_anterior"]
        ter["nuevos_creditos"] += factura["nuevos_creditos"]
        ter["abonos"] += factura["abonos"]
        ter["saldo_final"] += factura["saldo_final"]
        ter["facturas"].append(factura)

    @classmethod
    def _build_terceros_payload(
        cls,
        documentos,
        p: _ParamsExtractoCxp,
        anio_prev: int,
        mes_prev: int,
        saldo_map: Dict[Tuple[int, int, int], Decimal],
        movs_por_doc: Dict[int, List[EgresoObligacionPagada]],
    ) -> List[Dict[str, Any]]:
        terceros_map: Dict[int, Dict[str, Any]] = {}
        for documento_cxp in documentos:
            doc = documento_cxp.documento
            tercero = doc.tercero
            if not tercero:
                continue
            movimientos = movs_por_doc.get(doc.id, [])
            factura = cls._build_factura_payload(
                documento_cxp=documento_cxp,
                p=p,
                anio_prev=anio_prev,
                mes_prev=mes_prev,
                saldo_map=saldo_map,
                movimientos=movimientos,
            )
            if not factura:
                continue
            tercero_payload = terceros_map.get(tercero.id)
            if not tercero_payload:
                tercero_payload = cls._init_tercero_payload(tercero)
                terceros_map[tercero.id] = tercero_payload
            cls._append_factura_to_tercero(tercero_payload, factura)
        terceros = list(terceros_map.values())
        terceros.sort(key=lambda x: (x["descripcion"] or "").lower())
        return terceros

    @classmethod
    def _obtener_terceros_data(cls, p: _ParamsExtractoCxp) -> List[Dict[str, Any]]:
        prefijo_bodega = cls._resolver_prefijo_bodega(p.bodega_id)
        anio_prev, mes_prev = cls._periodo_anterior(p.anio_inicial, p.mes_inicial)
        documentos = cls._query_documentos(p, prefijo_bodega)
        if not documentos:
            return []
        doc_ids = [d.documento_id for d in documentos]
        saldo_map = cls._build_saldo_map(doc_ids, p, anio_prev, mes_prev)
        movs_por_doc = cls._build_movs_por_doc(doc_ids, p)
        return cls._build_terceros_payload(
            documentos=documentos,
            p=p,
            anio_prev=anio_prev,
            mes_prev=mes_prev,
            saldo_map=saldo_map,
            movs_por_doc=movs_por_doc,
        )

    @classmethod
    def consultar(cls, user, query_params) -> Dict[str, Any]:
        cls._validate_permissions(user)
        p = cls._parse_params(query_params)
        terceros = cls._obtener_terceros_data(p)
        if not terceros:
            return cls._empty_response()
        return cls._build_response(terceros)

    @classmethod
    def _parse_presentacion(cls, query_params) -> str:
        raw = (query_params.get("presentacion") or "clientes").strip().lower()
        aliases = {
            "resumen": "clientes",
            "total-cliente": "clientes",
            "total_cliente": "clientes",
            "detalle": "cliente-factura",
            "cliente_factura": "cliente-factura",
            "pagos": "pagos-abonos",
            "pagos_abonos": "pagos-abonos",
        }
        presentacion = aliases.get(raw, raw)
        if presentacion not in PRESENTACIONES_VALIDAS:
            raise CxpError(
                code="CXPEGR_006",
                message="La presentación del extracto no es válida.",
                solution="Use presentacion=clientes, cliente-factura, pagos-abonos o completo.",
                field="presentacion",
            )
        return presentacion

    @staticmethod
    def _filtros_display(p: _ParamsExtractoCxp) -> Dict[str, str]:
        return {
            "fecha_inicial": p.fecha_inicial.strftime("%d/%m/%Y"),
            "fecha_final": p.fecha_final.strftime("%d/%m/%Y"),
            "tercero": str(p.tercero_id or ""),
            "bodega": str(p.bodega_id or ""),
            "tipo_tercero": str(p.tipo_tercero_id or ""),
        }

    @staticmethod
    def _context_clientes(terceros: List[Dict[str, Any]]) -> Dict[str, Any]:
        filas: List[Dict[str, Any]] = []
        for t in terceros:
            filas.append(
                {
                    "nit": t["nit"],
                    "cliente": t["descripcion"],
                    "cant_facturas": len(t["facturas"]),
                    "saldo_anterior": t["saldo_anterior"],
                    "nuevos_creditos": t["nuevos_creditos"],
                    "abonos": t["abonos"],
                    "saldo_final": t["saldo_final"],
                }
            )
        return {
            "filas": filas,
            "totales": {
                "cant_facturas": sum(x["cant_facturas"] for x in filas),
                "saldo_anterior": sum(
                    (x["saldo_anterior"] for x in filas), Decimal("0")
                ),
                "nuevos_creditos": sum(
                    (x["nuevos_creditos"] for x in filas), Decimal("0")
                ),
                "abonos": sum((x["abonos"] for x in filas), Decimal("0")),
                "saldo_final": sum((x["saldo_final"] for x in filas), Decimal("0")),
            },
        }

    @staticmethod
    def _context_cliente_factura(terceros: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {"terceros": terceros}

    @staticmethod
    def _context_pagos_abonos(
        terceros: List[Dict[str, Any]], numero_factura: Optional[int]
    ) -> Dict[str, Any]:
        filas: List[Dict[str, Any]] = []
        for t in terceros:
            for f in t["facturas"]:
                if numero_factura is not None and int(f["numero"]) != numero_factura:
                    continue
                for mov in f["egresos_notas"]:
                    filas.append(
                        {
                            "cliente_nit": t["nit"],
                            "cliente_desc": t["descripcion"],
                            "factura": f"{f['prefijo']}-{f['numero']}",
                            "tipo_factura": f["tipo_documento_cod"],
                            "prefijo": mov["prefijo"],
                            "numero_recibo": mov["numero_egreso"],
                            "fecha": mov["fecha"],
                            "observacion": mov["descripcion"],
                            "valor": mov["valor_pagado"],
                            "anulado": mov["anulado"],
                        }
                    )
        filas.sort(key=lambda x: (x["cliente_desc"] or "").lower(), reverse=False)
        return {
            "filas": filas,
            "totales": {"valor": sum((x["valor"] for x in filas), Decimal("0"))},
        }

    @classmethod
    def _base_pdf_context(
        cls,
        request,
        p: _ParamsExtractoCxp,
        presentacion: str,
        terceros: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        titulos = {
            "clientes": "Extracto de proveedores",
            "cliente-factura": "Extracto de proveedores - factura",
            "pagos-abonos": "Informe de pagos y abonos proveedores",
            "completo": "Extracto completo por proveedor",
        }
        return {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "filtros": cls._filtros_display(p),
            "titulo_informe": titulos[presentacion],
            "sin_datos": len(terceros) == 0,
            "presentacion": presentacion,
        }

    @classmethod
    def _render_pdf(
        cls, template_name: str, context: Dict[str, Any], filename: str
    ) -> FileResponse:
        try:
            html_string = render_to_string(template_name, context)
            pdf_bytes = HTML(string=html_string).write_pdf()
        except Exception as exc:  # noqa: BLE001
            raise CxpError(
                code="CXPEGR_006",
                message="Ocurrió un error al generar el PDF del extracto.",
                solution="Intente nuevamente. Si el problema persiste, contacte al administrador del sistema.",
                field="pdf",
                status_code=500,
            ) from exc
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{filename}"'
        return resp

    @classmethod
    def build_informe_bundle(cls, request) -> Dict[str, Any]:
        """
        Contexto y metadatos del informe (PDF / Excel), misma lógica que ``generar_pdf``.

        Returns:
            dict con: ``ctx``, ``template``, ``filename_pdf``, ``presentacion``
        """
        cls._validate_permissions(request.user)
        p = cls._parse_params(request.query_params)
        presentacion = cls._parse_presentacion(request.query_params)
        numero_factura = parse_int_param(
            request.query_params, "numero_factura", default=None
        )
        terceros = cls._obtener_terceros_data(p)

        base_ctx = cls._base_pdf_context(request, p, presentacion, terceros)

        if presentacion == "clientes":
            ctx = {**base_ctx, **cls._context_clientes(terceros)}
            ctx["titulo_informe"] = "Extracto de proveedores"
            template = "pdf_templates/extracto_clientes.html"
        elif presentacion == "cliente-factura":
            ctx = {**base_ctx, **cls._context_cliente_factura(terceros)}
            template = "pdf_templates/extracto_cliente_factura.html"
        elif presentacion == "pagos-abonos":
            ctx = {
                **base_ctx,
                **cls._context_pagos_abonos(terceros, numero_factura=numero_factura),
                "numero_factura": numero_factura,
            }
            template = "pdf_templates/extracto_pagos_abonos.html"
        else:
            ctx = {
                **base_ctx,
                **cls._context_clientes(terceros),
                "detalle": cls._context_cliente_factura(terceros),
                "pagos": cls._context_pagos_abonos(terceros, numero_factura=None),
            }
            template = "pdf_templates/extracto_completo_cliente.html"

        fi = p.fecha_inicial.strftime("%Y%m%d")
        ff = p.fecha_final.strftime("%Y%m%d")
        filename_pdf = f"extracto_cxp_{presentacion.replace('-', '_')}_{fi}_{ff}.pdf"
        return {
            "ctx": ctx,
            "template": template,
            "filename_pdf": filename_pdf,
            "presentacion": presentacion,
        }

    @classmethod
    def generar_pdf(cls, request) -> FileResponse:
        bundle = cls.build_informe_bundle(request)
        return cls._render_pdf(
            bundle["template"], bundle["ctx"], bundle["filename_pdf"]
        )
