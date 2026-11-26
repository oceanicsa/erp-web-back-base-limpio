"""Parametrización reutilizable del asiento de depreciación.

Cabecera + líneas (cuenta, naturaleza, tipo de valor).
Tabla: ``ctp_parametrizacion_asiento_depreciacion`` /
       ``ctp_parametrizacion_asiento_depreciacion_linea``.
"""

from __future__ import annotations

from decimal import Decimal
from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class TipoValorAsientoDepreciacionChoices(models.TextChoices):
    """Cómo se calcula el monto de la línea a partir de la cuota del periodo."""

    CUOTA = "CUOTA", _("100 % de la cuota")
    PORCENTAJE = "PORCENTAJE", _("Porcentaje de la cuota")


@auditlog.register()
class ParametrizacionAsientoDepreciacion(CreateUpdateMixin):
    """
    Plantilla de asiento reutilizable para depreciaciones.

    - ``tipo_activo_fijo`` null = configuración global (fallback).
    - Con tipo = aplica a ese catálogo de activos.
    """

    nombre = models.CharField(_("nombre"), max_length=120)
    tipo_activo_fijo = models.ForeignKey(
        "contabilidad.ReglaDepreciacionActivoFijo",
        on_delete=models.CASCADE,
        related_name="parametrizaciones_asiento_depreciacion",
        verbose_name=_("tipo de activo fijo"),
        null=True,
        blank=True,
        db_index=True,
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_parametrizacion_asiento_depreciacion"
        verbose_name = _("parametrización asiento depreciación")
        verbose_name_plural = _("parametrizaciones asiento depreciación")
        ordering = ["nombre", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_activo_fijo"],
                condition=models.Q(tipo_activo_fijo__isnull=False, activo=True),
                name="uniq_param_asiento_dep_tipo_activo",
            ),
        ]
        permissions = [
            (
                "parametrizacionasientodepreciacion_export",
                _("Exportar parametrización asiento depreciación"),
            ),
            (
                "parametrizacionasientodepreciacion_print",
                _("Imprimir parametrización asiento depreciación"),
            ),
        ]

    def __str__(self) -> str:
        if self.tipo_activo_fijo_id:
            return f"{self.nombre} (tipo {self.tipo_activo_fijo_id})"
        return f"{self.nombre} (global)"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="nombre", titulo="Nombre", ancho_porcentaje=28),
            ExportarColumnaProp(
                llave="tipo_activo_fijo.descripcion",
                titulo="Tipo de activo",
                ancho_porcentaje=28,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=14,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []


@auditlog.register()
class ParametrizacionAsientoDepreciacionLinea(models.Model):
    """Línea de la plantilla: cuenta + naturaleza + fórmula de valor."""

    parametrizacion = models.ForeignKey(
        ParametrizacionAsientoDepreciacion,
        on_delete=models.CASCADE,
        related_name="lineas",
        verbose_name=_("parametrización"),
    )
    orden = models.PositiveSmallIntegerField(_("orden"), default=1)
    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="lineas_param_asiento_depreciacion",
        verbose_name=_("cuenta contable"),
    )
    naturaleza = models.CharField(
        _("naturaleza"),
        max_length=1,
        choices=DebitoCreditoChoices.choices,
    )
    tipo_valor = models.CharField(
        _("tipo de valor"),
        max_length=12,
        choices=TipoValorAsientoDepreciacionChoices.choices,
        default=TipoValorAsientoDepreciacionChoices.CUOTA,
    )
    porcentaje = models.DecimalField(
        _("porcentaje"),
        max_digits=8,
        decimal_places=4,
        null=True,
        blank=True,
        help_text=_("Obligatorio si tipo_valor = PORCENTAJE (0 < % ≤ 100)."),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_parametrizacion_asiento_depreciacion_linea"
        verbose_name = _("línea parametrización asiento depreciación")
        verbose_name_plural = _("líneas parametrización asiento depreciación")
        ordering = ["orden", "id"]

    def __str__(self) -> str:
        return (
            f"L{self.orden} {self.naturaleza} "
            f"{getattr(self.cuenta_contable, 'cuenta_contable', self.cuenta_contable_id)}"
        )

    def calcular_valor(self, cuota: Decimal) -> Decimal:
        if self.tipo_valor == TipoValorAsientoDepreciacionChoices.PORCENTAJE:
            pct = Decimal(str(self.porcentaje or 0))
            return (cuota * pct / Decimal("100")).quantize(Decimal("0.000001"))
        return Decimal(str(cuota))
