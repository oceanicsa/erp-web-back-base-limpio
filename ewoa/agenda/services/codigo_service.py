from __future__ import annotations

from django.db import transaction

from ewoa.agenda.models import AgendaSecuencia
from ewoa.core.tenant_transaction import resolve_tenant_db_alias


class AgendaCodigoService:
    @classmethod
    def siguiente_codigo(cls) -> str:
        with transaction.atomic(using=resolve_tenant_db_alias()):
            seq, _ = AgendaSecuencia.objects.select_for_update().get_or_create(pk=1)
            seq.ultimo_numero += 1
            seq.save(update_fields=["ultimo_numero"])
            return f"CITA-{seq.ultimo_numero}"
