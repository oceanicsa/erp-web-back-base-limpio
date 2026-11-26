"""Pixel de apertura y redirección de clics en correos de campaña."""

from __future__ import annotations

import re
import secrets
from typing import Optional
from urllib.parse import urlencode

from django.conf import settings
from django.utils import timezone

from ewoa.marketing.models.base import TipoEventoCampaniaChoices
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.services.evento_campania_service import registrar_evento

HREF_HTTP_PATTERN = re.compile(
    r"""href=(["'])(https?://[^"']+|www\.[^"']+)\1""",
    re.IGNORECASE,
)


def _normalizar_url_href(url: str) -> str:
    if url.lower().startswith("www."):
        return f"https://{url}"
    return url


def generar_token_seguimiento() -> str:
    return secrets.token_urlsafe(32)


def _base_publica() -> str:
    return (getattr(settings, "ERP_PUBLIC_API_URL", "") or "").strip().rstrip("/")


def url_pixel_apertura(token: str, *, empresa_id: int | None = None) -> str:
    base = _base_publica()
    if not base:
        return ""
    params = {}
    if empresa_id:
        params["empresa"] = str(empresa_id)
    query = f"?{urlencode(params)}" if params else ""
    return f"{base}/api/marketing/public/o/{token}/{query if query else ''}"


def url_redireccion_clic(
    token: str, destino: str, *, empresa_id: int | None = None
) -> str:
    base = _base_publica()
    if not base:
        return destino
    params = {"url": destino}
    if empresa_id:
        params["empresa"] = str(empresa_id)
    return f"{base}/api/marketing/public/r/{token}/?{urlencode(params)}"


def inyectar_seguimiento_html(
    html: str,
    envio: EnvioMarketing,
    *,
    empresa_id: int | None = None,
) -> str:
    """Agrega pixel de apertura y envuelve enlaces http(s) para contar clics."""
    if not envio.token_seguimiento:
        envio.token_seguimiento = generar_token_seguimiento()
        envio.save(update_fields=["token_seguimiento", "updated_at"])

    pixel = url_pixel_apertura(envio.token_seguimiento, empresa_id=empresa_id)
    if pixel:
        html = (
            html
            + f'<img src="{pixel}" width="1" height="1" alt="" style="display:none;" />'
        )

    token = envio.token_seguimiento

    def _reemplazar_href(match):
        comilla = match.group(1)
        url = _normalizar_url_href(match.group(2))
        if url.startswith("mailto:") or url.startswith("#"):
            return match.group(0)
        tracked = url_redireccion_clic(token, url, empresa_id=empresa_id)
        return f"href={comilla}{tracked}{comilla}"

    return HREF_HTTP_PATTERN.sub(_reemplazar_href, html)


def registrar_apertura(token: str) -> Optional[EnvioMarketing]:
    envio = EnvioMarketing.objects.filter(token_seguimiento=token).first()
    if not envio:
        return None
    ahora = timezone.now()
    if not envio.abierto_en:
        envio.abierto_en = ahora
    envio.abierto_veces = (envio.abierto_veces or 0) + 1
    envio.save(update_fields=["abierto_en", "abierto_veces", "updated_at"])
    registrar_evento(
        TipoEventoCampaniaChoices.APERTURA,
        tercero_id=envio.tercero_id,
        regla=envio.regla,
        envio=envio,
        detalle={"veces": envio.abierto_veces},
    )
    return envio


def registrar_clic(token: str, destino: str) -> Optional[EnvioMarketing]:
    envio = EnvioMarketing.objects.filter(token_seguimiento=token).first()
    if not envio:
        return None
    ahora = timezone.now()
    if not envio.clic_en:
        envio.clic_en = ahora
    envio.clic_veces = (envio.clic_veces or 0) + 1
    envio.save(update_fields=["clic_en", "clic_veces", "updated_at"])
    registrar_evento(
        TipoEventoCampaniaChoices.CLIC,
        tercero_id=envio.tercero_id,
        regla=envio.regla,
        envio=envio,
        detalle={"destino": destino, "veces": envio.clic_veces},
    )
    return envio


def registrar_entrega_ses(message_id: str) -> None:
    envio = EnvioMarketing.objects.filter(message_id=message_id).first()
    if not envio or envio.entregado_en:
        return
    envio.entregado_en = timezone.now()
    envio.save(update_fields=["entregado_en", "updated_at"])
    registrar_evento(
        TipoEventoCampaniaChoices.ENTREGA,
        tercero_id=envio.tercero_id,
        regla=envio.regla,
        envio=envio,
        detalle={"message_id": message_id},
    )
