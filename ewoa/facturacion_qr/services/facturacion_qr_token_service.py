"""
Token y enlaces públicos tienda virtual.
"""

from __future__ import annotations

import secrets
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ewoa.facturacion_qr.constants import ENTRADA_PATH_TEMPLATE, ModoPublicacionChoices
from ewoa.facturacion_qr.errors.errores_facturacion_qr import (
    FacturacionQrNotPublishedError,
)
from ewoa.facturacion_qr.models import (
    FacturacionQrPublicToken,
    FacturacionQrPublicTokenIndex,
)
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.facturacion_qr.services.facturacion_qr_link_signing import sign_tienda_link

TOKEN_BYTES = 32


class FacturacionQrTokenService:
    @staticmethod
    def _generate_token_value() -> str:
        return secrets.token_urlsafe(TOKEN_BYTES)

    @classmethod
    def _sync_index(
        cls,
        *,
        empresa_id: int,
        token: str,
        is_active: bool,
        regenerated: bool,
    ) -> None:
        now = timezone.now() if regenerated else None
        index, created = FacturacionQrPublicTokenIndex.objects.using(
            "default"
        ).get_or_create(
            empresa_id=empresa_id,
            defaults={
                "token": token,
                "is_active": is_active,
                "regenerated_at": now,
            },
        )
        if not created:
            index.token = token
            index.is_active = is_active
            if regenerated:
                index.regenerated_at = now
            index.save(
                update_fields=(
                    ["token", "is_active", "regenerated_at"]
                    if regenerated
                    else ["token", "is_active"]
                )
            )

    @classmethod
    def ensure_token_for_empresa(
        cls, *, empresa_id: int, activate: bool = True
    ) -> FacturacionQrPublicToken:
        from ewoa.core.tenant_transaction import resolve_tenant_db_alias

        db_alias = resolve_tenant_db_alias()
        row: FacturacionQrPublicToken
        regenerated = False
        with transaction.atomic(using=db_alias):
            row = FacturacionQrPublicToken.objects.first()
            if row is None:
                row = FacturacionQrPublicToken.objects.create(
                    token=cls._generate_token_value(),
                    is_active=activate,
                )
                regenerated = True
            elif not row.is_active and activate:
                row.is_active = True
                row.save(update_fields=["is_active"])
        with transaction.atomic(using="default"):
            cls._sync_index(
                empresa_id=empresa_id,
                token=row.token,
                is_active=row.is_active and activate,
                regenerated=regenerated,
            )
        return row

    @classmethod
    def deactivate_for_empresa(cls, empresa_id: int) -> None:
        row = FacturacionQrPublicToken.objects.first()
        if row:
            row.is_active = False
            row.save(update_fields=["is_active"])
        FacturacionQrPublicTokenIndex.objects.using("default").filter(
            empresa_id=empresa_id
        ).update(is_active=False)

    @classmethod
    def regenerate(cls, *, empresa_id: int) -> FacturacionQrPublicToken:
        from ewoa.core.tenant_transaction import resolve_tenant_db_alias

        config = FacturacionQrConfigService.get_or_create_config()
        if config.modo == ModoPublicacionChoices.DESACTIVADO:
            raise FacturacionQrNotPublishedError()
        new_token = cls._generate_token_value()
        db_alias = resolve_tenant_db_alias()
        row: FacturacionQrPublicToken
        with transaction.atomic(using=db_alias):
            row = FacturacionQrPublicToken.objects.first()
            if row is None:
                row = FacturacionQrPublicToken.objects.create(
                    token=new_token, is_active=True
                )
            else:
                row.token = new_token
                row.is_active = True
                row.regenerated_at = timezone.now()
                row.save(update_fields=["token", "is_active", "regenerated_at"])
        with transaction.atomic(using="default"):
            cls._sync_index(
                empresa_id=empresa_id,
                token=row.token,
                is_active=True,
                regenerated=True,
            )
        return row

    @staticmethod
    def _frontend_public_base() -> str:
        for attr in (
            "TIENDA_VIRTUAL_PUBLIC_URL",
            "ERP_TENANT_PUBLIC_URL",
            "WOOCOMMERCE_ERP_PUBLIC_URL",
        ):
            base = (getattr(settings, attr, None) or "").strip().rstrip("/")
            if base:
                return base
        return ""

    @classmethod
    def build_acceso_payload(cls, *, empresa_id: int) -> dict[str, Any]:
        config = FacturacionQrConfigService.get_or_create_config()
        if config.modo == ModoPublicacionChoices.DESACTIVADO:
            raise FacturacionQrNotPublishedError()

        token_row = cls.ensure_token_for_empresa(empresa_id=empresa_id, activate=True)
        sig = sign_tienda_link(empresa_id=empresa_id)
        entrada_path = ENTRADA_PATH_TEMPLATE.format(sig=sig)
        base = cls._frontend_public_base()
        entrada_url = f"{base}{entrada_path}" if base else None

        return {
            "modo": config.modo,
            "sig": sig,
            "token": token_row.token,
            "entrada_path": entrada_path,
            "entrada_url": entrada_url,
            "publicado": True,
        }

    @classmethod
    def bootstrap_from_sig(cls, sig: str) -> dict[str, Any]:
        from django.core.signing import BadSignature

        from ewoa.facturacion_qr.services.facturacion_qr_link_signing import (
            unsign_tienda_link,
        )
        from ewoa.pos_qr.services.tenant_context import (
            bind_tenant_context_for_empresa,
            get_empresa_from_admin,
        )

        try:
            empresa_id = unsign_tienda_link(sig)
        except BadSignature as exc:
            raise FacturacionQrNotPublishedError() from exc

        empresa = get_empresa_from_admin(empresa_id)
        if not empresa:
            raise FacturacionQrNotPublishedError()

        bind_tenant_context_for_empresa(empresa)
        config = FacturacionQrConfigService.get_or_create_config()
        if config.modo == ModoPublicacionChoices.DESACTIVADO:
            raise FacturacionQrNotPublishedError()

        token_row = cls.ensure_token_for_empresa(empresa_id=empresa_id, activate=True)
        return {
            "valid": True,
            "token": token_row.token,
            "modo": config.modo,
            "empresa": {
                "nombre": empresa.razon_social,
                "subdominio": (
                    empresa.suscriptor.subdominio if empresa.suscriptor_id else ""
                ),
            },
        }

    @classmethod
    def obtener_acceso(cls, user) -> dict[str, Any]:
        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id:
            raise FacturacionQrNotPublishedError()
        data = cls.build_acceso_payload(empresa_id=int(empresa_id))
        return {"message": "Acceso tienda virtual", "data": data}
