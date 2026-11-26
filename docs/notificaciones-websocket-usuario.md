# Notificaciones WebSocket dirigidas a un usuario

## Resumen

Además del grupo por empresa (`empresa_{empresa_id}`), cada conexión WebSocket se suscribe al grupo **`usuario_{user_id}`**.

Sirve para avisos que solo debe ver quien originó el movimiento, sin cambios en el front: el mensaje sigue siendo tipo **`NOTIFICACION`** (toast existente).

## Cuándo se usa

| Caso | Destinatario | Función |
|------|--------------|---------|
| Fallo contabilización (`PENDIENTE_CONTABILIDAD`) | `documento.usuario` / `recibo.usuario` / `egreso.usuario` | `notificar_pendiente_contabilidad` |
| Contabilización exitosa (`INTERFAZADO`) | Mismo usuario del documento | `notificar_contabilizacion_exitosa` |
| Fallo al encolar (`PUBLICACION_FALLIDA` en outbox) | Mismo usuario del documento | `notificar_fallo_encolado_contabilidad` |
| Pagos, KDS, QR, etc. | Toda la empresa | `enviar_notificacion_empresa` (sin cambios) |

## Backend

**Conexión** (`NotificationConsumer.connect`):

- `empresa_{empresa_id}` — broadcast empresa (comportamiento anterior).
- `usuario_{user.id}` — solo ese usuario conectado.

**Envío dirigido** (`enviar_notificacion_usuario`):

```python
from ewoa.core.services.notification_service import enviar_notificacion_usuario

enviar_notificacion_usuario(
    user_id,
    "Título",
    "Mensaje",
    nivel="warning",
)
```

**Contabilidad** (`notificacion_contabilidad_service.py`):

- Resuelve `usuario_id` del documento origen en la BD tenant.
- Si no hay usuario en el documento → no envía (solo log).

## Front

**No requiere cambios.** `useWebSocket` ya procesa `NOTIFICACION` con `titulo`, `mensaje` y `nivel`.

## Limitaciones

- Solo llega si ese usuario tiene el WebSocket abierto en ese momento.
- Si el documento no tiene `usuario_id`, no hay notificación WS (el estado `2` en BD sigue siendo la fuente de verdad).
- Varias pestañas del mismo usuario reciben el aviso (mismo `user_id`).

## Pruebas

```bash
docker compose -f testing.local.yml -p erp-web-back-dev exec django python -m pytest \
  ewoa/contabilidad/tests/test_notificacion_contabilidad_service.py -q
```
