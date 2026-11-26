"""
Informe «ventas por forma de pago» — solo PDF tamaño carta.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from django.db.models import Prefetch, Q
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone as django_tz
from weasyprint import HTML

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoPago,
    EstadoEdicionChoices,
)
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.errors.errores_informe_ventas_forma_pago import (
    InformeVentasFormaPagoValidationError,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso
from ewoa.pos.services.parametros_venta_forma_pago import (
    MODO_BODEGA_FORMA_TIPO,
    MODO_DOCUMENTO,
    MODO_FECHA_FORMA_PAGO,
    MODO_FORMA_PAGO_RESUMIDO,
    MODO_FORMA_PAGO_TIPO_DOC,
    MODO_TERCERO,
    VentaFormaPagoParametros,
)
from ewoa.pos.utils.documento_fmt import numero_documento_prefijo_guion
from ewoa.pos.utils.fecha_operativa import (
    fecha_operativa_de_documento,
    q_fecha_operativa_documento_rango,
)
from ewoa.utils.formatters import formato_colombiano

CODIGO_RECIBO_INGRESO = "REC-ING"
CODIGO_RECIBO_EGRESO = "REC-EGR"


@dataclass
class MovimientoInforme:
    """
    Línea normalizada (documento o recibo) para agrupar y totalizar.
    """

    fecha: date
    creado_en: Optional[datetime]
    tipo_codigo: str
    clase_documento: int
    prefijo_numero: str
    ref_documental: str
    tercero_txt: str
    tercero_id: Optional[int]
    forma_pago_id: int
    forma_pago_etiqueta: str
    usuario_txt: str
    valor: Decimal
    observaciones: str
    bodega_id: int
    doc_id: Optional[int]
    orden_numero: int
    valor_iva: Decimal
    valor_inc: Decimal
    valor_desc: Decimal
    es_recibo_ingreso: bool
    es_recibo_egreso: bool
    es_nota_credito: bool


def _etiqueta_forma_pago(forma) -> str:
    cod = (getattr(forma, "codigo_externo", None) or "").strip()
    desc = getattr(forma, "descripcion", "") or ""
    if cod:
        return f"{cod}-{desc}"[:120]
    return desc or str(getattr(forma, "pk", ""))


def _tercero_a_texto(tercero) -> str:
    if not tercero:
        return "-"
    nit = (getattr(tercero, "identificacion", None) or "").strip()
    nombre = (
        getattr(tercero, "nombre_persona_o_empresa", None)
        or getattr(tercero, "descripcion", None)
        or ""
    )
    nombre = str(nombre).strip()
    if nit and nombre:
        return f"{nit} — {nombre}"
    return nombre or nit or "-"


def _clave_orden_movimiento(m: MovimientoInforme) -> Tuple:
    return (
        m.clase_documento,
        m.tipo_codigo or "",
        m.fecha,
        m.orden_numero,
        m.doc_id or 0,
        m.forma_pago_id,
        m.ref_documental,
    )


class InformeVentasFormaPagoServicio:
    """
    Orquesta consulta, normalización y render PDF (métodos de instancia).
    """

    def __init__(self, parametros: VentaFormaPagoParametros):
        self.parametros = parametros

    def generar_pdf(self, usuario: Any) -> FileResponse:
        DocumentoService.validate_permissions(usuario, "read")
        contexto = self._construir_contexto(usuario)
        html = render_to_string(
            "pdf_templates/informe_ventas_forma_pago.html",
            contexto,
        )
        pdf_bytes = HTML(string=html).write_pdf()
        p = self.parametros
        btag = "_".join(str(i) for i in p.bodega_ids)
        fname = f"ventas_forma_pago_{p.fecha_inicial:%Y%m%d}_{p.fecha_final:%Y%m%d}_b{btag}.pdf"
        resp = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp

    def _construir_contexto(self, usuario: Any) -> Dict[str, Any]:
        dummy = type("R", (), {"user": usuario})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy)
        bodegas_ord = self._cargar_bodegas_ordenadas()
        movimientos = self._recolectar_movimientos(bodegas_ord)
        movimientos.sort(key=_clave_orden_movimiento)

        modo = self.parametros.modo
        if modo == MODO_FORMA_PAGO_TIPO_DOC:
            cuerpo = self._armar_modo_forma_pago_tipo_doc(movimientos)
        elif modo == MODO_DOCUMENTO:
            cuerpo = self._armar_modo_documento(movimientos)
        elif modo == MODO_FECHA_FORMA_PAGO:
            cuerpo = self._armar_modo_fecha_forma_pago(movimientos)
        elif modo == MODO_FORMA_PAGO_RESUMIDO:
            cuerpo = self._armar_modo_resumido(movimientos)
        elif modo == MODO_TERCERO:
            cuerpo = self._armar_modo_tercero(movimientos)
        elif modo == MODO_BODEGA_FORMA_TIPO:
            if len(bodegas_ord) > 1:
                secciones = []
                for b in bodegas_ord:
                    m_b = [m for m in movimientos if m.bodega_id == b["id"]]
                    sec_dict, _ = self._armar_modo_bodega_forma_tipo(
                        m_b, (b["descripcion"] or "").strip() or str(b["id"])
                    )
                    secciones.append(sec_dict)
                consol, _ = self._armar_modo_bodega_forma_tipo(movimientos, "")
                cuerpo = {
                    "tipo": MODO_BODEGA_FORMA_TIPO,
                    "multi_bodega": True,
                    "bodegas_txt": self._texto_bodegas_cabecera(bodegas_ord),
                    "secciones": secciones,
                    "totales_por_forma": consol["totales_por_forma"],
                    "total_iva_fmt": consol["total_iva_fmt"],
                    "total_inc_fmt": consol["total_inc_fmt"],
                    "total_desc_fmt": consol["total_desc_fmt"],
                    "total_total_fmt": consol["total_total_fmt"],
                }
            else:
                cuerpo, _ = self._armar_modo_bodega_forma_tipo(
                    movimientos,
                    (bodegas_ord[0]["descripcion"] or "").strip()
                    or str(bodegas_ord[0]["id"]),
                )
        else:
            cuerpo = self._armar_modo_forma_pago_tipo_doc(movimientos)

        hoy = django_tz.now()
        if django_tz.is_aware(hoy):
            hoy = django_tz.localtime(hoy)
        usuario_gen = (
            getattr(usuario, "username_sin_prefijo", None)
            or getattr(usuario, "username", None)
            or "-"
        )
        titulo = self.parametros.titulo
        periodo_txt = (
            f"Desde {self.parametros.fecha_inicial:%d/%m/%Y} "
            f"Hasta {self.parametros.fecha_final:%d/%m/%Y}"
        )
        logo = DocumentoImpresionService.get_logo(dummy)
        empresa_ctx = {
            "razon_social": empresa.get("razon_social") or "",
            "nit": empresa.get("nit") or "",
            "nit_etiqueta": empresa.get("nit_etiqueta") or "NIT",
            "tipo_persona": empresa.get("tipo_persona"),
        }

        return {
            # Contexto base_informe (mismo estilo que el resto de informes)
            "empresa": empresa_ctx,
            "logo_base64": logo,
            "fecha_generacion": hoy,
            "titulo_informe": titulo,
            "subtitulo_periodo": periodo_txt,
            "cabecera": {
                "empresa": empresa_ctx["razon_social"],
                "nit": empresa_ctx["nit"],
                "nit_etiqueta": empresa_ctx.get("nit_etiqueta") or "NIT",
                "logo_base64": logo,
                "titulo": titulo,
                "fecha_generacion": hoy.strftime("%d/%m/%Y %I:%M:%S %p"),
                "hora_generacion": hoy.strftime("%H:%M"),
                "usuario_generacion": usuario_gen,
                "periodo_txt": periodo_txt,
                "bodega": self._texto_bodegas_cabecera(bodegas_ord),
                "bodega_id": self.parametros.bodega_id,
            },
            "modo": modo,
            "cuerpo": cuerpo,
        }

    def _pasa_filtro_created(self, creado: Optional[datetime]) -> bool:
        rango = self.parametros.rango_created_at()
        if not rango:
            return True
        ini, fin = rango
        if creado is None:
            return True
        return ini <= creado <= fin

    def _acepta_forma(self, forma_id: Optional[int]) -> bool:
        if not self.parametros.formas_pago:
            return True
        if forma_id is None:
            return False
        return forma_id in self.parametros.formas_pago

    def _cargar_bodegas_ordenadas(self) -> List[Dict[str, Any]]:
        params = self.parametros
        rows = list(
            Bodega.objects.filter(pk__in=params.bodega_ids).values(
                "id", "descripcion", "prefijo"
            )
        )
        found = {r["id"] for r in rows}
        missing = set(params.bodega_ids) - found
        if missing:
            raise InformeVentasFormaPagoValidationError(
                mensaje=f"Hay bodegas inexistentes: {sorted(missing)}.",
                solucion="Verifique los ids enviados en bodega o bodega_id.",
                campo="bodega",
                error_code="POSIFP_010",
            )
        by_id = {r["id"]: r for r in rows}
        return [by_id[i] for i in params.bodega_ids]

    @staticmethod
    def _texto_bodegas_cabecera(bodegas_ord: List[Dict[str, Any]]) -> str:
        partes = []
        for b in bodegas_ord:
            d = (b.get("descripcion") or "").strip()
            partes.append(d if d else str(b["id"]))
        return " · ".join(partes)

    @staticmethod
    def _filtro_documentos_por_bodegas(bodegas_ord: List[Dict[str, Any]]) -> Q:
        q = Q()
        for b in bodegas_ord:
            pref = (b.get("prefijo") or "").strip()
            q |= Q(documentos_items__bodega_id=b["id"], prefijo__iexact=pref)
        return q

    @staticmethod
    def _bodega_movimiento_desde_documento(
        doc: Documento, bodegas_ord: List[Dict[str, Any]]
    ) -> int:
        pref_doc = (doc.prefijo or "").strip().upper()
        for b in bodegas_ord:
            if (b.get("prefijo") or "").strip().upper() == pref_doc:
                return int(b["id"])
        ids = [int(x["id"]) for x in bodegas_ord]
        bid = (
            doc.documentos_items.filter(bodega_id__in=ids)
            .values_list("bodega_id", flat=True)
            .first()
        )
        return int(bid) if bid is not None else ids[0]

    def _recolectar_movimientos(
        self, bodegas_ord: List[Dict[str, Any]]
    ) -> List[MovimientoInforme]:
        params = self.parametros
        clases = [TipoDocumentoConstants.CLASE_FACTURA_VENTA]
        if params.incluir_nc:
            clases.append(TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA)

        q_bod = self._filtro_documentos_por_bodegas(bodegas_ord)
        q_docs = Q(
            q_bod,
            q_fecha_operativa_documento_rango(params.fecha_inicial, params.fecha_final),
            anulado=False,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            tipo_de_documento__clase_documento__in=clases,
        )
        if params.tipos_doc:
            q_docs &= ~Q(
                tipo_de_documento__clase_documento=(
                    TipoDocumentoConstants.CLASE_FACTURA_VENTA
                )
            ) | Q(tipo_de_documento_id__in=params.tipos_doc)
        doc_ids = (
            Documento.objects.filter(q_docs).distinct().values_list("id", flat=True)
        )

        prefetch_pagos = Prefetch(
            "documentos_pagos",
            queryset=DocumentoPago.objects.filter(es_domicilio=False)
            .select_related("forma_pago", "usuario")
            .order_by("forma_pago_id", "id"),
        )

        documentos = (
            Documento.objects.filter(id__in=doc_ids)
            .select_related("tipo_de_documento", "tercero", "usuario", "forma_de_pago")
            .prefetch_related(prefetch_pagos)
            .order_by(
                "tipo_de_documento__clase_documento",
                "tipo_de_documento__codigo",
                "fecha",
                "numero_documento",
            )
        )

        salida: List[MovimientoInforme] = []
        for doc in documentos:
            if params.tercero_id and doc.tercero_id != params.tercero_id:
                continue
            if not self._pasa_filtro_created(doc.created_at):
                continue
            b_mov = self._bodega_movimiento_desde_documento(doc, bodegas_ord)

            es_nc = (
                doc.tipo_de_documento.clase_documento
                == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
            )
            signo = Decimal("-1") if es_nc else Decimal("1")
            tipo_cod = (doc.tipo_de_documento.codigo or "").strip() or "—"
            pref = (doc.prefijo or "").strip()
            pref_num = numero_documento_prefijo_guion(pref, doc.numero_documento)
            tercero_txt = _tercero_a_texto(doc.tercero)
            usuario_txt = (
                getattr(doc.usuario, "username_sin_prefijo", None)
                or getattr(doc.usuario, "username", None)
                or "-"
            )
            usuario_txt = (usuario_txt or "").strip() or "-"
            obs = (doc.observaciones or "").strip()
            ref_doc = str(doc.pk)
            v_iva = (doc.tot_valor_iva or Decimal("0")) * signo
            v_inc = (doc.tot_valor_inc or Decimal("0")) * signo
            v_desc = (doc.tot_descuento or Decimal("0")) * signo
            v_tot_doc = (doc.tot_gran_total or Decimal("0")) * signo

            cab_req = doc.tipo_de_documento.cab_req_forma_pago
            pagos = list(doc.documentos_pagos.all())

            if cab_req == CabReqFormaPagoChoices.SI_MULTIPLE and pagos:
                primer_fila_doc = True
                for pago in pagos:
                    fp = pago.forma_pago
                    fp_id = fp.pk if fp else None
                    if not self._acepta_forma(fp_id):
                        continue
                    etiqueta = _etiqueta_forma_pago(fp) if fp else "—"
                    usr_p = (
                        getattr(pago.usuario, "username_sin_prefijo", None)
                        or getattr(pago.usuario, "username", None)
                        or ""
                    ).strip()
                    if not usr_p:
                        usr_p = usuario_txt
                    valor_fila = (pago.valor_pago or Decimal("0")) * signo
                    if primer_fila_doc:
                        vi_f, vc_f, vd_f = v_iva, v_inc, v_desc
                        primer_fila_doc = False
                    else:
                        vi_f = vc_f = vd_f = Decimal("0")
                    salida.append(
                        MovimientoInforme(
                            fecha=fecha_operativa_de_documento(doc) or doc.fecha,
                            creado_en=doc.created_at,
                            tipo_codigo=tipo_cod,
                            clase_documento=doc.tipo_de_documento.clase_documento,
                            prefijo_numero=pref_num,
                            ref_documental=ref_doc,
                            tercero_txt=tercero_txt,
                            tercero_id=doc.tercero_id,
                            forma_pago_id=fp_id or 0,
                            forma_pago_etiqueta=etiqueta,
                            usuario_txt=usr_p,
                            valor=valor_fila,
                            observaciones=obs,
                            bodega_id=b_mov,
                            doc_id=doc.id,
                            orden_numero=doc.numero_documento,
                            valor_iva=vi_f,
                            valor_inc=vc_f,
                            valor_desc=vd_f,
                            es_recibo_ingreso=False,
                            es_recibo_egreso=False,
                            es_nota_credito=es_nc,
                        )
                    )
                # Cabecera con pagos múltiples: no se usa forma de pago de cabecera como fallback.
                continue

            fp_cab = doc.forma_de_pago
            fp_id = fp_cab.pk if fp_cab else None
            if not self._acepta_forma(fp_id):
                continue
            etiqueta = _etiqueta_forma_pago(fp_cab) if fp_cab else "—"
            salida.append(
                MovimientoInforme(
                    fecha=fecha_operativa_de_documento(doc) or doc.fecha,
                    creado_en=doc.created_at,
                    tipo_codigo=tipo_cod,
                    clase_documento=doc.tipo_de_documento.clase_documento,
                    prefijo_numero=pref_num,
                    ref_documental=ref_doc,
                    tercero_txt=tercero_txt,
                    tercero_id=doc.tercero_id,
                    forma_pago_id=fp_id or 0,
                    forma_pago_etiqueta=etiqueta,
                    usuario_txt=usuario_txt,
                    valor=v_tot_doc,
                    observaciones=obs,
                    bodega_id=b_mov,
                    doc_id=doc.id,
                    orden_numero=doc.numero_documento,
                    valor_iva=v_iva,
                    valor_inc=v_inc,
                    valor_desc=v_desc,
                    es_recibo_ingreso=False,
                    es_recibo_egreso=False,
                    es_nota_credito=es_nc,
                )
            )

        if params.incluir_recibos_pos:
            salida.extend(self._movimientos_recibos_ingreso())
            salida.extend(self._movimientos_recibos_egreso())

        return salida

    def _movimientos_recibos_ingreso(self) -> List[MovimientoInforme]:
        params = self.parametros
        qs = PosReciboIngreso.objects.filter(
            bodega_id__in=params.bodega_ids,
            fecha__gte=params.fecha_inicial,
            fecha__lte=params.fecha_final,
            anulado=False,
        ).select_related("tercero", "usuario", "forma_de_pago")
        if params.tercero_id:
            qs = qs.filter(tercero_id=params.tercero_id)

        salida: List[MovimientoInforme] = []
        for rec in qs:
            if not self._pasa_filtro_created(rec.created_at):
                continue
            fp = rec.forma_de_pago
            fp_id = fp.pk if fp else None
            if not self._acepta_forma(fp_id):
                continue
            etiqueta = _etiqueta_forma_pago(fp) if fp else "—"
            val = rec.valor or Decimal("0")
            usr = (
                getattr(rec.usuario, "username_sin_prefijo", None)
                or getattr(rec.usuario, "username", None)
                or "-"
            )
            ttxt = _tercero_a_texto(rec.tercero)
            obs = (rec.observaciones or "").strip()
            salida.append(
                MovimientoInforme(
                    fecha=rec.fecha,
                    creado_en=rec.created_at,
                    tipo_codigo=CODIGO_RECIBO_INGRESO,
                    clase_documento=-1,
                    prefijo_numero=str(rec.numero),
                    ref_documental=str(rec.pk),
                    tercero_txt=ttxt,
                    tercero_id=rec.tercero_id,
                    forma_pago_id=fp_id or 0,
                    forma_pago_etiqueta=etiqueta,
                    usuario_txt=usr,
                    valor=val,
                    observaciones=obs,
                    bodega_id=rec.bodega_id,
                    doc_id=None,
                    orden_numero=rec.numero,
                    valor_iva=Decimal("0"),
                    valor_inc=Decimal("0"),
                    valor_desc=Decimal("0"),
                    es_recibo_ingreso=True,
                    es_recibo_egreso=False,
                    es_nota_credito=False,
                )
            )
        return salida

    def _movimientos_recibos_egreso(self) -> List[MovimientoInforme]:
        params = self.parametros
        qs = PosReciboEgreso.objects.filter(
            bodega_id__in=params.bodega_ids,
            fecha__gte=params.fecha_inicial,
            fecha__lte=params.fecha_final,
            anulado=False,
        ).select_related("tercero", "usuario", "forma_de_pago")
        if params.tercero_id:
            qs = qs.filter(tercero_id=params.tercero_id)

        salida: List[MovimientoInforme] = []
        for rec in qs:
            if not self._pasa_filtro_created(rec.created_at):
                continue
            fp = rec.forma_de_pago
            fp_id = fp.pk if fp else None
            if not self._acepta_forma(fp_id):
                continue
            etiqueta = _etiqueta_forma_pago(fp) if fp else "—"
            val = (rec.valor or Decimal("0")) * Decimal("-1")
            usr = (
                getattr(rec.usuario, "username_sin_prefijo", None)
                or getattr(rec.usuario, "username", None)
                or "-"
            )
            ttxt = _tercero_a_texto(rec.tercero)
            obs = (rec.observaciones or "").strip()
            salida.append(
                MovimientoInforme(
                    fecha=rec.fecha,
                    creado_en=rec.created_at,
                    tipo_codigo=CODIGO_RECIBO_EGRESO,
                    clase_documento=-2,
                    prefijo_numero=str(rec.numero),
                    ref_documental=str(rec.pk),
                    tercero_txt=ttxt,
                    tercero_id=rec.tercero_id,
                    forma_pago_id=fp_id or 0,
                    forma_pago_etiqueta=etiqueta,
                    usuario_txt=usr,
                    valor=val,
                    observaciones=obs,
                    bodega_id=rec.bodega_id,
                    doc_id=None,
                    orden_numero=rec.numero,
                    valor_iva=Decimal("0"),
                    valor_inc=Decimal("0"),
                    valor_desc=Decimal("0"),
                    es_recibo_ingreso=False,
                    es_recibo_egreso=True,
                    es_nota_credito=False,
                )
            )
        return salida

    def _armar_modo_forma_pago_tipo_doc(
        self, movs: List[MovimientoInforme]
    ) -> Dict[str, Any]:
        grupos: Dict[int, Dict[str, Any]] = {}
        for m in movs:
            clave = m.forma_pago_id
            if clave not in grupos:
                grupos[clave] = {
                    "etiqueta": m.forma_pago_etiqueta or "—",
                    "filas": [],
                    "subtotal": Decimal("0"),
                }
            grupos[clave]["filas"].append(self._fila_detalle_estandar(m))
            grupos[clave]["subtotal"] += m.valor
        lista = sorted(grupos.values(), key=lambda g: g["etiqueta"].lower())
        total = sum((g["subtotal"] for g in lista), Decimal("0"))
        for g in lista:
            g["subtotal_fmt"] = formato_colombiano(g["subtotal"])
        return {
            "tipo": MODO_FORMA_PAGO_TIPO_DOC,
            "grupos": lista,
            "total_fmt": formato_colombiano(total),
        }

    def _armar_modo_documento(self, movs: List[MovimientoInforme]) -> Dict[str, Any]:
        filas = [self._fila_detalle_estandar(m) for m in movs]
        total = sum((m.valor for m in movs), Decimal("0"))
        return {
            "tipo": MODO_DOCUMENTO,
            "filas": filas,
            "total_fmt": formato_colombiano(total),
        }

    def _armar_modo_fecha_forma_pago(
        self, movs: List[MovimientoInforme]
    ) -> Dict[str, Any]:
        por_fecha: Dict[date, Dict[str, Any]] = {}
        for m in movs:
            if m.fecha not in por_fecha:
                por_fecha[m.fecha] = {
                    "fecha": m.fecha,
                    "filas": [],
                    "subtotal": Decimal("0"),
                }
            fila = self._fila_detalle_estandar(m)
            fila["forma_pago"] = m.forma_pago_etiqueta
            por_fecha[m.fecha]["filas"].append(fila)
            por_fecha[m.fecha]["subtotal"] += m.valor
        lista = sorted(por_fecha.values(), key=lambda x: x["fecha"])
        total = sum((g["subtotal"] for g in lista), Decimal("0"))
        for g in lista:
            g["fecha_fmt"] = f"{g['fecha']:%d/%m/%Y}"
            g["subtotal_fmt"] = formato_colombiano(g["subtotal"])
        return {
            "tipo": MODO_FECHA_FORMA_PAGO,
            "grupos": lista,
            "total_fmt": formato_colombiano(total),
        }

    def _armar_modo_resumido(self, movs: List[MovimientoInforme]) -> Dict[str, Any]:
        estructura: Dict[int, Dict[str, Any]] = {}
        for m in movs:
            fp_id = m.forma_pago_id
            if fp_id not in estructura:
                estructura[fp_id] = {
                    "etiqueta": m.forma_pago_etiqueta,
                    "facturacion": Decimal("0"),
                    "notas_credito": Decimal("0"),
                    "recibos_ingreso": Decimal("0"),
                    "recibos_egreso": Decimal("0"),
                }
            bloque = estructura[fp_id]
            if m.es_recibo_ingreso:
                bloque["recibos_ingreso"] += m.valor
            elif m.es_recibo_egreso:
                bloque["recibos_egreso"] += m.valor
            elif m.es_nota_credito:
                bloque["notas_credito"] += m.valor
            else:
                bloque["facturacion"] += m.valor

        grupos: List[Dict[str, Any]] = []
        totales_por_forma: List[Dict[str, Any]] = []
        total_general = Decimal("0")
        for fp_id in sorted(estructura.keys(), key=lambda i: estructura[i]["etiqueta"]):
            b = estructura[fp_id]
            sub = (
                b["facturacion"]
                + b["notas_credito"]
                + b["recibos_ingreso"]
                + b["recibos_egreso"]
            )
            total_general += sub
            filas_res = [
                {
                    "tipo": "Facturación",
                    "valor_fmt": formato_colombiano(b["facturacion"]),
                },
                {
                    "tipo": "Notas crédito",
                    "valor_fmt": formato_colombiano(b["notas_credito"]),
                },
                {
                    "tipo": "Recibos ingreso",
                    "valor_fmt": formato_colombiano(b["recibos_ingreso"]),
                },
                {
                    "tipo": "Recibos egreso",
                    "valor_fmt": formato_colombiano(b["recibos_egreso"]),
                },
            ]
            grupos.append(
                {
                    "etiqueta": b["etiqueta"],
                    "filas": filas_res,
                    "subtotal_fmt": formato_colombiano(sub),
                }
            )
            totales_por_forma.append(
                {
                    "forma_pago": b["etiqueta"],
                    "total_fmt": formato_colombiano(sub),
                }
            )
        return {
            "tipo": MODO_FORMA_PAGO_RESUMIDO,
            "grupos": grupos,
            "totales_por_forma": totales_por_forma,
            "total_fmt": formato_colombiano(total_general),
        }

    def _armar_modo_tercero(self, movs: List[MovimientoInforme]) -> Dict[str, Any]:
        from collections import defaultdict

        agg = defaultdict(
            lambda: {"positivos": Decimal("0"), "negativos": Decimal("0"), "txt": ""}
        )
        for m in movs:
            if m.tercero_id is not None:
                key = ("id", m.tercero_id)
            else:
                key = ("sin", m.doc_id or 0, m.ref_documental or "")
            agg[key]["txt"] = m.tercero_txt
            if m.valor >= 0:
                agg[key]["positivos"] += m.valor
            else:
                agg[key]["negativos"] += m.valor
        filas = []
        total_pos = Decimal("0")
        total_neg = Decimal("0")
        for _k, v in sorted(agg.items(), key=lambda kv: (kv[1]["txt"] or "").lower()):
            filas.append(
                {
                    "tercero": v["txt"],
                    "positivos_fmt": formato_colombiano(v["positivos"]),
                    "negativos_fmt": formato_colombiano(v["negativos"]),
                    "neto_fmt": formato_colombiano(v["positivos"] + v["negativos"]),
                }
            )
            total_pos += v["positivos"]
            total_neg += v["negativos"]
        return {
            "tipo": MODO_TERCERO,
            "filas": filas,
            "titulo_pos": "Facturas + recibos ingreso",
            "titulo_neg": "Notas crédito + recibos egreso",
            "total_pos_fmt": formato_colombiano(total_pos),
            "total_neg_fmt": formato_colombiano(total_neg),
            "total_neto_fmt": formato_colombiano(total_pos + total_neg),
        }

    def _armar_modo_bodega_forma_tipo(
        self, movs: List[MovimientoInforme], nombre_bodega: str
    ) -> Tuple[Dict[str, Any], Tuple[Decimal, Decimal, Decimal, Decimal]]:
        from collections import defaultdict

        nivel: Dict[Tuple[int, str], List[MovimientoInforme]] = defaultdict(list)
        for m in movs:
            nivel[(m.forma_pago_id, m.tipo_codigo)].append(m)

        bloques: List[Dict[str, Any]] = []
        totales_por_forma: Dict[int, Dict[str, Any]] = {}
        tot_iva = tot_inc = tot_desc = tot_total = Decimal("0")
        for (_fp_id, tipo_c), lista in sorted(
            nivel.items(),
            key=lambda item: (_etiqueta_sort_key(item[1][0]), item[0][1]),
        ):
            st_iva = sum((x.valor_iva for x in lista), Decimal("0"))
            st_inc = sum((x.valor_inc for x in lista), Decimal("0"))
            st_d = sum((x.valor_desc for x in lista), Decimal("0"))
            st_t = sum((x.valor for x in lista), Decimal("0"))
            tot_iva += st_iva
            tot_inc += st_inc
            tot_desc += st_d
            tot_total += st_t
            fp_key = _fp_id
            if fp_key not in totales_por_forma:
                totales_por_forma[fp_key] = {
                    "etiqueta": lista[0].forma_pago_etiqueta or "—",
                    "iva": Decimal("0"),
                    "inc": Decimal("0"),
                    "desc": Decimal("0"),
                    "total": Decimal("0"),
                }
            totales_por_forma[fp_key]["iva"] += st_iva
            totales_por_forma[fp_key]["inc"] += st_inc
            totales_por_forma[fp_key]["desc"] += st_d
            totales_por_forma[fp_key]["total"] += st_t
            filas = []
            for m in sorted(lista, key=_clave_orden_movimiento):
                filas.append(
                    {
                        "fecha_fmt": f"{m.fecha:%d/%m/%Y}",
                        "prefijo_numero": m.prefijo_numero,
                        "tercero": m.tercero_txt,
                        "iva_fmt": formato_colombiano(m.valor_iva),
                        "inc_fmt": formato_colombiano(m.valor_inc),
                        "desc_fmt": formato_colombiano(m.valor_desc),
                        "total_fmt": formato_colombiano(m.valor),
                    }
                )
            m0 = lista[0]
            bloque_tipo = {
                "forma_pago_id": _fp_id,
                "forma_etiqueta": m0.forma_pago_etiqueta,
                "tipo_codigo": tipo_c,
                "filas": filas,
                "sub_iva": st_iva,
                "sub_inc": st_inc,
                "sub_desc": st_d,
                "sub_total": st_t,
                "sub_iva_fmt": formato_colombiano(st_iva),
                "sub_inc_fmt": formato_colombiano(st_inc),
                "sub_desc_fmt": formato_colombiano(st_d),
                "sub_total_fmt": formato_colombiano(st_t),
            }
            bloques.append(bloque_tipo)
        totales_forma_lista = []
        for fp_id in sorted(
            totales_por_forma.keys(),
            key=lambda i: (totales_por_forma[i]["etiqueta"].lower(), i),
        ):
            t = totales_por_forma[fp_id]
            totales_forma_lista.append(
                {
                    "forma_etiqueta": t["etiqueta"],
                    "iva_fmt": formato_colombiano(t["iva"]),
                    "inc_fmt": formato_colombiano(t["inc"]),
                    "desc_fmt": formato_colombiano(t["desc"]),
                    "total_fmt": formato_colombiano(t["total"]),
                }
            )
        by_forma: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for bloque in bloques:
            by_forma[bloque["forma_pago_id"]].append(bloque)

        formas: List[Dict[str, Any]] = []
        for fp_id in sorted(
            by_forma.keys(),
            key=lambda i: (by_forma[i][0]["forma_etiqueta"] or "").lower(),
        ):
            blq = sorted(by_forma[fp_id], key=lambda b: b["tipo_codigo"])
            fi_iva = sum((b["sub_iva"] for b in blq), Decimal("0"))
            fi_inc = sum((b["sub_inc"] for b in blq), Decimal("0"))
            fi_desc = sum((b["sub_desc"] for b in blq), Decimal("0"))
            fi_total = sum((b["sub_total"] for b in blq), Decimal("0"))
            forma_etiq = blq[0]["forma_etiqueta"]
            formas.append(
                {
                    "forma_etiqueta": forma_etiq,
                    "bloques_tipo": blq,
                    "sub_iva_fmt": formato_colombiano(fi_iva),
                    "sub_inc_fmt": formato_colombiano(fi_inc),
                    "sub_desc_fmt": formato_colombiano(fi_desc),
                    "sub_total_fmt": formato_colombiano(fi_total),
                }
            )

        cuerpo = {
            "tipo": MODO_BODEGA_FORMA_TIPO,
            "nombre_bodega": nombre_bodega,
            "formas": formas,
            "bloques": bloques,
            "totales_por_forma": totales_forma_lista,
            "total_iva_fmt": formato_colombiano(tot_iva),
            "total_inc_fmt": formato_colombiano(tot_inc),
            "total_desc_fmt": formato_colombiano(tot_desc),
            "total_total_fmt": formato_colombiano(tot_total),
        }
        return cuerpo, (tot_iva, tot_inc, tot_desc, tot_total)

    def _fila_detalle_estandar(self, m: MovimientoInforme) -> Dict[str, Any]:
        prefijo = ""
        raw = (m.prefijo_numero or "").strip()
        if "-" in raw:
            prefijo = raw.split("-", 1)[0].strip()
        return {
            "fecha_fmt": f"{m.fecha:%d/%m/%Y}",
            "tipo": m.tipo_codigo,
            "prefijo": prefijo,
            "prefijo_numero": m.prefijo_numero,
            "documento": m.ref_documental,
            "tercero": m.tercero_txt,
            "caja": "—",
            "usuario": m.usuario_txt,
            "valor_fmt": formato_colombiano(m.valor),
            "observaciones": m.observaciones or "",
        }


def _etiqueta_sort_key(m: MovimientoInforme) -> str:
    return m.forma_pago_etiqueta or ""


def construir_servicio_desde_query(qp) -> InformeVentasFormaPagoServicio:
    return InformeVentasFormaPagoServicio(VentaFormaPagoParametros.desde_query(qp))
