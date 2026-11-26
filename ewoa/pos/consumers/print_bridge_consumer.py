"""
WebSocket PrintBridge — jobs hacia agente local.
"""

from __future__ import annotations

import json
import logging
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.utils.translation import gettext as _

from ewoa.pos.models.print_bridge import PrintBridgeAgente
from ewoa.pos.services.print_bridge_auth import decode_agent_access_token

logger = logging.getLogger(__name__)


class PrintBridgeAgentConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        query = parse_qs(self.scope.get("query_string", b"").decode())
        token_list = query.get("token") or []
        token = token_list[0] if token_list else ""
        if not token:
            await self.close()
            return
        try:
            self.agente = await self._load_agent(token)
        except Exception:
            logger.warning("PrintBridge WS: token inválido")
            await self.close()
            return

        self.group_name = self.agente.ws_group_name
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        await self._persist_agent_channel(self.channel_name)
        logger.info(
            "PrintBridge WS conectado agente=%s channel=%s",
            self.agente.agent_uuid,
            self.channel_name,
        )
        await self._repush_pending_after_connect(token)

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
        if hasattr(self, "agente"):
            await self._clear_agent_channel()

    async def receive(self, text_data=None, bytes_data=None):
        if text_data:
            try:
                msg = json.loads(text_data)
            except json.JSONDecodeError:
                return
            if msg.get("type") == "ping":
                await self.send(text_data=json.dumps({"type": "pong"}))

    async def print_bridge_job(self, event):
        """
        Handler group_send type print_bridge.job.
        """
        logger.info(
            "PrintBridge WS envía job_id=%s agente=%s",
            event.get("job_id"),
            getattr(self.agente, "agent_uuid", None),
        )
        await self.send(
            text_data=json.dumps(
                {
                    "type": "print_job",
                    "job_id": event.get("job_id"),
                    "title": event.get("title"),
                    "content_base64": event.get("content_base64"),
                    "local_printer_id": event.get("local_printer_id"),
                    "printer_bridge_id": event.get("printer_bridge_id"),
                }
            )
        )

    @database_sync_to_async
    def _load_agent(self, token: str) -> PrintBridgeAgente:
        payload = decode_agent_access_token(token)
        agente = PrintBridgeAgente.objects.filter(
            agent_uuid=payload["sub"],
            estado=PrintBridgeAgente.ESTADO_ACTIVO,
        ).first()
        if not agente:
            raise ValueError(_("agente no encontrado"))
        return agente

    @database_sync_to_async
    def _repush_pending_after_connect(self, token: str) -> None:
        from ewoa.pos.services.print_bridge_jobs import repush_pending_jobs_for_agent

        decode_agent_access_token(token)
        repush_pending_jobs_for_agent(self.agente)

    @database_sync_to_async
    def _persist_agent_channel(self, channel_name: str) -> None:
        PrintBridgeAgente.objects.filter(pk=self.agente.pk).update(
            channel_group=channel_name[:120]
        )

    @database_sync_to_async
    def _clear_agent_channel(self) -> None:
        PrintBridgeAgente.objects.filter(pk=self.agente.pk).update(channel_group="")
