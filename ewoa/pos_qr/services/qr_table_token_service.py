"""
Servicios para generación, regeneración y validación de tokens QR de mesas.
"""

from __future__ import annotations

import secrets
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.utils import timezone

from ewoa.pos.models.bodega_secciones import PosSeccionMesa
from ewoa.pos_qr.errors.errores_qr_table_token import (
    QrTableTokenAlreadyExistsError,
    QrTableTokenMesaInactivaError,
    QrTableTokenMesaNotFoundError,
    QrTableTokenNotConfiguredError,
    QrTableTokenNotFoundError,
    QrTableTokenPermissionError,
    QrTableTokenRequiredFieldError,
)
from ewoa.pos_qr.models import QrTableToken, QrTableTokenIndex
from ewoa.pos_qr.services.qr_link_signing import sign_mesa_link, unsign_mesa_link
from ewoa.pos_qr.services.qr_settings import assert_qr_orders_enabled
from ewoa.pos_qr.services.tenant_context import (
    bind_tenant_context_for_empresa,
    get_empresa_from_admin,
)
from ewoa.pos_qr.utils.coercion import parse_positive_int

PERM_ADD = "pos_qr.add_qrtabletoken"
PERM_CHANGE = "pos_qr.change_qrtabletoken"

TOKEN_BYTES = 32


class QrTableTokenService:
    @staticmethod
    def _validate_permissions(user: AbstractUser, perm: str) -> None:
        if not user.is_authenticated:
            raise QrTableTokenPermissionError()
        if not user.has_perm(perm):
            raise QrTableTokenPermissionError()

    @staticmethod
    def _generate_token_value() -> str:
        return secrets.token_urlsafe(TOKEN_BYTES)

    @staticmethod
    def _get_mesa_or_raise(mesa_id: int) -> PosSeccionMesa:
        mesa = (
            PosSeccionMesa.objects.select_related(
                "seccion_bodega", "seccion_bodega__bodega"
            )
            .filter(pk=mesa_id)
            .first()
        )
        if not mesa:
            raise QrTableTokenMesaNotFoundError()
        if not mesa.activo:
            raise QrTableTokenMesaInactivaError(
                detail={
                    "message": "La mesa está inactiva",
                    "errors": [
                        {
                            "code": "QRTOK_005",
                            "message": "No se puede asignar QR a una mesa inactiva",
                            "solution": "Active la mesa en gestión de mesas POS",
                            "field": "mesa",
                        }
                    ],
                }
            )
        return mesa

    @staticmethod
    def _empresa_id_for_user(user: AbstractUser) -> int:
        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id:
            raise QrTableTokenPermissionError(
                detail={
                    "message": "Usuario sin empresa asignada",
                    "errors": [
                        {
                            "code": "QRTOK_001",
                            "message": "No hay empresa en el contexto del usuario",
                            "solution": "Inicie sesión con un usuario de empresa",
                            "field": "empresa",
                        }
                    ],
                }
            )
        return int(empresa_id)

    @classmethod
    def _sync_index(
        cls,
        *,
        empresa_id: int,
        mesa_id: int,
        token: str,
        is_active: bool,
        regenerated: bool,
    ) -> None:
        now = timezone.now() if regenerated else None
        index, created = QrTableTokenIndex.objects.using("default").get_or_create(
            empresa_id=empresa_id,
            mesa_id=mesa_id,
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
                using="default",
                update_fields=["token", "is_active", "regenerated_at"],
            )

    @classmethod
    def _deactivate_index(cls, *, empresa_id: int, mesa_id: int, token: str) -> None:
        QrTableTokenIndex.objects.using("default").filter(
            empresa_id=empresa_id,
            mesa_id=mesa_id,
            token=token,
        ).update(is_active=False)

    @classmethod
    def ensure_token_for_mesa(cls, *, empresa_id: int, mesa_id: int) -> QrTableToken:
        """
        Crea o reactiva el token QR de una mesa (uso interno / bootstrap público).
        Requiere tenant ya enlazado en el hilo actual.
        """
        mesa = cls._get_mesa_or_raise(mesa_id)
        now = timezone.now()
        existing = QrTableToken.objects.filter(mesa_id=mesa.id).first()

        if existing and existing.is_active:
            # El menú público resuelve el token vía QrTableTokenIndex (BD admin).
            cls._sync_index(
                empresa_id=empresa_id,
                mesa_id=mesa.id,
                token=existing.token,
                is_active=True,
                regenerated=False,
            )
            return existing

        token_value = cls._generate_token_value()

        with transaction.atomic():
            if existing:
                existing.token = token_value
                existing.is_active = True
                existing.regenerated_at = now
                existing.save(update_fields=["token", "is_active", "regenerated_at"])
                qr_token = existing
                regenerated = True
            else:
                qr_token = QrTableToken.objects.create(
                    mesa=mesa,
                    token=token_value,
                    is_active=True,
                )
                regenerated = False

            cls._sync_index(
                empresa_id=empresa_id,
                mesa_id=mesa.id,
                token=qr_token.token,
                is_active=True,
                regenerated=regenerated,
            )

        return qr_token

    @classmethod
    def build_mesa_entrada_link(
        cls, user: AbstractUser, data: dict[str, Any]
    ) -> dict[str, Any]:
        """Enlace firmado para imprimir en QR (el token se crea al abrir el menú)."""
        cls._validate_permissions(user, PERM_ADD)
        mesa_raw = data.get("mesa")
        if mesa_raw is None or str(mesa_raw).strip() == "":
            raise QrTableTokenRequiredFieldError(campo="mesa")

        mesa_id = parse_positive_int(mesa_raw, campo="mesa")
        mesa = cls._get_mesa_or_raise(mesa_id)
        empresa_id = cls._empresa_id_for_user(user)
        sig = sign_mesa_link(empresa_id=empresa_id, mesa_id=mesa.id)
        entrada_path = f"/m/entrar?sig={sig}"

        return {
            "message": "Enlace QR generado",
            "data": {
                "mesa_id": mesa.id,
                "mesa_descripcion": mesa.descripcion,
                "seccion_descripcion": (
                    mesa.seccion_bodega.descripcion if mesa.seccion_bodega else ""
                ),
                "sig": sig,
                "entrada_path": entrada_path,
                "menu_path": entrada_path,
            },
        }

    @classmethod
    def bootstrap_from_sig(cls, sig: str) -> dict[str, Any]:
        """Valida firma, crea token si falta y devuelve datos de sesión pública."""
        from django.core.signing import BadSignature

        try:
            empresa_id, mesa_id = unsign_mesa_link(sig)
        except BadSignature as exc:
            raise QrTableTokenNotFoundError(public=True) from exc

        empresa = get_empresa_from_admin(empresa_id)
        if not empresa:
            raise QrTableTokenNotFoundError()

        bind_tenant_context_for_empresa(empresa)
        assert_qr_orders_enabled(public=True)
        qr_token = cls.ensure_token_for_mesa(empresa_id=empresa_id, mesa_id=mesa_id)
        mesa = qr_token.mesa
        bodega_id = mesa.seccion_bodega.bodega_id if mesa.seccion_bodega else None
        if bodega_id:
            from ewoa.pos_qr.services.qr_actor import get_qr_service_user
            from ewoa.pos_qr.services.qr_mesa_availability_service import (
                QrMesaAvailabilityService,
            )

            actor = get_qr_service_user(empresa_id=empresa_id)
            actor.bodega_id = bodega_id
            QrMesaAvailabilityService.assert_mesa_disponible_para_comensal(
                mesa_id=mesa_id,
                bodega_id=bodega_id,
                actor=actor,
            )

        return cls._build_public_bootstrap_payload(qr_token, mesa, empresa)

    @staticmethod
    def _build_public_bootstrap_payload(qr_token, mesa, empresa) -> dict[str, Any]:
        from ewoa.pos_qr.services.qr_settings import (
            is_pasarela_wompi_lista,
            is_qr_orders_enabled,
            is_qr_pago_obligatorio,
        )

        seccion = mesa.seccion_bodega
        bodega = seccion.bodega if seccion else None
        return {
            "valid": True,
            "token": qr_token.token,
            "mesa": {
                "nombre": mesa.descripcion,
                "seccion": seccion.descripcion if seccion else "",
                "ubicacion": seccion.ubicacion if seccion else "",
            },
            "bodega": {"nombre": bodega.descripcion if bodega else ""},
            "empresa": {
                "subdominio": (
                    empresa.suscriptor.subdominio if empresa.suscriptor else ""
                ),
                "nombre": empresa.razon_social,
            },
            "config": {
                "qr_pedidos_habilitados": is_qr_orders_enabled(),
                "qr_pago_obligatorio": is_qr_pago_obligatorio(),
                "qr_pasarela_wompi_lista": is_pasarela_wompi_lista(),
            },
        }

    @classmethod
    def generate(cls, user: AbstractUser, data: dict[str, Any]) -> dict[str, Any]:
        cls._validate_permissions(user, PERM_ADD)
        mesa_raw = data.get("mesa")
        if mesa_raw is None or str(mesa_raw).strip() == "":
            raise QrTableTokenRequiredFieldError(campo="mesa")

        mesa_id = parse_positive_int(mesa_raw, campo="mesa")
        mesa = cls._get_mesa_or_raise(mesa_id)
        empresa_id = cls._empresa_id_for_user(user)

        existing = QrTableToken.objects.filter(mesa_id=mesa.id).first()
        if existing:
            if existing.is_active:
                raise QrTableTokenAlreadyExistsError()
            raise QrTableTokenAlreadyExistsError(
                detail={
                    "message": "La mesa tiene un token QR inactivo",
                    "errors": [
                        {
                            "code": "QRTOK_006",
                            "message": "Use regenerar para reactivar con un token nuevo",
                            "solution": "POST /api/qr/regenerate/",
                            "field": "mesa",
                        }
                    ],
                }
            )

        token_value = cls._generate_token_value()

        with transaction.atomic():
            qr_token = QrTableToken.objects.create(
                mesa=mesa,
                token=token_value,
                is_active=True,
            )
            cls._sync_index(
                empresa_id=empresa_id,
                mesa_id=mesa.id,
                token=token_value,
                is_active=True,
                regenerated=False,
            )

        return cls._build_staff_response(qr_token, mesa, include_token=True)

    @classmethod
    def regenerate(cls, user: AbstractUser, data: dict[str, Any]) -> dict[str, Any]:
        cls._validate_permissions(user, PERM_CHANGE)
        mesa_raw = data.get("mesa")
        if mesa_raw is None or str(mesa_raw).strip() == "":
            raise QrTableTokenRequiredFieldError(campo="mesa")

        mesa_id = parse_positive_int(mesa_raw, campo="mesa")
        mesa = cls._get_mesa_or_raise(mesa_id)
        empresa_id = cls._empresa_id_for_user(user)

        qr_token = QrTableToken.objects.filter(mesa_id=mesa.id).first()
        if not qr_token:
            raise QrTableTokenNotConfiguredError()

        new_token = cls._generate_token_value()
        now = timezone.now()

        with transaction.atomic():
            qr_token.token = new_token
            qr_token.is_active = True
            qr_token.regenerated_at = now
            qr_token.save(update_fields=["token", "is_active", "regenerated_at"])
            cls._sync_index(
                empresa_id=empresa_id,
                mesa_id=mesa.id,
                token=new_token,
                is_active=True,
                regenerated=True,
            )

        return cls._build_staff_response(qr_token, mesa, include_token=True)

    @classmethod
    def deactivate(cls, user: AbstractUser, data: dict[str, Any]) -> dict[str, Any]:
        """Desactiva el token de una mesa (staff)."""
        cls._validate_permissions(user, PERM_CHANGE)
        mesa_raw = data.get("mesa")
        if mesa_raw is None or str(mesa_raw).strip() == "":
            raise QrTableTokenRequiredFieldError(campo="mesa")

        mesa_id = parse_positive_int(mesa_raw, campo="mesa")
        empresa_id = cls._empresa_id_for_user(user)

        qr_token = QrTableToken.objects.filter(mesa_id=mesa_id).first()
        if not qr_token:
            raise QrTableTokenNotConfiguredError()

        with transaction.atomic():
            qr_token.is_active = False
            qr_token.save(update_fields=["is_active"])
            cls._deactivate_index(
                empresa_id=empresa_id,
                mesa_id=mesa_id,
                token=qr_token.token,
            )

        return {"message": "Token QR desactivado", "mesa": mesa_id}

    @classmethod
    def validate_public_token(cls, token: str) -> dict[str, Any]:
        token = (token or "").strip()
        if not token:
            raise QrTableTokenNotFoundError()

        index = (
            QrTableTokenIndex.objects.using("default")
            .filter(token=token, is_active=True)
            .select_related("empresa", "empresa__suscriptor")
            .first()
        )
        if not index:
            raise QrTableTokenNotFoundError()

        empresa = get_empresa_from_admin(index.empresa_id)
        if not empresa:
            raise QrTableTokenNotFoundError()

        bind_tenant_context_for_empresa(empresa)

        qr_token = (
            QrTableToken.objects.filter(
                token=token,
                mesa_id=index.mesa_id,
                is_active=True,
            )
            .select_related(
                "mesa",
                "mesa__seccion_bodega",
                "mesa__seccion_bodega__bodega",
            )
            .first()
        )
        if not qr_token:
            raise QrTableTokenNotFoundError()

        mesa = qr_token.mesa
        if not mesa.activo:
            raise QrTableTokenNotFoundError()

        seccion = mesa.seccion_bodega
        bodega = seccion.bodega if seccion else None

        return {
            "valid": True,
            "token": token,
            "mesa": {
                "nombre": mesa.descripcion,
                "seccion": seccion.descripcion if seccion else "",
                "ubicacion": seccion.ubicacion if seccion else "",
            },
            "bodega": {
                "nombre": bodega.descripcion if bodega else "",
            },
            "empresa": {
                "subdominio": (
                    empresa.suscriptor.subdominio if empresa.suscriptor else ""
                ),
                "nombre": empresa.razon_social,
            },
        }

    @staticmethod
    def _build_staff_response(
        qr_token: QrTableToken,
        mesa: PosSeccionMesa,
        *,
        include_token: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "message": "Token QR generado",
            "data": {
                "mesa_id": mesa.id,
                "mesa_descripcion": mesa.descripcion,
                "seccion_descripcion": (
                    mesa.seccion_bodega.descripcion if mesa.seccion_bodega else ""
                ),
                "is_active": qr_token.is_active,
                "created_at": qr_token.created_at,
                "regenerated_at": qr_token.regenerated_at,
            },
        }
        if include_token:
            payload["data"]["token"] = qr_token.token
            payload["data"]["qr_url_path"] = f"/m/{qr_token.token}"
            payload["data"]["menu_path"] = f"/m/{qr_token.token}/menu"
        return payload
