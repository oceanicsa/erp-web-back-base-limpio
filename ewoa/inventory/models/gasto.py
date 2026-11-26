"""Catálogo de gastos y categorías — HU-01 (Facturación → Datos → Gastos).

Tablas:
- ``ttp_gastos_categoria`` — categoría maestra (CRUD propio)
- ``ttp_gastos`` — gasto reutilizable en Factura de Compra
"""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.core.utils.validators import validar_codigo
from ewoa.users.fields import Base64Field


@auditlog.register()
class CategoriaGasto(CreateUpdateMixin):
    """Categoría opcional de un gasto (sin jerarquías)."""

    codigo = models.SlugField(
        _("código"),
        max_length=50,
        unique=True,
        validators=[validar_codigo],
    )
    nombre = models.CharField(
        _("nombre"),
        max_length=250,
        unique=True,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("categoría de gasto")
        verbose_name_plural = _("categorías de gasto")
        ordering = ["nombre"]
        db_table = "ttp_gastos_categoria"
        indexes = [
            models.Index(fields=["nombre"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self) -> str:
        return f"{self.codigo} - {self.nombre}"

    @property
    def display_name(self) -> str:
        return self.nombre

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(llave="nombre", titulo="Nombre"),
            ExportarColumnaProp(llave="activo", titulo="Estado"),
            ExportarColumnaProp(
                llave="created_at", titulo="Fecha creación", es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(llave="nombre", titulo="Nombre", tipo=str),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]


@auditlog.register()
class Gasto(CreateUpdateMixin):
    """Gasto del catálogo (código único, nombre único, categoría opcional)."""

    codigo = models.SlugField(
        _("código"),
        max_length=50,
        unique=True,
        validators=[validar_codigo],
    )
    nombre = models.CharField(
        _("nombre"),
        max_length=250,
        unique=True,
    )
    categoria = models.ForeignKey(
        CategoriaGasto,
        on_delete=models.RESTRICT,
        related_name="gastos",
        verbose_name=_("categoría"),
        null=True,
        blank=True,
        db_index=True,
    )
    foto = Base64Field(
        _("foto"),
        null=True,
        blank=True,
        help_text=_("Key S3 de la imagen del gasto (misma estrategia que productos)."),
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("gasto")
        verbose_name_plural = _("gastos")
        ordering = ["nombre"]
        db_table = "ttp_gastos"
        indexes = [
            models.Index(fields=["nombre"]),
            models.Index(fields=["activo"]),
            models.Index(fields=["codigo"]),
        ]

    def __str__(self) -> str:
        return f"{self.codigo} - {self.nombre}"

    @property
    def display_name(self) -> str:
        return self.nombre

    @property
    def categoria_nombre(self) -> str:
        """RN-03: sin categoría → etiqueta fija para informes."""
        if self.categoria_id and self.categoria:
            return self.categoria.nombre
        return "Sin categoría"

    def tiene_movimientos(self) -> bool:
        """True si hay líneas de documento asociadas (HU posterior de FC)."""
        related = getattr(self, "documentos_gasto", None)
        if related is not None and hasattr(related, "exists"):
            return related.exists()
        return False

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(llave="nombre", titulo="Nombre"),
            ExportarColumnaProp(llave="categoria.nombre", titulo="Categoría"),
            ExportarColumnaProp(llave="activo", titulo="Estado"),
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
            CampoDescripcionTipoImportar(llave="nombre", titulo="Nombre", tipo=str),
            CampoDescripcionTipoImportar(
                llave="categoria_codigo", titulo="Código categoría", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]
