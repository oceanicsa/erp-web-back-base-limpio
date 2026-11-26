"""Progreso de un cliente hacia la meta de un programa de visitas."""

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.marketing.models.base import EstadoProgresoCuponChoices, MarketingBaseModel


class ProgresoCuponVisita(MarketingBaseModel):
    """Contador de visitas acumuladas por cliente y programa."""

    programa = models.ForeignKey(
        "marketing.ProgramaCuponVisita",
        on_delete=models.CASCADE,
        related_name="progresos",
        verbose_name=_("programa"),
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.CASCADE,
        related_name="progresos_cupon_visita",
        verbose_name=_("cliente"),
    )
    visitas_acumuladas = models.PositiveSmallIntegerField(
        _("visitas acumuladas"),
        default=0,
    )
    estado = models.CharField(
        _("estado"),
        max_length=20,
        choices=EstadoProgresoCuponChoices.choices,
        default=EstadoProgresoCuponChoices.EN_PROGRESO,
        db_index=True,
    )
    ultimo_cupon = models.ForeignKey(
        "marketing.Cupon",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="progresos_programa",
        verbose_name=_("último cupón emitido"),
    )

    class Meta:
        app_label = "marketing"
        verbose_name = _("progreso de cupón por visitas")
        verbose_name_plural = _("progresos de cupones por visitas")
        db_table = "mkt_progreso_cupon_visita"
        constraints = [
            models.UniqueConstraint(
                fields=["programa", "tercero"],
                name="mkt_prog_prog_ter_uq",
            )
        ]
        indexes = [
            models.Index(
                fields=["programa", "estado"],
                name="mkt_prog_prog_est_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.tercero} - {self.programa} ({self.visitas_acumuladas})"
