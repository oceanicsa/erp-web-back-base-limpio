"""
Sincroniza estado de interfaz en documentos origen tras anular CT.
"""

from __future__ import annotations

from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.cxc.models.recibo import EstadoInterfazContabilidadChoices as EstadoCxc
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.cxp.models.egreso_pago import EstadoInterfazContabilidadChoices as EstadoCxp
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.documentos import (
    EstadoInterfazContabilidadChoices as EstadoInv,
)
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices as EstadoPos,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso


class DocumentoCtOrigenSyncService:
    @staticmethod
    def sincronizar_tras_anular_ct(documento_ct: DocumentoCt) -> None:
        """
        Si no queda CT vigente para el origen, marca el documento sin interfazar.
        """
        if documento_ct.documento_inv_origen_id:
            doc_id = documento_ct.documento_inv_origen_id
            if not DocumentoCt.objects.filter(
                documento_inv_origen_id=doc_id,
                anulado=False,
            ).exists():
                Documento.objects.filter(pk=doc_id).update(
                    estado_interfaz_contabilidad=EstadoInv.SIN_INTERFAZAR,
                )

        if documento_ct.recibo_origen_id:
            recibo_id = documento_ct.recibo_origen_id
            if not DocumentoCt.objects.filter(
                recibo_origen_id=recibo_id,
                anulado=False,
            ).exists():
                ReciboCaja.objects.filter(pk=recibo_id).update(
                    estado_interfaz_contabilidad=EstadoCxc.SIN_INTERFAZAR,
                )

        if documento_ct.comp_egreso_origen_id:
            egreso_id = documento_ct.comp_egreso_origen_id
            if not DocumentoCt.objects.filter(
                comp_egreso_origen_id=egreso_id,
                anulado=False,
            ).exists():
                EgresoPago.objects.filter(pk=egreso_id).update(
                    estado_interfaz_contabilidad=EstadoCxp.SIN_INTERFAZAR,
                )

        if documento_ct.pos_recibo_ingreso_origen_id:
            pos_id = documento_ct.pos_recibo_ingreso_origen_id
            if not DocumentoCt.objects.filter(
                pos_recibo_ingreso_origen_id=pos_id,
                anulado=False,
            ).exists():
                PosReciboIngreso.objects.filter(pk=pos_id).update(
                    estado_interfaz_contabilidad=EstadoPos.SIN_INTERFAZAR,
                )

        if documento_ct.pos_recibo_egreso_origen_id:
            pos_id = documento_ct.pos_recibo_egreso_origen_id
            if not DocumentoCt.objects.filter(
                pos_recibo_egreso_origen_id=pos_id,
                anulado=False,
            ).exists():
                PosReciboEgreso.objects.filter(pk=pos_id).update(
                    estado_interfaz_contabilidad=EstadoPos.SIN_INTERFAZAR,
                )
