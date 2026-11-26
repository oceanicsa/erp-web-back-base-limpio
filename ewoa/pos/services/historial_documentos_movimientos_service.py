"""Historial de documentos para pantalla de movimientos (diseño B).

Incluye documentos con ítems en la bodega y también cabeceras sin ítems (p. ej. factura
de compra creada desde XML) cuyo prefijo coincide con la bodega.
"""

from __future__ import annotations

from typing import Any, Dict, Tuple

from django.db.models import Exists, OuterRef, Prefetch, Q
from django.utils.translation import gettext as _

from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    DocumentoPago,
    EstadoPagoChoices,
)
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices, TipoDocumento
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.services.facturas_detalladas_pos_service import (
    FacturasDetalladasPosParams,
    FacturasDetalladasPosService,
    _jornada_fiscal_txt,
)
from ewoa.pos.utils.fecha_operativa import q_fecha_documento_rango_historial
from ewoa.pos.utils.informe_tipos_documento import (
    tipos_doc_desde_peticion_historial_movimientos,
)


class HistorialDocumentosMovimientosService:
    """
    Consulta de documentos para el historial del módulo movimientos (diseño B).
    """

    @classmethod
    def params_desde_query(cls, qp) -> FacturasDetalladasPosParams:
        return FacturasDetalladasPosService.params_desde_query(
            qp,
            tipos_doc_resolver=tipos_doc_desde_peticion_historial_movimientos,
        )

    @classmethod
    def respuesta_desde_peticion(cls, user: Any, request) -> Dict[str, Any]:
        params = cls.params_desde_query(request.query_params)
        return cls.generar(user, params)

    @classmethod
    def generar(cls, user: Any, params: FacturasDetalladasPosParams) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "read")
        payload = cls._build_payload(user, params)
        return {
            "message": "Historial de documentos generado exitosamente",
            "data": payload,
        }

    @classmethod
    def _requiere_estado_dian(cls, params: FacturasDetalladasPosParams) -> bool:
        if params.documentos_sin_enviar_dian:
            return True
        if not params.tipos_doc:
            return True
        return TipoDocumento.objects.filter(
            pk__in=params.tipos_doc,
            es_documento_electronico=True,
        ).exists()

    @classmethod
    def _prefetch_lista_historial(cls, qs, *, requiere_estado_dian: bool):
        prefetches = [
            Prefetch(
                "documentos_pagos",
                queryset=DocumentoPago.objects.filter(
                    es_domicilio=False
                ).select_related("forma_pago"),
            ),
        ]
        if requiere_estado_dian:
            prefetches.append(
                FacturasDetalladasPosService._prefetch_documentos_electronicos()
            )
        return qs.prefetch_related(*prefetches)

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
        requiere_dian = cls._requiere_estado_dian(params)
        qs = cls._documentos_filtrados(
            params,
            prefijo_bodega=prefijo_bodega,
            requiere_estado_dian=requiere_dian,
        )
        qs = qs.annotate(
            tiene_asiento_contable=Exists(
                DocumentoCt.objects.filter(
                    documento_inv_origen_id=OuterRef("pk"),
                    anulado=False,
                )
            )
        )
        docs_list = list(qs)

        periodo_cache: Dict[Tuple[int, int], bool] = {}
        documentos_payload = [
            FacturasDetalladasPosService._serializar_documento(
                doc,
                params.bodega_id,
                user=user,
                incluir_items=False,
                incluir_estado_dian=requiere_dian,
                incluir_estado_contabilidad=True,
                periodo_abierto_cache=periodo_cache,
            )
            for doc in docs_list
        ]

        return {
            "cabecera": {
                "empresa": empresa.get("razon_social") or "",
                "nit": empresa.get("nit") or "",
                "nit_etiqueta": empresa.get("nit_etiqueta") or "NIT",
                "titulo": "Historial de documentos",
                "bodega_id": params.bodega_id,
                "bodega": bodega_row["descripcion"] or "",
                "prefijo_bodega": prefijo_bodega,
                "fecha_inicial": (
                    params.fecha_inicial.isoformat() if params.fecha_inicial else ""
                ),
                "fecha_final": (
                    params.fecha_final.isoformat() if params.fecha_final else ""
                ),
                "periodo_fmt": (
                    f"{params.fecha_inicial:%d/%m/%Y} — {params.fecha_final:%d/%m/%Y}"
                    if params.fecha_inicial and params.fecha_final
                    else (f"Búsqueda: {params.busqueda}" if params.busqueda else "")
                ),
                "jornada_fiscal_fmt": (
                    _jornada_fiscal_txt(params.fecha_final)
                    if params.fecha_final
                    else ""
                ),
            },
            "documentos": documentos_payload,
            "resumen": {},
        }

    @classmethod
    def _documentos_filtrados(
        cls,
        params: FacturasDetalladasPosParams,
        *,
        prefijo_bodega: str = "",
        requiere_estado_dian: bool = True,
    ):
        """
        Documentos en rango de fechas y tipos:

        - Con ítems en la bodega consultada, **o**
        - Con líneas de activo fijo en esa bodega, **o**
        - Con gastos cuyo prefijo coincida con el de la bodega, **o**
        - Solo cabecera (sin ítems) cuyo prefijo coincida con el de la bodega
          (p. ej. factura de compra creada desde XML).

        Incluye edición abierta y cerrada.
        Con ``busqueda`` ignora fechas/estado/forma de pago.
        """
        if params.busqueda:
            return FacturasDetalladasPosService._documentos_por_busqueda(
                params,
                prefijo_bodega=None,
                exigir_cerrado_y_prefijo=False,
                prefetch_items=False,
                prefetch_electronicos=requiere_estado_dian,
            )

        fecha_q = q_fecha_documento_rango_historial(
            params.fecha_inicial,
            params.fecha_final,
        )

        items_en_bodega = DocumentoItem.objects.filter(
            documento_id=OuterRef("pk"),
            bodega_id=params.bodega_id,
        )
        activos_en_bodega = ActivoFijoDocumento.objects.filter(
            documento_id=OuterRef("pk"),
            bodega_id=params.bodega_id,
        )
        gastos_en_documento = GastoDocumento.objects.filter(
            documento_id=OuterRef("pk"),
        )
        sin_lineas_inventario = ~Exists(
            DocumentoItem.objects.filter(documento_id=OuterRef("pk"))
        )

        pertenece_bodega = Q(Exists(items_en_bodega)) | Q(Exists(activos_en_bodega))
        if prefijo_bodega:
            pertenece_bodega |= (
                Q(Exists(gastos_en_documento), prefijo__iexact=prefijo_bodega)
                | Q(prefijo__iexact=prefijo_bodega) & sin_lineas_inventario
            )
        else:
            pertenece_bodega |= Q(Exists(gastos_en_documento))

        qs = (
            Documento.objects.filter(
                tipo_de_documento_id__in=params.tipos_doc,
                anulado=False,
            )
            .filter(fecha_q)
            .filter(pertenece_bodega)
            .distinct()
            .select_related(
                "tipo_de_documento",
                "factura_origen__tipo_de_documento",
                "tercero",
                "vendedor",
                "forma_de_pago",
                "mesa",
                "usuario",
            )
        )
        qs = cls._prefetch_lista_historial(
            qs, requiere_estado_dian=requiere_estado_dian
        ).order_by("-fecha", "-numero_documento", "prefijo")

        if params.facturas_sin_pagar:
            qs = qs.filter(
                tipo_de_documento__cab_req_forma_pago=(
                    CabReqFormaPagoChoices.SI_MULTIPLE
                ),
                estado_pago=EstadoPagoChoices.SIN_PAGAR,
            )

        if params.formas_pago:
            qs = qs.filter(
                Q(documentos_pagos__forma_pago_id__in=params.formas_pago)
                | Q(forma_de_pago_id__in=params.formas_pago)
            ).distinct()

        if params.documentos_sin_enviar_dian:
            qs = FacturasDetalladasPosService._aplicar_filtro_sin_enviar_dian(qs)

        qs = FacturasDetalladasPosService._aplicar_filtro_origen_correo(qs, params)
        qs = FacturasDetalladasPosService._aplicar_filtro_pago_en_linea(qs, params)

        return FacturasDetalladasPosService._aplicar_filtro_mesa(
            qs, params.mesa_asignada
        )
