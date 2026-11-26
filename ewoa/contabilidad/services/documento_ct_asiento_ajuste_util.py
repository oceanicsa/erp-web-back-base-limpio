"""
Marcado de asientos contables con origen automático editados manualmente.
"""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser
from django.utils import timezone

from ewoa.contabilidad.models.documento_ct import DocumentoCt


def documento_ct_tiene_origen_externo(documento: DocumentoCt) -> bool:
    return bool(
        documento.documento_inv_origen_id
        or documento.recibo_origen_id
        or documento.comp_egreso_origen_id
        or documento.pos_recibo_ingreso_origen_id
        or documento.pos_recibo_egreso_origen_id
    )


def marcar_asiento_ajustado_manual(
    user: AbstractUser,
    documento: DocumentoCt,
) -> None:
    if not documento_ct_tiene_origen_externo(documento):
        return
    DocumentoCt.objects.filter(pk=documento.pk).update(
        asiento_ajustado_manual=True,
        asiento_ajustado_en=timezone.now(),
        asiento_ajustado_por_id=user.pk,
        updated_at=timezone.now(),
    )
