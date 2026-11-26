"""Señales — invalidación de cache al cambiar reglas de depreciación (tenant)."""

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.services.depreciacion_catalogo_service import (
    invalidar_cache_reglas_depreciacion,
)


@receiver(post_save, sender=ReglaDepreciacionActivoFijo)
@receiver(post_delete, sender=ReglaDepreciacionActivoFijo)
def _invalidar_cache_reglas_depreciacion_signal(**kwargs) -> None:
    invalidar_cache_reglas_depreciacion()
