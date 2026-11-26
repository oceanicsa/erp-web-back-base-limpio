# -*- coding: utf-8 -*-

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionCreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.core.utils.validators import validar_codigo, validar_descripcion


@auditlog.register()
class ActividadEconomica(CodigoDescripcionCreateUpdateMixin):
    codigo = models.SlugField(
        _("código"), max_length=50, unique=True, validators=[validar_codigo]
    )
    descripcion = models.CharField(
        _("descripción"), max_length=250, unique=False, validators=[validar_descripcion]
    )

    class Meta:
        app_label = "common"
        verbose_name = _("actividad económica")
        verbose_name_plural = _("actividades económicas")
        ordering = ["codigo"]
        db_table = "ttp_actividad_economica"

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    def __repr__(self):
        return f"<ActividadEconomica(id={self.id}, codigo={self.codigo}, descripcion={self.descripcion})>"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
        ]
