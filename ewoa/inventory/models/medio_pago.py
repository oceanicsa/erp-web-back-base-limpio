from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionActivoModel,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class MedioDePago(CodigoDescripcionActivoModel):
    contado = models.BooleanField(_("es contado"), default=True)

    class Meta:
        app_label = "inventory"
        verbose_name = _("medio de pago")
        verbose_name_plural = _("medios de pago")

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self) -> str:
        return f"{self.codigo} - {self.descripcion}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="contado", titulo="Contado"),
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
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="contado", titulo="Contado", tipo=bool),
        ]
