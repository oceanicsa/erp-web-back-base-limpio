"""
Opciones formulario cliente (mismo catálogo que tienda virtual).
"""

from __future__ import annotations

from typing import Any

from ewoa.common.models.pais import Ciudad
from ewoa.common.models.tercero import TipoDeIdentificacion

LIMITE_CIUDADES = 20
MIN_CARACTERES_CIUDAD = 2


class AgendaCheckoutOpcionesService:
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
    def obtener(cls, buscar_ciudad: str = "") -> dict:
        from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
            FacturacionQrConfigService,
        )

        config = FacturacionQrConfigService.get_or_create_config()
        return {
            "tipos_identificacion": cls._tipos_identificacion(),
            "ciudades": cls._ciudades(buscar_ciudad),
            "campos_opcionales": list(config.campos_opcionales_formulario or []),
        }
