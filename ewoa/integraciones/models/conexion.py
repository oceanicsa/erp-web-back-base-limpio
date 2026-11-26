"""
Configuración de conexión Entrada/Salida por empresa (tenant).
"""

from __future__ import annotations

import uuid
from typing import List

from django.db import models

from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class ModoIntegracionConexion(models.TextChoices):
    SALIDA = "salida", "Salida"
    ENTRADA = "entrada", "Entrada"


class MetodoIntegracionConexion(models.TextChoices):
    PUSH = "push", "Push"
    PULL = "pull", "Pull"
    API = "api", "API lectura"


class EstadoIntegracionConexion(models.TextChoices):
    BORRADOR = "borrador", "Borrador"
    ACTIVA = "activa", "Activa"
    PAUSADA = "pausada", "Pausada"
    ERROR = "error", "Error"
    REVOCADA = "revocada", "Revocada"


class FrecuenciaProgramacionConexion(models.TextChoices):
    DIARIO = "diario", "Diario"
    SEMANAL = "semanal", "Semanal"
    INTERVALO = "intervalo", "Intervalo"


class AlcanceEnvioConexion(models.TextChoices):
    CAMBIOS = "cambios", "Cambios desde último envío"
    COMPLETO = "completo", "Catálogo completo"


def dias_semana_programacion_defecto() -> List[int]:
    """Convención UI: 0=domingo … 6=sábado."""
    return [1, 2, 3, 4, 5, 6, 0]


class IntegracionConexion(CreateUpdateMixin):
    """
    Metadatos de una conexión (spec §8 ``conexion`` simplificado).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    modo = models.CharField(
        max_length=16,
        choices=ModoIntegracionConexion.choices,
        default=ModoIntegracionConexion.ENTRADA,
    )
    entidad = models.CharField(max_length=40, db_index=True)
    metodo = models.CharField(
        max_length=16,
        choices=MetodoIntegracionConexion.choices,
        default=MetodoIntegracionConexion.PUSH,
    )
    nombre = models.CharField(max_length=120)
    estado = models.CharField(
        max_length=16,
        choices=EstadoIntegracionConexion.choices,
        default=EstadoIntegracionConexion.ACTIVA,
    )
    credencial_client_id = models.CharField(max_length=64, db_index=True, blank=True)
    esquema_version = models.CharField(max_length=32, blank=True, default="v1")
    filtros_alcance = models.JSONField(default=dict, blank=True)
    cursor = models.JSONField(default=dict, blank=True)
    activo = models.BooleanField(default=True, verbose_name="activo")
    programacion_habilitada = models.BooleanField(default=False)
    programacion_hora = models.TimeField(null=True, blank=True)
    programacion_cada_dias = models.PositiveSmallIntegerField(default=1)
    programacion_ultima_ejecucion = models.DateField(null=True, blank=True)
    programacion_frecuencia = models.CharField(
        max_length=16,
        choices=FrecuenciaProgramacionConexion.choices,
        default=FrecuenciaProgramacionConexion.DIARIO,
    )
    programacion_dias_semana = models.JSONField(
        default=dias_semana_programacion_defecto,
        blank=True,
    )
    programacion_zona_horaria = models.CharField(
        max_length=64,
        default="America/Bogota",
        blank=True,
    )
    envio_alcance = models.CharField(
        max_length=16,
        choices=AlcanceEnvioConexion.choices,
        default=AlcanceEnvioConexion.CAMBIOS,
    )

    class Meta:
        db_table = "integracion_conexion"
        verbose_name = "Conexión de integración"
        verbose_name_plural = "Conexiones de integración"
        indexes = [
            models.Index(fields=["modo", "entidad", "estado"]),
        ]

    def __str__(self) -> str:
        return f"{self.nombre} ({self.entidad}/{self.modo})"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []
