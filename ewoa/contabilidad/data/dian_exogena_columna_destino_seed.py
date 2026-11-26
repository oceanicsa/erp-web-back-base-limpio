"""Seed — columnas destino información exógena DIAN por formato."""

from __future__ import annotations

# (columna, descripcion)
COLUMNAS_DESTINO_POR_FORMATO: dict[int, list[tuple[str, str]]] = {
    1001: [
        ("M", "Pago o abono en cuenta deducible"),
        ("N", "Pago o abono en cuenta NO deducible"),
        ("O", "IVA mayor valor del costo o gasto deducible"),
        ("P", "IVA mayor valor del costo o gasto NO deducible"),
        ("Q", "Retención en la fuente practicada Renta"),
        ("R", "Retención en la fuente asumida Renta"),
        ("S", "Retención en la fuente practicada IVA Régimen Común"),
        ("T", "Retención en la fuente practicada IVA NO domiciliados"),
    ],
    1004: [
        ("N", "Valor del pago o Abono en Cuenta"),
        ("O", "Valor del Descuento Tributario"),
    ],
    1005: [
        ("I", "Impuesto descontable"),
        (
            "J",
            "IVA resultante por devoluciones en ventas anuladas, rescindidas o resueltas",
        ),
        ("K", "IVA tratado como mayor valor del costo o gasto (Art.490 E.T)"),
    ],
    1006: [
        ("I", "Impuesto generado"),
        (
            "J",
            "IVA recuperado en devoluciones en compras anuladas, rescindidas o resueltas",
        ),
        ("K", "Impuesto al Consumo"),
    ],
    1007: [
        ("J", "Ingresos brutos recibidos"),
    ],
    1010: [
        ("M", "Valor patrimonial acciones o aportes al 31-12"),
        (
            "N",
            "Valor participaciones o dividendos pagados y/o abonados a cuenta a 31-12",
        ),
    ],
    1647: [
        ("K", "Valor total de la operación"),
        (
            "L",
            "Valor ingreso reintegración transferido distribuido al tercero",
        ),
        (
            "M",
            "Valor retención reintegrada transferida distribuida al tercero",
        ),
    ],
    2276: [
        ("L", "Pagos por salario"),
        ("M", "Pagos por emolumentos eclesiásticos"),
        (
            "N",
            "Pagos realizados con bonos electrónicos o de papel de servicio, cheques, tarjetas, vales, etc.",
        ),
        (
            "O",
            "Valor del exceso de los pagos por alimentación mayores a 41 UVT, art. 387-1 E.T.",
        ),
        ("P", "Pagos por honorarios"),
        ("Q", "Pagos por servicios"),
        ("R", "Pagos por comisiones"),
        ("S", "Pagos por prestaciones sociales"),
        ("T", "Pagos por viáticos"),
        ("U", "Pagos por gastos de representación"),
        ("V", "Pagos por compensaciones trabajo asociado cooperativo"),
        (
            "W",
            "Valor apoyos económicos no reembolsables o condonados, entregados por el estado o financiados con recursos públicos, para financiar programas educativos",
        ),
        ("X", "Otros pagos"),
        (
            "Y",
            "Cesantías e intereses de cesantías efectivamente pagadas, consignadas o reconocidas en el periodo",
        ),
        ("Z", "Cesantías consignadas al fondo de cesantías"),
        (
            "AA",
            "Auxilio de cesantías reconocido a trabajadores del régimen tradicional de código sustantivo del trabajo capítulo VII, título VIII parte primera",
        ),
        ("AB", "Pensiones de Jubilación, vejez o invalidez"),
        ("AC", "Total ingresos brutos de rentas de trabajo y pension"),
        ("AD", "Aportes Obligatorios por Salud a cargo del trabajador"),
        (
            "AE",
            "Aportes obligatorios a fondos de pensiones y solidaridad pensional a cargo del trabajador",
        ),
        (
            "AF",
            "Aportes obligatorios a fondos de pensiones y solidaridad pensional y Aportes voluntarios al RAIS",
        ),
        ("AG", "Aportes voluntarios a fondos de pensiones voluntarias"),
        ("AH", "Aportes a cuentas AFC"),
        ("AI", "Aportes a cuentas AVC"),
        (
            "AJ",
            "Valor de las retenciones en la fuente por pagos de rentas de trabajo o pensiones",
        ),
        (
            "AK",
            "Impuesto sobre las ventas - IVA, mayor valor del costo o gasto",
        ),
        (
            "AL",
            "Retención en la fuente a título de impuesto sobre las ventas IVA",
        ),
        ("AM", "Pagos por alimentación hasta 41 UVT"),
        ("AN", "Valor ingreso laboral promedio de los últimos seis meses"),
        ("AO", "Tipo de documento del dependiente económico"),
        ("AP", "Número de identificación del dependiente económico"),
        ("AQ", "Identificación del fideicomiso"),
        ("AR", "Tipo documento participante en contrato de colaboración"),
        ("AS", "Identificación participante en contrato de colaboración"),
    ],
}
