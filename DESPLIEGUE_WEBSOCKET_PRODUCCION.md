# Instrucciones de Despliegue WebSocket en Producción

## ✅ Cambios ya implementados

Los siguientes cambios ya están en la rama `feature/websocket-notifications` y listos para producción:

### Backend (`erp-web-back`)
- ✅ Migración a ASGI con Django Channels
- ✅ Configuración de `CHANNEL_LAYERS` con Redis
- ✅ Consumer de WebSocket (`NotificationConsumer`)
- ✅ Servicio de notificaciones (`enviar_notificacion_empresa`)
- ✅ Integración con callback de Faclatam
- ✅ Script de inicio actualizado a Uvicorn (`compose/production/django/start`)
- ✅ Dependencias agregadas (`channels`, `channels-redis`, `uvicorn`)
- ✅ Configuración de Traefik con middleware WebSocket

### Frontend (`erp-web-front`)
- ✅ Composable `useWebSocket.ts`
- ✅ Integración en `App.vue`
- ✅ Conexión automática al iniciar sesión

---

## 📋 Pasos para Desplegar en Producción

### 1. Conectar al servidor de producción

```bash
ssh usuario@servidor-produccion
```

### 2. Navegar al directorio del proyecto

```bash
cd /ruta/al/erp-web-back
```

### 3. Obtener los últimos cambios

```bash
# Asegúrate de estar en la rama correcta
git fetch origin
git checkout feature/websocket-notifications
# O si prefieres mergear a master/main:
# git checkout master
# git merge feature/websocket-notifications
```

### 4. Verificar variables de entorno

Asegúrate de que el archivo `.envs/.production/.django` tenga:

```bash
REDIS_URL=redis://redis:6379/0
# O la URL correcta de tu Redis en producción
```

### 5. Reconstruir y levantar los contenedores

```bash
# Si usas testing.yml (como mencionaste):
docker compose -f testing.yml -p erp-web-back-dev down

# Reconstruir las imágenes con los nuevos cambios
docker compose -f testing.yml -p erp-web-back-dev build --no-cache django

# Levantar los servicios
docker compose -f testing.yml -p erp-web-back-dev up -d
```

**Nota:** Si en producción usas `production.yml` en lugar de `testing.yml`, reemplaza `testing.yml` por `production.yml` en los comandos.

### 6. Verificar que Uvicorn está corriendo

```bash
docker compose -f testing.yml -p erp-web-back-dev logs django | grep -i uvicorn
```

Deberías ver algo como:
```
INFO:     Uvicorn running on http://0.0.0.0:8085
```

### 7. Verificar que Redis está disponible

```bash
docker compose -f testing.yml -p erp-web-back-dev exec redis redis-cli ping
```

Debería responder: `PONG`

### 8. Verificar logs de WebSocket

```bash
docker compose -f testing.yml -p erp-web-back-dev logs django | grep -i websocket
```

### 9. Verificar configuración de Traefik

Asegúrate de que `compose/production/traefik/traefik.yml` tenga el middleware `websocket-headers`:

```yaml
middlewares:
  websocket-headers:
    headers:
      Upgrade: "websocket"
      Connection: "Upgrade"
```

Y que esté aplicado a los routers:
```yaml
routers:
  web-router:
    middlewares:
      - websocket-headers
  web-secure-router:
    middlewares:
      - websocket-headers
```

### 10. Reiniciar Traefik (si es necesario)

```bash
docker compose -f testing.yml -p erp-web-back-dev restart traefik
```

---

## 🧪 Pruebas Post-Despliegue

### 1. Probar conexión WebSocket desde el navegador

1. Abre la aplicación frontend en el navegador
2. Inicia sesión
3. Abre la consola del navegador (F12)
4. Deberías ver: `WebSocket conectado exitosamente`

### 2. Probar notificación de prueba (si el endpoint está habilitado)

```bash
# Desde el servidor o localmente (con autenticación)
curl -X POST https://tu-dominio.com/api/notificaciones/enviar-prueba/ \
  -H "Authorization: Bearer TU_TOKEN" \
  -H "Content-Type: application/json"
```

### 3. Probar notificación real (callback de Faclatam)

- Realiza una consulta de eventos desde la aplicación
- Cuando llegue el callback, deberías recibir una notificación en tiempo real

---

## 🔍 Troubleshooting

### Error: WebSocket connection failed

**Posibles causas:**
1. Traefik no está configurado correctamente para WebSocket
2. El puerto 8085 no está expuesto correctamente
3. El middleware `websocket-headers` no está aplicado

**Solución:**
- Verifica los logs de Traefik: `docker compose logs traefik`
- Verifica que el servicio Django esté en `http://django:8085` en Traefik

### Error: Channel layer not available

**Posibles causas:**
1. Redis no está corriendo
2. `REDIS_URL` no está configurado correctamente
3. `CHANNEL_LAYERS` no está configurado en settings

**Solución:**
- Verifica Redis: `docker compose exec redis redis-cli ping`
- Verifica `REDIS_URL` en `.envs/.production/.django`
- Verifica logs de Django: `docker compose logs django | grep -i channel`

### Error: AttributeError: 'NoneType' object has no attribute 'group_add'

**Posibles causas:**
1. `CHANNEL_LAYERS` no está configurado correctamente
2. Redis no está disponible cuando se intenta conectar

**Solución:**
- Verifica la configuración de `CHANNEL_LAYERS` en `config/settings/production.py`
- Verifica que Redis esté corriendo antes de iniciar Django

### Uvicorn no está corriendo

**Posibles causas:**
1. El script `/start` no fue actualizado en la imagen Docker
2. La imagen no fue reconstruida

**Solución:**
- Reconstruye la imagen: `docker compose build --no-cache django`
- Verifica el contenido de `compose/production/django/start`

---

## 📝 Notas Importantes

1. **Puerto:** El servicio Django ahora corre en el puerto `8085` (no `8000`). Asegúrate de que Traefik apunte al puerto correcto.

2. **Redis:** WebSockets requieren Redis para funcionar. Asegúrate de que Redis esté corriendo y accesible.

3. **Workers:** Uvicorn está configurado con `--workers 5`. Ajusta según la capacidad de tu servidor.

4. **Timeout:** Se configuró `--timeout-keep-alive 120` para mantener conexiones WebSocket abiertas.

5. **Frontend:** Asegúrate de que el frontend también esté desplegado con los cambios de WebSocket.

---

## 🚀 Comandos Rápidos de Referencia

```bash
# Ver logs en tiempo real
docker compose -f testing.yml -p erp-web-back-dev logs -f django

# Reiniciar solo Django
docker compose -f testing.yml -p erp-web-back-dev restart django

# Ver estado de todos los servicios
docker compose -f testing.yml -p erp-web-back-dev ps

# Ejecutar shell de Django
docker compose -f testing.yml -p erp-web-back-dev exec django python manage.py shell

# Verificar configuración de Channel Layers desde Django shell
python manage.py shell
>>> from channels.layers import get_channel_layer
>>> channel_layer = get_channel_layer()
>>> print(channel_layer)
```

---

## ✅ Checklist Pre-Despliegue

- [ ] Código actualizado en la rama `feature/websocket-notifications`
- [ ] Variables de entorno configuradas (`REDIS_URL`)
- [ ] Redis corriendo y accesible
- [ ] Traefik configurado con middleware WebSocket
- [ ] Imágenes Docker reconstruidas
- [ ] Logs verificados (Uvicorn corriendo)
- [ ] Frontend desplegado con cambios de WebSocket
- [ ] Pruebas realizadas en ambiente de staging (si aplica)

---

## 📞 Soporte

Si encuentras problemas durante el despliegue, revisa:
1. Logs de Django: `docker compose logs django`
2. Logs de Traefik: `docker compose logs traefik`
3. Logs de Redis: `docker compose logs redis`
4. Consola del navegador para errores de WebSocket
