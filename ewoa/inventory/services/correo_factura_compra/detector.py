"""Detección de correos que pueden contener facturas de compra."""

from __future__ import annotations

import mimetypes
import re
from typing import List, Optional, Tuple

from ewoa.common.models.tercero import Tercero
from ewoa.inventory.services.correo_factura_compra.types import (
    CorreoAdjunto,
    CorreoEntrante,
)

_EXTENSIONES_VALIDAS = {"pdf", "jpg", "jpeg", "png", "webp"}
_MIME_VALIDOS = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
}
_PALABRAS_ASUNTO = re.compile(
    r"\b(factura|invoice|fe\b|documento\s+soporte|cuenta\s+de\s+cobro)\b",
    re.IGNORECASE,
)
_PALABRAS_NOMBRE_ADJUNTO = re.compile(
    r"\b(factura|invoice|fe|documento\s+soporte|comprobante|cuenta|cobro|bill)\b",
    re.IGNORECASE,
)
_PALABRAS_EXCLUSION = re.compile(
    r"\b("
    r"desprendible|colilla|nomina|n[oó]mina|liquidaci[oó]n|"
    r"extracto|estado\s+de\s+cuenta|movimientos|"
    r"recibo\s+de\s+pago|comprobante\s+de\s+pago|"
    r"cesant[ií]as|pensiones?\s+obligatorias?|"
    r"service\s+desk|tiquete|"
    r"suscripci[oó]n|subscription|"
    r"suscripci[oó]n\s+confirmada|subscription\s+confirmed|"
    r"app\s+store|google\s+play|google\s+one|itunes|"
    r"recibo\s+de\s+la\s+tienda|recibo\s+digital|"
    r"confirmaci[oó]n\s+de\s+compra"
    r")\b",
    re.IGNORECASE,
)
_EMAIL_EN_REMITENTE = re.compile(r"<([^>]+@[^>]+)>|([^\s<>]+@[^\s<>]+)")

# Descartes que no aportan valor en auditoría (promos, notificaciones, etc.).
_MOTIVOS_DESCARTE_SIN_AUDITORIA: frozenset[str] = frozenset()


class CorreoFacturaDetector:
    @staticmethod
    def es_adjunto_valido(adjunto: CorreoAdjunto) -> bool:
        nombre = (adjunto.nombre or "").lower()
        ext = nombre.rsplit(".", 1)[-1] if "." in nombre else ""
        if ext in _EXTENSIONES_VALIDAS:
            return True
        ctype = (adjunto.content_type or "").split(";")[0].strip().lower()
        return ctype in _MIME_VALIDOS

    @classmethod
    def seleccionar_adjunto_factura(
        cls, correo: CorreoEntrante
    ) -> Optional[CorreoAdjunto]:
        validos = [a for a in correo.adjuntos if cls.es_adjunto_valido(a)]
        if not validos:
            return None
        pdfs = [a for a in validos if (a.nombre or "").lower().endswith(".pdf")]
        if pdfs:
            return pdfs[0]
        return validos[0]

    @staticmethod
    def extraer_email_remitente(remitente: str) -> str:
        texto = (remitente or "").strip()
        if not texto:
            return ""
        match = _EMAIL_EN_REMITENTE.search(texto)
        if not match:
            return ""
        return (match.group(1) or match.group(2) or "").strip().lower()

    @classmethod
    def remitente_es_proveedor_conocido(cls, remitente: str) -> bool:
        email = cls.extraer_email_remitente(remitente)
        if not email:
            return False
        return Tercero.objects.filter(
            es_proveedor=True,
            activo=True,
            emails_tercero__email__iexact=email,
        ).exists()

    @classmethod
    def _texto_tiene_exclusion(cls, texto: str) -> bool:
        return bool(_PALABRAS_EXCLUSION.search(texto or ""))

    @classmethod
    def correo_es_excluido(cls, correo: CorreoEntrante) -> Tuple[bool, str]:
        """True si el correo claramente no es factura de compra (nómina, extracto, etc.)."""
        asunto = correo.asunto or ""
        if cls._texto_tiene_exclusion(asunto):
            return True, "tipo_correo_excluido"

        for adjunto in correo.adjuntos:
            if cls._texto_tiene_exclusion(adjunto.nombre or ""):
                return True, "tipo_correo_excluido"

        return False, ""

    @classmethod
    def asunto_tiene_senal_factura(cls, asunto: str) -> bool:
        return bool(_PALABRAS_ASUNTO.search(asunto or ""))

    @classmethod
    def adjunto_parece_factura(
        cls, adjunto: CorreoAdjunto, *, asunto: str = "", remitente: str = ""
    ) -> bool:
        nombre = (adjunto.nombre or "").lower()
        if _PALABRAS_NOMBRE_ADJUNTO.search(nombre):
            return True
        if cls.asunto_tiene_senal_factura(asunto):
            return True
        if cls.remitente_es_proveedor_conocido(remitente):
            return True
        return False

    @classmethod
    def tiene_senal_factura(cls, correo: CorreoEntrante) -> bool:
        asunto = correo.asunto or ""
        if cls.asunto_tiene_senal_factura(asunto):
            return True
        if cls.remitente_es_proveedor_conocido(correo.remitente):
            return True
        for adjunto in correo.adjuntos:
            if cls.es_adjunto_valido(adjunto) and cls.adjunto_parece_factura(
                adjunto, asunto=asunto, remitente=correo.remitente
            ):
                return True
        return False

    @staticmethod
    def descarte_requiere_auditoria(motivo: str) -> bool:
        """True si el descarte debe quedar visible en la tabla de auditoría."""
        return (motivo or "").strip() not in _MOTIVOS_DESCARTE_SIN_AUDITORIA

    @classmethod
    def evaluar_correo(
        cls, correo: CorreoEntrante
    ) -> Tuple[bool, str, Optional[CorreoAdjunto]]:
        """
        Retorna (procesar, motivo_descarte, adjunto_elegido).
        """
        excluido, motivo_exclusion = cls.correo_es_excluido(correo)
        if excluido:
            return False, motivo_exclusion, None

        adjunto = cls.seleccionar_adjunto_factura(correo)
        if not adjunto:
            return False, "sin_adjunto_valido", None
        if not cls.tiene_senal_factura(correo):
            return False, "no_parece_factura", None
        return True, "", adjunto

    @staticmethod
    def inferir_content_type(nombre: str) -> str:
        ctype, _ = mimetypes.guess_type(nombre)
        return ctype or "application/octet-stream"
