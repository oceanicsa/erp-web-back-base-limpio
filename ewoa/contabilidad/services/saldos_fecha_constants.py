"""Constantes del informe saldos por fecha y cuenta contable."""

from __future__ import annotations


class PresentacionSaldosFecha:
    """Modos de desglose del informe."""

    CUENTA = "CU"
    CUENTA_TIPO = "CU-TI"
    CUENTA_DOCUMENTO = "CU-DO"
    VALIDAS = frozenset({CUENTA, CUENTA_TIPO, CUENTA_DOCUMENTO})
    ETIQUETAS = {
        CUENTA: "Cuenta contable",
        CUENTA_TIPO: "Cuenta y tipo documento",
        CUENTA_DOCUMENTO: "Cuenta y documento",
    }


class FormatoSaldosFecha:
    """Formatos de respuesta del endpoint."""

    JSON = "json"
    PDF = "pdf"
    EXCEL = "excel"
    VALIDOS = frozenset({JSON, PDF, EXCEL})
    DEFAULT = JSON


TITULO_INFORME_SALDOS_FECHA = "Saldos por fecha"
