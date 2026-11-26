"""
Destino HTTP para pull / envío (spec §8 conexion_destino).
"""

from __future__ import annotations

from django.db import models


class TipoAuthConexionDestino(models.TextChoices):
    NONE = "none", "Sin autenticación"
    API_KEY = "api_key", "API Key"
    BEARER = "bearer", "Bearer"
    BASIC = "basic", "Basic"


class MetodoHttpConexionDestino(models.TextChoices):
    GET = "GET", "GET"
    POST = "POST", "POST"


class IntegracionConexionDestino(models.Model):
    conexion = models.OneToOneField(
        "integraciones.IntegracionConexion",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="destino",
    )
    url_base = models.CharField(max_length=500)
    endpoint = models.CharField(max_length=300, blank=True, default="")
    metodo_http = models.CharField(
        max_length=8,
        choices=MetodoHttpConexionDestino.choices,
        default=MetodoHttpConexionDestino.GET,
    )
    tipo_auth = models.CharField(
        max_length=16,
        choices=TipoAuthConexionDestino.choices,
        default=TipoAuthConexionDestino.NONE,
    )
    credenciales_cifradas = models.TextField(blank=True, default="")
    paginacion = models.JSONField(default=dict, blank=True)
    ruta_datos = models.CharField(max_length=200, blank=True, default="")
    filtro_incremental = models.CharField(max_length=500, blank=True, default="")
    secreto_firma_cifrado = models.TextField(blank=True, default="")
    headers_extra = models.JSONField(default=list, blank=True)
    formato_cuerpo = models.CharField(max_length=16, blank=True, default="oceanic")
    plantilla_cuerpo = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "integracion_conexion_destino"
