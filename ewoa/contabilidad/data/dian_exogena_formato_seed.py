"""Seed — formatos información exógena DIAN (réplica tenant)."""

from __future__ import annotations

from decimal import Decimal

FORMATOS_EXOGENA: dict[int, dict] = {
    1001: {
        "descripcion": "Pagos o abonos en cuenta y retenciones practicadas",
        "version": 10,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1003: {
        "descripcion": "Retenciones en la fuente que le practicaron",
        "version": 8,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1004: {
        "descripcion": "Descuentos tributarios del impuesto sobre la renta",
        "version": 7,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1005: {
        "descripcion": "IVA descontable",
        "version": 7,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1006: {
        "descripcion": "IVA generado",
        "version": 7,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1007: {
        "descripcion": "Ingresos recibidos para terceros",
        "version": 7,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1008: {
        "descripcion": "Saldo de cuentas por cobrar al 31 de diciembre",
        "version": 7,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1009: {
        "descripcion": "Saldo de cuentas por pagar al 31 de diciembre",
        "version": 7,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1010: {
        "descripcion": ("Información de socios, accionistas, comuneros y cooperados"),
        "version": 7,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1011: {
        "descripcion": "Información de pasivos",
        "version": 7,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1012: {
        "descripcion": "Información de activos - valor patrimonial",
        "version": 7,
        "cuantia_minima_uvts": Decimal("0"),
    },
    1647: {
        "descripcion": "Ingresos recibidos para terceros (reintegros)",
        "version": 2,
        "cuantia_minima_uvts": Decimal("0"),
    },
    2275: {
        "descripcion": "Ingresos no constitutivos de renta ni ganancia ocasional",
        "version": 2,
        "cuantia_minima_uvts": Decimal("0"),
    },
    2276: {
        "descripcion": (
            "Información de pagos o abonos en cuenta y retenciones en la fuente"
        ),
        "version": 2,
        "cuantia_minima_uvts": Decimal("0"),
    },
}
