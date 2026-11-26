"""Depreciación mensual por activo fijo.

Cada fila es una cuota calculada y guardada para un activo en un año/mes.
Estados:
    GUARDADO (1): calculada y persistida; aún sin asiento contable.
    CONTABILIZADO (2): enlazada a un ``DocumentoCt`` tipo DP vía ``documento_ct``.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.contabilidad.services.depreciacion_constants import (
    EstadoDepreciacionPeriodoChoices,
    MetodoDepreciacionChoices,
)


class DepreciacionPeriodo(models.Model):
    """
    Cuota mensual de depreciación.

    Tabla: ``ctp_depreciacion_periodo``.
    Único por (activo_fijo, anio, mes).
    """

    activo_fijo = models.ForeignKey(
        "contabilidad.ActivoFijoDepreciacion",
        on_delete=models.CASCADE,
        related_name="periodos",
        verbose_name=_("activo fijo"),
    )
    anio = models.PositiveSmallIntegerField(_("año"), db_index=True)
    mes = models.PositiveSmallIntegerField(_("mes"), db_index=True)
    cuota_depreciacion = models.DecimalField(
        _("cuota depreciación"),
        max_digits=21,
        decimal_places=6,
    )
    valor_libros_inicial = models.DecimalField(
        _("valor libros inicial"),
        max_digits=21,
        decimal_places=6,
    )
    valor_libros_final = models.DecimalField(
        _("valor libros final"),
        max_digits=21,
        decimal_places=6,
    )
    metodo_depreciacion = models.PositiveSmallIntegerField(
        _("método depreciación"),
        choices=MetodoDepreciacionChoices.choices,
    )
    estado = models.PositiveSmallIntegerField(
        _("estado"),
        choices=EstadoDepreciacionPeriodoChoices.choices,
        default=EstadoDepreciacionPeriodoChoices.GUARDADO,
        db_index=True,
    )
    documento_ct = models.ForeignKey(
        "contabilidad.DocumentoCt",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="depreciaciones_periodo",
        verbose_name=_("documento contable"),
    )
    calculado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="depreciaciones_periodo_calculadas",
        verbose_name=_("calculado por"),
    )
    fecha_calculo = models.DateTimeField(_("fecha cálculo"), auto_now_add=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_depreciacion_periodo"
        verbose_name = _("depreciación periodo")
        verbose_name_plural = _("depreciaciones periodo")
        ordering = ["-anio", "-mes", "activo_fijo_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["activo_fijo", "anio", "mes"],
                name="uq_ctp_depreciacion_periodo_activo_anio_mes",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.activo_fijo_id} — {self.anio}/{self.mes:02d}"
