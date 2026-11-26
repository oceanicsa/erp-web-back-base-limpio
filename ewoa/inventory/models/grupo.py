from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.core.utils.validators import validar_descripcion

from ...core.models.mixins import (
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
    DescripcionCreateUpdateMixin,
)


class EcommerceMostrarChoices(models.IntegerChoices):
    """Visibilidad del producto en WooCommerce (equivalente legacy PR_PORTALDELCLIENTEMOSTRAR)."""

    NO_APLICA = 0, _("No sincronizar")
    PUBLICAR = 1, _("Publicar en tienda")
    BORRADOR = 2, _("Sincronizar como borrador")


@auditlog.register()
class Grupo(DescripcionCreateUpdateMixin):
    ecommerce_id = models.PositiveIntegerField(
        _("ID categoría WooCommerce"),
        null=True,
        blank=True,
        help_text=_(
            "Identificador de la categoría en WooCommerce tras la sincronización."
        ),
    )
    usar_en_facturacion = models.BooleanField(
        _("usar en facturación"),
        default=True,
        blank=False,
        null=False,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("grupo")
        verbose_name_plural = _("grupos")
        ordering = ["descripcion"]
        db_table = "inp_producto_grupo"
        indexes = [
            models.Index(fields=["descripcion"]),
        ]

    @property
    def display_name(self) -> str:
        return str(self)

    def __repr__(self):
        return f"<Grupo(id={self.id}, descripcion={self.descripcion})>"

    def __str__(self):
        return f"{self.descripcion}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(
                llave="usar_en_facturacion",
                titulo="Usar en facturación",
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Actualizado el",
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
        ]


@auditlog.register()
class Subgrupo(CreateUpdateMixin):

    descripcion = models.CharField(
        _("descripción"),
        max_length=250,
        null=False,
        blank=False,
        validators=[validar_descripcion],
    )
    grupo = models.ForeignKey(
        to=Grupo,
        on_delete=models.RESTRICT,
        verbose_name=_("grupo"),
        related_name="subgrupos",
    )

    def __str__(self):
        return f"{self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    class Meta:
        app_label = "inventory"
        verbose_name = _("subgrupo")
        verbose_name_plural = _("subgrupos")
        ordering = ["descripcion"]
        unique_together = [["grupo", "descripcion"]]
        db_table = "inp_producto_subgrupo"
        indexes = [
            models.Index(fields=["descripcion"]),
        ]

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="grupo.descripcion", titulo="Grupo"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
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

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="grupo_descripcion", titulo="Grupo", tipo=str
            ),
        ]
