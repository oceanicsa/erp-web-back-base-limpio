"""Plantillas del catálogo ctp_tipo_comprobante (poblar al crear empresa)."""

from __future__ import annotations

from dataclasses import dataclass

from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices


@dataclass(frozen=True)
class PlantillaTipoComprobante:
    codigo: str
    descripcion: str
    clase_documento: int
    cxc_recibo_de_caja: bool = False
    cxp_comprobante_de_egreso: bool = False
    pos_recibo_ingreso: bool = False
    pos_recibo_egreso: bool = False


PLANTILLAS_TIPOS_COMPROBANTE_CONTABILIDAD: tuple[PlantillaTipoComprobante, ...] = (
    PlantillaTipoComprobante(
        "NC", "Nota Contable", ClaseDocumentoComprobanteChoices.NOTA_CONTABLE
    ),
    PlantillaTipoComprobante(
        "CA", "Cierre de año", ClaseDocumentoComprobanteChoices.CIERRE_ANIO
    ),
    PlantillaTipoComprobante(
        "SI", "Saldos Iniciales", ClaseDocumentoComprobanteChoices.SALDOS_INICIALES
    ),
    PlantillaTipoComprobante(
        "DP", "Depreciación", ClaseDocumentoComprobanteChoices.DEPRECIACION
    ),
    PlantillaTipoComprobante(
        "NB", "Notas Bancarias", ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS
    ),
    PlantillaTipoComprobante(
        "RC",
        "Reembolsos Caja Menor",
        ClaseDocumentoComprobanteChoices.REEMBOLSOS_CAJA_MENOR,
    ),
    PlantillaTipoComprobante(
        "NN", "Nómina Novedades", ClaseDocumentoComprobanteChoices.NOTA_CONTABLE
    ),
    PlantillaTipoComprobante(
        "NP", "Nómina Parafiscales", ClaseDocumentoComprobanteChoices.NOTA_CONTABLE
    ),
    PlantillaTipoComprobante(
        "NV", "Nómina Provisiones", ClaseDocumentoComprobanteChoices.NOTA_CONTABLE
    ),
    PlantillaTipoComprobante(
        "RI",
        "Recibo ingreso POS",
        ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
        pos_recibo_ingreso=True,
    ),
    PlantillaTipoComprobante(
        "RE",
        "Recibo egreso POS",
        ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
        pos_recibo_egreso=True,
    ),
)
