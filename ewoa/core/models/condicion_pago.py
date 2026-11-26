# -*- coding: utf-8 -*-
from datetime import date
from time import strftime
from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionModelUnico,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class CondicionPago(CodigoDescripcionModelUnico):
    """Modelo Condiciones de pago."""

    dias = models.PositiveSmallIntegerField(_("días"), default=0)

    class Meta:
        app_label = "core"
        verbose_name = _("condición de pago")
        verbose_name_plural = _("condiciones de pago")

    def __str__(self):
        return f"{self.codigo} - {self.descripcion} - {self.dias}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código", ancho_porcentaje=20),
            ExportarColumnaProp(
                llave="descripcion", titulo="Descripción", ancho_porcentaje=70
            ),
            ExportarColumnaProp(
                llave="dias",
                titulo="Días",
                ancho_porcentaje=10,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="dias", titulo="Días", tipo=int),
        ]
