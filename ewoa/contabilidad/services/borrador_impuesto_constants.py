"""
Constantes — borrador de impuestos (HU-BI-001).

Centraliza tipos de declaración, estados del borrador por período y referencias DIAN.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _


class TipoImpuestoBorradorChoices(models.IntegerChoices):
    """
    Tipos de declaración soportados en el módulo Borrador de Impuestos.

    Values:
        IVA (1): Formulario 300 — permite envío RPA (Fase 3).
        RETENCION (2): Formulario 350 — permite envío RPA (Fase 3).
        ICA (3): Autorretención ICA — sin envío RPA en alcance actual.
    """

    IVA = 1, _("IVA — Formulario 300")
    RETENCION = 2, _("Retención en la fuente — Formulario 350")
    ICA = 3, _("Industria y Comercio — Autorretención ICA")


class EstadoBorradorImpuestoDeclaracionChoices(models.IntegerChoices):
    """Estado del borrador guardado por período (Fase 2)."""

    BORRADOR = 1, _("Borrador")
    DEFINITIVO = 2, _("Definitivo")


# Código de formulario DIAN por tipo (referencia UI / integración RPA futura).
FORMULARIO_DIAN_POR_TIPO: dict[int, str] = {
    TipoImpuestoBorradorChoices.IVA: "300",
    TipoImpuestoBorradorChoices.RETENCION: "350",
    TipoImpuestoBorradorChoices.ICA: "ICA",
}

# Etiqueta corta del impuesto (informes PDF/Excel: «300 - IVA»).
ETIQUETA_IMPUESTO_POR_TIPO: dict[int, str] = {
    TipoImpuestoBorradorChoices.IVA: "IVA",
    TipoImpuestoBorradorChoices.RETENCION: "Retención",
    TipoImpuestoBorradorChoices.ICA: "Industria y Comercio",
}


def etiqueta_formulario_dian(tipo_impuesto: int) -> str:
    """Devuelve «300 - IVA», «350 - Retención» o «ICA - Industria y Comercio»."""
    codigo = FORMULARIO_DIAN_POR_TIPO.get(tipo_impuesto, "")
    etiqueta = ETIQUETA_IMPUESTO_POR_TIPO.get(tipo_impuesto, "")
    if codigo and etiqueta:
        return f"{codigo} - {etiqueta}"
    return codigo or etiqueta or str(tipo_impuesto)


# Mes operativo máximo para cálculo (excluye mes 13 de cierre contable).
MES_MAXIMO_BORRADOR_IMPUESTO = 12

# Casillas ICA calculadas por el ERP (B5 y C3 por actividad).
ICA_CASILLAS_CALCULADAS_ERP: frozenset[str] = frozenset({"B5", "C3"})

# Casillas de captura repetidas por cada actividad ICA.
ICA_CAMPOS_ACTIVIDAD: frozenset[str] = frozenset({"B1", "B2", "B3", "B4", "C1", "C2"})

ICA_NUMEROS_CASILLA: frozenset[str] = ICA_CAMPOS_ACTIVIDAD | ICA_CASILLAS_CALCULADAS_ERP
