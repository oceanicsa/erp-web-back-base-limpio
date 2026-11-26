"""
Alta y rotación de credenciales de integración.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.db.utils import OperationalError, ProgrammingError

from ewoa.integraciones.constants import SCOPE_DEFECTO_CREDENCIAL
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.services.conexion_service import IntegracionConexionService
from ewoa.integraciones.services.scope_validacion_service import validar_scopes_string
from ewoa.integraciones.services.secret_util import (
    generar_client_id,
    generar_client_secret,
    guardar_secret_cifrado,
    leer_secret,
)


class IntegracionClienteService:
    @classmethod
    @transaction.atomic(using="default")
    def crear(  # pylint: disable=too-many-arguments
        cls,
        *,
        empresa_id: int,
        nombre: str,
        scopes: str,
        compat_sistext_headers: bool = False,
        usuario_integracion_id: int | None = None,
    ) -> dict[str, Any]:
        if not empresa_id:
            raise ValueError("empresa_id es requerido")
        scopes_norm = validar_scopes_string(scopes or SCOPE_DEFECTO_CREDENCIAL)
        client_id = generar_client_id()
        secret = generar_client_secret()
        conexion_id = None
        try:
            conexion = IntegracionConexionService.crear_entrada_push_documentos(
                empresa_id=empresa_id,
                nombre=nombre.strip(),
                credencial_client_id=client_id,
            )
            conexion_id = conexion.id
        except (ProgrammingError, OperationalError):
            conexion_id = None

        cliente = IntegracionCliente.objects.using("default").create(
            client_id=client_id,
            nombre=nombre.strip(),
            empresa_id=empresa_id,
            secret_encrypted=guardar_secret_cifrado(secret),
            scopes=scopes_norm,
            compat_sistext_headers=compat_sistext_headers,
            usuario_integracion_id=usuario_integracion_id,
            conexion_id=conexion_id,
        )
        return {
            "cliente": cliente,
            "client_secret": secret,
            "conexion_id": str(conexion_id) if conexion_id else None,
        }

    @classmethod
    def obtener_secret(cls, cliente: IntegracionCliente) -> str:
        return leer_secret(cliente.secret_encrypted)

    @classmethod
    def rotar_secret(cls, cliente: IntegracionCliente) -> str:
        secret = generar_client_secret()
        cliente.secret_encrypted = guardar_secret_cifrado(secret)
        cliente.save(update_fields=["secret_encrypted", "updated_at"])
        return secret
