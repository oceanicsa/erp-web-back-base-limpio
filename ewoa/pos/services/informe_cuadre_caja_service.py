"""Informe cuadre de caja: JSON o tirilla PDF (ancho según config POS, como precuenta)."""

from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Any, Optional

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
from ewoa.pos.errors.errores_control_diario import (
    PosControlDiarioDatosError,
    PosControlDiarioDiaNoExisteInformeError,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.control_diario_services import (
    _obtener_bodega_id_usuario,
    _obtener_bodega_o_error,
    validate_permissions_cuadre_caja,
)
from ewoa.pos.services.cuadre_caja_payload import (
    CuadreCajaContextoOperativo,
    construir_cuadre_caja_payload,
)
from ewoa.pos.utils.informe_tipos_documento import tipos_doc_desde_peticion
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.request_parsers import parse_bool_param


def _parse_fecha_cuadre(raw: Any) -> date:
    if raw in (None, ""):
        raise PosControlDiarioDatosError(
            mensaje="Indique para qué día quiere el cuadre de caja.",
            campo="fecha",
            solucion=(
                "Elija la fecha en pantalla o escríbala en formato AAAA-MM-DD "
                "(por ejemplo 2026-03-15)."
            ),
        )
    try:
        return safe_parse_date(str(raw).strip()[:10])
    except ValueError as exc:
        raise PosControlDiarioDatosError(
            mensaje="La fecha del cuadre no es correcta.",
            campo="fecha",
            solucion="Use formato AAAA-MM-DD (año de cuatro cifras, mes y día con dos).",
        ) from exc


def _resolver_bodega_id_cuadre(user, qp: QueryDict) -> int:
    raw = qp.get("bodega") or qp.get("bodega_id")
    usuario_bodega = _obtener_bodega_id_usuario(
        user,
        solucion="Pida al administrador que le asigne una caja (punto de venta).",
    )
    if raw in (None, ""):
        return usuario_bodega
    try:
        solicitada = int(str(raw).strip())
    except (TypeError, ValueError) as exc:
        raise PosControlDiarioDatosError(
            mensaje="El dato de caja o punto de venta no es válido.",
            campo="bodega",
            solucion="Si filtra por caja, use solo números. Si no está seguro, no indique caja.",
        ) from exc
    if solicitada != usuario_bodega:
        raise PosControlDiarioDatosError(
            mensaje="Solo puede ver el cuadre de la caja que tiene asignada.",
            campo="bodega",
            solucion="Quite el filtro de caja o pídale al administrador que le autorice otra.",
        )
    return solicitada


def _control_para_fecha(bodega_id: int, fecha_d: date) -> Optional[PosControlDiario]:
    return (
        PosControlDiario.objects.filter(bodega_id=bodega_id, fecha=fecha_d)
        .order_by("-id")
        .first()
    )


def _bodega_id_safe(data: dict) -> int:
    return int(data.get("bodega_id") or 0)


class InformeCuadreCajaService:
    @classmethod
    def datos_desde_peticion(cls, user, request) -> dict[str, Any]:
        qp = request.query_params
        validate_permissions_cuadre_caja(user)
        DocumentoService.validate_permissions(user, "read")
        fecha_d = _parse_fecha_cuadre(qp.get("fecha"))
        bodega_id = _resolver_bodega_id_cuadre(user, qp)
        bodega = _obtener_bodega_o_error(bodega_id)
        control = _control_para_fecha(bodega_id, fecha_d)
        if not control:
            raise PosControlDiarioDiaNoExisteInformeError()
        tipos_doc = tipos_doc_desde_peticion(qp)
        return construir_cuadre_caja_payload(
            CuadreCajaContextoOperativo(
                fecha=fecha_d,
                bodega=bodega,
                control=control,
                tipos_doc=tipos_doc,
            )
        )

    @classmethod
    def pdf_desde_peticion(cls, user, request) -> FileResponse:
        data = cls.datos_desde_peticion(user, request)
        dummy = type("R", (), {"user": user})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy)
        logo_b64 = DocumentoImpresionService.get_logo(dummy)
        cajero = (
            getattr(user, "username_sin_prefijo", None)
            or getattr(user, "username", None)
            or "—"
        )
        totales = data.get("totales_cuadre") or {}
        tr_ing = totales.get("total_recibos_ingreso") or 0
        tr_egr = totales.get("total_recibos_egreso") or 0
        mostrar_rec_ing = tr_ing != 0
        mostrar_rec_egr = tr_egr != 0
        tirilla = DocumentoImpresionService.contexto_tirilla_pos_cuadre_caja(
            formas_cuadre_count=len(data.get("formas_cuadre") or []),
            mostrar_totales_recibos_ingreso=mostrar_rec_ing,
            mostrar_totales_recibos_egreso=mostrar_rec_egr,
        )
        ahora = timezone.localtime()
        ctx = {
            **tirilla,
            "empresa": empresa,
            "logo_base64": logo_b64,
            "cajero": cajero,
            "cuadre": data,
            "fecha_impresion_txt": ahora.strftime("%d/%m/%Y"),
            "hora_impresion_txt": ahora.strftime("%H:%M:%S"),
            "cuadre_pdf_mostrar_recibo_ingreso": mostrar_rec_ing,
            "cuadre_pdf_mostrar_recibo_egreso": mostrar_rec_egr,
        }
        html = render_to_string("pdf_templates/cuadre_caja_pos.html", ctx)
        pdf_bytes = HTML(string=html).write_pdf()
        fname = f"cuadre_caja_{data['fecha']}_b{_bodega_id_safe(data)}.pdf"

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
            {"message": "Cuadre de caja", "data": data},
            status=status.HTTP_200_OK,
        )
