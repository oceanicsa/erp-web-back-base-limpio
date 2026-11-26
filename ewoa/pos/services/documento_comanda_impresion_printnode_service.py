"""
Impresión de comandas POS por sección KDS vía PrintNode.
"""

from __future__ import annotations

from typing import Any

from django.utils import timezone

from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaPrintnodeError,
    DocumentoComandaValidacionError,
)
from ewoa.pos.models.kds import PosKdsSeccion
from ewoa.pos.services.comanda_impresion_cabecera_service import (
    ComandaImpresionCabeceraService,
)
from ewoa.pos.services.comanda_impresion_incremental_service import (
    ComandaImpresionIncrementalService,
)
from ewoa.pos.services.comanda_impresion_preparacion_service import (
    ComandaImpresionPreparacionService,
)
from ewoa.pos.services.escpos_comanda import build_escpos_comanda_bytes
from ewoa.pos.services.pos_impresion_transport import send_pos_raw_ticket


class DocumentoComandaImpresionPrintnodeService:
    """
    Agrupa ítems del documento por sección KDS y envía un ticket por impresora.
    """

    @classmethod
    def ejecutar(  # pylint: disable=too-many-locals
        cls,
        user,
        documento_id: int,
        *,
        mesa_nombre_override: str | None = None,
    ) -> dict[str, Any]:
        documento, resolucion = ComandaImpresionPreparacionService.preparar_impresion(
            user,
            documento_id,
            codigo_sin_items="POS_PRINT_001",
        )
        lineas_impresion = resolucion.lineas

        buckets, _general, omitidos = (
            ComandaImpresionIncrementalService.agrupar_items_por_seccion_kds(
                lineas_impresion
            )
        )

        # En PrintNode solo se imprimen secciones con impresora configurada.
        buckets_impresion: dict[int, list] = {}
        for seccion_id, seccion_lineas in buckets.items():
            seccion = PosKdsSeccion.objects.filter(pk=seccion_id).first()
            if seccion is None or not seccion.impresora_id:
                for linea in seccion_lineas:
                    prod = linea.item.producto
                    producto_desc = (
                        (prod.descripcion or "").strip() if prod else ""
                    ) or f"Ítem {linea.item.numero_item}"
                    omitidos.append(
                        {
                            "motivo": "seccion_sin_impresora",
                            "seccion_id": seccion_id,
                            "seccion": seccion.descripcion if seccion else None,
                            "producto_desc": producto_desc,
                            "numero_item": linea.item.numero_item,
                        }
                    )
                continue
            buckets_impresion[seccion_id] = seccion_lineas

        if not buckets_impresion:
            raise DocumentoComandaValidacionError(
                detail={
                    "message": "Ningún ítem pudo enrutarse a una impresora",
                    "errors": [
                        {
                            "code": "POS_PRINT_002",
                            "message": (
                                "Configure comandas de cocina e impresoras "
                                "PrintNode, y asocie grupos de producto a "
                                "cada sección."
                            ),
                            "field": "impresora_id",
                        }
                    ],
                    "omitidos": omitidos,
                }
            )

        cabecera_mesa = ComandaImpresionCabeceraService.resolver(
            documento,
            mesa_nombre_override=mesa_nombre_override,
        )

        doc_ref = (
            f"{documento.tipo_de_documento.codigo} "
            f"{documento.prefijo}-{documento.numero_documento}"
        )
        impreso_en = timezone.localtime(timezone.now()).strftime("%d/%m/%Y %H:%M")

        secciones_por_id = PosKdsSeccion.objects.in_bulk(buckets_impresion.keys())
        jobs: list[dict[str, Any]] = []

        for seccion_id, seccion_lineas in buckets_impresion.items():
            seccion = secciones_por_id.get(seccion_id)
            if seccion is None or not seccion.impresora_id:
                continue
            lineas = []
            for linea in seccion_lineas:
                di = linea.item
                lineas.append(
                    {
                        "cantidad": linea.cantidad,
                        "nombre": di.producto.descripcion,
                        "observacion": (di.observaciones or "").strip() or None,
                    }
                )
            titulo_ticket = f"Pedido {seccion.descripcion}"
            ticket = build_escpos_comanda_bytes(
                titulo=titulo_ticket,
                mesa=cabecera_mesa.mesa,
                documento_ref=doc_ref,
                impreso_en=impreso_en,
                lineas=lineas,
                seccion_restaurante=cabecera_mesa.seccion_restaurante,
            )
            try:
                job_id = send_pos_raw_ticket(
                    user,
                    int(seccion.impresora_id),
                    ticket,
                    title=titulo_ticket,
                    documento_id=documento_id,
                )
            except ValueError as exc:
                raise DocumentoComandaPrintnodeError(
                    detail={
                        "message": str(exc),
                        "errors": [
                            {
                                "code": "PRINTNODE_CONFIG",
                                "message": str(exc),
                            }
                        ],
                    }
                ) from exc
            except RuntimeError as exc:
                raise DocumentoComandaPrintnodeError(
                    detail={
                        "message": "PrintNode rechazó o no respondió correctamente",
                        "errors": [
                            {
                                "code": "PRINTNODE_HTTP",
                                "message": str(exc),
                            }
                        ],
                    }
                ) from exc

            jobs.append(
                {
                    "seccion_id": seccion.id,
                    "seccion": seccion.descripcion,
                    "printer_id": int(seccion.impresora_id),
                    "nombre_impresora": seccion.nombre_impresora,
                    "printnode_job_id": job_id,
                    "lineas": len(seccion_lineas),
                }
            )

        if not resolucion.es_reimpresion_ultimo_lote:
            ComandaImpresionIncrementalService.registrar_lote_impreso(
                documento_id,
                lineas_impresion,
            )

        return {
            "jobs": jobs,
            "omitidos": omitidos,
        }
