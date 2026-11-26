"""Informe POS: facturas detalladas en rango de fechas, con filtros y resumen
tributario.

Parámetros solo por query string (GET). Ver vista ``InformeFacturasDetalladasPosView``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple, Union

from django.db.models import CharField, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.db.models.functions import Cast, Coalesce, Concat
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from weasyprint import HTML

from ewoa.core.utils.exporter_excel_pdf import convertir_mes_a_nombre
from ewoa.inventory.constants.separado_constants import EstadoSeparadoChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    DocumentoItem,
    DocumentoPago,
    EstadoEdicionChoices,
    EstadoEnvioChoices,
    EstadoPagoChoices,
    OrigenChoices,
)
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.separado_documento_service import SeparadoDocumentoService
from ewoa.inventory.utils.interfaz_contabilidad import payload_estado_contabilizacion
from ewoa.pos.utils.documento_fmt import numero_documento_prefijo_guion
from ewoa.pos.utils.fecha_operativa import (
    q_fecha_operativa_documento_gte,
    q_fecha_operativa_documento_lte,
    q_fecha_operativa_documento_rango,
)
from ewoa.pos.utils.informe_tipos_documento import (
    parse_id_list_from_query,
    q_filtro_tipo_documento_fv_informe,
    tipos_doc_desde_peticion,
)
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.formatters import formato_colombiano
from ewoa.utils.request_parsers import parse_bool_param


def _fmt_decimal(val: Decimal) -> str:
    return formato_colombiano(val)


def _jornada_fiscal_txt(d: date) -> str:
    mes = convertir_mes_a_nombre(d.month)
    return f"{d.day} de {mes} de {d.year}"


# Tope de resultados cuando se busca sin rango de fechas (evita respuestas enormes).
_LIMITE_BUSQUEDA_SIN_FECHA = 150


@dataclass(frozen=True)
class FacturasDetalladasPosParams:
    fecha_inicial: Optional[date]
    fecha_final: Optional[date]
    bodega_id: int
    formas_pago: Tuple[int, ...]
    facturas_sin_pagar: bool
    documentos_sin_enviar_dian: bool
    tipos_doc: Optional[Tuple[int, ...]] = None
    mesa_asignada: bool | None = None
    busqueda: str | None = None
    origen_correo: bool = False
    pago_en_linea: bool = False


class FacturasDetalladasPosService:
    @staticmethod
    def _aplicar_filtro_mesa(qs, mesa_asignada: bool | None):
        if mesa_asignada is True:
            return qs.filter(mesa_id__isnull=False)
        if mesa_asignada is False:
            return qs.filter(mesa_id__isnull=True)
        return qs

    @staticmethod
    def _prefetch_documentos_electronicos():
        return Prefetch(
            "documentos_electronicos",
            queryset=DocumentoElectronico.objects.order_by("id"),
        )

    @staticmethod
    def _aplicar_filtro_sin_enviar_dian(qs):
        """
        Documentos electrónicos no enviados a la DIAN (mismo criterio que cierre POS).
        """
        ultimo_estado = (
            DocumentoElectronico.objects.filter(documento_id=OuterRef("pk"))
            .order_by("-id")
            .values("estado_envio")[:1]
        )
        return (
            qs.annotate(ultimo_estado_envio_dian=Subquery(ultimo_estado))
            .filter(tipo_de_documento__es_documento_electronico=True)
            .filter(
                Q(ultimo_estado_envio_dian__isnull=True)
                | ~Q(ultimo_estado_envio_dian=EstadoEnvioChoices.ENVIADO)
            )
        )

    @staticmethod
    def _estado_envio_dian_desde_documento(
        doc: Documento,
    ) -> tuple[int | None, str | None, bool]:
        if not doc.es_documento_electronico():
            return None, None, False
        electronicos = list(doc.documentos_electronicos.all())
        if not electronicos:
            return (
                EstadoEnvioChoices.SIN_ENVIAR,
                EstadoEnvioChoices.SIN_ENVIAR.label,
                True,
            )
        ultimo = max(electronicos, key=lambda registro: registro.id)
        pendiente = ultimo.estado_envio != EstadoEnvioChoices.ENVIADO
        return (
            ultimo.estado_envio,
            EstadoEnvioChoices(ultimo.estado_envio).label,
            pendiente,
        )

    @staticmethod
    def _aplicar_filtro_busqueda(qs, busqueda: str | None):
        """Filtra por texto libre (número, prefijo, cliente, vendedor, mesa, forma de
        pago).

        Independiente de fechas / estado / forma de pago del informe.
        """
        texto = (busqueda or "").strip()
        if not texto:
            return qs

        qs = qs.annotate(
            _num_txt=Cast("numero_documento", CharField()),
            _num_completo=Concat(
                Coalesce("prefijo", Value("")),
                Value("-"),
                Cast("numero_documento", CharField()),
            ),
            _num_completo_sin_guion=Concat(
                Coalesce("prefijo", Value("")),
                Cast("numero_documento", CharField()),
            ),
        )

        q = (
            Q(tipo_de_documento__codigo__icontains=texto)
            | Q(tipo_de_documento__descripcion__icontains=texto)
            | Q(prefijo__icontains=texto)
            | Q(_num_txt__icontains=texto)
            | Q(_num_completo__icontains=texto)
            | Q(_num_completo_sin_guion__icontains=texto)
            | Q(tercero__identificacion__icontains=texto)
            | Q(tercero__descripcion__icontains=texto)
            | Q(vendedor__nombre__icontains=texto)
            | Q(vendedor__codigo_externo__icontains=texto)
            | Q(mesa__descripcion__icontains=texto)
            | Q(forma_de_pago__descripcion__icontains=texto)
            | Q(documentos_pagos__forma_pago__descripcion__icontains=texto)
        )

        digitos = "".join(ch for ch in texto if ch.isdigit())
        if digitos:
            q |= Q(_num_txt__icontains=digitos)
            try:
                q |= Q(numero_documento=int(digitos))
            except (TypeError, ValueError):
                pass

        return qs.filter(q).distinct()

    @staticmethod
    def _bodega_id_desde_query(qp) -> int:
        """
        Obligatorio si falta; si el valor no es entero, error explícito (no
        «obligatorio»).
        """
        for key in ("bodega", "bodega_id"):
            raw = qp.get(key)
            if raw is None or str(raw).strip() == "":
                continue
            try:
                return int(str(raw).strip())
            except (ValueError, TypeError) as exc:
                raise ValueError(
                    f"El parámetro '{key}' debe ser un número entero válido (bodega)."
                ) from exc
        raise ValueError(_("El campo 'bodega' es obligatorio"))

    @classmethod
    def params_desde_query(
        cls, qp, *, tipos_doc_resolver=None
    ) -> FacturasDetalladasPosParams:
        if tipos_doc_resolver is None:
            tipos_doc_resolver = tipos_doc_desde_peticion
        busqueda_raw = qp.get("busqueda") or qp.get("q") or qp.get("search")
        busqueda = str(busqueda_raw).strip() if busqueda_raw else ""
        busqueda = busqueda or None

        fi_raw = qp.get("fecha_inicial") or qp.get("fecha_desde")
        ff_raw = qp.get("fecha_final") or qp.get("fecha_hasta")

        fecha_inicial: Optional[date] = None
        fecha_final: Optional[date] = None

        if busqueda:
            # Con búsqueda textual las fechas son opcionales (se ignoran los
            # demás filtros de estado / forma de pago).
            try:
                if fi_raw and str(fi_raw).strip():
                    fecha_inicial = safe_parse_date(str(fi_raw))
                if ff_raw and str(ff_raw).strip():
                    fecha_final = safe_parse_date(str(ff_raw))
            except ValueError as exc:
                raise ValueError(
                    "Las fechas no tienen un formato válido (use YYYY-MM-DD)"
                ) from exc
            if (
                fecha_inicial is not None
                and fecha_final is not None
                and fecha_final < fecha_inicial
            ):
                raise ValueError(
                    "El valor de fecha final no puede ser anterior a fecha inicial"
                )
        else:
            if not fi_raw or str(fi_raw).strip() == "":
                raise ValueError(_("El valor de fecha_inicial es obligatorio"))
            if not ff_raw or str(ff_raw).strip() == "":
                raise ValueError(_("El valor de fecha_final es obligatorio"))
            try:
                fecha_inicial = safe_parse_date(str(fi_raw))
                fecha_final = safe_parse_date(str(ff_raw))
            except ValueError as exc:
                raise ValueError(
                    "Las fechas no tienen un formato válido (use YYYY-MM-DD)"
                ) from exc
            if fecha_final < fecha_inicial:
                raise ValueError(
                    "El valor de fecha final no puede ser anterior a fecha inicial"
                )

        bodega_id = cls._bodega_id_desde_query(qp)

        tipos_doc = tipos_doc_resolver(qp)

        if busqueda:
            formas: Tuple[int, ...] = ()
            sin_pagar = False
            sin_enviar_dian = False
            pago_en_linea = False
        else:
            formas = tuple(parse_id_list_from_query(qp, "formas_pago"))
            sin_pagar = parse_bool_param(qp, "facturas_sin_pagar", default=False)
            sin_enviar_dian = parse_bool_param(
                qp, "documentos_sin_enviar_dian", default=False
            )
            pago_en_linea = parse_bool_param(qp, "pago_en_linea", default=False)

        mesa_raw = qp.get("mesa_asignada")
        mesa_asignada = (
            parse_bool_param(qp, "mesa_asignada")
            if mesa_raw is not None and str(mesa_raw).strip() != ""
            else None
        )
        origen_correo = parse_bool_param(qp, "origen_correo", default=False)

        return FacturasDetalladasPosParams(
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            bodega_id=bodega_id,
            tipos_doc=tipos_doc,
            formas_pago=formas,
            facturas_sin_pagar=sin_pagar,
            documentos_sin_enviar_dian=sin_enviar_dian,
            mesa_asignada=mesa_asignada,
            busqueda=busqueda,
            origen_correo=origen_correo,
            pago_en_linea=pago_en_linea,
        )

    @classmethod
    def respuesta_desde_peticion(
        cls, user: Any, request
    ) -> Union[Dict[str, Any], FileResponse]:
        params = cls.params_desde_query(request.query_params)
        if parse_bool_param(request.query_params, "imprimir", default=False):
            return cls.generar_pdf(user, params)
        return cls.generar(user, params)

    @classmethod
    def generar(cls, user: Any, params: FacturasDetalladasPosParams) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "read")
        payload = cls._build_payload(user, params)
        return {
            "message": "Informe de facturas detalladas generado exitosamente",
            "data": payload,
        }

    @staticmethod
    def _lineas_estimadas_pdf_detalladas(payload: Dict[str, Any]) -> int:
        """
        Estima líneas para alto de tirilla (una página continua).
        """
        lineas = 26
        for d in payload.get("documentos") or []:
            lineas += 6
            lineas += 2 + len(d.get("items") or []) * 2
            lineas += 2 + len(d.get("pagos") or []) * 2
            lineas += 2
        lineas += 52
        return lineas

    @classmethod
    def generar_pdf(
        cls, user: Any, params: FacturasDetalladasPosParams
    ) -> FileResponse:
        DocumentoService.validate_permissions(user, "read")
        payload = cls._build_payload(user, params)
        dummy = type("R", (), {"user": user})()
        lineas = cls._lineas_estimadas_pdf_detalladas(payload)
        tirilla = DocumentoImpresionService.contexto_tirilla_pos_altura_lineas(
            lineas_estimadas=lineas,
            alto_min_mm=120,
        )
        ctx = {
            **tirilla,
            "empresa": DocumentoImpresionService.get_datos_empresa(dummy),
            "logo_base64": DocumentoImpresionService.get_logo(dummy),
            "payload": payload,
        }
        html_string = render_to_string(
            "pdf_templates/informe_facturas_detalladas_pos.html",
            ctx,
        )
        pdf_bytes = HTML(string=html_string).write_pdf()
        fname = f"facturas_detalladas_{params.fecha_inicial:%Y%m%d}_{params.fecha_final:%Y%m%d}.pdf"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{fname}"'
        return response

    @classmethod
    def _build_payload(
        cls, user: Any, params: FacturasDetalladasPosParams
    ) -> Dict[str, Any]:
        dummy_r = type("R", (), {"user": user})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy_r)

        bodega_row = (
            Bodega.objects.filter(pk=params.bodega_id)
            .values("prefijo", "descripcion")
            .first()
        )
        if not bodega_row:
            raise ValueError(_("La bodega indicada no existe"))
        prefijo_bodega = (bodega_row["prefijo"] or "").strip()

        qs = cls._documentos_filtrados(params, prefijo_bodega)
        docs_list = list(qs)

        documentos_payload = [
            cls._serializar_documento(doc, params.bodega_id, user=user)
            for doc in docs_list
        ]
        fecha_ref = params.fecha_final or params.fecha_inicial or date.today()
        resumen = cls._resumen_desde_documentos(
            [d.id for d in docs_list], params.bodega_id, fecha_ref
        )

        if params.fecha_inicial and params.fecha_final:
            periodo_fmt = (
                f"{params.fecha_inicial:%d/%m/%Y} — {params.fecha_final:%d/%m/%Y}"
            )
            jornada_fmt = _jornada_fiscal_txt(params.fecha_final)
        elif params.busqueda:
            periodo_fmt = f"Búsqueda: {params.busqueda}"
            jornada_fmt = ""
        else:
            periodo_fmt = ""
            jornada_fmt = ""

        return {
            "cabecera": {
                "empresa": empresa.get("razon_social") or "",
                "nit": empresa.get("nit") or "",
                "nit_etiqueta": empresa.get("nit_etiqueta") or "NIT",
                "titulo": "Listado de facturas detalladas",
                "bodega_id": params.bodega_id,
                "bodega": bodega_row["descripcion"] or "",
                "prefijo_bodega": prefijo_bodega,
                "fecha_inicial": (
                    params.fecha_inicial.isoformat() if params.fecha_inicial else ""
                ),
                "fecha_final": (
                    params.fecha_final.isoformat() if params.fecha_final else ""
                ),
                "periodo_fmt": periodo_fmt,
                "jornada_fiscal_fmt": jornada_fmt,
            },
            "documentos": documentos_payload,
            "resumen": resumen,
        }

    @staticmethod
    def _aplicar_filtro_origen_correo(qs, params: FacturasDetalladasPosParams):
        if not params.origen_correo:
            return qs
        return qs.filter(origen=OrigenChoices.EMAIL)

    @staticmethod
    def _aplicar_filtro_pago_en_linea(qs, params: FacturasDetalladasPosParams):
        if not params.pago_en_linea:
            return qs
        return qs.filter(qr_pagado=True)

    @classmethod
    def _documentos_por_busqueda(
        cls,
        params: FacturasDetalladasPosParams,
        *,
        prefijo_bodega: str | None = None,
        exigir_cerrado_y_prefijo: bool = False,
        prefetch_items: bool = True,
        prefetch_electronicos: bool = True,
    ):
        """
        Consulta por texto libre, sin filtros de estado / forma de pago.
        """
        items_pf = DocumentoItem.objects.filter(
            bodega_id=params.bodega_id
        ).select_related("producto")

        qs = Documento.objects.filter(
            anulado=False,
            documentos_items__bodega_id=params.bodega_id,
        ).filter(q_filtro_tipo_documento_fv_informe(params.tipos_doc))
        if exigir_cerrado_y_prefijo:
            qs = qs.filter(
                prefijo__iexact=(prefijo_bodega or "").strip(),
                estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            )
        if params.fecha_inicial is not None and params.fecha_final is not None:
            qs = qs.filter(
                q_fecha_operativa_documento_rango(
                    params.fecha_inicial, params.fecha_final
                )
            )
        elif params.fecha_inicial is not None:
            qs = qs.filter(q_fecha_operativa_documento_gte(params.fecha_inicial))
        elif params.fecha_final is not None:
            qs = qs.filter(q_fecha_operativa_documento_lte(params.fecha_final))

        qs = cls._aplicar_filtro_busqueda(qs, params.busqueda)
        qs = cls._aplicar_filtro_mesa(qs, params.mesa_asignada)

        qs = (
            qs.select_related(
                "tipo_de_documento",
                "factura_origen__tipo_de_documento",
                "tercero",
                "vendedor",
                "forma_de_pago",
                "mesa",
                "usuario",
            )
            .prefetch_related(
                *(
                    [Prefetch("documentos_items", queryset=items_pf)]
                    if prefetch_items
                    else []
                ),
                Prefetch(
                    "documentos_pagos",
                    queryset=DocumentoPago.objects.filter(
                        es_domicilio=False
                    ).select_related("forma_pago"),
                ),
                *(
                    [cls._prefetch_documentos_electronicos()]
                    if prefetch_electronicos
                    else []
                ),
            )
            .distinct()
            .order_by("-fecha", "-numero_documento", "prefijo")
        )

        sin_rango_fechas = params.fecha_inicial is None and params.fecha_final is None
        qs = cls._aplicar_filtro_origen_correo(qs, params)
        if sin_rango_fechas:
            return qs[:_LIMITE_BUSQUEDA_SIN_FECHA]
        return qs

    @classmethod
    def _documentos_filtrados(
        cls, params: FacturasDetalladasPosParams, prefijo_bodega: str
    ):
        if params.busqueda:
            return cls._documentos_por_busqueda(
                params,
                prefijo_bodega=prefijo_bodega,
                exigir_cerrado_y_prefijo=True,
            )

        doc_ids_items_qs = (
            DocumentoItem.objects.filter(
                bodega_id=params.bodega_id,
                documento__prefijo__iexact=prefijo_bodega,
                documento__anulado=False,
                documento__estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            )
            .filter(
                q_filtro_tipo_documento_fv_informe(
                    params.tipos_doc, field_prefix="documento__"
                )
            )
            .filter(
                q_fecha_operativa_documento_rango(
                    params.fecha_inicial,
                    params.fecha_final,
                    field_prefix="documento__",
                )
            )
        )
        doc_ids_items = list(
            doc_ids_items_qs.values_list("documento_id", flat=True).distinct()
        )

        items_pf = DocumentoItem.objects.filter(
            bodega_id=params.bodega_id
        ).select_related("producto")

        qs = (
            Documento.objects.filter(
                id__in=doc_ids_items or [-1],
                prefijo__iexact=prefijo_bodega,
                anulado=False,
                estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            )
            .filter(q_filtro_tipo_documento_fv_informe(params.tipos_doc))
            .filter(
                q_fecha_operativa_documento_rango(
                    params.fecha_inicial,
                    params.fecha_final,
                )
            )
            .select_related(
                "tipo_de_documento",
                "tercero",
                "vendedor",
                "forma_de_pago",
                "mesa",
                "usuario",
            )
            .prefetch_related(
                Prefetch("documentos_items", queryset=items_pf),
                Prefetch(
                    "documentos_pagos",
                    queryset=DocumentoPago.objects.filter(
                        es_domicilio=False
                    ).select_related("forma_pago"),
                ),
                FacturasDetalladasPosService._prefetch_documentos_electronicos(),
            )
            .order_by("fecha", "prefijo", "numero_documento")
        )

        if params.facturas_sin_pagar:
            qs = qs.filter(
                tipo_de_documento__cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
                estado_pago=EstadoPagoChoices.SIN_PAGAR,
            )

        if params.formas_pago:
            qs = qs.filter(
                Q(documentos_pagos__forma_pago_id__in=params.formas_pago)
                | Q(forma_de_pago_id__in=params.formas_pago)
            ).distinct()

        if params.documentos_sin_enviar_dian:
            qs = cls._aplicar_filtro_sin_enviar_dian(qs)

        qs = cls._aplicar_filtro_pago_en_linea(qs, params)

        return cls._aplicar_filtro_mesa(qs, params.mesa_asignada)

    @classmethod
    def _items_activo_fijo_para_historial(
        cls, doc: Documento, bodega_id: int, numero_inicial: int
    ) -> List[Dict[str, Any]]:
        """
        Líneas de activo fijo en FC para historial / facturas detalladas.
        """
        relacion = getattr(doc, "activos_fijos_documento", None)
        if relacion is None:
            return []

        items_out: List[Dict[str, Any]] = []
        numero = int(numero_inicial)
        for af in sorted(relacion.all(), key=lambda row: row.id):
            if af.bodega_id != bodega_id:
                continue
            numero += 1
            cant = af.cantidad or Decimal("0")
            pu = af.valor_unitario or Decimal("0")
            tot = af.valor_total if af.valor_total is not None else Decimal("0")
            activo = af.activo_fijo
            ref = (getattr(activo, "codigo", None) or "").strip()
            desc = (getattr(activo, "descripcion", None) or "").strip()
            items_out.append(
                {
                    "numero_item": numero,
                    "producto_referencia": ref,
                    "producto_descripcion": desc,
                    "cantidad": float(cant),
                    "cantidad_fmt": formato_colombiano(cant, decimales=2),
                    "precio_unitario": float(pu),
                    "precio_unitario_fmt": _fmt_decimal(Decimal(str(pu))),
                    "total_linea": float(tot),
                    "total_linea_fmt": _fmt_decimal(Decimal(str(tot))),
                    "es_activo_fijo": True,
                }
            )
        return items_out

    @classmethod
    def _items_gasto_para_historial(
        cls, doc: Documento, numero_inicial: int
    ) -> List[Dict[str, Any]]:
        """
        Líneas de gasto en FC para historial / facturas detalladas (HU-02).
        """
        relacion = getattr(doc, "gastos_documento", None)
        if relacion is None:
            return []

        items_out: List[Dict[str, Any]] = []
        numero = int(numero_inicial)
        for gd in sorted(relacion.all(), key=lambda row: row.id):
            numero += 1
            pu = gd.valor_base or Decimal("0")
            tot = gd.valor_total if gd.valor_total is not None else Decimal("0")
            gasto = gd.gasto
            ref = (getattr(gasto, "codigo", None) or "").strip()
            desc = (getattr(gasto, "nombre", None) or "").strip()
            items_out.append(
                {
                    "numero_item": numero,
                    "producto_referencia": ref,
                    "producto_descripcion": desc,
                    "cantidad": 1.0,
                    "cantidad_fmt": formato_colombiano(Decimal("1"), decimales=2),
                    "precio_unitario": float(pu),
                    "precio_unitario_fmt": _fmt_decimal(Decimal(str(pu))),
                    "total_linea": float(tot),
                    "total_linea_fmt": _fmt_decimal(Decimal(str(tot))),
                    "es_gasto": True,
                }
            )
        return items_out

    @staticmethod
    def _total_documento_cobrado(doc: Documento) -> Decimal:
        """Importe cobrado al cliente.

        ``tot_gran_total`` ya incluye bolsas, flete y domicilio en cabecera. La propina
        va en cada ``DocumentoPago`` (suma todas las líneas de pago).
        """
        base = Decimal(str(doc.tot_gran_total or 0))
        propina = Decimal("0")
        for pago in doc.documentos_pagos.all():
            if getattr(pago, "es_domicilio", False):
                continue
            propina += Decimal(str(getattr(pago, "valor_propina", None) or 0))
        if propina <= 0 and doc.factura_origen_id:
            from ewoa.inventory.constants.tipo_documento_constants import (
                TipoDocumentoConstants,
            )
            from ewoa.inventory.services.documento_item_services import (
                DocumentoItemService,
            )

            clase = doc.tipo_de_documento.clase_documento
            if clase == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
                propina = DocumentoItemService.propina_factura_origen_para_nc_total(doc)
        return base + propina

    @classmethod
    def _serializar_documento(
        cls,
        doc: Documento,
        bodega_id: int,
        user: Any = None,
        *,
        incluir_items: bool = True,
        incluir_estado_dian: bool = True,
        incluir_estado_contabilidad: bool = False,
        periodo_abierto_cache: dict | None = None,
    ) -> Dict[str, Any]:
        items_out: List[Dict[str, Any]] = []
        if incluir_items:
            for it in doc.documentos_items.all():
                if it.bodega_id != bodega_id:
                    continue
                cant = it.cantidad or Decimal("0")
                pu = it.precio_unitario or Decimal("0")
                tot = (
                    it.tot_gran_total
                    if it.tot_gran_total is not None
                    else (it.precio_total or Decimal("0"))
                )
                prod = it.producto
                ref = (
                    prop.strip()
                    if (prop := getattr(prod, "referencia", None) or "")
                    else ""
                ) or ""
                desc = (
                    prop.strip()
                    if (prop := getattr(prod, "descripcion", None) or "")
                    else ""
                ) or ""
                items_out.append(
                    {
                        "numero_item": it.numero_item,
                        "producto_referencia": ref,
                        "producto_descripcion": desc,
                        "cantidad": float(cant),
                        "cantidad_fmt": formato_colombiano(cant, decimales=2),
                        "precio_unitario": float(pu),
                        "precio_unitario_fmt": _fmt_decimal(Decimal(str(pu))),
                        "total_linea": float(tot),
                        "total_linea_fmt": _fmt_decimal(Decimal(str(tot))),
                    }
                )
            items_out.sort(key=lambda x: x["numero_item"])
            ultimo_numero = max((item["numero_item"] for item in items_out), default=0)
            items_out.extend(
                cls._items_activo_fijo_para_historial(doc, bodega_id, ultimo_numero)
            )
            ultimo_numero = max((item["numero_item"] for item in items_out), default=0)
            items_out.extend(cls._items_gasto_para_historial(doc, ultimo_numero))
            items_out.sort(key=lambda x: x["numero_item"])

        pagos_out: List[Dict[str, Any]] = []
        for p in doc.documentos_pagos.all():
            if getattr(p, "es_domicilio", False):
                continue
            pagos_out.append(
                {
                    "forma_pago_descripcion": getattr(p.forma_pago, "descripcion", "")
                    or "",
                    "valor_pago": float(p.valor_pago or 0),
                    "valor_pago_fmt": _fmt_decimal(Decimal(str(p.valor_pago or 0))),
                    "valor_propina": float(p.valor_propina or 0),
                    "valor_propina_fmt": _fmt_decimal(
                        Decimal(str(p.valor_propina or 0))
                    ),
                }
            )

        total_cobrado = cls._total_documento_cobrado(doc)

        tercero = doc.tercero
        vendedor = doc.vendedor
        mesa = doc.mesa
        bloqueo_anulacion = DocumentoService.mensaje_bloqueo_anulacion(
            doc,
            user=user,
            periodo_abierto_cache=periodo_abierto_cache,
        )
        cab_req_forma_pago = getattr(
            doc.tipo_de_documento, "cab_req_forma_pago", CabReqFormaPagoChoices.NO
        )
        estado_pago = doc.estado_pago
        estado_pago_desc = (
            EstadoPagoChoices(estado_pago).label if estado_pago is not None else None
        )
        if incluir_estado_dian and doc.es_documento_electronico():
            estado_envio, estado_envio_desc, pendiente_envio_dian = (
                cls._estado_envio_dian_desde_documento(doc)
            )
        else:
            estado_envio, estado_envio_desc, pendiente_envio_dian = (
                None,
                None,
                False,
            )

        payload = {
            "documento_id": doc.id,
            "tipo_codigo": doc.tipo_de_documento.codigo,
            "tipo_descripcion": doc.tipo_de_documento.descripcion or "",
            "prefijo": (doc.prefijo or "").strip(),
            "numero_documento": doc.numero_documento,
            "numero_completo_fmt": numero_documento_prefijo_guion(
                (doc.prefijo or "").strip(), doc.numero_documento
            ),
            "fecha": doc.fecha.isoformat(),
            "fecha_fmt": f"{doc.fecha:%d/%m/%Y}",
            "tot_gran_total": float(doc.tot_gran_total or 0),
            "tot_gran_total_fmt": _fmt_decimal(Decimal(str(doc.tot_gran_total or 0))),
            "total_documento_cobrado": float(total_cobrado),
            "total_documento_cobrado_fmt": _fmt_decimal(total_cobrado),
            "tot_descuento_fmt": _fmt_decimal(Decimal(str(doc.tot_descuento or 0))),
            "cantidad_de_bolsas": doc.cantidad_de_bolsas or 0,
            "valor_total_bolsas_fmt": _fmt_decimal(
                Decimal(str(doc.valor_total_bolsas or 0))
            ),
            "tercero_identificacion": (
                str(getattr(tercero, "identificacion", "") or "") if tercero else ""
            ),
            "tercero_nombre": (
                str(
                    getattr(tercero, "nombre_persona_o_empresa", None)
                    or getattr(tercero, "descripcion", None)
                    or ""
                )
                if tercero
                else ""
            ),
            "vendedor_fmt": (
                (
                    f"{vendedor.codigo_externo}-{vendedor.nombre}"
                    if vendedor and getattr(vendedor, "codigo_externo", None)
                    else (getattr(vendedor, "nombre", "") or "")
                )
                if vendedor
                else ""
            ),
            "mesa_descripcion": (mesa.descripcion if mesa else None),
            "items": items_out,
            "pagos": pagos_out,
            "items_count": len(items_out),
            "anulado": bool(doc.anulado),
            "es_documento_electronico": bool(doc.es_documento_electronico()),
            "puede_anular": bloqueo_anulacion is None,
            "motivo_no_anulable": bloqueo_anulacion or "",
            "cab_req_forma_pago": cab_req_forma_pago,
            "requiere_pago_multiple": doc.forma_pago_requiere_pago_multiple(),
            "estado_pago": estado_pago,
            "estado_pago_desc": estado_pago_desc,
            "estado_envio": estado_envio,
            "estado_envio_desc": estado_envio_desc,
            "pendiente_envio_dian": pendiente_envio_dian,
            "origen": int(doc.origen or OrigenChoices.NA),
            "origen_desc": OrigenChoices(int(doc.origen or OrigenChoices.NA)).label,
            "es_recibida_correo": int(doc.origen or 0) == OrigenChoices.EMAIL,
            "clase_documento": int(doc.tipo_de_documento.clase_documento),
            "estado_interfaz_cxc": int(doc.estado_interfaz_cxc or 0),
            "estado_interfaz_cxp": int(doc.estado_interfaz_cxp or 0),
        }
        if SeparadoDocumentoService.es_documento_separado(doc):
            estado_sep = doc.estado_separado
            payload["estado_separado"] = estado_sep
            if estado_sep is not None:
                payload["estado_separado_desc"] = EstadoSeparadoChoices(
                    estado_sep
                ).label
            else:
                payload["estado_separado_desc"] = None
        if incluir_estado_contabilidad:
            payload.update(payload_estado_contabilizacion(doc))
        return payload

    @classmethod
    def _resumen_desde_documentos(
        cls, documento_ids: List[int], bodega_id: int, _fecha_ref: date
    ) -> Dict[str, Any]:
        if not documento_ids:
            zero = Decimal("0")
            bolsas = {
                "cantidad": 0,
                "total_inc": 0.0,
                "total_inc_fmt": _fmt_decimal(zero),
            }
            return cls._bloques_resumen_ceros(bolsas)

        items = DocumentoItem.objects.filter(
            documento_id__in=documento_ids, bodega_id=bodega_id
        ).select_related("documento__tipo_de_documento")

        fv = TipoDocumentoConstants.CLASE_FACTURA_VENTA
        nc = TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
        items_fv = items.filter(documento__tipo_de_documento__clase_documento=fv)
        items_nc = items.filter(documento__tipo_de_documento__clase_documento=nc)

        agg_fv = items_fv.aggregate(
            unidades=Coalesce(Sum("cantidad"), Decimal("0")),
            descuento=Coalesce(Sum("tot_descuento"), Decimal("0")),
            total=Coalesce(Sum("tot_gran_total"), Decimal("0")),
            base_iva=Coalesce(Sum("tot_base"), Decimal("0")),
            iva=Coalesce(Sum("tot_valor_iva"), Decimal("0")),
            base_inc=Coalesce(Sum("tot_base_inc"), Decimal("0")),
            inc=Coalesce(Sum("tot_valor_inc"), Decimal("0")),
        )
        agg_nc = items_nc.aggregate(
            total=Coalesce(Sum("tot_gran_total"), Decimal("0")),
            base_iva=Coalesce(Sum("tot_base"), Decimal("0")),
            iva=Coalesce(Sum("tot_valor_iva"), Decimal("0")),
            base_inc=Coalesce(Sum("tot_base_inc"), Decimal("0")),
            inc=Coalesce(Sum("tot_valor_inc"), Decimal("0")),
        )
        unidades_fv = agg_fv["unidades"] or Decimal("0")
        desc_fv = agg_fv["descuento"] or Decimal("0")
        neta_fv = agg_fv["total"] or Decimal("0")
        bruta_fv = neta_fv + desc_fv
        total_nc = agg_nc["total"] or Decimal("0")
        base_iva_nc = agg_nc["base_iva"] or Decimal("0")
        iva_nc = agg_nc["iva"] or Decimal("0")
        base_inc_nc = agg_nc["base_inc"] or Decimal("0")
        inc_nc = agg_nc["inc"] or Decimal("0")
        base_iva_fv = agg_fv["base_iva"] or Decimal("0")
        iva_fv = agg_fv["iva"] or Decimal("0")
        base_inc_fv = agg_fv["base_inc"] or Decimal("0")
        inc_fv = agg_fv["inc"] or Decimal("0")

        total_ventas = neta_fv - total_nc
        base_iva_neta = base_iva_fv - base_iva_nc
        iva_neta = iva_fv - iva_nc
        base_inc_neta = base_inc_fv - base_inc_nc
        inc_neta = inc_fv - inc_nc

        bolsas_agg = Documento.objects.filter(id__in=documento_ids).aggregate(
            cantidad=Coalesce(Sum("cantidad_de_bolsas"), 0),
            total=Coalesce(Sum("valor_total_bolsas"), Decimal("0")),
        )
        bolsas = {
            "cantidad": int(bolsas_agg["cantidad"] or 0),
            "total_inc": float(bolsas_agg["total"] or 0),
            "total_inc_fmt": _fmt_decimal(Decimal(str(bolsas_agg["total"] or 0))),
        }

        return {
            "facturacion": {
                "unidades_vendidas": float(unidades_fv),
                "unidades_vendidas_fmt": formato_colombiano(unidades_fv, decimales=0),
                "facturacion_bruta": float(bruta_fv),
                "facturacion_bruta_fmt": _fmt_decimal(bruta_fv),
                "descuentos": float(desc_fv),
                "descuentos_fmt": _fmt_decimal(desc_fv),
                "facturacion_neta": float(neta_fv),
                "facturacion_neta_fmt": _fmt_decimal(neta_fv),
                "gravada_iva": float(base_iva_fv),
                "gravada_iva_fmt": _fmt_decimal(base_iva_fv),
                "iva_facturacion": float(iva_fv),
                "iva_facturacion_fmt": _fmt_decimal(iva_fv),
                "gravada_ico": float(base_inc_fv),
                "gravada_ico_fmt": _fmt_decimal(base_inc_fv),
                "impoconsumo_facturas": float(inc_fv),
                "impoconsumo_facturas_fmt": _fmt_decimal(inc_fv),
                "total_inc_bolsas_fmt": bolsas["total_inc_fmt"],
                "bolsas": bolsas,
            },
            "notas_credito": {
                "total": float(total_nc),
                "total_fmt": _fmt_decimal(total_nc),
                "gravada_iva": float(base_iva_nc),
                "gravada_iva_fmt": _fmt_decimal(base_iva_nc),
                "iva": float(iva_nc),
                "iva_fmt": _fmt_decimal(iva_nc),
                "gravada_ico": float(base_inc_nc),
                "gravada_ico_fmt": _fmt_decimal(base_inc_nc),
                "impoconsumo": float(inc_nc),
                "impoconsumo_fmt": _fmt_decimal(inc_nc),
            },
            "ventas_netas": {
                "total": float(total_ventas),
                "total_fmt": _fmt_decimal(total_ventas),
                "gravada_iva": float(base_iva_neta),
                "gravada_iva_fmt": _fmt_decimal(base_iva_neta),
                "iva": float(iva_neta),
                "iva_fmt": _fmt_decimal(iva_neta),
                "gravada_ico": float(base_inc_neta),
                "gravada_ico_fmt": _fmt_decimal(base_inc_neta),
                "impoconsumo": float(inc_neta),
                "impoconsumo_fmt": _fmt_decimal(inc_neta),
                "total_inc_bolsas_fmt": bolsas["total_inc_fmt"],
                "bolsas": bolsas,
            },
        }

    @staticmethod
    def _bloques_resumen_ceros(bolsas: Dict[str, Any]) -> Dict[str, Any]:
        z = Decimal("0")
        zf = _fmt_decimal(z)
        return {
            "facturacion": {
                "unidades_vendidas": 0.0,
                "unidades_vendidas_fmt": "0",
                "facturacion_bruta": 0.0,
                "facturacion_bruta_fmt": zf,
                "descuentos": 0.0,
                "descuentos_fmt": zf,
                "facturacion_neta": 0.0,
                "facturacion_neta_fmt": zf,
                "gravada_iva": 0.0,
                "gravada_iva_fmt": zf,
                "iva_facturacion": 0.0,
                "iva_facturacion_fmt": zf,
                "gravada_ico": 0.0,
                "gravada_ico_fmt": zf,
                "impoconsumo_facturas": 0.0,
                "impoconsumo_facturas_fmt": zf,
                "total_inc_bolsas_fmt": bolsas["total_inc_fmt"],
                "bolsas": bolsas,
            },
            "notas_credito": {
                "total": 0.0,
                "total_fmt": zf,
                "gravada_iva": 0.0,
                "gravada_iva_fmt": zf,
                "iva": 0.0,
                "iva_fmt": zf,
                "gravada_ico": 0.0,
                "gravada_ico_fmt": zf,
                "impoconsumo": 0.0,
                "impoconsumo_fmt": zf,
            },
            "ventas_netas": {
                "total": 0.0,
                "total_fmt": zf,
                "gravada_iva": 0.0,
                "gravada_iva_fmt": zf,
                "iva": 0.0,
                "iva_fmt": zf,
                "gravada_ico": 0.0,
                "gravada_ico_fmt": zf,
                "impoconsumo": 0.0,
                "impoconsumo_fmt": zf,
                "total_inc_bolsas_fmt": bolsas["total_inc_fmt"],
                "bolsas": bolsas,
            },
        }
