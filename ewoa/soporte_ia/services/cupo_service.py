"""Cupo mensual agente de soporte (admin)."""

from __future__ import annotations

from dataclasses import dataclass

from django.contrib.auth.models import AbstractUser

from ewoa.core.services.admin_api_soporte_ia_client import (
    get_empresa_soporte_ia_cupo,
    reservar_soporte_ia_cupo,
    revertir_soporte_ia_cupo,
)
from ewoa.soporte_ia.errors.errores_soporte_ia import (
    SoporteIaCupoAgotadoError,
    SoporteIaNoHabilitadaError,
)


@dataclass
class SoporteIaCupo:
    activo: bool
    limite_mensual: int
    consumo_mes: int
    restante: int
    agotado: bool


class SoporteIaCupoService:
    @staticmethod
    def _empresa_id(user: AbstractUser) -> int:
        resolved = getattr(user, "empresa_id", None)
        if not resolved:
            raise SoporteIaNoHabilitadaError()
        return int(resolved)

    @classmethod
    def estado(cls, user: AbstractUser) -> SoporteIaCupo:
        data = get_empresa_soporte_ia_cupo(cls._empresa_id(user)) or {}
        return SoporteIaCupo(
            activo=bool(data.get("activo", True)),
            limite_mensual=int(data.get("limite_mensual") or 0),
            consumo_mes=int(data.get("consumo_mes") or 0),
            restante=int(data.get("restante") or 0),
            agotado=bool(data.get("agotado")),
        )

    @classmethod
    def assert_puede_preguntar(cls, user: AbstractUser) -> SoporteIaCupo:
        cupo = cls.estado(user)
        if not cupo.activo:
            raise SoporteIaNoHabilitadaError()
        if cupo.agotado:
            raise SoporteIaCupoAgotadoError()
        return cupo

    @classmethod
    def reservar(cls, user: AbstractUser) -> None:
        empresa_id = cls._empresa_id(user)
        data = reservar_soporte_ia_cupo(empresa_id)
        if not data or data.get("agotado"):
            raise SoporteIaCupoAgotadoError()

    @classmethod
    def revertir(cls, user: AbstractUser) -> None:
        revertir_soporte_ia_cupo(cls._empresa_id(user))
