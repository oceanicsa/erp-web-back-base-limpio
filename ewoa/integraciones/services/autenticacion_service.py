"""
Autenticación API pública (firma cliente) y compatibilidad Sistext (X-OC-*).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.plan_admin_service import (
    ESTADO_RENOVACION_INACTIVO,
    get_plan_suscripcion_from_admin,
)
from ewoa.integraciones.constants import FIRMA_VENTANA_SEGUNDOS
from ewoa.integraciones.errors.errores_integracion import (
    IntegracionAuthError,
    IntegracionRenovacionError,
)
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.integracion_permisos_service import (
    error_scope_credencial_faltante,
)
from ewoa.integraciones.services.secret_util import verificar_firma_request


@dataclass(frozen=True)
class ContextoIntegracionAuth:
    cliente: IntegracionCliente
    empresa: SuscriptorEmpresa


class IntegracionAutenticacionService:
    @classmethod
    def autenticar_firma_cliente(
        cls,
        request,
        *,
        body_bytes: bytes,
        ruta_firma: str,
        scope_requerido: str,
    ) -> ContextoIntegracionAuth:
        client_id = (request.headers.get("X-Client-Id") or "").strip()
        timestamp = (request.headers.get("X-Timestamp") or "").strip()
        firma = (request.headers.get("X-Firma") or "").strip()
        if not client_id or not timestamp or not firma:
            raise IntegracionAuthError("Faltan X-Client-Id, X-Timestamp o X-Firma")

        cls._validar_timestamp(timestamp)
        cliente = (
            IntegracionCliente.objects.using("default")
            .filter(client_id=client_id, activo=True)
            .first()
        )
        if cliente is None:
            raise IntegracionAuthError("Credencial inválida o inactiva")

        secret = IntegracionClienteService.obtener_secret(cliente)
        if not verificar_firma_request(
            secret, timestamp, body_bytes, ruta_firma, firma
        ):
            raise IntegracionAuthError("Firma inválida")

        if not cliente.tiene_scope(scope_requerido):
            raise error_scope_credencial_faltante(cliente, scope_requerido)

        empresa = cls._cargar_empresa(cliente.empresa_id)
        cls._validar_renovacion_empresa(empresa.id)
        return ContextoIntegracionAuth(cliente=cliente, empresa=empresa)

    @classmethod
    def autenticar_sistext(  # pylint: disable=too-many-arguments
        cls,
        request,
        *,
        body_bytes: bytes,
        ruta_firma: str,
        scope_requerido: str,
        usar_firma2: bool = False,
    ) -> ContextoIntegracionAuth:
        nit = (request.headers.get("X-OC-Empresa") or "").strip()
        if not nit:
            raise IntegracionAuthError("Header X-OC-Empresa es requerido")

        timestamp = (request.headers.get("X-Timestamp") or "").strip()
        if not timestamp:
            raise IntegracionAuthError("Header X-Timestamp es requerido")
        cls._validar_timestamp(timestamp)

        if usar_firma2:
            firma = (
                request.headers.get("X-OC-Firma2")
                or request.headers.get("X-Firma")
                or ""
            ).strip()
            body_sign = b""
        else:
            firma = (
                request.headers.get("X-OC-Firma")
                or request.headers.get("X-Firma")
                or ""
            ).strip()
            body_sign = body_bytes

        if not firma:
            raise IntegracionAuthError("Firma requerida")

        empresa = (
            SuscriptorEmpresa.objects.using("default")
            .filter(nit__iexact=nit, activo=True)
            .first()
        )
        if empresa is None:
            raise IntegracionAuthError("Empresa no encontrada")

        clientes = list(
            IntegracionCliente.objects.using("default").filter(
                empresa_id=empresa.id,
                activo=True,
                compat_sistext_headers=True,
            )
        )
        cliente_ok: IntegracionCliente | None = None
        for cliente in clientes:
            secret = IntegracionClienteService.obtener_secret(cliente)
            if verificar_firma_request(
                secret,
                timestamp,
                body_sign,
                ruta_firma,
                firma,
            ):
                cliente_ok = cliente
                break
        if cliente_ok is None:
            raise IntegracionAuthError("Firma inválida")

        if not cliente_ok.tiene_scope(scope_requerido):
            raise error_scope_credencial_faltante(cliente_ok, scope_requerido)

        cls._validar_renovacion_empresa(empresa.id)
        return ContextoIntegracionAuth(cliente=cliente_ok, empresa=empresa)

    @staticmethod
    def _validar_timestamp(timestamp: str) -> None:
        try:
            ts = int(timestamp)
        except ValueError as exc:
            raise IntegracionAuthError("X-Timestamp inválido") from exc
        ahora = int(time.time())
        if abs(ahora - ts) > FIRMA_VENTANA_SEGUNDOS:
            raise IntegracionAuthError("Sello de tiempo fuera de ventana")

    @staticmethod
    def _validar_renovacion_empresa(empresa_id: int) -> None:
        data = get_plan_suscripcion_from_admin(empresa_id)
        plan = (data or {}).get("plan_suscripcion") or {}
        if plan.get("estado") == ESTADO_RENOVACION_INACTIVO:
            raise IntegracionRenovacionError()

    @staticmethod
    def _cargar_empresa(empresa_id: int) -> SuscriptorEmpresa:
        empresa = (
            SuscriptorEmpresa.objects.using("default")
            .filter(pk=empresa_id, activo=True)
            .first()
        )
        if empresa is None:
            raise IntegracionAuthError("Empresa no encontrada")
        return empresa
