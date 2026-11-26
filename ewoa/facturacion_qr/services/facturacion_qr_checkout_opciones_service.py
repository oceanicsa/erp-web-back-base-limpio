"""
Opciones del formulario de cliente en el checkout público de tienda virtual.
"""

from __future__ import annotations

from typing import Any

from ewoa.common.models.pais import Ciudad
from ewoa.common.models.tercero import TipoDeIdentificacion
from ewoa.facturacion_qr.services.facturacion_qr_token_resolver import (
    FacturacionQrTokenResolver,
)

LIMITE_CIUDADES = 20
MIN_CARACTERES_CIUDAD = 2


class FacturacionQrCheckoutOpcionesService:
    @staticmethod
    def _tipos_identificacion() -> list[dict[str, Any]]:
        return [
            {
                "id": tipo.id,
                "descripcion": tipo.descripcion,
                "codigo_dian": tipo.codigo_dian,
            }
            for tipo in TipoDeIdentificacion.objects.order_by("descripcion")
        ]

    @staticmethod
    def _ciudades(buscar: str) -> list[dict[str, Any]]:
        texto = (buscar or "").strip()
        if len(texto) < MIN_CARACTERES_CIUDAD:
            return []
        ciudades = (
            Ciudad.objects.select_related("region")
            .filter(descripcion__unaccent=texto)
            .order_by("descripcion")[:LIMITE_CIUDADES]
        )
        return [
            {
                "id": ciudad.id,
                "descripcion": ciudad.descripcion,
                "region": ciudad.region.descripcion if ciudad.region_id else "",
            }
            for ciudad in ciudades
        ]

    @classmethod
    def obtener(cls, token: str, buscar_ciudad: str = "") -> dict[str, Any]:
        FacturacionQrTokenResolver.resolve(token, bind_tenant=True, public=True)
        return {
            "tipos_identificacion": cls._tipos_identificacion(),
            "ciudades": cls._ciudades(buscar_ciudad),
        }
