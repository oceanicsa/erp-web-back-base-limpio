import logging
from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.pais import Ciudad
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    DescripcionActivoCreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

LOGGER = logging.getLogger(__name__)


@auditlog.register()
class Bodega(DescripcionActivoCreateUpdateMixin):
    centro_costo = models.ForeignKey(
        to=CentroDeCosto,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        verbose_name=_("centro de costo"),
    )
    ciudad = models.ForeignKey(
        to=Ciudad,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        verbose_name=_("ciudad"),
    )
    prefijo = models.CharField(_("prefijo"), max_length=5, null=False, unique=True)
    codigo_externo = models.CharField(
        _("código externo (ERP Pyme)"),
        max_length=50,
        blank=True,
        default="",
        help_text=_("Código de la bodega en Oceanic ERP Pyme."),
    )
    maneja_existencias = models.BooleanField(_("maneja existencias"), default=True)
    direccion = models.CharField(_("direccion"), max_length=250, blank=True, null=True)
    telefono = models.CharField(_("teléfono"), max_length=100, blank=True, null=True)

    class Meta:
        app_label = "inventory"
        verbose_name = _("bodega")
        verbose_name_plural = _("bodegas")
        ordering = ["descripcion"]
        indexes = [
            models.Index(fields=["prefijo"]),
        ]
        db_table = "inp_bodega"

    def __str__(self):
        return f"{self.descripcion} - {self.prefijo}"

    def __repr__(self):
        return f"Bodega(descripcion={self.descripcion}, prefijo={self.prefijo})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="descripcion", titulo="Descripción", ancho_porcentaje=20
            ),
            ExportarColumnaProp(llave="prefijo", titulo="Prefijo", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="codigo_externo",
                titulo="Código externo ERP Pyme",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="centro_costo.descripcion",
                titulo="Centro de costo",
                ancho_porcentaje=15,
            ),
            ExportarColumnaProp(
                llave="ciudad.descripcion", titulo="Ciudad", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="maneja_existencias",
                titulo="Maneja existencias",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                ancho_porcentaje=10,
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
                llave="centro_costo_descripcion", titulo="Centro de costo", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="prefijo", titulo="Prefijo", tipo=str),
            CampoDescripcionTipoImportar(
                llave="ciudad_descripcion", titulo="Ciudad", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="telefono", titulo="Teléfono", tipo=str),
            CampoDescripcionTipoImportar(
                llave="direccion", titulo="Dirección", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="maneja_existencias", titulo="Maneja existencias", tipo=bool
            ),
        ]
