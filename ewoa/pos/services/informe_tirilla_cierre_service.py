"""Informe tirilla de cierre: rango de fechas, solo días cerrados; JSON o PDF."""

from __future__ import annotations

from datetime import date, timedelta
from io import BytesIO
from typing import Any, Iterator, Optional

from django.http import FileResponse, QueryDict
from django.template.loader import render_to_string
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from weasyprint import HTML

from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_control_diario import PosControlDiarioDatosError
from ewoa.pos.errors.errores_informe_tirilla_cierre import (
    PosTirillaCierreDiaNoCerradoError,
    PosTirillaCierreRangoFechasError,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.control_diario_services import (
    _obtener_bodega_id_usuario,
    _obtener_bodega_o_error,
    validate_permissions_lectura,
)
from ewoa.pos.services.tirilla_cierre_payload import construir_tirilla_cierre_dia
from ewoa.pos.utils.informe_tipos_documento import tipos_doc_desde_peticion
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.request_parsers import parse_bool_param


def _etiqueta_fecha_informe(campo: str) -> tuple[str, str]:
    """(mensaje corto, pista para la solución) en lenguaje claro."""
    if campo == "fecha_final":
        return (
            "la fecha hasta la que llega el informe",
            "Indique hasta qué día quiere incluir (por ejemplo 2026-03-15), formato AAAA-MM-DD.",
        )
    return (
        "la fecha desde la que empieza el informe",
        "Indique el primer día que quiere incluir (por ejemplo 2026-03-01), formato AAAA-MM-DD.",
    )


def _parse_fecha_param(raw: Any, campo: str) -> date:
    if raw in (None, ""):
        etiqueta, pista = _etiqueta_fecha_informe(campo)
        raise PosControlDiarioDatosError(
            mensaje=f"No ha indicado {etiqueta}.",
            campo=campo,
            solucion=pista,
        )
    try:
        return safe_parse_date(str(raw).strip()[:10])
    except ValueError as exc:
        etiqueta, _ = _etiqueta_fecha_informe(campo)
        raise PosControlDiarioDatosError(
            mensaje=f"La fecha no es válida: revise {etiqueta}.",
            campo=campo,
            solucion="Compruebe día, mes y año. Use cuatro dígitos para el año.",
        ) from exc


def _resolver_bodega_id_informe_tirilla_cierre(user, qp: QueryDict) -> int:
    """
    Documentación funcional: bodega obligatoria en query.
    Debe coincidir con la bodega del usuario (no se consultan otras cajas).
    """
    raw = qp.get("bodega") or qp.get("bodega_id")
    usuario_bodega = _obtener_bodega_id_usuario(
        user,
        solucion="Pida al administrador que le asigne una caja (punto de venta).",
    )
    if raw in (None, ""):
        raise PosControlDiarioDatosError(
            mensaje="Debe indicar la caja (bodega) del informe.",
            campo="bodega",
            solucion=(
                "Envíe el parámetro bodega o bodega_id con el número de su punto de venta "
                "(el mismo que tiene asignado en su usuario)."
            ),
        )
    try:
        solicitada = int(str(raw).strip())
    except (TypeError, ValueError) as exc:
        raise PosControlDiarioDatosError(
            mensaje="El dato de caja o punto de venta no es válido.",
            campo="bodega",
            solucion="Use solo el número entero de su bodega, sin letras ni símbolos.",
        ) from exc
    if solicitada != usuario_bodega:
        raise PosControlDiarioDatosError(
            mensaje="Solo puede consultar la caja que tiene asignada.",
            campo="bodega",
            solucion="Envíe el identificador de su caja o pídale al administrador que le autorice otra.",
        )
    return solicitada


def _control_para_fecha(bodega_id: int, fecha_d: date) -> Optional[PosControlDiario]:
    return (
        PosControlDiario.objects.filter(bodega_id=bodega_id, fecha=fecha_d)
        .select_related("usuario_cerro")
        .order_by("-id")
        .first()
    )


def _iter_fechas(d1: date, d2: date) -> Iterator[date]:
    d = d1
    while d <= d2:
        yield d
        d += timedelta(days=1)


class InformeTirillaCierreService:
    @classmethod
    def _validar_y_parametros(cls, user, request):
        qp = request.query_params
        validate_permissions_lectura(user)
        DocumentoService.validate_permissions(user, "read")
        fecha_ini = _parse_fecha_param(qp.get("fecha_inicial"), "fecha_inicial")
        fecha_fin = _parse_fecha_param(qp.get("fecha_final"), "fecha_final")
        if fecha_ini > fecha_fin:
            raise PosTirillaCierreRangoFechasError()
        bodega_id = _resolver_bodega_id_informe_tirilla_cierre(user, qp)
        bodega = _obtener_bodega_o_error(bodega_id)
        cerrado_por = (qp.get("cerrado_por") or "").strip() or None
        tipos_doc = tipos_doc_desde_peticion(qp)
        return fecha_ini, fecha_fin, bodega, cerrado_por, tipos_doc

    @classmethod
    def _tirillas_en_rango(
        cls,
        user,
        fecha_ini: date,
        fecha_fin: date,
        bodega,
        cerrado_por,
        tipos_doc: Optional[tuple[int, ...]],
    ):
        bodega_id = bodega.pk
        out = []
        for d in _iter_fechas(fecha_ini, fecha_fin):
            control = _control_para_fecha(bodega_id, d)
            if not control:
                # Día sin apertura/cierre en el rango: se omite (no bloquea el informe).
                continue
            out.append(
                construir_tirilla_cierre_dia(
                    fecha_d=d,
                    bodega=bodega,
                    control=control,
                    usuario_impresion=user,
                    cerrado_por_txt=cerrado_por,
                    tipos_doc=tipos_doc,
                )
            )
        if not out:
            raise PosTirillaCierreDiaNoCerradoError(
                fecha_ini,
                "No hay registros de apertura o cierre de caja en el rango solicitado.",
            )
        return out

    @classmethod
    def datos_desde_peticion(cls, user, request) -> dict[str, Any]:
        fecha_ini, fecha_fin, bodega, cerrado_por, tipos_doc = (
            cls._validar_y_parametros(user, request)
        )
        tirillas = cls._tirillas_en_rango(
            user, fecha_ini, fecha_fin, bodega, cerrado_por, tipos_doc
        )
        return {
            "fecha_inicial": fecha_ini.isoformat(),
            "fecha_final": fecha_fin.isoformat(),
            "bodega_id": bodega.id,
            "bodega_descripcion": bodega.descripcion or "",
            "bodega_prefijo": (bodega.prefijo or "").strip(),
            "cerrado_por": cerrado_por,
            "tipos_doc": list(tipos_doc) if tipos_doc else [],
            "tirillas": tirillas,
        }

    @classmethod
    def _estimar_alto_mm(cls, data: dict[str, Any]) -> int:
        n = 0
        for t in data.get("tirillas") or []:
            cu = t.get("cuadre") or {}
            n += 165
            n += max(1, len(cu.get("formas_cuadre") or [])) * 18
            rf = t.get("resumen_facturacion") or {}
            n += 40 + len(rf.get("iva_por_tarifa") or []) * 8
            n += len(rf.get("impuesto_consumo_por_tarifa") or []) * 8
            n += 25 + len(t.get("recibos_ingreso") or []) * 5
            n += 25 + len(t.get("recibos_egreso") or []) * 5
            vfp = (t.get("ventas_por_forma_pago") or {}).get("formas") or []
            n += 55 + len(vfp) * 52
        return max(280, min(12000, n))

    @classmethod
    def pdf_desde_peticion(cls, user, request) -> FileResponse:
        """PDF en una sola página continua (alto acumulado); varios días van seguidos en el HTML."""
        data = cls.datos_desde_peticion(user, request)
        dummy = type("R", (), {"user": user})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy)
        logo_b64 = DocumentoImpresionService.get_logo(dummy)
        tirilla = DocumentoImpresionService.contexto_tirilla_pos_tirilla_cierre(
            alto_tirilla_pos_mm=cls._estimar_alto_mm(data),
        )
        ahora = timezone.localtime()
        ctx = {
            **tirilla,
            "empresa": empresa,
            "logo_base64": logo_b64,
            "payload": data,
            "fecha_impresion_txt": ahora.strftime("%d/%m/%Y"),
            "hora_impresion_txt": ahora.strftime("%H:%M:%S"),
            "jornada_fiscal_impresion_txt": timezone.localdate().strftime("%d/%m/%Y"),
        }
        html = render_to_string("pdf_templates/tirilla_cierre_pos.html", ctx)
        pdf_bytes = HTML(string=html).write_pdf()
        fi = data["fecha_inicial"].replace("-", "")
        ff = data["fecha_final"].replace("-", "")
        fname = f"tirilla_cierre_{fi}_{ff}_b{data['bodega_id']}.pdf"
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp

    @classmethod
    def respuesta_desde_peticion(cls, user, request):
        qp = request.query_params
        imprimir = parse_bool_param(qp, "imprimir", default=False)
        if imprimir:
            return cls.pdf_desde_peticion(user, request)
        data = cls.datos_desde_peticion(user, request)
        return Response(
            {"message": "Tirilla de Cierre Fiscal", "data": data},
            status=status.HTTP_200_OK,
        )
