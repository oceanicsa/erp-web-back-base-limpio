"""Cuentas con base (retenciones e IVA) por plan de cuentas."""

from __future__ import annotations

from decimal import Decimal
from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class TipoCuentaBaseRetencionChoices(models.IntegerChoices):
    RETENCION_FUENTE = 1, _("Retención en la fuente")
    RETEIVA = 2, _("ReteIVA")
    IVA_DESCONTABLE = 3, _("IVA descontable")
    IVA_POR_PAGAR = 4, _("IVA por pagar")


@auditlog.register()
class CuentaBaseRetencion(models.Model):
    """
    Parámetros de base y porcentaje por cuenta contable, tipo y fecha.

    Tabla: ctp_cuenta_base_retencion (BD empresa).
    Parámetros de base y porcentaje por cuenta contable de detalle.
    """

    uuid = models.UUIDField(
        _("uuid"),
        null=True,
        blank=True,
        unique=True,
        db_index=True,
        editable=False,
    )
    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="cuentas_base_retencion",
        verbose_name=_("cuenta contable"),
        db_index=True,
    )
    tipo = models.PositiveSmallIntegerField(
        _("tipo"),
        choices=TipoCuentaBaseRetencionChoices.choices,
    )
    fecha = models.DateField(_("fecha"), db_index=True)
    monto_minimo = models.DecimalField(
        _("monto mínimo"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    porcentaje = models.DecimalField(
        _("porcentaje"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_cuenta_base_retencion"
        verbose_name = _("cuenta con base")
        verbose_name_plural = _("cuentas con base")
        ordering = ["cuenta_contable_id", "tipo", "-fecha"]
        constraints = [
            models.UniqueConstraint(
                fields=["cuenta_contable"],
                name="uq_ctp_cuenta_base_retencion_cuenta_contable",
            ),
        ]
        permissions = [
            (
                "cuentabaseretencion_export",
                _("Exportar cuentas con base"),
            ),
            (
                "cuentabaseretencion_print",
                _("Imprimir cuentas con base"),
            ),
        ]

    def __str__(self) -> str:
        codigo = getattr(
            self.cuenta_contable, "cuenta_contable", self.cuenta_contable_id
        )
        return f"{codigo} — {self.get_tipo_display()} — {self.fecha}"

    def __repr__(self) -> str:
        return (
            f"CuentaBaseRetencion(id={self.id}, cuenta_contable_id="
            f"{self.cuenta_contable_id}, tipo={self.tipo}, fecha={self.fecha})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def tipo_desc(self) -> str:
        return self.get_tipo_display()

    @property
    def cuenta_contable_cod(self) -> str:
        return getattr(self.cuenta_contable, "cuenta_contable", "")

    @property
    def cuenta_contable_desc(self) -> str:
        return getattr(self.cuenta_contable, "descripcion", "")

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="cuenta_contable.cuenta_contable",
                titulo="Cuenta contable",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable.descripcion",
                titulo="Descripción cuenta",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(
                llave="tipo_desc",
                titulo="Tipo descripción",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="fecha",
                titulo="Fecha",
                es_fecha=True,
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="monto_minimo",
                titulo="Base",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="porcentaje",
                titulo="Porcentaje",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=12,
            ),
        ]
