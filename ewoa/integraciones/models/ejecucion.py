"""
Historial de ejecuciones pull / envío.
"""

from __future__ import annotations

from django.db import models


class ModoEjecucionIntegracion(models.TextChoices):
    MANUAL = "manual", "Manual"
    PROGRAMADO = "programado", "Programado"
    API = "api", "API"
    PUSH = "push", "Push"


class ResultadoEjecucionIntegracion(models.TextChoices):
    EN_PROCESO = "en_proceso", "En proceso"
    EXITOSA = "exitosa", "Exitosa"
    PARCIAL = "parcial", "Parcial"
    FALLIDA = "fallida", "Fallida"


class IntegracionEjecucion(models.Model):
    id = models.BigAutoField(primary_key=True)
    conexion = models.ForeignKey(
        "integraciones.IntegracionConexion",
        on_delete=models.CASCADE,
        related_name="ejecuciones",
    )
    modo_ejecucion = models.CharField(
        max_length=16,
        choices=ModoEjecucionIntegracion.choices,
        default=ModoEjecucionIntegracion.MANUAL,
    )
    usuario_id = models.IntegerField(null=True, blank=True)
    inicio = models.DateTimeField(auto_now_add=True)
    fin = models.DateTimeField(null=True, blank=True)
    resultado = models.CharField(
        max_length=16,
        choices=ResultadoEjecucionIntegracion.choices,
        default=ResultadoEjecucionIntegracion.EN_PROCESO,
    )
    total = models.PositiveIntegerField(default=0)
    exitosos = models.PositiveIntegerField(default=0)
    fallidos = models.PositiveIntegerField(default=0)
    omitidos = models.PositiveIntegerField(default=0)
    alcance = models.JSONField(default=dict, blank=True)
    respuesta_partner = models.JSONField(default=dict, blank=True)
    error_general = models.TextField(blank=True, default="")
    trace_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "integracion_ejecucion"
        ordering = ["-inicio"]


class ResultadoEjecucionItemIntegracion(models.TextChoices):
    OK = "ok", "Ok"
    RECHAZADO = "rechazado", "Rechazado"
    FALLIDO = "fallido", "Fallido"


class AccionEjecucionItemIntegracion(models.TextChoices):
    CREADO = "creado", "Creado"
    ACTUALIZADO = "actualizado", "Actualizado"
    ENVIADO = "enviado", "Enviado"
    OMITIDO = "omitido", "Omitido"
    CONSULTADO = "consultado", "Consultado"


class IntegracionEjecucionItem(models.Model):
    id = models.BigAutoField(primary_key=True)
    ejecucion = models.ForeignKey(
        IntegracionEjecucion,
        on_delete=models.CASCADE,
        related_name="items",
    )
    secuencia = models.PositiveIntegerField(default=0)
    referencia = models.CharField(max_length=120, blank=True, default="")
    registro_id = models.BigIntegerField(null=True, blank=True)
    accion = models.CharField(
        max_length=16,
        choices=AccionEjecucionItemIntegracion.choices,
        default=AccionEjecucionItemIntegracion.OMITIDO,
    )
    resultado = models.CharField(
        max_length=16,
        choices=ResultadoEjecucionItemIntegracion.choices,
        default=ResultadoEjecucionItemIntegracion.FALLIDO,
    )
    error_codigo = models.CharField(max_length=64, blank=True, default="")
    error_detalle = models.TextField(blank=True, default="")
    respuesta_partner = models.JSONField(default=dict, blank=True)
    datos_origen = models.JSONField(default=dict, blank=True)
    mensaje_id = models.UUIDField(null=True, blank=True)
    duracion_ms = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        db_table = "integracion_ejecucion_item"
        ordering = ["secuencia"]
