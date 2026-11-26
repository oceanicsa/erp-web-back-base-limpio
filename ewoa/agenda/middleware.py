from __future__ import annotations

import re

from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

from ewoa.agenda.errors.errores_agenda import AgendaError
from ewoa.agenda.services.token_resolver import AgendaTokenResolver
from ewoa.core.tenant_transaction import ensure_tenant_and_catalog_connections

AGENDA_PUBLIC_PATTERN = re.compile(r"^/api/public/agenda/(?P<token>[A-Za-z0-9_-]+)/")


class AgendaPublicTenantMiddleware(MiddlewareMixin):
    def process_request(self, request):
        match = AGENDA_PUBLIC_PATTERN.match(request.path or "")
        if not match:
            return None
        token = match.group("token")
        try:
            ctx = AgendaTokenResolver.resolve(token, bind_tenant=True)
        except AgendaError as exc:
            detail = (
                exc.detail if isinstance(exc.detail, dict) else {"message": str(exc)}
            )
            return JsonResponse(detail, status=exc.status_code)
        request.agenda_public_token = token
        request.agenda_public_empresa_id = ctx.empresa_id
        ensure_tenant_and_catalog_connections(None)
        return None
