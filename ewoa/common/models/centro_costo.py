"""modelo para los centros de costos."""

from typing import List

from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

from ...core.models.mixins import (
    CampoDescripcionTipoImportar,
    DescripcionActivoCreateUpdateMixin,
)


@auditlog.register()
class CentroDeCosto(DescripcionActivoCreateUpdateMixin):
    """Modelo para los centros de costos."""

    class Meta:
        """Clase Meta."""

        app_label = "common"
        verbose_name = _("centro de costos")
        verbose_name_plural = _("centros de costos")
        ordering = ["descripcion"]
        db_table = "ttp_centro_de_costo"

    def __str__(self) -> str:
        return f"{self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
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
