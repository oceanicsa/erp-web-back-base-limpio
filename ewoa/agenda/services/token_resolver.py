from __future__ import annotations

from dataclasses import dataclass

from ewoa.agenda.errors.errores_agenda import AgendaTokenInvalidoError
from ewoa.agenda.models import AgendaConfig, AgendaPublicTokenIndex
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.pos_qr.services.tenant_context import (
    bind_tenant_context_for_empresa,
    get_empresa_from_admin,
)


@dataclass(frozen=True)
class AgendaSessionContext:
    token: str
    empresa_id: int
    empresa: SuscriptorEmpresa


class AgendaTokenResolver:
    @classmethod
    def resolve(cls, token: str, *, bind_tenant: bool = True) -> AgendaSessionContext:
        token = (token or "").strip()
        if not token:
            raise AgendaTokenInvalidoError()
        index = (
            AgendaPublicTokenIndex.objects.using("default")
            .filter(token=token, is_active=True)
            .first()
        )
        if not index:
            raise AgendaTokenInvalidoError()
        empresa = get_empresa_from_admin(index.empresa_id)
        if not empresa:
            raise AgendaTokenInvalidoError()
        if bind_tenant:
            bind_tenant_context_for_empresa(empresa)
        config = AgendaConfig.objects.filter(token_reserva_publico=token).first()
        if not config:
            raise AgendaTokenInvalidoError()
        return AgendaSessionContext(
            token=token,
            empresa_id=empresa.id,
            empresa=empresa,
        )
