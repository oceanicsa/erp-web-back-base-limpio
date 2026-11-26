"""
Enganche con ventas: cada factura cerrada suma una visita del cliente.

Se hace con una señal para no acoplar el módulo de ventas al de marketing. El
registro es idempotente por documento, así que reguardar la factura no duplica
visitas.
"""

import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from ewoa.inventory.models.documentos import Documento, EstadoEdicionChoices
from ewoa.marketing.services.programa_cupon_service import registrar_visita_en_programas
from ewoa.marketing.services.visita_service import registrar_visita_por_documento

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Documento, dispatch_uid="marketing_visita_por_documento")
def registrar_visita_al_cerrar_documento(sender, instance, **kwargs):
    """Registra la visita cuando la factura de venta queda cerrada."""
    if instance.estado_edicion != EstadoEdicionChoices.EDICION_CERRADA:
        return

    try:
        visita = registrar_visita_por_documento(instance)
        if visita and instance.tercero_id:
            registrar_visita_en_programas(
                instance.tercero_id,
                automatico=True,
            )
    except Exception as exc:  # noqa: BLE001
        # Una venta nunca debe fallar porque marketing no pudo contar la visita.
        logger.warning(
            "No se pudo registrar la visita del documento %s: %s", instance.pk, exc
        )
