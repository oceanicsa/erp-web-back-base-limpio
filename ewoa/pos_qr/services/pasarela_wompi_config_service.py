"""
Servicio Portal Pagos: credenciales Wompi por empresa (tenant).
"""

from __future__ import annotations

import logging
from typing import Any

import requests
from django.conf import settings
from django.utils import timezone

from ewoa.pos_qr.errors.errores_pasarela_wompi import (
    PasarelaWompiCredencialesInvalidasError,
    PasarelaWompiDatoRequeridoError,
    PasarelaWompiPermissionError,
    PasarelaWompiWebhookIndexError,
)
from ewoa.pos_qr.models.pasarela_wompi_config import (
    AmbienteWompiChoices,
    PasarelaWompiConfig,
)

logger = logging.getLogger(__name__)

WOMPI_BASE = {
    AmbienteWompiChoices.SANDBOX: "https://sandbox.wompi.co/v1",
    AmbienteWompiChoices.PRODUCTION: "https://production.wompi.co/v1",
}


class PasarelaWompiConfigService:
    """CRUD + validación de credenciales Wompi del restaurante."""

    @staticmethod
    def _validar_permiso_admin(user) -> None:
        if not user or not user.is_authenticated:
            raise PasarelaWompiPermissionError()
        if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
            return
        if user.has_perm("core.change_configuraciongeneral"):
            return
        raise PasarelaWompiPermissionError()

    @classmethod
    def get_or_none(cls) -> PasarelaWompiConfig | None:
        return PasarelaWompiConfig.objects.order_by("-id").first()

    @classmethod
    def ensure_config(cls) -> PasarelaWompiConfig:
        """
        Garantiza fila de config (y token webhook) en la BD del tenant.
        No toca el índice en BD default: eso solo al guardar (cuando el webhook
        debe poder resolverse).
        """
        config = cls.get_or_none()
        if config is not None:
            return config
        return PasarelaWompiConfig.objects.create()

    @classmethod
    def is_lista_para_pago_qr(cls) -> bool:
        config = cls.get_or_none()
        return bool(config and config.esta_validada)

    @classmethod
    def obtener_config(cls, user, *, request=None) -> dict[str, Any]:
        cls._validar_permiso_admin(user)
        # Solo lectura/creación en BD empresa. Sin sync a default aquí.
        config = cls.ensure_config()
        return {
            "message": "Configuración Portal Pagos obtenida.",
            "data": cls._serializar(config, request=request),
        }

    @classmethod
    def guardar_config(cls, user, data: dict, *, request=None) -> dict[str, Any]:
        """
        Guarda credenciales y valida contra Wompi antes de marcar validado.
        Llaves privadas vacías en el payload = conservar las ya guardadas.
        """
        cls._validar_permiso_admin(user)

        ambiente = (data.get("ambiente") or AmbienteWompiChoices.SANDBOX).strip()
        if ambiente not in AmbienteWompiChoices.values:
            raise PasarelaWompiDatoRequeridoError("ambiente")

        llave_publica = (data.get("llave_publica") or "").strip()
        if not llave_publica:
            raise PasarelaWompiDatoRequeridoError("llave_publica")

        config = cls.get_or_none() or PasarelaWompiConfig()
        llave_privada = (data.get("llave_privada") or "").strip()
        llave_eventos = (data.get("llave_eventos") or "").strip()
        integrity = (data.get("integrity_secret") or "").strip()

        if not llave_privada and not config.tiene_llave_privada:
            raise PasarelaWompiDatoRequeridoError("llave_privada")
        if not llave_eventos and not config.tiene_llave_eventos:
            raise PasarelaWompiDatoRequeridoError("llave_eventos")
        integrity_efectiva = integrity or (
            config.obtener_integrity_secret() if config.pk else ""
        )
        if not (integrity_efectiva or "").strip() and not data.get(
            "limpiar_integrity_secret"
        ):
            if not config.tiene_integrity_secret:
                raise PasarelaWompiDatoRequeridoError("integrity_secret")

        privada_efectiva = llave_privada or config.obtener_llave_privada()
        eventos_efectiva = llave_eventos or config.obtener_llave_eventos()

        merchant = cls._validar_contra_wompi(
            ambiente=ambiente,
            llave_publica=llave_publica,
            llave_privada=privada_efectiva,
        )

        config.ambiente = ambiente
        config.llave_publica = llave_publica
        if llave_privada:
            config.establecer_llave_privada(llave_privada)
        if llave_eventos:
            config.establecer_llave_eventos(llave_eventos)
        if integrity:
            config.establecer_integrity_secret(integrity)
        elif data.get("limpiar_integrity_secret"):
            config.establecer_integrity_secret("")

        config.comercio_nombre = str(merchant.get("name") or "")[:255]
        config.comercio_email = str(merchant.get("email") or "")[:254]
        config.validado_en = timezone.now()
        config.save()
        cls._sync_webhook_index(config)

        logger.info(
            "[PasarelaWompi] config guardada id=%s ambiente=%s",
            config.pk,
            config.ambiente,
        )
        return {
            "message": "Credenciales Wompi validadas y guardadas.",
            "data": cls._serializar(config, request=request),
        }

    @staticmethod
    def _sync_webhook_index(config: PasarelaWompiConfig) -> None:
        """Registra webhook_token → empresa en BD default para el endpoint público."""
        from ewoa.core.middleware import get_current_empresa
        from ewoa.pos_qr.models.pasarela_wompi_webhook_index import (
            PasarelaWompiWebhookIndex,
        )

        empresa = get_current_empresa()
        if empresa is None:
            raise PasarelaWompiWebhookIndexError(
                "No hay empresa en contexto para registrar el webhook Wompi."
            )

        try:
            PasarelaWompiWebhookIndex.objects.using("default").update_or_create(
                empresa_id=empresa.id,
                defaults={"webhook_token": config.webhook_token},
            )
        except Exception as exc:
            logger.exception(
                "[PasarelaWompi] no se pudo sincronizar índice webhook (%s). "
                "En admin-back: python manage.py migrate core 0060_pasarela_wompi_webhook_index",
                exc.__class__.__name__,
            )
            raise PasarelaWompiWebhookIndexError() from exc

    @classmethod
    def _validar_contra_wompi(
        cls,
        *,
        ambiente: str,
        llave_publica: str,
        llave_privada: str,
    ) -> dict[str, Any]:
        cls._assert_prefijos(ambiente, llave_publica, llave_privada)
        base = WOMPI_BASE.get(ambiente) or WOMPI_BASE[AmbienteWompiChoices.SANDBOX]
        url = f"{base}/merchants/{llave_publica}"
        try:
            resp = requests.get(
                url,
                headers={"Authorization": f"Bearer {llave_publica}"},
                timeout=12,
            )
        except requests.RequestException as exc:
            logger.warning("[PasarelaWompi] error red Wompi: %s", exc)
            raise PasarelaWompiCredencialesInvalidasError(
                "No se pudo contactar a Wompi. Intente de nuevo."
            ) from exc

        if resp.status_code == 404:
            raise PasarelaWompiCredencialesInvalidasError(
                "Llave pública no encontrada en Wompi para el ambiente seleccionado."
            )
        if resp.status_code >= 400:
            reason = cls._extraer_razon_error_wompi(resp)
            detalle = f" ({reason})" if reason else f" (HTTP {resp.status_code})"
            raise PasarelaWompiCredencialesInvalidasError(
                f"Wompi rechazó la llave pública{detalle}."
            )

        body = resp.json() if resp.content else {}
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict):
            raise PasarelaWompiCredencialesInvalidasError(
                "Respuesta inesperada de Wompi al validar el comercio."
            )

        # La privada no se valida por HTTP aquí: GET /payment_links a menudo
        # responde 401 "formato incorrecto" incluso con llaves válidas del panel
        # sandbox. Prefijos + merchants (pública) bastan para Portal Pagos;
        # la privada se usa luego al consultar transacciones.
        return data

    @staticmethod
    def _extraer_razon_error_wompi(resp: requests.Response) -> str:
        try:
            body = resp.json() if resp.content else {}
            err = body.get("error") if isinstance(body, dict) else None
            if isinstance(err, dict):
                raw = str(err.get("reason") or err.get("type") or "").strip()
                # No devolver llaves/secretos que Wompi a veces incluye en "reason".
                for prefijo in (
                    "prv_",
                    "pub_",
                    "test_events_",
                    "prod_events_",
                    "test_integrity_",
                    "prod_integrity_",
                ):
                    if prefijo in raw:
                        return str(err.get("type") or "INVALID_ACCESS_TOKEN")
                return raw
        except Exception:
            pass
        return ""

    @staticmethod
    def _assert_prefijos(ambiente: str, pub: str, prv: str) -> None:
        if ambiente == AmbienteWompiChoices.SANDBOX:
            if not pub.startswith("pub_test_"):
                raise PasarelaWompiCredencialesInvalidasError(
                    "En sandbox la llave pública debe iniciar con pub_test_."
                )
            if not prv.startswith("prv_test_"):
                raise PasarelaWompiCredencialesInvalidasError(
                    "En sandbox la llave privada debe iniciar con prv_test_."
                )
        else:
            if not pub.startswith("pub_prod_"):
                raise PasarelaWompiCredencialesInvalidasError(
                    "En producción la llave pública debe iniciar con pub_prod_."
                )
            if not prv.startswith("prv_prod_"):
                raise PasarelaWompiCredencialesInvalidasError(
                    "En producción la llave privada debe iniciar con prv_prod_."
                )

    @classmethod
    def _base_api_publica(cls) -> str:
        """URL pública del API (para webhooks que Wompi debe alcanzar)."""
        for attr in ("API_PUBLIC_URL", "ERP_PUBLIC_API_URL"):
            base = (getattr(settings, attr, None) or "").strip().rstrip("/")
            if base:
                return base
        return ""

    @classmethod
    def _build_webhook_url(
        cls, config: PasarelaWompiConfig, *, request=None
    ) -> str | None:
        token = config.webhook_token
        suffix = f"/public/qr/wompi/webhook/{token}/"
        base = cls._base_api_publica()
        if base:
            if base.endswith("/api"):
                return f"{base}{suffix}"
            return f"{base}/api{suffix}"
        if request is not None:
            return request.build_absolute_uri(f"/api/public/qr/wompi/webhook/{token}/")
        return None

    @classmethod
    def _serializar(
        cls, config: PasarelaWompiConfig | None, *, request=None
    ) -> dict[str, Any]:
        from ewoa.pos_qr.services.qr_settings import (
            existe_forma_pago_qr,
            is_qr_orders_enabled,
            puede_activar_pago_obligatorio_qr,
        )

        if config is None:
            return {
                "ambiente": AmbienteWompiChoices.SANDBOX,
                "llave_publica": "",
                "tiene_llave_privada": False,
                "tiene_llave_eventos": False,
                "tiene_integrity_secret": False,
                "validado": False,
                "validado_en": None,
                "comercio_nombre": "",
                "comercio_email": "",
                "webhook_url": None,
                "webhook_token": None,
                "forma_pago_qr_lista": existe_forma_pago_qr(),
                "puede_activar_pago_obligatorio_qr": puede_activar_pago_obligatorio_qr(
                    pedidos_habilitados=is_qr_orders_enabled()
                ),
            }

        return {
            "ambiente": config.ambiente,
            "llave_publica": config.llave_publica,
            "tiene_llave_privada": config.tiene_llave_privada,
            "tiene_llave_eventos": config.tiene_llave_eventos,
            "tiene_integrity_secret": config.tiene_integrity_secret,
            "validado": config.esta_validada,
            "validado_en": (
                config.validado_en.isoformat() if config.validado_en else None
            ),
            "comercio_nombre": config.comercio_nombre,
            "comercio_email": config.comercio_email,
            "webhook_url": cls._build_webhook_url(config, request=request),
            "webhook_token": str(config.webhook_token),
            "forma_pago_qr_lista": existe_forma_pago_qr(),
            "puede_activar_pago_obligatorio_qr": puede_activar_pago_obligatorio_qr(
                pedidos_habilitados=is_qr_orders_enabled()
            ),
        }
