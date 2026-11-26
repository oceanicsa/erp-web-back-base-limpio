"""Configuración OceanicIA por empresa (contexto y usuarios habilitados)."""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.utils import timezone

from ewoa.ia.errors.errores_ia import IaConfiguracionInvalidaError
from ewoa.ia.models import IaConfiguracionEmpresa
from ewoa.ia.services.access_service import (
    IaAccessService,
    normalize_usuarios_habilitados_ids,
)

User = get_user_model()
CONTEXTO_NEGOCIO_MAX_LENGTH = 750


class IaConfiguracionService:
    @staticmethod
    def obtener_para_admin(*, empresa_id: int | None) -> dict[str, Any]:
        config = IaAccessService.get_configuracion()
        habilitados = set(
            normalize_usuarios_habilitados_ids(config.usuarios_habilitados_ids)
        )
        usuarios_qs = User.objects.filter(is_deleted=False)
        if empresa_id is not None:
            usuarios_qs = usuarios_qs.filter(empresa_id=empresa_id)

        usuarios = []
        for usuario in usuarios_qs.order_by("first_name", "last_name", "id"):
            usuarios.append(
                {
                    "id": usuario.id,
                    "username": getattr(
                        usuario, "username_sin_prefijo", usuario.username
                    ),
                    "first_name": usuario.first_name or "",
                    "last_name": usuario.last_name or "",
                    "email": getattr(usuario, "email_sin_prefijo", usuario.email),
                    "habilitado_ia": usuario.id in habilitados,
                }
            )

        return {
            "contexto_negocio": (config.contexto_negocio or "").strip(),
            "contexto_negocio_max_length": CONTEXTO_NEGOCIO_MAX_LENGTH,
            "habilitado_empresa": config.habilitado_empresa,
            "usuarios_habilitados_ids": sorted(habilitados),
            "usuarios": usuarios,
            "updated_at": config.updated_at.isoformat() if config.updated_at else None,
        }

    @staticmethod
    def actualizar_para_admin(
        *,
        empresa_id: int | None,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        config = IaAccessService.get_configuracion()
        update_fields: list[str] = []

        if "contexto_negocio" in data:
            texto = str(data.get("contexto_negocio") or "").strip()
            if len(texto) > CONTEXTO_NEGOCIO_MAX_LENGTH:
                raise IaConfiguracionInvalidaError(
                    motivo=(
                        f"el contexto de negocio no puede superar "
                        f"{CONTEXTO_NEGOCIO_MAX_LENGTH} caracteres"
                    ),
                    field="contexto_negocio",
                )
            config.contexto_negocio = texto
            update_fields.append("contexto_negocio")

        if "usuarios_habilitados_ids" in data:
            raw_ids = data.get("usuarios_habilitados_ids")
            if not isinstance(raw_ids, list):
                raise IaConfiguracionInvalidaError(
                    motivo="usuarios_habilitados_ids debe ser una lista de IDs",
                    field="usuarios_habilitados_ids",
                )
            usuario_ids = []
            for item in raw_ids:
                try:
                    usuario_ids.append(int(item))
                except (TypeError, ValueError) as exc:
                    raise IaConfiguracionInvalidaError(
                        motivo="usuarios_habilitados_ids contiene valores no válidos",
                        field="usuarios_habilitados_ids",
                    ) from exc

            IaConfiguracionService._validar_usuarios_empresa(
                empresa_id=empresa_id,
                usuario_ids=usuario_ids,
            )
            config.usuarios_habilitados_ids = usuario_ids
            update_fields.append("usuarios_habilitados_ids")

        if "habilitado_empresa" in data:
            config.habilitado_empresa = bool(data.get("habilitado_empresa"))
            update_fields.append("habilitado_empresa")

        if update_fields:
            config.updated_at = timezone.now()
            update_fields.append("updated_at")
            config.save(update_fields=update_fields)

        return IaConfiguracionService.obtener_para_admin(empresa_id=empresa_id)

    @staticmethod
    def _validar_usuarios_empresa(
        *, empresa_id: int | None, usuario_ids: list[int]
    ) -> None:
        if not usuario_ids:
            return
        qs = User.objects.filter(id__in=usuario_ids, is_deleted=False)
        if empresa_id is not None:
            qs = qs.filter(empresa_id=empresa_id)
        encontrados = set(qs.values_list("id", flat=True))
        faltantes = [uid for uid in usuario_ids if uid not in encontrados]
        if faltantes:
            raise IaConfiguracionInvalidaError(
                motivo=(
                    "algunos usuarios no pertenecen a la empresa o no existen: "
                    f"{', '.join(map(str, faltantes))}"
                ),
                field="usuarios_habilitados_ids",
            )
