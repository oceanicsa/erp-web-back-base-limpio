"""
Resolución de token QR público → contexto de tenant (empresa + mesa + bodega).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.pos.models.bodega_secciones import PosBodegaConfiguracion, PosSeccionMesa

CONFIG_POS_TIPO_DOCUMENTO = "pos_tipo_documento"
from ewoa.pos_qr.errors.errores_qr_table_token import QrTableTokenNotFoundError
from ewoa.pos_qr.models import QrTableToken, QrTableTokenIndex
from ewoa.pos_qr.services.qr_settings import assert_qr_orders_enabled
from ewoa.pos_qr.services.tenant_context import (
    bind_tenant_context_for_empresa,
    get_empresa_from_admin,
)


@dataclass(frozen=True)
class QrSessionContext:
    token: str
    empresa_id: int
    empresa: SuscriptorEmpresa
    mesa_id: int
    mesa: PosSeccionMesa
    bodega_id: int
    tipo_documento_id: Optional[int]
    vendedor_id: Optional[int]


class QrTokenResolver:
    """Resuelve un token público y activa el contexto multi-tenant del request."""

    @staticmethod
    def _resolve_tipo_documento_y_vendedor(
        bodega_id: int,
    ) -> tuple[Optional[int], Optional[int]]:
        """
        Misma fuente que POS Touch: primero configuración por bodega, luego
        ConfiguracionGeneral ``pos_tipo_documento``.
        """
        cfg = (
            PosBodegaConfiguracion.objects.filter(bodega_id=bodega_id)
            .only("tipo_de_documento_id", "vendedor_id")
            .first()
        )
        tipo_id = cfg.tipo_de_documento_id if cfg else None
        vendedor_id = cfg.vendedor_id if cfg else None

        if not tipo_id:
            general_tipo = ConfiguracionGeneral.get_int(
                CONFIG_POS_TIPO_DOCUMENTO, default=None
            )
            if general_tipo:
                tipo_id = int(general_tipo)

        return tipo_id, vendedor_id

    @classmethod
    def resolve(
        cls,
        token: str,
        *,
        bind_tenant: bool = True,
        public: bool = False,
    ) -> QrSessionContext:
        token = (token or "").strip()
        if not token:
            raise QrTableTokenNotFoundError(public=public)

        index = (
            QrTableTokenIndex.objects.using("default")
            .filter(token=token, is_active=True)
            .first()
        )
        if not index:
            raise QrTableTokenNotFoundError(public=public)

        empresa = get_empresa_from_admin(index.empresa_id)
        if not empresa:
            raise QrTableTokenNotFoundError(public=public)

        if bind_tenant:
            bind_tenant_context_for_empresa(empresa)

        assert_qr_orders_enabled(public=public)

        qr_token = (
            QrTableToken.objects.filter(
                token=token,
                mesa_id=index.mesa_id,
                is_active=True,
            )
            .select_related(
                "mesa",
                "mesa__seccion_bodega",
                "mesa__seccion_bodega__bodega",
            )
            .first()
        )
        if not qr_token or not qr_token.mesa.activo:
            raise QrTableTokenNotFoundError(public=public)

        mesa = qr_token.mesa
        bodega = mesa.seccion_bodega.bodega if mesa.seccion_bodega_id else None
        if not bodega or not bodega.activo:
            raise QrTableTokenNotFoundError(public=public)

        tipo_documento_id, vendedor_id = cls._resolve_tipo_documento_y_vendedor(
            bodega.id
        )

        return QrSessionContext(
            token=token,
            empresa_id=empresa.id,
            empresa=empresa,
            mesa_id=mesa.id,
            mesa=mesa,
            bodega_id=bodega.id,
            tipo_documento_id=tipo_documento_id,
            vendedor_id=vendedor_id,
        )
