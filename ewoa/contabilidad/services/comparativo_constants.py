"""Constantes compartidas por los informes comparativos contables."""

from __future__ import annotations


class ValorDeComparativo:
    """Origen del importe mostrado en columnas de comparación."""

    SALDO_FINAL = "SF"
    DEBITO_CREDITO = "DC"
    VALIDOS = frozenset({SALDO_FINAL, DEBITO_CREDITO})


class PresentacionComparativo:
    """Filtro de presentación del PUC en informes comparativos."""

    TODAS = "T"
    MAYORES = "M"
    DETALLE = "D"
    PREFIJO_NIVEL = "N"
    VALIDAS = frozenset(
        {
            TODAS,
            MAYORES,
            DETALLE,
            "N1",
            "N2",
            "N3",
            "N4",
            "N5",
            "N6",
        }
    )

    @classmethod
    def es_nivel(cls, presentacion: str) -> bool:
        """Indica si la presentación es por nivel (N1..N6)."""
        return (
            len(presentacion) == 2
            and presentacion[0] == cls.PREFIJO_NIVEL
            and presentacion[1] in "123456"
        )

    @classmethod
    def nivel(cls, presentacion: str) -> int:
        """Extrae el dígito de nivel de presentaciones N1..N6."""
        return int(presentacion[1])


class ModoComparativoRango:
    """Modo de agrupación del informe comparativo cuentas rango períodos."""

    CUENTA = "CT"
    CENTRO_COSTO = "CC"
    CUENTA_CENTRO_COSTO = "CT-CC"
    VALIDOS = frozenset({CUENTA, CENTRO_COSTO, CUENTA_CENTRO_COSTO})
