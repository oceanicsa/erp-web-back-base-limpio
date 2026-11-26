"""
Preferencias de método de contabilización (tenant).
"""

from __future__ import annotations

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


class MetodoContabilizacionChoices(models.TextChoices):
    PARAMETRIZACION = "parametrizacion", _("Parametrización")
    IA = "ia", _("Inteligencia artificial")


class RespaldoBajoUmbralChoices(models.TextChoices):
    POR_REVISAR = "por_revisar", _("Por revisar")
    CUENTA_COMODIN = "cuenta_comodin", _("Cuenta comodín")


class RespaldoSinCupoChoices(models.TextChoices):
    POR_REVISAR = "por_revisar", _("Por revisar")
    # Legacy en front; sin híbrido no se usa parametrizacion al guardar.
    PARAMETRIZACION = "parametrizacion", _("Parametrización")


@auditlog.register()
class ContabilidadMetodoIa(models.Model):
    """
    Singleton por empresa (BD tenant).
    """

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    registro_unico = models.BooleanField(default=True, editable=False)
    metodo = models.CharField(
        max_length=32,
        choices=MetodoContabilizacionChoices.choices,
        default=MetodoContabilizacionChoices.PARAMETRIZACION,
    )
    umbral = models.PositiveSmallIntegerField(
        default=90,
        validators=[MinValueValidator(70), MaxValueValidator(99)],
    )
    bajo_umbral = models.CharField(
        max_length=32,
        choices=RespaldoBajoUmbralChoices.choices,
        default=RespaldoBajoUmbralChoices.POR_REVISAR,
    )
    sin_cupo = models.CharField(
        max_length=32,
        choices=RespaldoSinCupoChoices.choices,
        default=RespaldoSinCupoChoices.POR_REVISAR,
    )
    instrucciones = models.TextField(blank=True, default="", max_length=2000)

    class Meta:
        db_table = "ctp_contabilidad_metodo_ia"
        verbose_name = _("método contabilización IA")
        verbose_name_plural = _("método contabilización IA")
        constraints = [
            models.UniqueConstraint(
                fields=["registro_unico"],
                name="uq_ctp_contabilidad_metodo_ia_singleton",
            ),
        ]

    @classmethod
    def obtener_o_crear(cls) -> ContabilidadMetodoIa:
        obj = cls.objects.first()
        if obj is not None:
            return obj
        return cls.objects.create(registro_unico=True)
