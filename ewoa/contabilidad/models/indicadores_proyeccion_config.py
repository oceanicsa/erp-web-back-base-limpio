"""Cuentas PUC usadas en la proyección de impuestos del tablero de indicadores."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas


class IndicadoresProyeccionImpuestoClave(models.TextChoices):
    IVA = "iva", _("IVA proyectado a pagar")
    RETEFUENTE = "retefuente", _("Retención fuente por pagar")
    RENTA = "renta", _("Impuesto de renta proyectado")


@auditlog.register()
class IndicadoresProyeccionImpuestoCuenta(models.Model):
    """Cuenta contable incluida en el cálculo de un impuesto del tablero."""

    clave = models.CharField(
        max_length=20,
        choices=IndicadoresProyeccionImpuestoClave.choices,
        verbose_name=_("impuesto"),
    )
    cuenta_contable = models.ForeignKey(
        PlanDeCuentas,
        on_delete=models.CASCADE,
        related_name="indicadores_proyeccion_impuesto_cuentas",
        verbose_name=_("cuenta contable"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ct_indicadores_proyeccion_impuesto_cuenta"
        verbose_name = _("cuenta proyección impuesto indicadores")
        verbose_name_plural = _("cuentas proyección impuesto indicadores")
        constraints = [
            models.UniqueConstraint(
                fields=("clave", "cuenta_contable"),
                name="uq_ind_proy_imp_clave_cuenta",
            )
        ]

    def __str__(self) -> str:
        return f"{self.clave} — {self.cuenta_contable_id}"
