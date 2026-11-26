"""Réplica tenant — tipos de activo fijo (catálogo admin / reglas depreciación).

Sincronizado desde ``erp_tipo_activo_fijo`` (admin-back).
Tabla tenant: ``ctm_tipo_activo_fijo``.

Las cuentas de gasto/acumulada se definen en el activo depreciable
(``ctp_activo_fijo_depreciacion``), no en este catálogo.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class ReglaDepreciacionActivoFijo(models.Model):
    """Catálogo maestro «tipo de activo» — tabla ``ctm_tipo_activo_fijo``."""

    uuid = models.UUIDField(
        _("uuid"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    codigo = models.CharField(_("código"), max_length=20, unique=True, db_index=True)
    descripcion = models.CharField(_("descripción"), max_length=200)
    activo = models.BooleanField(_("activo"), default=True, db_index=True)
    vida_util_meses = models.PositiveIntegerField(_("vida útil (meses)"))
    coeficiente_anual = models.DecimalField(
        _("coeficiente anual (%)"),
        max_digits=9,
        decimal_places=6,
        default=Decimal("0"),
    )
    permite_lineal = models.BooleanField(_("permite línea recta"), default=True)
    permite_saldos_decrecientes = models.BooleanField(
        _("permite saldos decrecientes"),
        default=True,
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctm_tipo_activo_fijo"
        verbose_name = _("tipo de activo fijo")
        verbose_name_plural = _("tipos de activo fijo")
        ordering = ["descripcion", "id"]
        permissions = [
            (
                "regladepreciacionactivofijo_export",
                _("Exportar tipos de activo"),
            ),
            (
                "regladepreciacionactivofijo_print",
                _("Imprimir tipos de activo"),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.codigo} — {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=8),
            ExportarColumnaProp(
                llave="vida_util_meses",
                titulo="Vida útil (meses)",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="coeficiente_anual",
                titulo="Coeficiente anual (%)",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="permite_lineal",
                titulo="Línea recta",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="permite_saldos_decrecientes",
                titulo="Saldos decrecientes",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha actualización",
                es_fecha=True,
            ),
        ]
