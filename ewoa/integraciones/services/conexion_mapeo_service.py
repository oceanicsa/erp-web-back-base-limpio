"""
Mapeo JSON externo → payload canónico según conexion_campo.
"""

from __future__ import annotations

from typing import Any

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.conexion_campo import (
    IntegracionConexionCampo,
    TipoOrigenConexionCampo,
)
from ewoa.integraciones.services.integracion_http_externo_util import extraer_valor_ruta


class IntegracionConexionMapeoService:
    @classmethod
    def mapear_registro(
        cls,
        item: dict[str, Any],
        campos: list[IntegracionConexionCampo],
    ) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise IntegracionNegocioError(
                "Cada registro del origen debe ser un objeto JSON",
                code="INTEGRACION_MAPEO",
            )
        out: dict[str, Any] = {}
        errores: list[str] = []
        for campo in campos:
            if not campo.habilitado:
                continue
            valor = cls._valor_desde_campo(item, campo)
            if valor in (None, "") and campo.obligatorio:
                errores.append(campo.campo_oceanic)
                continue
            if valor not in (None, ""):
                out[campo.campo_oceanic] = valor
        if errores:
            raise IntegracionNegocioError(
                f"Faltan campos obligatorios: {', '.join(errores)}",
                code="INTEGRACION_MAPEO_OBLIGATORIO",
            )
        return out

    @staticmethod
    def _valor_desde_campo(
        item: dict[str, Any],
        campo: IntegracionConexionCampo,
    ) -> Any:
        tipo = campo.tipo_origen
        if tipo == TipoOrigenConexionCampo.FIJO:
            return campo.origen
        if tipo == TipoOrigenConexionCampo.EQUIVALENCIA:
            clave_origen = campo.origen or campo.campo_oceanic
            raw = extraer_valor_ruta(item, clave_origen)
            if raw is None:
                return None
            tabla = campo.equivalencias or {}
            return tabla.get(str(raw), tabla.get(raw))
        ruta = campo.origen or campo.campo_oceanic
        return extraer_valor_ruta(item, ruta)
