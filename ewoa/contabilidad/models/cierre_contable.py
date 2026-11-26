"""Configuración de cierres contables y cuentas a cerrar."""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    DescripcionActivoCreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class CierreContable(DescripcionActivoCreateUpdateMixin):
    """
    Parámetros de un proceso de cierre contable.

    Tabla: ctp_cierre_contable (BD empresa).
    Si tercero_de_cierre o centro_costo_de_cierre son nulos, se genera un movimiento
    por cada NIT o centro de costo respectivamente.
    """

    cuenta_de_cierre = models.ForeignKey(
        PlanDeCuentas,
        on_delete=models.RESTRICT,
        related_name="cierres_contables_cuenta_cierre",
        verbose_name=_("cuenta de cierre"),
    )
    tercero_de_cierre = models.ForeignKey(
        "common.Tercero",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="cierres_contables_tercero_cierre",
        verbose_name=_("tercero de cierre"),
        help_text=_("Vacío: generar un movimiento por cada NIT al ejecutar el cierre."),
    )
    centro_costo_de_cierre = models.ForeignKey(
        "common.CentroDeCosto",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="cierres_contables_centro_costo_cierre",
        verbose_name=_("centro de costo de cierre"),
        help_text=_(
            "Vacío: generar un movimiento por cada centro de costo al ejecutar el cierre."
        ),
    )
    tipo_comprobante = models.ForeignKey(
        TipoComprobante,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="cierres_contables",
        verbose_name=_("tipo de comprobante"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_cierre_contable"
        verbose_name = _("cierre contable")
        verbose_name_plural = _("cierres contables")
        ordering = ["descripcion"]
        permissions = [
            (
                "generate_cierrecontable",
                _("Generar cierre contable"),
            ),
        ]

    def __str__(self) -> str:
        return self.descripcion

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(
                llave="cuenta_de_cierre.cuenta_contable",
                titulo="Cuenta de cierre",
            ),
            ExportarColumnaProp(
                llave="tipo_comprobante.codigo",
                titulo="Tipo comprobante",
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(
                llave="created_at", titulo="Fecha creación", es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at", titulo="Fecha actualización", es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]


@auditlog.register()
class CierreContableCuentaCerrar(models.Model):
    """
    Cuentas del PUC que participan en un cierre contable.

    Tabla: ctp_cierre_contable_cuenta_cerrar (BD empresa).
    Permite cuentas mayor y de detalle.
    """

    cierre_contable = models.ForeignKey(
        CierreContable,
        on_delete=models.CASCADE,
        related_name="cuentas_cerrar",
        verbose_name=_("cierre contable"),
        db_index=True,
    )
    cuenta_contable_cerrar = models.ForeignKey(
        PlanDeCuentas,
        on_delete=models.RESTRICT,
        related_name="cierres_contables_cuenta_cerrar",
        verbose_name=_("cuenta contable a cerrar"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_cierre_contable_cuenta_cerrar"
        verbose_name = _("cierre contable cuenta a cerrar")
        verbose_name_plural = _("cierres contables cuentas a cerrar")
        ordering = ["cierre_contable_id", "cuenta_contable_cerrar_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["cierre_contable", "cuenta_contable_cerrar"],
                name="uq_ctp_cierre_contable_cuenta_cerrar",
            ),
        ]

    def __str__(self) -> str:
        cuenta = getattr(self.cuenta_contable_cerrar, "cuenta_contable", "")
        return f"{self.cierre_contable} → {cuenta or self.pk}"
