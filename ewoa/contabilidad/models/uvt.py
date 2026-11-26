# -*- coding: utf-8 -*-
from typing import List

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, ExportarColumnaProp


@auditlog.register()
class Uvt(models.Model):
    """UVT por año fiscal (réplica desde admin). Solo consulta en tenant."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    anio = models.PositiveSmallIntegerField(
        _("año"),
        unique=True,
        db_index=True,
        validators=[MinValueValidator(1990), MaxValueValidator(2100)],
    )
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(0.000001)],
    )

    class Meta:
        app_label = "contabilidad"
        verbose_name = _("UVT")
        verbose_name_plural = _("UVTs")
        ordering = ["-anio"]
        db_table = "ttp_uvt"
        permissions = [
            ("uvt_export", _("Exportar UVT")),
            ("uvt_print", _("Imprimir UVT")),
        ]

    def __str__(self) -> str:
        return f"{self.anio} — {self.valor}"

    def __repr__(self) -> str:
        return f"Uvt(id={self.id}, anio={self.anio}, valor={self.valor})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="anio", titulo="Año"),
            ExportarColumnaProp(
                llave="valor",
                titulo="Valor",
                cantidad_decimales=0,
                es_numero_formateado=True,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(llave="anio", titulo="Año", tipo=int),
            CampoDescripcionTipoImportar(llave="valor", titulo="Valor", tipo=float),
        ]
