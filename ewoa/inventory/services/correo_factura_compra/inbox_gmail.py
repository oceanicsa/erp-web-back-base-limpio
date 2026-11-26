"""Adaptador Gmail API (OAuth)."""

from __future__ import annotations

import base64
import logging
from datetime import datetime
from datetime import timezone as dt_timezone
from email.utils import parsedate_to_datetime
from typing import List

import requests
from django.conf import settings
from django.utils.translation import gettext as _
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from ewoa.inventory.models.correo_factura_compra import CorreoFacturaCompraConfig
from ewoa.inventory.services.correo_factura_compra.detector import CorreoFacturaDetector
from ewoa.inventory.services.correo_factura_compra.types import (
    CorreoAdjunto,
    CorreoEntrante,
)

logger = logging.getLogger(__name__)

_GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
_MAX_ADJUNTO_BYTES = 15 * 1024 * 1024
_GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"


class CorreoInboxGmailAdapter:
    @staticmethod
    def _credentials(config: CorreoFacturaCompraConfig) -> Credentials:
        refresh = config.get_secreto()
        if not refresh:
            raise ValueError(_("Refresh token Gmail no configurado."))
        creds = Credentials(
            token=config.get_access_token() or None,
            refresh_token=refresh,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=getattr(settings, "GMAIL_OAUTH_CLIENT_ID", ""),
            client_secret=getattr(settings, "GMAIL_OAUTH_CLIENT_SECRET", ""),
            scopes=_GMAIL_SCOPES,
        )
        if creds.refresh_token and (not creds.token or creds.expired):
            creds.refresh(Request())
            config.set_access_token(creds.token or "")
            config.save(update_fields=["oauth_access_token_cifrado"])
        return creds

    @staticmethod
    def probar_conexion(config: CorreoFacturaCompraConfig) -> None:
        creds = CorreoInboxGmailAdapter._credentials(config)
        headers = {"Authorization": f"Bearer {creds.token}"}
        resp = requests.get(f"{_GMAIL_API}/profile", headers=headers, timeout=30)
        resp.raise_for_status()

    @staticmethod
    def listar_nuevos(config: CorreoFacturaCompraConfig) -> List[CorreoEntrante]:
        creds = CorreoInboxGmailAdapter._credentials(config)
        headers = {"Authorization": f"Bearer {creds.token}"}
        params = {"q": "is:unread has:attachment", "maxResults": 25}
        resp = requests.get(
            f"{_GMAIL_API}/messages", headers=headers, params=params, timeout=60
        )
        resp.raise_for_status()
        data = resp.json()
        ids = [m["id"] for m in data.get("messages", [])]
        return [
            c
            for mid in ids
            if (c := CorreoInboxGmailAdapter._fetch_message(headers, mid))
        ]

    @staticmethod
    def marcar_leido(config: CorreoFacturaCompraConfig, uid: str) -> None:
        if not uid:
            return
        creds = CorreoInboxGmailAdapter._credentials(config)
        headers = {
            "Authorization": f"Bearer {creds.token}",
            "Content-Type": "application/json",
        }
        requests.post(
            f"{_GMAIL_API}/messages/{uid}/modify",
            headers=headers,
            json={"removeLabelIds": ["UNREAD"]},
            timeout=30,
        ).raise_for_status()

    @staticmethod
    def _fetch_message(headers: dict, message_id: str) -> CorreoEntrante | None:
        resp = requests.get(
            f"{_GMAIL_API}/messages/{message_id}",
            headers=headers,
            params={"format": "full"},
            timeout=60,
        )
        if resp.status_code != 200:
            return None
        payload = resp.json()
        hdrs = {
            h["name"]: h["value"] for h in payload.get("payload", {}).get("headers", [])
        }
        remitente = hdrs.get("From", "")
        asunto = hdrs.get("Subject", "")
        mid = hdrs.get("Message-ID") or message_id
        fecha = None
        try:
            if hdrs.get("Date"):
                fecha = parsedate_to_datetime(hdrs["Date"])
                if fecha.tzinfo is None:
                    fecha = fecha.replace(tzinfo=dt_timezone.utc)
        except Exception:
            fecha = None

        adjuntos: List[CorreoAdjunto] = []
        CorreoInboxGmailAdapter._extraer_partes(
            payload.get("payload", {}), headers, adjuntos, message_id
        )
        return CorreoEntrante(
            message_id=mid,
            remitente=remitente,
            asunto=asunto,
            fecha=fecha,
            adjuntos=adjuntos,
            uid=message_id,
        )

    @staticmethod
    def _extraer_partes(
        part: dict, headers: dict, out: List[CorreoAdjunto], uid: str
    ) -> None:
        filename = part.get("filename") or ""
        body = part.get("body", {})
        if filename and body.get("attachmentId"):
            att_id = body["attachmentId"]
            att_resp = requests.get(
                f"{_GMAIL_API}/messages/{uid}/attachments/{att_id}",
                headers=headers,
                timeout=60,
            )
            if att_resp.status_code == 200:
                raw = base64.urlsafe_b64decode(att_resp.json().get("data", "") + "==")
                if len(raw) > _MAX_ADJUNTO_BYTES:
                    logger.warning(
                        "Adjunto Gmail %s omitido por tamaño (%s bytes)",
                        filename,
                        len(raw),
                    )
                else:
                    ctype = part.get(
                        "mimeType"
                    ) or CorreoFacturaDetector.inferir_content_type(filename)
                    out.append(
                        CorreoAdjunto(
                            nombre=filename,
                            contenido=raw,
                            content_type=ctype,
                            uid=uid,
                        )
                    )
        for sub in part.get("parts") or []:
            CorreoInboxGmailAdapter._extraer_partes(sub, headers, out, uid)
