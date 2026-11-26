"""Registro y conteo de visitas de clientes."""

from __future__ import annotations

import logging
from typing import Optional

from django.db import IntegrityError, transaction
from django.utils import timezone

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.marketing.constants.compra_marketing import CLASES_DOCUMENTO_VISITA_MARKETING
from ewoa.marketing.errors.errores_marketing import VisitaDuplicadaError
from ewoa.marketing.models.base import OrigenVisitaChoices
from ewoa.marketing.models.visita import VisitaCliente
from ewoa.marketing.services.documento_marketing_service import (
    validar_documento_de_tercero,
)
from ewoa.marketing.services.evento_campania_service import registrar_visita

logger = logging.getLogger(__name__)

CLASES_VENTA_CUENTAN_VISITA = CLASES_DOCUMENTO_VISITA_MARKETING


def _documento_cuenta_como_visita(documento) -> bool:
    if getattr(documento, "anulado", False):
        return False
    if not getattr(documento, "tercero_id", None):
        return False
    tipo = getattr(documento, "tipo_de_documento", None)
    clase = getattr(tipo, "clase_documento", None)
    if clase is None:
        tipo_id = getattr(documento, "tipo_de_documento_id", None)
        if not tipo_id:
            return False
        from ewoa.inventory.models.tipo_documento import TipoDocumento

        clase = (
            TipoDocumento.objects.filter(pk=tipo_id)
            .values_list("clase_documento", flat=True)
            .first()
        )
    return clase in CLASES_VENTA_CUENTAN_VISITA


def _db_alias_desde_documento(documento) -> str:
    """BD tenant del documento o, si no hay alias en el instance, la del contexto."""
    return getattr(documento._state, "db", None) or resolve_tenant_db_alias()


def registrar_visita_por_documento(documento) -> Optional[VisitaCliente]:
    """
    Registra la visita asociada a una factura de venta.

    Es idempotente: el constraint único por documento evita duplicados si la
    venta se guarda más de una vez. Devuelve None si el documento no aplica
    o si la visita ya existía.

    Importante: el savepoint debe ir en la BD tenant (misma que ``@atomic_tenant``
    del pago). Un ``atomic()`` sin ``using`` abre savepoint en ``default`` y, si
    hay IntegrityError en tenant, deja esa conexión abortada → el pago falla
    después en retenciones con TransactionManagementError.
    """
    if not _documento_cuenta_como_visita(documento):
        return None

    documento_id = getattr(documento, "id", None)
    if not documento_id:
        return None

    db_alias = _db_alias_desde_documento(documento)

    if VisitaCliente.objects.using(db_alias).filter(documento_id=documento_id).exists():
        logger.debug("Visita ya registrada para documento_id=%s", documento_id)
        return None

    try:
        with transaction.atomic(using=db_alias):
            visita, created = VisitaCliente.objects.using(db_alias).get_or_create(
                documento_id=documento_id,
                defaults={
                    "tercero_id": documento.tercero_id,
                    "fecha": documento.fecha or timezone.localdate(),
                    "origen": OrigenVisitaChoices.DOCUMENTO,
                },
            )
            if created:
                registrar_visita(
                    documento.tercero_id,
                    OrigenVisitaChoices.DOCUMENTO,
                    documento_id=documento_id,
                )
            return visita if created else None
    except IntegrityError:
        logger.debug("Visita ya registrada para documento_id=%s", documento_id)
        return None


def registrar_visita_manual(tercero_id: int, usuario=None, fecha=None) -> VisitaCliente:
    """Registra una visita sin documento asociado (check-in en mostrador)."""
    from ewoa.marketing.services.programa_cupon_service import (
        registrar_visita_en_programas,
    )

    db_alias = resolve_tenant_db_alias()
    with transaction.atomic(using=db_alias):
        visita = VisitaCliente.objects.create(
            tercero_id=tercero_id,
            fecha=fecha or timezone.localdate(),
            origen=OrigenVisitaChoices.MANUAL,
            usuario=usuario if usuario and getattr(usuario, "pk", None) else None,
        )
        registrar_visita(tercero_id, OrigenVisitaChoices.MANUAL)
        registrar_visita_en_programas(tercero_id, automatico=False)
        return visita


def visitas_disponibles(tercero_id: int) -> int:
    """Visitas acumuladas que aún no se han canjeado por un cupón."""
    return VisitaCliente.objects.filter(
        tercero_id=tercero_id,
        consumida_en_cupon__isnull=True,
    ).count()


def consumir_visitas(tercero_id: int, cantidad: int, cupon) -> int:
    """
    Marca las visitas más antiguas como consumidas por el cupón entregado.

    Devuelve cuántas visitas quedaron asociadas al cupón.
    """
    db_alias = resolve_tenant_db_alias()
    with transaction.atomic(using=db_alias):
        visitas = list(
            VisitaCliente.objects.select_for_update()
            .filter(
                tercero_id=tercero_id,
                consumida_en_cupon__isnull=True,
            )
            .order_by("fecha", "id")[:cantidad]
        )
        if not visitas:
            return 0
        ids = [visita.id for visita in visitas]
        return VisitaCliente.objects.filter(id__in=ids).update(
            consumida_en_cupon=cupon,
            updated_at=timezone.now(),
        )


def registrar_visita_manual_validando_duplicado(
    tercero_id: int, documento_id: Optional[int], usuario=None
) -> VisitaCliente:
    """Variante usada por la API cuando el usuario indica un documento explícito."""
    from ewoa.marketing.services.programa_cupon_service import (
        registrar_visita_en_programas,
    )

    validar_documento_de_tercero(documento_id, tercero_id)

    origen = (
        OrigenVisitaChoices.DOCUMENTO if documento_id else OrigenVisitaChoices.MANUAL
    )
    db_alias = resolve_tenant_db_alias()

    try:
        with transaction.atomic(using=db_alias):
            visita = VisitaCliente.objects.create(
                tercero_id=tercero_id,
                fecha=timezone.localdate(),
                origen=origen,
                documento_id=documento_id,
                usuario=usuario if usuario and getattr(usuario, "pk", None) else None,
            )
            registrar_visita(
                tercero_id,
                origen,
                documento_id=documento_id,
            )
            registrar_visita_en_programas(tercero_id, automatico=False)
            return visita
    except IntegrityError as error:
        if documento_id:
            raise VisitaDuplicadaError() from error
        raise
