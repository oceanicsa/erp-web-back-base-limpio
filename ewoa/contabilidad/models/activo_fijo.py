"""Maestro de activos fijos (tenant ERP) — HU-AF-02."""

from __future__ import annotations

from typing import List

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.users.fields import Base64Field


@auditlog.register()
class ActivoFijo(CreateUpdateMixin):
    """
    Maestro propio de activos fijos por empresa.

    Tabla: ``ctm_activo_fijo``.
    ``regla_depreciacion`` es el catálogo «tipo de activo» (admin → tenant).
    """

    codigo = models.CharField(
        _("código"),
        max_length=50,
        unique=True,
        db_index=True,
        editable=False,
    )
    descripcion = models.CharField(_("descripción"), max_length=255)
    regla_depreciacion = models.ForeignKey(
        ReglaDepreciacionActivoFijo,
        on_delete=models.RESTRICT,
        related_name="activos_fijos",
        verbose_name=_("tipo de activo"),
        db_index=True,
    )
    vida_util = models.PositiveIntegerField(
        _("vida útil (meses)"),
        null=True,
        blank=True,
        help_text=_("Opcional. Si se omite al crear, se toma de la regla/tipo."),
    )
    foto = Base64Field(
        _("foto"),
        null=True,
        blank=True,
        help_text=_(
            "Key S3 de la imagen (igual que productos). El front envía base64 "
            "y el servicio la sube a AWS."
        ),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activos_fijos_creados",
        verbose_name=_("usuario creación"),
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activos_fijos_modificados",
        verbose_name=_("usuario modificación"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctm_activo_fijo"
        verbose_name = _("activo fijo")
        verbose_name_plural = _("activos fijos")
        ordering = ["descripcion", "id"]
        permissions = [
            ("activo_fijo_export", _("Exportar activos fijos")),
            ("activo_fijo_print", _("Imprimir activos fijos")),
        ]

    def __str__(self) -> str:
        return f"{self.codigo} — {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código", ancho_porcentaje=12),
            ExportarColumnaProp(
                llave="descripcion", titulo="Descripción", ancho_porcentaje=30
            ),
            ExportarColumnaProp(
                llave="regla_depreciacion.codigo",
                titulo="Cód. tipo",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="regla_depreciacion.descripcion",
                titulo="Tipo de activo",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(
                llave="vida_util", titulo="Vida útil (meses)", ancho_porcentaje=12
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=8),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=6,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha modificación",
                es_fecha=True,
                ancho_porcentaje=6,
            ),
        ]

    @classmethod
    def optimizar_queryset_exportar(cls, queryset):
        return queryset.select_related("regla_depreciacion")

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion",
                titulo="Descripción",
                tipo=str,
                obligatorio=True,
            ),
            CampoDescripcionTipoImportar(
                llave="regla_depreciacion_id",
                titulo="Tipo de activo / regla (id)",
                tipo=int,
                obligatorio=True,
            ),
            CampoDescripcionTipoImportar(
                llave="vida_util",
                titulo="Vida útil (meses)",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="activo",
                titulo="Activo",
                tipo=bool,
            ),
        ]
