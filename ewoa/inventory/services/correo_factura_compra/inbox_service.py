"""Orquestador de lectura de inbox según tipo de conexión."""

from __future__ import annotations

from typing import List

from ewoa.inventory.models.correo_factura_compra import (
    CorreoFacturaCompraConfig,
    TipoConexionCorreoChoices,
)
from ewoa.inventory.services.correo_factura_compra.inbox_gmail import (
    CorreoInboxGmailAdapter,
)
from ewoa.inventory.services.correo_factura_compra.inbox_imap import (
    CorreoInboxImapAdapter,
)
from ewoa.inventory.services.correo_factura_compra.inbox_outlook import (
    CorreoInboxOutlookAdapter,
)
from ewoa.inventory.services.correo_factura_compra.types import CorreoEntrante


class CorreoInboxService:
    @staticmethod
    def probar_conexion(config: CorreoFacturaCompraConfig) -> None:
        adapter = CorreoInboxService._adapter(config.tipo_conexion)
        adapter.probar_conexion(config)

    @staticmethod
    def listar_nuevos(config: CorreoFacturaCompraConfig) -> List[CorreoEntrante]:
        adapter = CorreoInboxService._adapter(config.tipo_conexion)
        return adapter.listar_nuevos(config)

    @staticmethod
    def marcar_leido(config: CorreoFacturaCompraConfig, uid: str) -> None:
        adapter = CorreoInboxService._adapter(config.tipo_conexion)
        adapter.marcar_leido(config, uid)

    @staticmethod
    def _adapter(tipo_conexion: str):
        if tipo_conexion == TipoConexionCorreoChoices.GMAIL_OAUTH:
            return CorreoInboxGmailAdapter
        if tipo_conexion == TipoConexionCorreoChoices.OUTLOOK_OAUTH:
            return CorreoInboxOutlookAdapter
        return CorreoInboxImapAdapter
