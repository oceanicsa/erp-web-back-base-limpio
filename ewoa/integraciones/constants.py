"""
Constantes de la pasarela de integraciones.
"""

from __future__ import annotations

# Operaciones (comandos asíncronos)
OPERACION_DOCUMENTOS_CREAR = "documentos.crear"
OPERACION_TERCEROS_CREAR = "terceros.crear"
OPERACION_PRODUCTOS_CREAR = "productos.crear"
OPERACION_RECIBOS_CAJA_CREAR = "recibos_caja.crear"

# Scopes (espacio en credencial; lectura Salida + mensajes)
SCOPE_DOCUMENTOS_CREAR = "documentos.crear"
SCOPE_DOCUMENTOS_LEER = "documentos.leer"
SCOPE_TERCEROS_CREAR = "terceros.crear"
SCOPE_TERCEROS_LEER = "terceros.leer"
SCOPE_PRODUCTOS_CREAR = "productos.crear"
SCOPE_PRODUCTOS_LEER = "productos.leer"
SCOPE_RECIBOS_CAJA_CREAR = "recibos_caja.crear"
SCOPE_RECIBOS_CAJA_LEER = "recibos_caja.leer"
SCOPE_MENSAJES_LEER = "mensajes.leer"

SCOPE_TODOS = frozenset(
    {
        SCOPE_DOCUMENTOS_CREAR,
        SCOPE_DOCUMENTOS_LEER,
        SCOPE_TERCEROS_CREAR,
        SCOPE_TERCEROS_LEER,
        SCOPE_PRODUCTOS_CREAR,
        SCOPE_PRODUCTOS_LEER,
        SCOPE_RECIBOS_CAJA_CREAR,
        SCOPE_RECIBOS_CAJA_LEER,
        SCOPE_MENSAJES_LEER,
    }
)

SCOPE_DEFECTO_CREDENCIAL = (
    f"{SCOPE_DOCUMENTOS_CREAR} {SCOPE_TERCEROS_CREAR} "
    f"{SCOPE_RECIBOS_CAJA_CREAR} {SCOPE_MENSAJES_LEER}"
)

# Listado Salida
SALIDA_PAGE_SIZE_DEFECTO = 50
SALIDA_PAGE_SIZE_MAX = 200

# Event bus
EVENT_PROCESAR_MENSAJE = "integracion.procesar_mensaje"
EVENT_ENTREGAR_WEBHOOK = "integracion.entregar_webhook"

# Ventana de validez de X-Timestamp (segundos)
FIRMA_VENTANA_SEGUNDOS = 300

# Reintentos transitorios (minutos)
REINTENTO_MINUTOS = (1, 5, 15, 60)
MAX_INTENTOS_TRANSITORIOS = len(REINTENTO_MINUTOS)
BLOQUEO_PROCESO_MINUTOS = 5

# Webhook
WEBHOOK_TIMESTAMP_MAX_EDAD_SEG = 300
