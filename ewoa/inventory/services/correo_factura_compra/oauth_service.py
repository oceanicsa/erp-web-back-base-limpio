"""OAuth Gmail / Outlook para configuración de buzón."""

from __future__ import annotations

import secrets
from typing import Any, Dict
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.utils.translation import gettext as _
from google_auth_oauthlib.flow import Flow

from ewoa.inventory.models.correo_factura_compra import (
    CorreoFacturaCompraConfig,
    EstadoConexionCorreoChoices,
    TipoConexionCorreoChoices,
)
from ewoa.inventory.services.correo_factura_compra.catalog_sync import (
    sync_correo_fc_buzon_desde_tenant,
)
from ewoa.inventory.services.correo_factura_compra.config_service import (
    CorreoFacturaCompraConfigError,
    CorreoFacturaCompraConfigService,
)
from ewoa.inventory.services.correo_factura_compra.inbox_service import (
    CorreoInboxService,
)

_GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
_OUTLOOK_SCOPES = [
    "https://graph.microsoft.com/Mail.ReadWrite",
    "offline_access",
]


class CorreoFacturaOAuthService:
    @staticmethod
    def iniciar_gmail(state: str) -> str:
        client_id = getattr(settings, "GMAIL_OAUTH_CLIENT_ID", "")
        client_secret = getattr(settings, "GMAIL_OAUTH_CLIENT_SECRET", "")
        redirect_uri = getattr(settings, "GMAIL_OAUTH_REDIRECT_URI", "")
        if not client_id or not redirect_uri:
            raise ValueError(_("OAuth Gmail no configurado en el servidor."))
        flow = Flow.from_client_config(
            {
                "web": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            },
            scopes=_GMAIL_SCOPES,
            redirect_uri=redirect_uri,
        )
        auth_url, _ = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
            state=state,
        )
        return auth_url

    @staticmethod
    def callback_gmail(code: str) -> Dict[str, Any]:
        client_id = getattr(settings, "GMAIL_OAUTH_CLIENT_ID", "")
        client_secret = getattr(settings, "GMAIL_OAUTH_CLIENT_SECRET", "")
        redirect_uri = getattr(settings, "GMAIL_OAUTH_REDIRECT_URI", "")
        flow = Flow.from_client_config(
            {
                "web": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            },
            scopes=_GMAIL_SCOPES,
            redirect_uri=redirect_uri,
        )
        flow.fetch_token(code=code)
        creds = flow.credentials
        email = CorreoFacturaOAuthService._gmail_profile_email(creds.token)
        return {
            "email": email,
            "refresh_token": creds.refresh_token or "",
            "access_token": creds.token or "",
            "provider_user_id": email,
        }

    @staticmethod
    def _gmail_profile_email(access_token: str) -> str:
        resp = requests.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json().get("emailAddress", "")

    @staticmethod
    def iniciar_outlook(state: str) -> str:
        client_id = getattr(settings, "OUTLOOK_OAUTH_CLIENT_ID", "")
        redirect_uri = getattr(settings, "OUTLOOK_OAUTH_REDIRECT_URI", "")
        tenant = getattr(settings, "OUTLOOK_OAUTH_TENANT", "common")
        if not client_id or not redirect_uri:
            raise ValueError(_("OAuth Outlook no configurado en el servidor."))
        params = {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "response_mode": "query",
            "scope": " ".join(_OUTLOOK_SCOPES),
            "state": state,
        }
        return (
            f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize?"
            f"{urlencode(params)}"
        )

    @staticmethod
    def callback_outlook(code: str) -> Dict[str, Any]:
        client_id = getattr(settings, "OUTLOOK_OAUTH_CLIENT_ID", "")
        client_secret = getattr(settings, "OUTLOOK_OAUTH_CLIENT_SECRET", "")
        redirect_uri = getattr(settings, "OUTLOOK_OAUTH_REDIRECT_URI", "")
        tenant = getattr(settings, "OUTLOOK_OAUTH_TENANT", "common")
        resp = requests.post(
            f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "scope": " ".join(_OUTLOOK_SCOPES),
            },
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        access = data.get("access_token", "")
        email = CorreoFacturaOAuthService._outlook_profile_email(access)
        return {
            "email": email,
            "refresh_token": data.get("refresh_token", ""),
            "access_token": access,
            "provider_user_id": email,
        }

    @staticmethod
    def _outlook_profile_email(access_token: str) -> str:
        resp = requests.get(
            "https://graph.microsoft.com/v1.0/me",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"$select": "mail,userPrincipalName"},
            timeout=30,
        )
        resp.raise_for_status()
        body = resp.json()
        return body.get("mail") or body.get("userPrincipalName") or ""

    @staticmethod
    def generar_state() -> str:
        return secrets.token_urlsafe(32)

    @staticmethod
    def aplicar_oauth_a_config(
        config: CorreoFacturaCompraConfig,
        tipo: str,
        tokens: Dict[str, Any],
    ) -> CorreoFacturaCompraConfig:
        CorreoFacturaCompraConfigService.desactivar_otros(excluir_id=config.id)
        config.tipo_conexion = tipo
        config.email = tokens.get("email") or ""
        config.oauth_provider_user_id = tokens.get("provider_user_id") or config.email
        config.set_secreto(tokens.get("refresh_token") or "")
        config.set_access_token(tokens.get("access_token") or "")
        config.activo = False
        config.ultimo_error = ""
        config.save()
        try:
            CorreoInboxService.probar_conexion(config)
            config.estado_conexion = EstadoConexionCorreoChoices.CONECTADO
            config.activo = True
            config.save(update_fields=["estado_conexion", "activo"])
            sync_correo_fc_buzon_desde_tenant(True)
        except Exception as exc:
            config.estado_conexion = EstadoConexionCorreoChoices.ERROR
            config.activo = False
            config.ultimo_error = str(exc)
            config.save(update_fields=["estado_conexion", "activo", "ultimo_error"])
            sync_correo_fc_buzon_desde_tenant(False)
            raise CorreoFacturaCompraConfigError(
                f"No se pudo conectar al buzón: {exc}", status_code=400
            ) from exc
        return config
