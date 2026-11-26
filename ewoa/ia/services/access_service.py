"""Acceso al agente IA: plan empresa (ERP default/admin), lista de usuarios y permiso Django."""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser

from ewoa.ia.errors.errores_ia import (
    IaFuncionalidadNoHabilitadaError,
    IaPermisoDenegadoError,
)
from ewoa.ia.models import IaConfiguracionEmpresa
from ewoa.ia.services.ia_admin_config_service import IaAdminConfigService


def normalize_usuarios_habilitados_ids(raw) -> list[int]:
    """JSONField puede venir como lista, un solo int o vacío según datos legacy."""
    if raw is None:
        return []
    if isinstance(raw, bool):
        return []
    if isinstance(raw, int):
        return [raw]
    if isinstance(raw, (list, tuple, set)):
        ids: list[int] = []
        for item in raw:
            try:
                ids.append(int(item))
            except (TypeError, ValueError):
                continue
        return ids
    return []


class IaAccessService:
    @staticmethod
    def get_configuracion() -> IaConfiguracionEmpresa:
        config, _ = IaConfiguracionEmpresa.objects.get_or_create(pk=1)
        return config

    @staticmethod
    def assert_puede_usar_agente(user: AbstractUser) -> None:
        if not user or not getattr(user, "is_authenticated", False):
            raise IaPermisoDenegadoError()

        config = IaAccessService.get_configuracion()
        admin_cfg = IaAdminConfigService.obtener_config(user)
        if admin_cfg.fuente in ("erp_default", "admin_db", "admin_api"):
            if not admin_cfg.activo:
                raise IaFuncionalidadNoHabilitadaError()
            if admin_cfg.vigencia_vencida:
                raise IaFuncionalidadNoHabilitadaError()
        elif not config.habilitado_empresa:
            raise IaFuncionalidadNoHabilitadaError()

        habilitados = normalize_usuarios_habilitados_ids(
            config.usuarios_habilitados_ids
        )
        if user.id not in habilitados:
            if not user.has_perm("ia.use_agente_ia"):
                raise IaPermisoDenegadoError()

    @staticmethod
    def get_contexto_negocio() -> str:
        config = IaAccessService.get_configuracion()
        return (config.contexto_negocio or "").strip()[:750]
