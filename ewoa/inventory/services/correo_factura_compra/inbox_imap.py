"""Adaptador IMAP para lectura de buzón."""

from __future__ import annotations
from django.utils.translation import gettext as _

import email
import imaplib
import logging
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from email.header import decode_header
from email.utils import parsedate_to_datetime
from typing import List

from ewoa.inventory.models.correo_factura_compra import CorreoFacturaCompraConfig
from ewoa.inventory.services.correo_factura_compra.detector import CorreoFacturaDetector
from ewoa.inventory.services.correo_factura_compra.types import (
    CorreoAdjunto,
    CorreoEntrante,
)

logger = logging.getLogger(__name__)

_MAX_ADJUNTO_BYTES = 15 * 1024 * 1024


def _decodificar_header(valor: str | bytes | None) -> str:
    if not valor:
        return ""
    if isinstance(valor, bytes):
        valor = valor.decode("utf-8", errors="replace")
    partes = decode_header(valor)
    texto = []
    for frag, charset in partes:
        if isinstance(frag, bytes):
            texto.append(frag.decode(charset or "utf-8", errors="replace"))
        else:
            texto.append(str(frag))
    return "".join(texto).strip()


class CorreoInboxImapAdapter:
    _MAX_CORREOS_POR_EJECUCION = 50
    _DIAS_BUSQUEDA_RECIENTE = 14

    @staticmethod
    def _es_gmail(config: CorreoFacturaCompraConfig) -> bool:
        host = (config.imap_host or "imap.gmail.com").lower()
        email_dominio = (config.email or "").split("@")[-1].lower()
        return "gmail" in host or email_dominio in {"gmail.com", "googlemail.com"}

    @staticmethod
    def _uids_desde_busqueda(
        client: imaplib.IMAP4, criterio: str, *terminos: str
    ) -> list[str]:
        status, data = client.uid("search", None, criterio, *terminos)
        if status != "OK" or not data or not data[0]:
            return []
        return [
            uid.decode() if isinstance(uid, bytes) else str(uid)
            for uid in data[0].split()
        ]

    @classmethod
    def _obtener_uids_candidatos(
        cls, client: imaplib.IMAP4, config: CorreoFacturaCompraConfig
    ) -> list[str]:
        """Prioriza no leídos; completa con recientes solo si hay cupo."""
        uids: list[str] = []
        vistos: set[str] = set()

        for uid in cls._uids_desde_busqueda(client, "UNSEEN"):
            if uid not in vistos:
                vistos.add(uid)
                uids.append(uid)
            if len(uids) >= cls._MAX_CORREOS_POR_EJECUCION:
                return uids

        restantes = cls._MAX_CORREOS_POR_EJECUCION - len(uids)
        if restantes <= 0:
            return uids

        if cls._es_gmail(config):
            dias = cls._DIAS_BUSQUEDA_RECIENTE
            for uid in cls._uids_desde_busqueda(
                client,
                "X-GM-RAW",
                f'"has:attachment newer_than:{dias}d"',
            ):
                if uid in vistos:
                    continue
                vistos.add(uid)
                uids.append(uid)
                if len(uids) >= cls._MAX_CORREOS_POR_EJECUCION:
                    break
        else:
            desde = (
                datetime.now(tz=dt_timezone.utc)
                - timedelta(days=cls._DIAS_BUSQUEDA_RECIENTE)
            ).strftime("%d-%b-%Y")
            for uid in cls._uids_desde_busqueda(client, "SINCE", desde):
                if uid in vistos:
                    continue
                vistos.add(uid)
                uids.append(uid)
                if len(uids) >= cls._MAX_CORREOS_POR_EJECUCION:
                    break

        return uids

    @staticmethod
    def probar_conexion(config: CorreoFacturaCompraConfig) -> None:
        client = CorreoInboxImapAdapter._conectar(config)
        try:
            client.select("INBOX")
        finally:
            try:
                client.logout()
            except Exception:
                pass

    @staticmethod
    def listar_nuevos(config: CorreoFacturaCompraConfig) -> List[CorreoEntrante]:
        client = CorreoInboxImapAdapter._conectar(config)
        correos: List[CorreoEntrante] = []
        try:
            client.select("INBOX")
            uids = CorreoInboxImapAdapter._obtener_uids_candidatos(client, config)
            if not uids:
                return []
            for uid_str in uids:
                parsed = CorreoInboxImapAdapter._fetch_uid(client, uid_str)
                if parsed and parsed.adjuntos:
                    correos.append(parsed)
            config.ultimo_uid_procesado = uids[-1]
        finally:
            try:
                client.logout()
            except Exception:
                pass
        return correos

    @staticmethod
    def marcar_leido(config: CorreoFacturaCompraConfig, uid: str) -> None:
        if not uid:
            return
        client = CorreoInboxImapAdapter._conectar(config)
        try:
            client.select("INBOX")
            client.uid("store", uid, "+FLAGS", "\\Seen")
        finally:
            try:
                client.logout()
            except Exception:
                pass

    @staticmethod
    def _conectar(config: CorreoFacturaCompraConfig) -> imaplib.IMAP4:
        host = config.imap_host or "imap.gmail.com"
        port = config.imap_port or 993
        password = config.get_secreto()
        if not config.email or not password:
            raise ValueError(_("Correo o contraseña IMAP no configurados."))
        if not config.imap_use_ssl:
            raise ValueError(_("La conexión IMAP debe usar SSL/TLS."))
        client = imaplib.IMAP4_SSL(host, port)
        client.login(config.email, password)
        return client

    @staticmethod
    def _fetch_uid(client: imaplib.IMAP4, uid: str) -> CorreoEntrante | None:
        status, msg_data = client.uid("fetch", uid, "(RFC822)")
        if status != "OK" or not msg_data:
            return None
        raw = msg_data[0][1]
        msg = email.message_from_bytes(raw)
        message_id = _decodificar_header(msg.get("Message-ID")) or f"imap-uid:{uid}"
        remitente = _decodificar_header(msg.get("From"))
        asunto = _decodificar_header(msg.get("Subject"))
        fecha = None
        try:
            fecha_raw = msg.get("Date")
            if fecha_raw:
                fecha = parsedate_to_datetime(fecha_raw)
                if fecha.tzinfo is None:
                    fecha = fecha.replace(tzinfo=dt_timezone.utc)
        except Exception:
            fecha = None

        adjuntos: List[CorreoAdjunto] = []
        for part in msg.walk():
            disp = str(part.get("Content-Disposition") or "")
            if "attachment" not in disp.lower() and not part.get_filename():
                continue
            nombre = _decodificar_header(part.get_filename()) or "adjunto"
            payload = part.get_payload(decode=True) or b""
            if len(payload) > _MAX_ADJUNTO_BYTES:
                logger.warning(
                    "Adjunto %s omitido por tamaño (%s bytes) uid=%s",
                    nombre,
                    len(payload),
                    uid,
                )
                continue
            ctype = (
                part.get_content_type()
                or CorreoFacturaDetector.inferir_content_type(nombre)
            )
            adjuntos.append(
                CorreoAdjunto(
                    nombre=nombre,
                    contenido=payload,
                    content_type=ctype,
                    uid=uid,
                )
            )

        return CorreoEntrante(
            message_id=message_id,
            remitente=remitente,
            asunto=asunto,
            fecha=fecha,
            adjuntos=adjuntos,
            uid=uid,
        )
