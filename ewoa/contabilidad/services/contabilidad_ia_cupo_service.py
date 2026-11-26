"""
Cupo contabilización IA (admin) para el tenant.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.contabilidad.errors.errores_contabilidad_metodo_ia import (
    ContabilidadIaCupoAgotadoError,
    ContabilidadIaNoHabilitadaError,
)
from ewoa.core.services.admin_api_contabilidad_ia_client import (
    get_contabilidad_ia_config,
    get_empresa_contabilidad_ia_cupo,
    registrar_contabilidad_ia_movimiento,
)


@dataclass
class CupoContabilidadIa:
    activo: bool
    limite_mensual: int
    consumo_mes: int
    restante: int
    agotado: bool


class ContabilidadIaCupoService:
    @staticmethod
    def _empresa_id(
        user: AbstractUser,
        empresa_id: int | None = None,
    ) -> int:
        if empresa_id is not None:
            return int(empresa_id)
        resolved = getattr(user, "empresa_id", None)
        if not resolved:
            raise ContabilidadIaNoHabilitadaError()
        return int(resolved)

    @classmethod
    def estado_cupo(
        cls,
        user: AbstractUser,
        *,
        empresa_id: int | None = None,
    ) -> CupoContabilidadIa:
        data = get_empresa_contabilidad_ia_cupo(
            cls._empresa_id(user, empresa_id)
        ) or {}
        return CupoContabilidadIa(
            activo=bool(data.get("activo", True)),
            limite_mensual=int(data.get("limite_mensual") or 0),
            consumo_mes=int(data.get("consumo_mes") or 0),
            restante=int(data.get("restante") or 0),
            agotado=bool(data.get("agotado")),
        )

    @classmethod
    def assert_puede_contabilizar(
        cls,
        user: AbstractUser,
        *,
        empresa_id: int | None = None,
    ) -> CupoContabilidadIa:
        cupo = cls.estado_cupo(user, empresa_id=empresa_id)
        if not cupo.activo:
            raise ContabilidadIaNoHabilitadaError()
        if cupo.agotado:
            raise ContabilidadIaCupoAgotadoError()
        return cupo

    @classmethod
    def registrar_movimiento(  # pylint: disable=too-many-arguments
        cls,
        user: AbstractUser,
        *,
        empresa_id: int | None = None,
        iteraciones: int = 1,
        tokens_entrada: int = 0,
        tokens_salida: int = 0,
        costo_estimado_usd: float = 0,
    ) -> dict[str, Any] | None:
        return registrar_contabilidad_ia_movimiento(
            cls._empresa_id(user, empresa_id),
            iteraciones=iteraciones,
            tokens_entrada=tokens_entrada,
            tokens_salida=tokens_salida,
            costo_estimado_usd=costo_estimado_usd,
        )

    @classmethod
    def config_admin(cls) -> dict[str, Any] | None:
        return get_contabilidad_ia_config()
