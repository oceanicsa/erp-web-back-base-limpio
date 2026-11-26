"""
Textos de cabecera (mesa / sección restaurante) para comanda PDF y ESC/POS.
"""

from __future__ import annotations

from dataclasses import dataclass

from ewoa.inventory.models.documentos import Documento
from ewoa.pos.models.bodega_secciones import PosSeccionBodega


@dataclass(frozen=True)
class CabeceraComandaImpresion:
    mesa: str
    seccion_restaurante: str | None


class ComandaImpresionCabeceraService:
    @classmethod
    def resolver(
        cls,
        documento: Documento,
        *,
        mesa_nombre_override: str | None = None,
    ) -> CabeceraComandaImpresion:
        mesa_txt = (mesa_nombre_override or "").strip()
        if not mesa_txt and documento.mesa_id:
            mesa = documento.mesa
            mesa_txt = (getattr(mesa, "descripcion", None) or "").strip()
        if not mesa_txt:
            mesa_txt = "Mostrador"

        seccion_txt = cls._seccion_restaurante_si_aplica(documento)
        return CabeceraComandaImpresion(mesa=mesa_txt, seccion_restaurante=seccion_txt)

    @classmethod
    def _seccion_restaurante_si_aplica(cls, documento: Documento) -> str | None:
        mesa = getattr(documento, "mesa", None)
        if mesa is None:
            return None
        seccion_mesa = getattr(mesa, "seccion_bodega", None)
        if seccion_mesa is None:
            return None
        bodega_id = getattr(seccion_mesa, "bodega_id", None)
        if not bodega_id:
            return None
        if PosSeccionBodega.objects.filter(bodega_id=bodega_id).count() <= 1:
            return None
        descripcion = (getattr(seccion_mesa, "descripcion", None) or "").strip()
        return descripcion or None
