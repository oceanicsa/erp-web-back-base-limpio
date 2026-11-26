import uuid as uuid_lib
from typing import List

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
    DescripcionCreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class Pais(DescripcionCreateUpdateMixin):

    codigo_dane = models.CharField(
        _("código DANE"), max_length=3, null=True, blank=True
    )
    codigo_iso = models.CharField(_("código ISO"), max_length=2, null=True, blank=True)
    faclatam_id = models.IntegerField(
        _("ID Faclatam"), validators=[MinValueValidator(1)], null=True, blank=True
    )
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid_lib.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )

    class Meta:
        app_label = "common"
        verbose_name = _("país")
        verbose_name_plural = _("paises")
        ordering = ["descripcion"]
        db_table = "ttp_pais"
        indexes = [
            models.Index(fields=["descripcion"]),
        ]

    def __str__(self):
        return self.descripcion

    def __repr__(self):
        return f"Pais(descripcion={self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
            ),
            ExportarColumnaProp(
                llave="codigo_dane",
                titulo="Código DANE",
            ),
            ExportarColumnaProp(
                llave="codigo_iso",
                titulo="Código ISO",
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="codigo_dane", titulo="Código DANE", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="codigo_iso", titulo="Código ISO", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="faclatam_id", titulo="ID Faclatam", tipo=int
            ),
        ]


@auditlog.register()
class Region(DescripcionCreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid_lib.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    pais = models.ForeignKey(
        to=Pais,
        on_delete=models.RESTRICT,
        verbose_name=_("pais"),
    )

    faclatam_id = models.IntegerField(
        _("ID Faclatam"), validators=[MinValueValidator(1)], null=True, blank=True
    )

    class Meta:
        app_label = "common"
        verbose_name = _("Region")
        verbose_name_plural = _("Regiones")
        ordering = ["descripcion"]
        db_table = "ttp_region"
        indexes = [
            models.Index(fields=["descripcion"]),
        ]

    def __str__(self):
        return self.descripcion

    def __repr__(self):
        return f"Region(descripcion={self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="pais.descripcion",
                titulo="País",
            ),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="pais_descripcion", titulo="País", tipo=str
            ),
        ]


@auditlog.register()
class Ciudad(CreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid_lib.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    region = models.ForeignKey(
        to=Region,
        on_delete=models.RESTRICT,
        verbose_name=_("Region"),
    )
    codigo_dane = models.CharField(
        _("código DANE"), max_length=20, null=True, blank=True
    )
    faclatam_id = models.IntegerField(
        _("ID Faclatam"), validators=[MinValueValidator(1)], null=True, blank=True
    )
    descripcion = models.CharField(
        _("descripción"), max_length=250, null=False, blank=False
    )

    class Meta:
        app_label = "common"
        verbose_name = _("ciudad")
        verbose_name_plural = _("ciudades")
        ordering = ["descripcion"]
        db_table = "ttp_ciudad"
        indexes = [
            models.Index(fields=["descripcion"]),
        ]

    def __str__(self):
        return self.descripcion

    def __repr__(self):
        return f"Ciudad(descripcion={self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="region.descripcion",
                titulo="Región",
            ),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
            ),
            ExportarColumnaProp(
                llave="codigo_dane",
                titulo="Código DANE",
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="region_descripcion", titulo="Región", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="codigo_dane", titulo="Código DANE", tipo=str
            ),
        ]
