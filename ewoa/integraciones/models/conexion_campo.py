"""Mapeo de campos origen → Oceanic (spec §8 conexion_campo)."""

from __future__ import annotations

import uuid

from django.db import models


class TipoOrigenConexionCampo(models.TextChoices):
    CAMPO = "campo", "Campo en JSON origen"
    FIJO = "fijo", "Valor fijo"
    EQUIVALENCIA = "equivalencia", "Tabla de equivalencias"


class IntegracionConexionCampo(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conexion = models.ForeignKey(
        "integraciones.IntegracionConexion",
        on_delete=models.CASCADE,
        related_name="campos",
    )
    campo_oceanic = models.CharField(max_length=80)
    obligatorio = models.BooleanField(default=False)
    habilitado = models.BooleanField(default=True)
    tipo_origen = models.CharField(
        max_length=16,
        choices=TipoOrigenConexionCampo.choices,
        default=TipoOrigenConexionCampo.CAMPO,
    )
    origen = models.CharField(max_length=300, blank=True, default="")
    equivalencias = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "integracion_conexion_campo"
        constraints = [
            models.UniqueConstraint(
                fields=("conexion", "campo_oceanic"),
                name="integracion_conexion_campo_uq",
            ),
        ]
