"""
Constantes para eventos de documentos electrónicos DIAN (recepción electrónica).

Códigos internos (Faclatam event_id) ↔ DIAN:
  1 Acuse recibido          → 030
  2 Reclamo                 → 031
  3 Recibo del bien/servicio → 032
  4 Aceptación expresa      → 033
  5 Aceptación tácita       → 034
"""

# Tipos de evento DIAN (valores numéricos)
ACUSE_RECIBIDO = 1
RECLAMO = 2
RECIBO_BIEN = 3
ACEPTACION_EXPRESA = 4
ACEPTACION_TACITA = 5

# Factura de compra (adquiriente): 1 → 2 → (3.1 | 3.2)  ≡  Acuse → Recibo → (Expresa | Reclamo)
EVENTOS_PERMITIDOS_COMPRA = frozenset(
    {ACUSE_RECIBIDO, RECIBO_BIEN, ACEPTACION_EXPRESA, RECLAMO}
)

# Factura de venta (emisor): solo aceptación tácita (si cumple requisitos)
EVENTOS_PERMITIDOS_VENTA = frozenset({ACEPTACION_TACITA})

# Secuencia sugerida compra (sin reclamo; el reclamo es alternativa a expresa)
SECUENCIA_OBLIGATORIA = [ACUSE_RECIBIDO, RECIBO_BIEN, ACEPTACION_EXPRESA]

# Eventos que requieren tipo_rechazo (solo RECLAMO)
EVENTOS_REQUIEREN_TIPO_RECHAZO = [RECLAMO]

# IDs de tipo rechazo (según catálogo ttp_dian_tipo_rechazo_evento)
# 1 Documento inconsistente, 2 Mercancía no entregada,
# 3 Mercancía parcialmente no entregada, 4 Servicio no prestado
TIPOS_RECHAZO_VALIDOS = [1, 2, 3, 4]

# Días hábiles que deben HABER TRANSCURRIDO tras el Recibo Bien (DIAN DC24e).
# No se cuenta el día del Recibo. Ejemplo: Recibo vie 21 → lun24, mar25, mié26
# son los 3 días; la aceptación tácita se habilita el jue 27 (días > 3).
DIAS_HABILES_ACEPTACION_TACITA = 3

MENSAJE_PLAZO_ACEPTACION_TACITA = (
    "Aún no han terminado de transcurrir los 3 días hábiles desde el Recibo "
    "del bien/servicio (regla DIAN DC24e). La Aceptación tácita se habilita "
    "el día hábil siguiente a esos 3 días."
)
