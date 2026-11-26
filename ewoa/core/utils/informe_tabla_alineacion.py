"""
Alineación y constantes compartidas de informes (HTML, PDF, Excel).
"""

from __future__ import annotations

from typing import Final, Literal

AlineacionCss = Literal["left"]

ALINEACION_CELDA_INFORME: Final[str] = "left"
MIME_TIPO_EXCEL: Final[str] = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


def alineacion_css_por_tipo(tipo: str) -> AlineacionCss:
    """
    Todo el contenido de tablas de informe va alineado a la izquierda.
    """
    return ALINEACION_CELDA_INFORME


def clase_css_alineacion(tipo: str) -> str:
    return "ta-left"
