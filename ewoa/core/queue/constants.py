"""Constantes del bus de eventos y outbox (HU-CTB-002)."""

from __future__ import annotations

# Dominio / área de negocio que consume o publica el evento (filtro en histórico).
DOMINIO_CONTABILIDAD = "contabilidad"
DOMINIO_NOTIFICACIONES = "notificaciones"
DOMINIO_SINCRONIZACION = "sincronizacion"

DOMINIO_EVENTO_COLA_CHOICES = (
    (DOMINIO_CONTABILIDAD, "Contabilidad"),
    (DOMINIO_NOTIFICACIONES, "Notificaciones"),
    (DOMINIO_SINCRONIZACION, "Sincronización"),
)
