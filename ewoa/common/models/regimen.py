# -*- coding: utf-8 -*-
from typing import List

from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    DescripcionCreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class Regimen(DescripcionCreateUpdateMixin):

    class Meta:
        app_label = "common"
        verbose_name = _("regimen")
        verbose_name_plural = _("regimenes")
        ordering = ["descripcion"]
        db_table = "ttp_regimen_fiscal"

    def __str__(self):
        return f"{self.descripcion}"

    def __repr__(self):
        return f"<Regimen(id={self.id}, descripcion={self.descripcion})>"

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
        ]
