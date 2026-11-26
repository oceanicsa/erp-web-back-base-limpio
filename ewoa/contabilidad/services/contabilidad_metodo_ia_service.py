"""
Método de contabilización (parametrización vs IA) en el tenant.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.contabilidad.errors.errores_contabilidad_metodo_ia import (
    ContabilidadMetodoIaDatosInvalidosError,
    ContabilidadMetodoIaPermissionError,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import (
    ContabilidadMetodoIa,
    MetodoContabilizacionChoices,
    RespaldoBajoUmbralChoices,
    RespaldoSinCupoChoices,
)
from ewoa.contabilidad.services.contabilidad_ia_cupo_service import (
    ContabilidadIaCupoService,
)

_PERMISOS = {
    "consultar": "contabilidad.view_contabilidadmetodoia",
    "modificar": "contabilidad.change_contabilidadmetodoia",
}


class ContabilidadMetodoIaService:
    @staticmethod
    def _assert_perm(user: AbstractUser, action: str) -> None:
        codigo = _PERMISOS.get(action, _PERMISOS["consultar"])
        if not user.has_perm(codigo):
            raise ContabilidadMetodoIaPermissionError(action)

    @classmethod
    def usar_ia(cls) -> bool:
        cfg = ContabilidadMetodoIa.obtener_o_crear()
        return cfg.metodo == MetodoContabilizacionChoices.IA

    @classmethod
    def obtener(cls, user: AbstractUser) -> dict[str, Any]:
        cls._assert_perm(user, "consultar")
        cfg = ContabilidadMetodoIa.obtener_o_crear()
        cupo = ContabilidadIaCupoService.estado_cupo(user)
        return cls._serializar(cfg, cupo)

    @classmethod
    def guardar(cls, user: AbstractUser, payload: dict[str, Any]) -> dict[str, Any]:
        cls._assert_perm(user, "modificar")
        cfg = ContabilidadMetodoIa.obtener_o_crear()
        if "metodo" in payload:
            metodo = str(payload["metodo"])
            if metodo not in dict(MetodoContabilizacionChoices.choices):
                raise ContabilidadMetodoIaDatosInvalidosError(
                    "Método de contabilización no válido.",
                    field="metodo",
                )
            cfg.metodo = metodo
        if "umbral" in payload:
            umbral = int(payload["umbral"])
            if umbral < 70 or umbral > 99:
                raise ContabilidadMetodoIaDatosInvalidosError(
                    "El umbral debe estar entre 70 y 99.",
                    field="umbral",
                )
            cfg.umbral = umbral
        if "bajo_umbral" in payload:
            valor = str(payload["bajo_umbral"])
            if valor not in dict(RespaldoBajoUmbralChoices.choices):
                raise ContabilidadMetodoIaDatosInvalidosError(
                    "Valor de respaldo bajo umbral no válido.",
                    field="bajo_umbral",
                )
            cfg.bajo_umbral = valor
        if "sin_cupo" in payload:
            valor = str(payload["sin_cupo"])
            if valor == RespaldoSinCupoChoices.PARAMETRIZACION:
                valor = RespaldoSinCupoChoices.POR_REVISAR
            if valor not in dict(RespaldoSinCupoChoices.choices):
                raise ContabilidadMetodoIaDatosInvalidosError(
                    "Valor de respaldo sin cupo no válido.",
                    field="sin_cupo",
                )
            cfg.sin_cupo = valor
        if "instrucciones" in payload:
            texto = str(payload.get("instrucciones") or "")[:2000]
            cfg.instrucciones = texto
        cfg.save()
        cupo = ContabilidadIaCupoService.estado_cupo(user)
        return cls._serializar(cfg, cupo)

    @staticmethod
    def _serializar(cfg: ContabilidadMetodoIa, cupo) -> dict[str, Any]:
        return {
            "metodo": cfg.metodo,
            "umbral": cfg.umbral,
            "bajo_umbral": cfg.bajo_umbral,
            "sin_cupo": cfg.sin_cupo,
            "instrucciones": cfg.instrucciones or "",
            "consumo_usado": cupo.consumo_mes,
            "consumo_limite": cupo.limite_mensual,
        }
