"""
Seed — catálogo de casillas borrador de impuestos (HU-BI-001 anexo 7).

Cada fila:
    (tipo_impuesto, numero_casilla, concepto, seccion, orden, es_parametrizable,
     grupo_concepto, tipo_par)

``tipo_par``: None | "base" | "retencion" (pares formulario 350).
"""

from __future__ import annotations

from typing import Sequence

from ewoa.contabilidad.services.borrador_impuesto_constants import (
    TipoImpuestoBorradorChoices,
)

_CasillaSeed = tuple[int, str, str, str, int, bool, str | None, str | None]

_TIPO_IVA = TipoImpuestoBorradorChoices.IVA
_TIPO_RET = TipoImpuestoBorradorChoices.RETENCION
_TIPO_ICA = TipoImpuestoBorradorChoices.ICA


def _iva_captura() -> list[_CasillaSeed]:
    filas: list[_CasillaSeed] = []
    ingresos = [
        ("27", "Por operaciones gravadas al 5%"),
        ("28", "Por operaciones gravadas a la tarifa general"),
        ("29", "A.I.U por operaciones gravadas (base gravable especial)"),
        ("30", "Por exportación de bienes"),
        ("31", "Por exportación de servicios"),
        ("32", "Por ventas a sociedades de comercialización internacional"),
        ("33", "Por ventas a zonas francas"),
        ("34", "Por juegos de suerte y azar"),
        ("35", "Por operaciones exentas"),
        ("36", "Por venta de cerveza de producción nacional o importada"),
        ("37", "Por venta de gaseosas y similares"),
        ("38", "Por venta de licores, aperitivos, vinos y similares"),
        ("39", "Por operaciones excluidas"),
        ("40", "Por operaciones no gravadas"),
        ("42", "Devoluciones en ventas anuladas, rescindidas o resueltas"),
    ]
    for orden, (num, desc) in enumerate(ingresos, start=1):
        filas.append((_TIPO_IVA, num, desc, "Ingresos", orden, True, None, None))

    importacion = [
        ("44", "De bienes gravados a la tarifa del 5%"),
        ("45", "De bienes gravados a la tarifa general"),
        ("46", "De bienes y servicios gravados provenientes de Zonas Francas"),
        ("47", "De bienes no gravados"),
        (
            "48",
            "De bienes excluidos, exentos y no gravados provenientes de Zonas Francas",
        ),
        ("49", "De servicios"),
    ]
    base_ord = len(filas)
    for i, (num, desc) in enumerate(importacion, start=1):
        filas.append(
            (_TIPO_IVA, num, desc, "Importación", base_ord + i, True, None, None)
        )

    compras = [
        ("50", "De bienes gravados a la tarifa del 5%"),
        ("51", "De bienes gravados a la tarifa general"),
        ("52", "De servicios gravados a la tarifa del 5%"),
        ("53", "De servicios gravados a la tarifa general"),
        ("54", "De bienes y servicios excluidos, exentos y no gravados"),
        (
            "56",
            "Devoluciones en compras anuladas, rescindidas o resueltas en este período",
        ),
    ]
    base_ord = len(filas)
    for i, (num, desc) in enumerate(compras, start=1):
        filas.append(
            (_TIPO_IVA, num, desc, "Compras nacionales", base_ord + i, True, None, None)
        )

    liquidacion = [
        ("58", "A la tarifa del 5%"),
        ("59", "A la tarifa general"),
        ("60", "Sobre A.I.U en operaciones gravadas (base gravable especial)"),
        ("61", "En juegos de suerte y azar"),
        ("62", "En venta cerveza de producción nacional o importada"),
        ("63", "En venta de gaseosas y similares"),
        ("64", "En venta de licores, aperitivos, vinos y similares 5%"),
        (
            "65",
            "En retiro de inventario para activos fijos, consumo, muestras gratis o donaciones",
        ),
        (
            "66",
            "IVA recuperado en devoluciones en compras anuladas, rescindidas o resueltas",
        ),
    ]
    base_ord = len(filas)
    for i, (num, desc) in enumerate(liquidacion, start=1):
        filas.append(
            (
                _TIPO_IVA,
                num,
                desc,
                "Liquidación privada — impuesto generado",
                base_ord + i,
                True,
                None,
                None,
            )
        )

    descontable = [
        ("68", "Por importaciones gravadas a tarifa del 5%"),
        ("69", "Por importaciones gravadas la tarifa general"),
        ("70", "De bienes y servicios gravados provenientes de Zonas Francas"),
        ("71", "Por compras de bienes gravados a la tarifa 5%"),
        ("72", "Por compras de bienes gravados a tarifa general"),
        ("73", "Por licores, aperitivos, vinos y similares"),
        ("74", "Por servicios gravados a la tarifa del 5%"),
        ("75", "Por servicios gravados a la tarifa general"),
        ("76", "Descuento IVA exploración hidrocarburos Art. 485-2 ET"),
        (
            "78",
            "IVA retenido por servicios prestados en Colombia por no domiciliados o no residentes",
        ),
        (
            "79",
            "IVA resultante por devoluciones en ventas anuladas, rescindidas o resueltas",
        ),
        (
            "80",
            "Ajuste impuestos descontables (pérdidas, hurto o castigo de inventarios)",
        ),
    ]
    base_ord = len(filas)
    for i, (num, desc) in enumerate(descontable, start=1):
        filas.append(
            (
                _TIPO_IVA,
                num,
                desc,
                "Impuesto descontable",
                base_ord + i,
                True,
                None,
                None,
            )
        )

    control = [
        ("83", "Saldo a favor del período fiscal anterior"),
        ("85", "Retenciones por IVA que le practicaron"),
        ("87", "Sanciones"),
        (
            "90",
            "Saldo a favor susceptible de devolución y/o compensación por el presente período",
        ),
        (
            "91",
            "Saldo a favor susceptible de ser devuelto y/o compensado a imputar en el período siguiente",
        ),
        (
            "92",
            "Saldo a favor sin derecho a dev. y/o compensación susceptible de ser imputado en el período siguiente",
        ),
    ]
    base_ord = len(filas)
    for i, (num, desc) in enumerate(control, start=1):
        filas.append(
            (_TIPO_IVA, num, desc, "Control de saldos", base_ord + i, True, None, None)
        )

    anticipos = [
        ("AB1", "Anticipo bimestre 1"),
        ("AB2", "Anticipo bimestre 2"),
        ("AB3", "Anticipo bimestre 3"),
        ("AB4", "Anticipo bimestre 4"),
        ("AB5", "Anticipo bimestre 5"),
        ("AB6", "Anticipo bimestre 6"),
    ]
    base_ord = len(filas)
    for i, (num, desc) in enumerate(anticipos, start=1):
        filas.append(
            (
                _TIPO_IVA,
                num,
                desc,
                "Anticipos Régimen SIMPLE",
                base_ord + i,
                True,
                None,
                None,
            )
        )

    calculadas = [
        ("41", "Total ingresos brutos"),
        ("43", "Total ingresos netos recibidos durante el período"),
        ("55", "Total compras e importaciones brutas"),
        ("57", "Total compras netas realizadas durante el período"),
        ("67", "Total impuesto generado por operaciones gravadas"),
        ("77", "Total Impuesto pagado o facturado"),
        ("81", "Total impuestos descontables"),
        ("82", "Saldo a pagar por el período fiscal"),
        ("84", "Saldo a favor del período fiscal"),
        ("86", "Saldo a pagar por impuesto"),
        ("88", "Total saldo a pagar"),
        ("89", "Total saldo a favor"),
        ("93", "Total saldo a favor a imputar al período siguiente"),
        ("100", "Total anticipos IVA Régimen SIMPLE"),
    ]
    base_ord = len(filas)
    for i, (num, desc) in enumerate(calculadas, start=1):
        filas.append(
            (
                _TIPO_IVA,
                num,
                desc,
                "Totales DIAN (calculados)",
                base_ord + i,
                False,
                None,
                None,
            )
        )
    return filas


def _ret_pares(
    concepto: str,
    num_base: str,
    num_ret: str,
    seccion: str,
    orden_base: int,
) -> list[_CasillaSeed]:
    return [
        (
            _TIPO_RET,
            num_base,
            f"{concepto} — base",
            seccion,
            orden_base,
            True,
            concepto,
            "base",
        ),
        (
            _TIPO_RET,
            num_ret,
            f"{concepto} — retención",
            seccion,
            orden_base + 1,
            True,
            concepto,
            "retencion",
        ),
    ]


def _retencion_captura() -> list[_CasillaSeed]:
    filas: list[_CasillaSeed] = []
    renta = [
        ("Rentas de trabajo", "27", "52"),
        ("Honorarios", "29", "54"),
        ("Comisiones", "30", "55"),
        ("Servicios", "31", "56"),
        ("Rendimientos financieros e intereses", "32", "57"),
        ("Arrendamientos (Muebles e inmuebles)", "33", "58"),
        ("Regalías y explotación de la propiedad intelectual", "34", "59"),
        ("Dividendos y participaciones", "35", "60"),
        ("Compras", "36", "61"),
        ("Transacciones con tarjetas débito y crédito", "37", "62"),
        ("Contratos de construcción", "38", "63"),
        (
            "Enajenación de activos fijos de personas naturales ante notarios y autoridades de tránsito",
            "39",
            "64",
        ),
        ("Loterías, rifas, apuestas y similares", "40", "65"),
        ("Otros pagos sujetos a retención", "41", "66"),
    ]
    orden = 1
    for concepto, nb, nr in renta:
        filas.extend(
            _ret_pares(concepto, nb, nr, "A título de renta y complementario", orden)
        )
        orden += 2
    filas.append(
        (
            _TIPO_RET,
            "28",
            "Rentas de pensiones — base",
            "A título de renta y complementario",
            orden,
            True,
            "Rentas de pensiones",
            "base",
        )
    )
    filas.append(
        (
            _TIPO_RET,
            "53",
            "Rentas de pensiones — retención",
            "A título de renta y complementario",
            orden + 1,
            True,
            "Rentas de pensiones",
            "retencion",
        )
    )
    orden += 2

    auto = [
        ("Contribuyentes exonerados de aportes (art. 114-1 E.T.)", "42", "67"),
        ("Ventas", "43", "68"),
        ("Honorarios", "44", "69"),
        ("Comisiones", "45", "70"),
        ("Servicios", "46", "71"),
        ("Rendimientos financieros", "47", "72"),
        (
            "Pagos mensuales provisionales de carácter voluntario (hidrocarburos y demás productos mineros)",
            "48",
            "73",
        ),
        ("Otros conceptos", "49", "74"),
    ]
    for concepto, nb, nr in auto:
        filas.extend(_ret_pares(concepto, nb, nr, "Autorretenciones", orden))
        orden += 2

    exterior = [
        ("Pagos o abonos en cuenta al exterior a países sin convenio", "50", "75"),
        (
            "Pagos o abonos en cuenta al exterior a países con convenio vigente",
            "51",
            "76",
        ),
    ]
    for concepto, nb, nr in exterior:
        filas.extend(_ret_pares(concepto, nb, nr, "Pagos al exterior", orden))
        orden += 2

    otras = [
        (
            "77",
            "Menos retenciones practicadas en exceso o indebidas o por operaciones anuladas, rescindidas o resueltas (renta)",
        ),
        ("79", "A responsables del impuesto sobre las ventas"),
        ("80", "Practicadas por servicios a no residentes o no domiciliados"),
        (
            "81",
            "Menos retenciones practicadas en exceso o indebidas o por operaciones anuladas, rescindidas o resueltas (IVA)",
        ),
        ("83", "Retenciones impuesto timbre nacional"),
        ("84", "Retenciones impuesto nacional al consumo"),
        ("86", "Sanciones"),
    ]
    for i, (num, desc) in enumerate(otras, start=0):
        filas.append(
            (_TIPO_RET, num, desc, "Otras casillas", orden + i, True, None, None)
        )
    orden += len(otras)

    calculadas = [
        ("78", "Total retenciones renta y complementario"),
        ("82", "Total retenciones IVA"),
        ("85", "Total retenciones"),
        ("87", "Total retenciones más sanciones"),
    ]
    for i, (num, desc) in enumerate(calculadas, start=0):
        filas.append(
            (
                _TIPO_RET,
                num,
                desc,
                "Totales DIAN (calculados)",
                orden + i,
                False,
                None,
                None,
            )
        )
    return filas


def _ica_captura() -> list[_CasillaSeed]:
    """Plantilla por actividad (filas dinámicas en fases posteriores)."""
    filas: list[_CasillaSeed] = []
    captura = [
        (
            "B1",
            "Total, Ingresos Brutos Ordinarios y Extraordinarios del Período Base de Autorretención",
        ),
        ("B2", "Menos Ingresos Obtenidos Fuera del Municipio"),
        ("B3", "Menos Devoluciones y Descuentos Condicionados en el Municipio"),
        ("B4", "Menos Ingresos por Actividades No Sujetas en el Municipio"),
        ("C1", "Tarifa"),
        ("C2", "Clasificación"),
    ]
    for orden, (num, desc) in enumerate(captura, start=1):
        filas.append(
            (
                _TIPO_ICA,
                num,
                desc,
                "Actividad (plantilla)",
                orden,
                True,
                "Actividad",
                None,
            )
        )
    calculadas = [
        ("B5", "Total, Ingresos por Operaciones Gravadas Base de Autorretención"),
        ("C3", "Subtotales Autorretención por Actividad"),
    ]
    base_ord = len(filas)
    for i, (num, desc) in enumerate(calculadas, start=1):
        filas.append(
            (
                _TIPO_ICA,
                num,
                desc,
                "Totales (calculados)",
                base_ord + i,
                False,
                "Actividad",
                None,
            )
        )
    return filas


def filas_casillas_borrador_impuesto() -> Sequence[_CasillaSeed]:
    """
    Devuelve todas las filas del catálogo para la migración ``0031``.

    Incluye casillas de captura (parametrizables) y totales DIAN
    (``es_parametrizable=False``) según anexo 7 de HU-BI-001.
    """
    return _iva_captura() + _retencion_captura() + _ica_captura()
