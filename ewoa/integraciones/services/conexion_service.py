"""
Alta de ``IntegracionConexion`` en tenant al crear credencial.
"""

from __future__ import annotations

from ewoa.integraciones.models.conexion import (
    IntegracionConexion,
    MetodoIntegracionConexion,
    ModoIntegracionConexion,
)
from ewoa.integraciones.registry.entidades import ENTIDAD_DOCUMENTOS
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa


class IntegracionConexionService:
    @classmethod
    def crear_entrada_push_documentos(
        cls,
        *,
        empresa_id: int,
        nombre: str,
        credencial_client_id: str,
    ) -> IntegracionConexion:
        db_alias = alias_bd_empresa(empresa_id)
        return IntegracionConexion.objects.using(db_alias).create(
            modo=ModoIntegracionConexion.ENTRADA,
            entidad=ENTIDAD_DOCUMENTOS,
            metodo=MetodoIntegracionConexion.PUSH,
            nombre=nombre,
            credencial_client_id=credencial_client_id,
            esquema_version="documentos.v1",
        )
