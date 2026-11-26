"""
Tipos de comprobante contable por empresa.
"""

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionCreateUpdateMixin,
    crear_campo_importar_con_choices,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class ClaseDocumentoComprobanteChoices(models.IntegerChoices):
    SALDOS_INICIALES = 100, _("Saldos Iniciales")
    CIERRE_ANIO = 101, _("Cierre de año")
    NOTA_CONTABLE = 102, _("Nota Contable")
    GASTOS_BANCARIOS = 103, _("Gastos Bancarios")
    NOTAS_BANCARIAS = 104, _("Notas Bancarias")
    REEMBOLSOS_CAJA_MENOR = 105, _("Reembolsos Caja Menor")
    DEPRECIACION = 106, _("Depreciación")
    NOMINA_DEVENGOS = 107, _("Nómina — devengos")
    NOMINA_PROVISIONES = 108, _("Nómina — provisiones")
    NOMINA_PARAFISCALES = 109, _("Nómina — parafiscales")
    ORIGEN_INVENTARIOS = 150, _("Origen Inventarios")


CLASES_DOCUMENTO_COMPROBANTE_VALIDAS = frozenset(
    choice.value for choice in ClaseDocumentoComprobanteChoices
)


@auditlog.register()
class TipoComprobante(CodigoDescripcionCreateUpdateMixin):
    """Catálogo de tipos de comprobante (ej.

    factura, nota crédito).
        Tabla: ctp_tipo_comprobante (BD empresa).
    """

    clase_documento = models.SmallIntegerField(
        _("clase de documento"),
        choices=ClaseDocumentoComprobanteChoices.choices,
        default=ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
    )
    tipo_de_documento = models.ForeignKey(
        "inventory.TipoDocumento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tipos_comprobante",
        verbose_name=_("tipo de documento inventario"),
        db_index=True,
    )
    cxc_recibo_de_caja = models.BooleanField(
        _("CxC recibo de caja"),
        default=False,
    )
    cxp_comprobante_de_egreso = models.BooleanField(
        _("CxP comprobante de egreso"),
        default=False,
    )
    pos_recibo_ingreso = models.BooleanField(
        _("POS recibo de ingreso"),
        default=False,
    )
    pos_recibo_egreso = models.BooleanField(
        _("POS recibo de egreso"),
        default=False,
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_tipo_comprobante"
        verbose_name = _("tipo de documento contabilidad")
        verbose_name_plural = _("tipos de documento contabilidad")
        ordering = ["codigo"]

    @property
    def clase_desc(self) -> str:
        return self.get_clase_documento_display()

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="codigo",
                titulo="Código",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
                ancho_porcentaje=30,
            ),
            ExportarColumnaProp(
                llave="clase_desc",
                titulo="Clase",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=8),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha actualización",
                es_fecha=True,
                ancho_porcentaje=20,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion",
                titulo="Descripción",
                tipo=str,
            ),
            crear_campo_importar_con_choices(
                "clase_documento",
                "Clase documento",
                ClaseDocumentoComprobanteChoices,
            ),
            CampoDescripcionTipoImportar(
                llave="activo",
                titulo="Activo",
                tipo=bool,
            ),
        ]
