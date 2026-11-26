# 🧪 Guía para Probar Notificaciones WebSocket

## ✅ Estado Actual

El WebSocket está conectado correctamente:
- ✅ Usuario: `adminOceanic2`
- ✅ Empresa ID: `10`
- ✅ Grupo: `empresa_10`
- ✅ Conexión establecida y activa

## 🧪 Métodos de Prueba

### Método 1: Endpoint de Prueba (Recomendado)

Se creó un endpoint específico para probar notificaciones:

**Endpoint:** `POST /api/notificaciones/prueba/`

**Requisitos:**
- Usuario autenticado (sesión válida)
- Solo disponible en modo DEBUG/testing

**Ejemplo con curl:**
```bash
curl -X POST http://localhost:8085/api/notificaciones/prueba/ \
  -H "Content-Type: application/json" \
  -H "Cookie: sessionid=TU_SESSION_ID; test_cookiecsrf=TU_CSRF_TOKEN" \
  -H "X-CSRFToken: TU_CSRF_TOKEN" \
  -d '{
    "titulo": "Prueba de Notificación",
    "mensaje": "Esta es una notificación de prueba desde el endpoint",
    "nivel": "success"
  }'
```

**Ejemplo con JavaScript (desde la consola del navegador):**
```javascript
fetch('/api/notificaciones/prueba/', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'X-CSRFToken': document.cookie.match(/test_cookiecsrf=([^;]+)/)?.[1]
  },
  credentials: 'include',
  body: JSON.stringify({
    titulo: 'Prueba desde navegador',
    mensaje: 'Esta notificación debería aparecer inmediatamente',
    nivel: 'success'
  })
})
.then(r => r.json())
.then(data => console.log('✅ Notificación enviada:', data))
.catch(err => console.error('❌ Error:', err));
```

### Método 2: Django Shell

Desde el contenedor Django:

```bash
docker compose -f testing.yml -p erp-web-back-dev exec django python manage.py shell
```

Luego en el shell:
```python
from ewoa.core.services.notification_service import enviar_notificacion_empresa

# Enviar notificación a la empresa 10
enviar_notificacion_empresa(
    empresa_id=10,
    titulo="Prueba desde Shell",
    mensaje="Esta es una notificación de prueba enviada desde Django shell",
    nivel="success"
)

# Probar diferentes niveles
enviar_notificacion_empresa(10, "Éxito", "Operación completada", "success")
enviar_notificacion_empresa(10, "Error", "Algo salió mal", "error")
enviar_notificacion_empresa(10, "Advertencia", "Ten cuidado", "warning")
enviar_notificacion_empresa(10, "Info", "Información importante", "info")
```

### Método 3: Simular Callback de Faclatam

Si tienes un callback de Faclatam disponible, puedes simularlo:

```bash
curl -X POST http://localhost:8085/api/faclatam/callback/ \
  -H "Content-Type: application/json" \
  -H "X-Faclatam-Token: TU_TOKEN" \
  -d '{
    "sqs_message_id": "test-123",
    "company_id": 10,
    "response": {"status": "success"}
  }'
```

Esto debería enviar una notificación automáticamente cuando se procese el callback.

## 📋 Verificación

Después de enviar una notificación, deberías ver:

1. **En el navegador:**
   - Una notificación apareciendo en la esquina superior derecha
   - El mensaje y título que enviaste
   - El nivel de color correspondiente (verde=success, rojo=error, etc.)

2. **En los logs del servidor:**
   ```
   INFO: Notificación enviada al grupo empresa_10: [titulo]
   DEBUG: Notificación enviada vía WebSocket: [titulo]
   ```

3. **En la consola del navegador:**
   ```
   📩 Mensaje WebSocket recibido: {type: "NOTIFICACION", titulo: "...", mensaje: "...", nivel: "success"}
   ```

## 🐛 Troubleshooting

Si la notificación no aparece:

1. **Verificar que el WebSocket esté conectado:**
   - Abre la consola del navegador
   - Deberías ver: `🟢 WebSocket conectado exitosamente`

2. **Verificar logs del servidor:**
   ```bash
   docker compose -f testing.yml -p erp-web-back-dev logs django | grep -i "notificación\|websocket"
   ```

3. **Verificar que el usuario tenga empresa asignada:**
   - El endpoint de prueba verifica esto automáticamente
   - Si falla, verifica en Django admin que el usuario tenga `empresa` asignada

4. **Verificar que el empresa_id sea correcto:**
   - El WebSocket se conecta al grupo `empresa_{empresa_id}`
   - La notificación debe enviarse al mismo `empresa_id`

## 🎯 Prueba Rápida

La forma más rápida de probar es desde la consola del navegador (F12):

```javascript
// Copiar y pegar en la consola del navegador
fetch('/api/notificaciones/prueba/', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'X-CSRFToken': document.cookie.match(/test_cookiecsrf=([^;]+)/)?.[1] || ''
  },
  credentials: 'include',
  body: JSON.stringify({
    titulo: '🎉 ¡Funciona!',
    mensaje: 'Las notificaciones WebSocket están funcionando correctamente',
    nivel: 'success'
  })
})
.then(r => r.json())
.then(data => console.log('✅', data))
.catch(err => console.error('❌', err));
```
