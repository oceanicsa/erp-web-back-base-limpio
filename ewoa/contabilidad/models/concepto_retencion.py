# -*- coding: utf-8 -*-
"""Concepto de retención (réplica admin). Solo lectura en tenant."""

import uuid as uuid_module
from decimal import Decimal
from typing import List, Mapping, Optional

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.uvt import Uvt
from ewoa.core.models.mixins import ExportarColumnaProp


@auditlog.register()
class ConceptoRetencion(models.Model):
    """Catálogo oficial de conceptos de retención por año (réplica desde admin)."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    uuid = models.UUIDField(
        _("uuid"),
        default=uuid_module.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    concepto = models.CharField(_("concepto"), max_length=1000)
    anio = models.PositiveSmallIntegerField(
        _("año vigencia"),
        db_index=True,
        validators=[MinValueValidator(1990), MaxValueValidator(2100)],
    )
    valor_base_uvt = models.DecimalField(
        _("valor base mínimo (UVT)"),
        max_digits=20,
        decimal_places=6,
        default=0,
        validators=[MinValueValidator(0)],
    )
    pct_declarante = models.DecimalField(
        _("% declarante"),
        max_digits=8,
        decimal_places=4,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    pct_no_declarante = models.DecimalField(
        _("% no declarante"),
        max_digits=8,
        decimal_places=4,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    class Meta:
        app_label = "contabilidad"
        verbose_name = _("concepto de retención")
        verbose_name_plural = _("conceptos de retención")
        ordering = ["-anio", "concepto"]
        db_table = "ttp_concepto_retencion"
        permissions = [
            ("conceptoretencion_export", _("Exportar conceptos de retención")),
            ("conceptoretencion_print", _("Imprimir conceptos de retención")),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["concepto", "anio"],
                name="uq_ttp_concepto_retencion_concepto_anio",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.concepto} ({self.anio})"

    @property
    def display_name(self) -> str:
        return str(self)

    def valor_uvt_anio(
        self, uvt_por_anio: Optional[Mapping[int, Decimal]] = None
    ) -> Optional[Decimal]:
        if uvt_por_anio is not None:
            return uvt_por_anio.get(self.anio)
        try:
            return Uvt.objects.get(anio=self.anio).valor
        except Uvt.DoesNotExist:
            return None

    def base_minima_pesos(
        self, uvt_por_anio: Optional[Mapping[int, Decimal]] = None
    ) -> Optional[Decimal]:
        """``valor_base_uvt * UVT[anio]``. None si no hay UVT del año."""
        uvt = self.valor_uvt_anio(uvt_por_anio=uvt_por_anio)
        if uvt is None:
            return None
        return (self.valor_base_uvt * uvt).quantize(Decimal("0.000001"))

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="concepto", titulo="Concepto"),
            ExportarColumnaProp(llave="anio", titulo="Año"),
            ExportarColumnaProp(llave="valor_base_uvt", titulo="Base mínima UVT"),
            ExportarColumnaProp(llave="pct_declarante", titulo="% Declarante"),
            ExportarColumnaProp(llave="pct_no_declarante", titulo="% No declarante"),
        ]
