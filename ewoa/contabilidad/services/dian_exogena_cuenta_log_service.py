"""Registro de logs — cuentas concepto información exógena DIAN (tenant ERP)."""

from __future__ import annotations

from ewoa.audit.utils import create_log_manual


class DianExogenaCuentaContableLogService:
    ORIGEN = "Cuenta Concepto Exógena"

    @staticmethod
    def registrar_exportacion(request) -> None:
        if request is None:
            return
        create_log_manual(
            request,
            "Exportar cuentas concepto exógena",
            additional_data={
                "origen": DianExogenaCuentaContableLogService.ORIGEN,
                "tipo_accion": "exportar",
            },
        )

    @staticmethod
    def registrar_impresion(request) -> None:
        if request is None:
            return
        create_log_manual(
            request,
            "Imprimir cuentas concepto exógena",
            additional_data={
                "origen": DianExogenaCuentaContableLogService.ORIGEN,
                "tipo_accion": "imprimir",
            },
        )
