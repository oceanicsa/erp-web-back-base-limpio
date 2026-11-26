"""
Entrega de webhooks salientes con protección SSRF básica.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import socket
import uuid
from datetime import timedelta
from urllib.parse import urlparse

import requests
from django.utils import timezone

from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.models.evento import EstadoEntregaIntegracion, IntegracionEvento
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.secret_util import firma_webhook, leer_secret
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.pos_qr.services.tenant_context import get_empresa_from_admin

logger = logging.getLogger(__name__)
LOG_PREFIX = "[INTEGRACION_WEBHOOK]"


class IntegracionWebhookEntregaService:
    @classmethod
    def entregar_por_id(cls, tenant_id: int, evento_id: str) -> None:
        empresa = get_empresa_from_admin(tenant_id)
        if empresa is None:
            return
        alias_bd_empresa(tenant_id)
        try:
            eid = uuid.UUID(str(evento_id))
        except ValueError:
            return
        evento = IntegracionEvento.objects.filter(id=eid).first()
        if evento is None:
            return
        if evento.estado_entrega == EstadoEntregaIntegracion.ENVIADO:
            return
        cls._entregar(evento)

    @classmethod
    def _entregar(cls, evento: IntegracionEvento) -> None:
        mensaje = evento.mensaje
        cliente = (
            IntegracionCliente.objects.using("default")
            .filter(client_id=mensaje.cliente_id, activo=True)
            .first()
        )
        if cliente is None or not cliente.webhook_url:
            return
        if not cls._url_segura(cliente.webhook_url):
            evento.ultimo_error = "URL de webhook no permitida (SSRF)"
            evento.estado_entrega = EstadoEntregaIntegracion.FALLIDO
            evento.save(update_fields=["ultimo_error", "estado_entrega"])
            return

        body = json.dumps(evento.cuerpo, separators=(",", ":"), ensure_ascii=False)
        timestamp = str(int(timezone.now().timestamp()))
        if cliente.webhook_secret_cifrado:
            wh_secret = leer_secret(cliente.webhook_secret_cifrado)
        else:
            wh_secret = IntegracionClienteService.obtener_secret(cliente)
        firma = firma_webhook(wh_secret, timestamp, body.encode("utf-8"))
        headers = {
            "Content-Type": "application/json",
            "X-Timestamp": timestamp,
            "X-Firma": firma,
        }
        try:
            resp = requests.post(
                cliente.webhook_url,
                data=body.encode("utf-8"),
                headers=headers,
                timeout=30,
                allow_redirects=False,
            )
            if 200 <= resp.status_code < 300:
                evento.estado_entrega = EstadoEntregaIntegracion.ENVIADO
                evento.entregado_en = timezone.now()
                evento.ultimo_error = ""
            else:
                cls._fallo_entrega(
                    evento,
                    f"HTTP {resp.status_code}: {resp.text[:500]}",
                )
        except requests.RequestException as exc:
            cls._fallo_entrega(evento, str(exc))
        evento.save()

    @classmethod
    def _fallo_entrega(cls, evento: IntegracionEvento, error: str) -> None:
        evento.intentos += 1
        evento.ultimo_error = error[:4000]
        if evento.intentos >= 5:
            evento.estado_entrega = EstadoEntregaIntegracion.FALLIDO
        else:
            evento.estado_entrega = EstadoEntregaIntegracion.PENDIENTE
            evento.proximo_intento = timezone.now() + timedelta(minutes=5)

    @staticmethod
    def _url_segura(url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme != "https":
            return False
        host = parsed.hostname or ""
        if not host:
            return False
        if host in ("localhost", "127.0.0.1", "169.254.169.254"):
            return False
        try:
            for info in socket.getaddrinfo(host, None):
                ip = ipaddress.ip_address(info[4][0])
                if ip.is_private or ip.is_loopback or ip.is_link_local:
                    return False
        except socket.gaierror:
            return False
        return True
