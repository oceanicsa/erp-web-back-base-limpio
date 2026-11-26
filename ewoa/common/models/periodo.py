from typing import List

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
    ExportarColumnaProp,
)


class EstadoPeriodoChoices(models.IntegerChoices):
    CERRADO = 0, _("Cerrado")
    ABIERTO = 1, _("Abierto")


@auditlog.register()
class Periodo(CreateUpdateMixin):

    anio = models.PositiveIntegerField(
        _("año"),
        validators=[MinValueValidator(2000), MaxValueValidator(3000)],
        null=False,
        blank=False,
    )
    mes = models.PositiveIntegerField(
        _("mes"),
        validators=[MinValueValidator(1), MaxValueValidator(13)],
        null=False,
        blank=False,
    )
    estado = models.IntegerField(
        _("estado"),
        choices=EstadoPeriodoChoices.choices,
        default=EstadoPeriodoChoices.ABIERTO,
        null=False,
        blank=False,
    )

    descripcion = models.CharField(
        _("descripción"),
        max_length=50,
        null=True,
        blank=True,
    )

    class Meta:
        """opcionales de la clase."""

        app_label = "common"
        ordering = ["-anio", "-mes"]
        verbose_name = _("periodo")
        verbose_name_plural = _("periodos")
        unique_together = [["anio", "mes"]]
        db_table = "ttp_periodo"
        indexes = [
            models.Index(fields=["anio", "mes"]),
        ]

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def estado_display(self) -> str:
        """Retorna el texto del estado en lugar del número."""
        return self.get_estado_display()

    def __repr__(self):
        return f"Periodo(id={self.id}, anio={self.anio}, mes={self.mes})"

    def __str__(self):
        return f"{self.anio} - {str(self.mes).zfill(2)}"

    def esta_cerrado(self) -> bool:
        """Verificar si el período está cerrado"""
        return self.estado == EstadoPeriodoChoices.CERRADO

    def esta_abierto(self) -> bool:
        """Verificar si el período está abierto"""
        return self.estado == EstadoPeriodoChoices.ABIERTO

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="anio", titulo="Año"),
            ExportarColumnaProp(llave="mes", titulo="Mes"),
            ExportarColumnaProp(llave="estado_display", titulo="Estado"),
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
            CampoDescripcionTipoImportar(llave="anio", titulo="Año", tipo=int),
            CampoDescripcionTipoImportar(llave="mes", titulo="Mes", tipo=int),
            CampoDescripcionTipoImportar(llave="estado", titulo="Estado", tipo=int),
        ]
