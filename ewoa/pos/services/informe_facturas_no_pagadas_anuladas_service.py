from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from io import BytesIO
from typing import Any, Dict, List, Optional, Union

from django.db.models import Q
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from weasyprint import HTML

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoEdicionChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.utils.documento_fmt import numero_documento_prefijo_guion
from ewoa.pos.utils.fecha_operativa import q_fecha_operativa_documento
from ewoa.pos.utils.informe_tipos_documento import (
    q_filtro_tipo_documento_fv_informe,
    tipos_doc_desde_peticion,
)
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.request_parsers import parse_bool_param

# pylint: disable=import-error,no-member


ESTADO_ANULADA = "Anulada"
ESTADO_NO_PAGADA = "No pagada"


@dataclass
class InformeFacturasNoPagadasAnuladasParams:
    fecha: date
    bodega_id: int
    tipos_doc: Optional[tuple[int, ...]] = None


class InformeFacturasNoPagadasAnuladasService:
    """
    Informe facturas no pagadas / anuladas (POS).

    Criterio (``inm_documento`` + ``inp_tipo_documento``):
    - Clase documento = factura de venta, fecha y bodega vía ítems, edición cerrada.
    - **Anulada:** ``anulado`` = True (prioridad en la etiqueta mostrada).
    - **No pagada:** tipo exige pago múltiple (``cab_req_forma_pago`` = SI_MULTIPLE),
      ``anulado`` = False y ``estado_pago`` = 0 (``EstadoPagoChoices.SIN_PAGAR``).
      No se usa ``inm_documento_pago`` para esta regla: el estado de pago del encabezado es la fuente.
    """

    @classmethod
    def params_desde_query(cls, qp) -> InformeFacturasNoPagadasAnuladasParams:
        fecha_raw = qp.get("fecha")
        if not fecha_raw or str(fecha_raw).strip() == "":
            raise ValueError(_("El valor de fecha es obligatorio"))
        try:
            fecha = safe_parse_date(str(fecha_raw))
        except ValueError as exc:
            raise ValueError(_("El valor de fecha no tiene un formato válido")) from exc

        raw_bodega = qp.get("bodega")
        if raw_bodega in (None, "") or str(raw_bodega).strip() == "":
            raw_bodega = qp.get("bodega_id")
        if raw_bodega in (None, "") or str(raw_bodega).strip() == "":
            raise ValueError(_("El valor de bodega es obligatorio"))
        try:
            bodega_id = int(str(raw_bodega).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "El valor de bodega debe ser un identificador numérico válido"
            ) from exc

        return InformeFacturasNoPagadasAnuladasParams(
            fecha=fecha,
            bodega_id=bodega_id,
            tipos_doc=tipos_doc_desde_peticion(qp),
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
    def generar(
        cls, user: Any, params: InformeFacturasNoPagadasAnuladasParams
    ) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "read")
        payload = cls._build_payload(user, params)
        return {
            "message": "Informe generado exitosamente",
            "data": payload,
        }

    @classmethod
    def generar_pdf(
        cls, user: Any, params: InformeFacturasNoPagadasAnuladasParams
    ) -> FileResponse:
        DocumentoService.validate_permissions(user, "read")
        payload = cls._build_payload(user, params)
        dummy = type("R", (), {"user": user})()
        n_filas = len(payload.get("facturas") or [])
        lineas = 18 + max(1, n_filas) + 10
        tirilla = DocumentoImpresionService.contexto_tirilla_pos_altura_lineas(
            lineas_estimadas=lineas,
        )
        ctx = {
            **tirilla,
            "empresa": DocumentoImpresionService.get_datos_empresa(dummy),
            "logo_base64": DocumentoImpresionService.get_logo(dummy),
            "payload": payload,
        }
        html_string = render_to_string(
            "pdf_templates/informe_facturas_no_pagadas_anuladas.html",
            ctx,
        )
        pdf_bytes = HTML(string=html_string).write_pdf()
        fname = f"informe_facturas_no_pagadas_anuladas_{params.fecha:%Y%m%d}.pdf"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{fname}"'
        return response

    @classmethod
    def _build_payload(
        cls, user: Any, params: InformeFacturasNoPagadasAnuladasParams
    ) -> Dict[str, Any]:
        dummy_request = type("R", (), {"user": user})()
        empresa = DocumentoImpresionService.get_datos_empresa(dummy_request)
        bodega_desc = (
            Bodega.objects.filter(pk=params.bodega_id)
            .values_list("descripcion", flat=True)
            .first()
            or ""
        )
        docs = cls._documentos_filtrados(params)
        facturas = cls._facturas(docs)

        total_no_pagadas = sum(1 for x in facturas if x["estado"] == ESTADO_NO_PAGADA)
        total_anuladas = sum(1 for x in facturas if x["estado"] == ESTADO_ANULADA)

        return {
            "cabecera": {
                "empresa": empresa.get("razon_social") or "",
                "nit": empresa.get("nit") or "",
                "nit_etiqueta": empresa.get("nit_etiqueta") or "NIT",
                "fecha": params.fecha.isoformat(),
                "bodega_descripcion": bodega_desc,
                "titulo": "Facturas no pagadas / anuladas",
            },
            "facturas": facturas,
            "totales": {
                "total_no_pagadas": total_no_pagadas,
                "total_anuladas": total_anuladas,
                "total_registros": len(facturas),
            },
        }

    @classmethod
    def _documentos_filtrados(cls, params: InformeFacturasNoPagadasAnuladasParams):
        # Anuladas: cualquier FV anulada del día/bodega.
        # No pagadas: solo FV no anuladas, con pago múltiple y estado_pago = 0 (sin pagar).
        estados_objetivo = Q(anulado=True) | Q(
            anulado=False,
            tipo_de_documento__cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
        )
        return (
            Documento.objects.filter(
                documentos_items__bodega_id=params.bodega_id,
                tipo_de_documento__clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            )
            .filter(q_fecha_operativa_documento(params.fecha))
            .filter(q_filtro_tipo_documento_fv_informe(params.tipos_doc))
            .filter(estados_objetivo)
            .select_related("tipo_de_documento")
            .distinct()
            .order_by("tipo_de_documento__codigo", "prefijo", "numero_documento")
        )

    @classmethod
    def _facturas(cls, documentos) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for doc in documentos:
            estado = None
            if doc.anulado:
                estado = "Anulada"
            elif doc.es_no_pagada_para_informe_pos():
                estado = "No pagada"

            if not estado:
                continue

            codigo = doc.tipo_de_documento.codigo
            pref = (doc.prefijo or "").strip()
            out.append(
                {
                    "tipo_doc": codigo,
                    "tipo_documento": codigo,
                    "prefijo": pref,
                    "numero": doc.numero_documento,
                    "numero_documento": numero_documento_prefijo_guion(
                        pref, doc.numero_documento
                    ),
                    "estado": estado,
                    "anulado": bool(doc.anulado),
                    "estado_pago": int(doc.estado_pago),
                }
            )
        return out
