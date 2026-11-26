from typing import List

from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.core.utils.validators import validar_descripcion, validar_telefono


@auditlog.register()
class Domiciliario(CreateUpdateMixin):
    """Catálogo de domiciliarios (repartidores) para POS / Facturación."""

    nombre = models.CharField(
        _("nombre"),
        max_length=250,
        null=False,
        blank=False,
        validators=[validar_descripcion],
    )
    telefono = models.CharField(
        _("telefono"),
        max_length=100,
        null=True,
        blank=True,
        validators=[validar_telefono],
    )
    identificacion = models.CharField(
        _("identificacion"), max_length=100, null=True, blank=True
    )

    class Meta:
        app_label = "common"
        verbose_name = _("domiciliario")
        verbose_name_plural = _("domiciliarios")
        ordering = ["nombre"]
        db_table = "ttp_domiciliario"
        constraints = [
            models.UniqueConstraint(
                Lower("nombre"),
                name="uq_ttp_domiciliario_nombre_lower",
            ),
        ]

    @property
    def display_name(self) -> str:
        return self.nombre

    def __repr__(self):
        return f"<Domiciliario(id={self.id}, nombre={self.nombre})>"

    def __str__(self):
        return self.nombre

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="nombre", titulo="Nombre"),
            ExportarColumnaProp(llave="telefono", titulo="Teléfono"),
            ExportarColumnaProp(llave="identificacion", titulo="Identificación"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="nombre", titulo="Nombre", tipo=str, requerido=True
            ),
            CampoDescripcionTipoImportar(
                llave="telefono", titulo="Teléfono", tipo=str, requerido=False
            ),
            CampoDescripcionTipoImportar(
                llave="identificacion",
                titulo="Identificación",
                tipo=str,
                requerido=False,
            ),
            CampoDescripcionTipoImportar(
                llave="activo", titulo="Activo", tipo=bool, requerido=False
            ),
        ]
