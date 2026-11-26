"""Registro de logs — formatos información exógena DIAN (tenant ERP)."""

from __future__ import annotations

from ewoa.audit.utils import create_log_manual


class DianExogenaFormatoLogService:
    ORIGEN = "Formato Exógena"

    @staticmethod
    def registrar_exportacion(request) -> None:
        if request is None:
            return
        create_log_manual(
            request,
            "Exportar formatos exógena",
            additional_data={
                "origen": DianExogenaFormatoLogService.ORIGEN,
                "tipo_accion": "exportar",
            },
        )

    @staticmethod
    def registrar_impresion(request) -> None:
        if request is None:
            return
        create_log_manual(
            request,
            "Imprimir formatos exógena",
            additional_data={
                "origen": DianExogenaFormatoLogService.ORIGEN,
                "tipo_accion": "imprimir",
            },
        )
