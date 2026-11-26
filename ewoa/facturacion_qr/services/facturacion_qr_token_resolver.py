"""
Resolución token público tienda virtual → tenant + config.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.facturacion_qr.constants import ModoPublicacionChoices
from ewoa.facturacion_qr.errors.errores_facturacion_qr import (
    FacturacionQrNotPublishedError,
    FacturacionQrValidationError,
)
from ewoa.facturacion_qr.models import FacturacionQrConfig, FacturacionQrPublicToken
from ewoa.facturacion_qr.models.facturacion_qr_public_token_index import (
    FacturacionQrPublicTokenIndex,
)
from ewoa.pos_qr.services.tenant_context import (
    bind_tenant_context_for_empresa,
    get_empresa_from_admin,
)


# pylint: disable=too-many-instance-attributes
@dataclass(frozen=True)
class FacturacionQrSessionContext:
    token: str
    empresa_id: int
    empresa: SuscriptorEmpresa
    bodega_id: int
    tipo_documento_id: Optional[int]
    vendedor_id: Optional[int]
    domiciliario_id: Optional[int]
    modo: str
    pedidos_habilitados: bool
    pago_habilitado: bool


class FacturacionQrTokenResolver:
    @classmethod
    def _load_config(cls) -> FacturacionQrConfig:
        config = FacturacionQrConfig.objects.first()
        if config is None:
            config = FacturacionQrConfig.objects.create(
                pk=1, modo=ModoPublicacionChoices.DESACTIVADO
            )
        return config

    @classmethod
    def resolve(
        cls,
        token: str,
        *,
        bind_tenant: bool = True,
        public: bool = False,
    ) -> FacturacionQrSessionContext:
        token = (token or "").strip()
        if not token:
            raise FacturacionQrNotPublishedError()

        index = (
            FacturacionQrPublicTokenIndex.objects.using("default")
            .filter(token=token, is_active=True)
            .first()
        )
        if not index:
            raise FacturacionQrNotPublishedError()

        empresa = get_empresa_from_admin(index.empresa_id)
        if not empresa:
            raise FacturacionQrNotPublishedError()

        if bind_tenant:
            bind_tenant_context_for_empresa(empresa)

        public_token = FacturacionQrPublicToken.objects.filter(
            token=token, is_active=True
        ).first()
        if not public_token:
            raise FacturacionQrNotPublishedError()

        config = cls._load_config()
        if config.modo == ModoPublicacionChoices.DESACTIVADO:
            raise FacturacionQrNotPublishedError()

        if not config.bodega_id:
            raise FacturacionQrValidationError(
                detail={
                    "message": "Tienda virtual sin bodega configurada",
                    "errors": [
                        {
                            "code": "FQR_004",
                            "message": "Falta bodega en configuración",
                            "field": "bodega",
                        }
                    ],
                }
            )

        pedidos = config.modo == ModoPublicacionChoices.TIENDA
        pago = pedidos
        tipo_id = config.tipo_documento_id if pedidos else None
        if pedidos and not tipo_id:
            raise FacturacionQrValidationError(
                detail={
                    "message": "Tienda virtual sin tipo de documento",
                    "errors": [
                        {
                            "code": "FQR_003",
                            "field": "tipo_documento",
                        }
                    ],
                }
            )

        return FacturacionQrSessionContext(
            token=token,
            empresa_id=empresa.id,
            empresa=empresa,
            bodega_id=int(config.bodega_id),
            tipo_documento_id=tipo_id,
            vendedor_id=config.vendedor_id,
            domiciliario_id=config.domiciliario_id,
            modo=config.modo,
            pedidos_habilitados=pedidos,
            pago_habilitado=pago,
        )
