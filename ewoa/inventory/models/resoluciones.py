import logging
from datetime import date
from typing import List

from dateutil.relativedelta import relativedelta
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.tipo_documento import TipoDocumento

LOGGER = logging.getLogger(__name__)


class TipoResolucionChoices(models.IntegerChoices):
    AUTORIZACIÓN = 0
    HABILITACIÓN = 1


@auditlog.register()
class Resolucion(CreateUpdateMixin):
    tipo_documento = models.ForeignKey(
        to=TipoDocumento,
        on_delete=models.CASCADE,
        blank=True,
        null=True,
        verbose_name=_("tipo de documento"),
    )
    bodega = models.ForeignKey(
        to=Bodega,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        verbose_name=_("bodega"),
    )
    numero_resolucion = models.CharField(
        _("numero de resolución"), max_length=20, null=False, unique=True
    )
    tipo = models.SmallIntegerField(
        _("tipo"), choices=TipoResolucionChoices.choices, null=False, default=0
    )
    fecha_expedicion = models.DateField(_("fecha de expedición"), null=False)
    vigencia = models.SmallIntegerField(
        _("vigencia de la resolución"),
        default=0,
        null=False,
    )
    factura_inicial = models.IntegerField(
        _("factura inicial"),
        default=0,
        validators=[MinValueValidator(0)],
        null=False,
    )
    factura_final = models.IntegerField(
        _("factura final"), default=0, validators=[MinValueValidator(0)], null=False
    )
    prefijo_facturacion = models.CharField(_("prefijo de facturación"), max_length=5)
    clave_tecnica = models.CharField(
        _("clave técnica"), max_length=250, default="", blank=True
    )
    fecha_hasta = models.DateField(
        _("fecha hasta (fin vigencia)"), null=True, blank=True
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("resolución de facturación")
        verbose_name_plural = _("resoluciones de facturación")
        ordering = [
            "tipo_documento",
        ]
        indexes = [
            models.Index(fields=["tipo_documento"]),
        ]
        db_table = "inp_resolucion_facturacion"
        unique_together = ["tipo_documento", "bodega", "numero_resolucion"]

    def __str__(self):
        return f"{self.numero_resolucion}"

    def __repr__(self):
        return f"Resolucion(id={self.id}, numero_resolucion={self.numero_resolucion}, prefijo={self.prefijo_facturacion})"

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def tipo_display(self) -> str:
        """Etiqueta del choice ``tipo`` (p. ej. Autorización / Habilitación)."""
        return self.get_tipo_display()

    @property
    def fecha_fin_vigencia(self) -> date:
        if self.fecha_hasta:
            return self.fecha_hasta
        return self.fecha_expedicion + relativedelta(months=self.vigencia)

    def es_rango_valido_para_numero(self, numero: int) -> bool:

        return self.factura_inicial <= numero <= self.factura_final

    def esta_vigente(self, fecha: date) -> bool:

        return self.fecha_expedicion <= fecha <= self.fecha_fin_vigencia

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="numero_resolucion", titulo="Número de resolución"
            ),
            ExportarColumnaProp(
                llave="prefijo_facturacion", titulo="Prefijo de facturación"
            ),
            ExportarColumnaProp(
                llave="fecha_hasta", titulo="Fecha hasta", es_fecha=True
            ),
            ExportarColumnaProp(llave="clave_tecnica", titulo="Clave técnica"),
            ExportarColumnaProp(
                llave="tipo_documento.descripcion", titulo="Tipo de documento"
            ),
            ExportarColumnaProp(llave="bodega.descripcion", titulo="Bodega"),
            ExportarColumnaProp(
                llave="fecha_expedicion", titulo="Fecha de expedición", es_fecha=True
            ),
            ExportarColumnaProp(llave="vigencia", titulo="Vigencia"),
            ExportarColumnaProp(llave="factura_inicial", titulo="Factura inicial"),
            ExportarColumnaProp(llave="factura_final", titulo="Factura final"),
            ExportarColumnaProp(llave="tipo_display", titulo="Tipo"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="tipo_documento_codigo", titulo="Tipo de documento", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="bodega_descripcion", titulo="Bodega", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="numero_resolucion", titulo="Número de resolución", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_expedicion", titulo="Fecha de expedición", tipo=date
            ),
            CampoDescripcionTipoImportar(llave="vigencia", titulo="Vigencia", tipo=int),
            CampoDescripcionTipoImportar(
                llave="factura_inicial", titulo="Factura inicial", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="factura_final", titulo="Factura final", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="prefijo_facturacion", titulo="Prefijo de facturación", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_hasta", titulo="Fecha hasta", tipo=date
            ),
            CampoDescripcionTipoImportar(
                llave="clave_tecnica", titulo="Clave técnica", tipo=str
            ),
        ]
