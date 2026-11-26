"""Registro de logs — conceptos información exógena DIAN (tenant ERP)."""

from __future__ import annotations

from ewoa.audit.utils import create_log_manual


class DianExogenaConceptoLogService:
    ORIGEN = "Concepto Exógena"

    @staticmethod
    def registrar_exportacion(request) -> None:
        if request is None:
            return
        create_log_manual(
            request,
            "Exportar conceptos exógena",
            additional_data={
                "origen": DianExogenaConceptoLogService.ORIGEN,
                "tipo_accion": "exportar",
            },
        )

    @staticmethod
    def registrar_impresion(request) -> None:
        if request is None:
            return
        create_log_manual(
            request,
            "Imprimir conceptos exógena",
            additional_data={
                "origen": DianExogenaConceptoLogService.ORIGEN,
                "tipo_accion": "imprimir",
            },
        )
