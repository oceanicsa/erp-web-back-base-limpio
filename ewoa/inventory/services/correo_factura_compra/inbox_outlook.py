"""Adaptador Microsoft Graph (Outlook OAuth)."""

from __future__ import annotations

import base64
import logging
from datetime import datetime
from datetime import timezone as dt_timezone
from typing import List

import requests
from django.conf import settings
from django.utils.translation import gettext as _

from ewoa.inventory.models.correo_factura_compra import CorreoFacturaCompraConfig
from ewoa.inventory.services.correo_factura_compra.detector import CorreoFacturaDetector
from ewoa.inventory.services.correo_factura_compra.types import (
    CorreoAdjunto,
    CorreoEntrante,
)

logger = logging.getLogger(__name__)

_GRAPH = "https://graph.microsoft.com/v1.0/me"
_OUTLOOK_SCOPES = ["https://graph.microsoft.com/Mail.ReadWrite"]
_MAX_ADJUNTO_BYTES = 15 * 1024 * 1024


class CorreoInboxOutlookAdapter:
    @staticmethod
    def _refresh_access_token(config: CorreoFacturaCompraConfig) -> str:
        refresh = config.get_secreto()
        if not refresh:
            raise ValueError(_("Refresh token Outlook no configurado."))
        tenant = getattr(settings, "OUTLOOK_OAUTH_TENANT", "common")
        client_id = getattr(settings, "OUTLOOK_OAUTH_CLIENT_ID", "")
        client_secret = getattr(settings, "OUTLOOK_OAUTH_CLIENT_SECRET", "")
        resp = requests.post(
            f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh,
                "grant_type": "refresh_token",
                "scope": " ".join(_OUTLOOK_SCOPES + ["offline_access"]),
            },
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        access = data.get("access_token", "")
        if not access:
            raise ValueError(_("No se obtuvo access token de Outlook."))
        config.set_access_token(access)
        if data.get("refresh_token"):
            config.set_secreto(data["refresh_token"])
        config.save(
            update_fields=["oauth_access_token_cifrado", "credenciales_cifradas"]
        )
        return access

    @staticmethod
    def _access_token(
        config: CorreoFacturaCompraConfig, force_refresh: bool = False
    ) -> str:
        if not force_refresh:
            token = config.get_access_token()
            if token:
                return token
        return CorreoInboxOutlookAdapter._refresh_access_token(config)

    @classmethod
    def _request(
        cls,
        config: CorreoFacturaCompraConfig,
        method: str,
        url: str,
        **kwargs,
    ) -> requests.Response:
        token = cls._access_token(config)
        headers = dict(kwargs.pop("headers", {}))
        headers["Authorization"] = f"Bearer {token}"
        resp = requests.request(method, url, headers=headers, **kwargs)
        if resp.status_code == 401:
            token = cls._access_token(config, force_refresh=True)
            headers["Authorization"] = f"Bearer {token}"
            resp = requests.request(method, url, headers=headers, **kwargs)
        resp.raise_for_status()
        return resp

    @staticmethod
    def probar_conexion(config: CorreoFacturaCompraConfig) -> None:
        CorreoInboxOutlookAdapter._request(
            config,
            "get",
            f"{_GRAPH}/mailFolders/inbox",
            timeout=30,
        )

    @staticmethod
    def listar_nuevos(config: CorreoFacturaCompraConfig) -> List[CorreoEntrante]:
        resp = CorreoInboxOutlookAdapter._request(
            config,
            "get",
            f"{_GRAPH}/mailFolders/inbox/messages",
            params={
                "$filter": "isRead eq false and hasAttachments eq true",
                "$top": 25,
                "$select": "id,subject,from,receivedDateTime,internetMessageId,hasAttachments",
            },
            timeout=60,
        )
        items = resp.json().get("value", [])
        correos: List[CorreoEntrante] = []
        for item in items:
            msg_id = item["id"]
            att_resp = CorreoInboxOutlookAdapter._request(
                config,
                "get",
                f"{_GRAPH}/messages/{msg_id}/attachments",
                timeout=60,
            )
            adjuntos: List[CorreoAdjunto] = []
            if att_resp.status_code == 200:
                for att in att_resp.json().get("value", []):
                    if att.get("@odata.type") != "#microsoft.graph.fileAttachment":
                        continue
                    nombre = att.get("name") or "adjunto"
                    raw_b64 = att.get("contentBytes") or ""
                    raw = base64.b64decode(raw_b64) if raw_b64 else b""
                    if len(raw) > _MAX_ADJUNTO_BYTES:
                        logger.warning(
                            "Adjunto Outlook %s omitido por tamaño (%s bytes)",
                            nombre,
                            len(raw),
                        )
                        continue
                    ctype = att.get(
                        "contentType"
                    ) or CorreoFacturaDetector.inferir_content_type(nombre)
                    adjuntos.append(
                        CorreoAdjunto(
                            nombre=nombre,
                            contenido=raw,
                            content_type=ctype,
                            uid=msg_id,
                        )
                    )
            remitente = ((item.get("from") or {}).get("emailAddress") or {}).get(
                "address", ""
            )
            fecha = None
            try:
                raw_f = item.get("receivedDateTime")
                if raw_f:
                    fecha = datetime.fromisoformat(raw_f.replace("Z", "+00:00"))
            except Exception:
                fecha = None
            correos.append(
                CorreoEntrante(
                    message_id=item.get("internetMessageId") or msg_id,
                    remitente=remitente,
                    asunto=item.get("subject") or "",
                    fecha=fecha,
                    adjuntos=adjuntos,
                    uid=msg_id,
                )
            )
        return correos

    @staticmethod
    def marcar_leido(config: CorreoFacturaCompraConfig, uid: str) -> None:
        if not uid:
            return
        CorreoInboxOutlookAdapter._request(
            config,
            "patch",
            f"{_GRAPH}/messages/{uid}",
            headers={"Content-Type": "application/json"},
            json={"isRead": True},
            timeout=30,
        )
