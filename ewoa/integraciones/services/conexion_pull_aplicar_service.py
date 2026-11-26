"""
Aplica un registro mapeado usando los mismos servicios de entrada push.
"""

from __future__ import annotations

from typing import Any

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.registry.entidades import (
    ENTIDAD_DOCUMENTOS,
    ENTIDAD_PRODUCTOS,
    ENTIDAD_RECIBOS_CAJA,
    ENTIDAD_TERCEROS,
)
from ewoa.integraciones.services.integracion_entrada_producto_service import (
    IntegracionEntradaProductoService,
)
from ewoa.integraciones.services.integracion_entrada_recibo_service import (
    IntegracionEntradaReciboService,
)
from ewoa.integraciones.services.integracion_entrada_tercero_service import (
    IntegracionEntradaTerceroService,
)
from ewoa.integraciones.services.sistext_documento_service import (
    SistextDocumentoService,
)


class IntegracionConexionPullAplicarService:
    @classmethod
    def aplicar(  # pylint: disable=too-many-arguments
        cls,
        *,
        entidad: str,
        payload: dict[str, Any],
        empresa_id: int,
        db_alias: str,
        client_id: str,
        llave_idempotencia: str | None = None,
    ) -> int:
        cliente = cls._cliente_para_conexion(client_id, empresa_id=empresa_id)
        if llave_idempotencia:
            llave = llave_idempotencia[:128]
        else:
            ident = (
                payload.get("codigo")
                or payload.get("identificacion")
                or payload.get("id")
                or "x"
            )
            llave = f"pull-{ident}"[:128]
        if entidad == ENTIDAD_TERCEROS:
            out = IntegracionEntradaTerceroService.aplicar_mensaje(
                cliente=cliente,
                llave_idempotencia=llave,
                terceros=[payload],
            )
            return int(out["recurso_id"])
        if entidad == ENTIDAD_PRODUCTOS:
            out = IntegracionEntradaProductoService.aplicar_mensaje(
                cliente=cliente,
                llave_idempotencia=llave,
                productos=[payload],
            )
            return int(out["recurso_id"])
        if entidad == ENTIDAD_DOCUMENTOS:
            out = SistextDocumentoService.aplicar_mensaje(
                cliente=cliente,
                llave_idempotencia=llave,
                documentos=[payload],
            )
            return int(out["recurso_id"])
        if entidad == ENTIDAD_RECIBOS_CAJA:
            out = IntegracionEntradaReciboService.aplicar_mensaje(
                cliente=cliente,
                llave_idempotencia=llave,
                recibos=[payload],
            )
            return int(out["recurso_id"])
        raise IntegracionNegocioError(
            f"Pull aún no implementado para entidad {entidad}",
            code="INTEGRACION_PULL_ENTIDAD",
        )

    @staticmethod
    def _cliente_para_conexion(
        client_id: str,
        *,
        empresa_id: int,
    ) -> IntegracionCliente:
        if not client_id:
            raise IntegracionNegocioError(
                "La conexión no tiene credencial_client_id",
                code="INTEGRACION_PULL_CONFIG",
            )
        cliente = (
            IntegracionCliente.objects.using("default")
            .filter(client_id=client_id, empresa_id=empresa_id, activo=True)
            .first()
        )
        if cliente is None:
            raise IntegracionNegocioError(
                "Credencial de la conexión no encontrada en catálogo",
                code="INTEGRACION_PULL_CONFIG",
            )
        return cliente
