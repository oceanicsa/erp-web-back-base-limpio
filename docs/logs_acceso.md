# Sistema de Logs de Acceso al Sistema

## Descripción

Se ha implementado un sistema completo de logs de acceso que registra automáticamente todos los intentos de login y logout al sistema. Este sistema utiliza la infraestructura de auditoría existente (`ewoa.audit`) para mantener un registro detallado de todas las actividades de autenticación.

**✅ IMPORTANTE: Ahora captura TODOS los accesos, incluyendo el admin de Django**
**✅ NUEVO: User Agent se guarda en todos los accesos (logins y logouts)**
**✅ NUEVO: Estadísticas por dispositivo y navegador**
**✅ NUEVO: Campo user_id disponible en todas las respuestas**

## Funcionalidades Implementadas

### 1. Logs Automáticos de Acceso

El sistema registra automáticamente:

- **Logins exitosos** (credenciales normales, Google OAuth, **y admin de Django**)
- **Logouts** (desde cualquier fuente)
- **Timestamp** exacto de cada acción
- **Método de autenticación** utilizado
- **User Agent** del navegador/dispositivo
- **ID del usuario** para identificación única

### 2. Información del User Agent

El sistema ahora captura y analiza el User Agent para proporcionar:

#### **Tipos de Dispositivo Detectados:**
- **Desktop**: Computadoras de escritorio y laptops
- **Mobile**: Teléfonos móviles (Android, iPhone)
- **Tablet**: Tablets (iPad, Android tablets)

#### **Navegadores Detectados:**
- **Chrome**: Google Chrome
- **Firefox**: Mozilla Firefox
- **Safari**: Apple Safari
- **Edge**: Microsoft Edge
- **Opera**: Opera Browser
- **Otro**: Otros navegadores no identificados

#### **Ejemplo de User Agent:**
```
Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36
```
- **Sistema**: Linux x86_64
- **Navegador**: Chrome 137
- **Dispositivo**: Desktop

### 4. Cobertura Completa de Accesos

#### **Antes (solo API):**
- ✅ Logins desde API REST
- ❌ Logins desde admin de Django
- ❌ Logins desde otras fuentes

#### **Ahora (completo):**
- ✅ Logins desde API REST
- ✅ Logins desde admin de Django
- ✅ Logins desde cualquier otra fuente
- ✅ Logouts desde cualquier fuente
- ✅ User Agent en todos los accesos

### 5. Endpoints de API para Consulta de Logs

#### 5.1 Logs de Acceso Específicos
```
GET /api/bitacora/accesos/
```

**Parámetros de consulta:**
- `fecha_inicial`: Fecha de inicio (YYYY-MM-DD) - **Opcional**
- `fecha_final`: Fecha de fin (YYYY-MM-DD) - **Opcional**
- `usuario`: Filtrar por nombre de usuario - **Opcional**
- `tipo_acceso`: Tipo de acceso a filtrar - **Opcional**
  - `login`: Solo logins exitosos
  - `logout`: Solo logouts
  - `todos`: Todos los tipos (por defecto)

**Ejemplo de uso:**
```bash
# Obtener todos los accesos (sin filtros)
GET /api/bitacora/accesos/

# Obtener accesos de un usuario específico
GET /api/bitacora/accesos/?usuario=juan

# Obtener accesos con filtros de fecha
GET /api/bitacora/accesos/?fecha_inicial=2024-01-01&fecha_final=2024-01-07

**Respuesta:**
```json
{
  "count": 150,
  "next": "http://localhost:8000/api/bitacora/accesos/?page=2",
  "previous": null,
  "results": [
    {
      "id": 123,
      "username": "juan",
      "user_id": 456,
      "tipo_acceso": "Login Exitoso",
      "fecha_hora": "2024-01-15 10:30:45",
      "detalles": "Inicio de sesión exitoso",
      "user_agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36...",
      "timestamp": "2024-01-15T10:30:45Z"
    }
  ]
}
```

#### 5.2 Estadísticas de Accesos (Mejoradas)
```
GET /api/bitacora/estadisticas_accesos/
```

**Parámetros:**
- `dias`: Número de días hacia atrás para analizar (por defecto: 30)

**Respuesta:**
```json
{
    "estadisticas_diarias": [
        {
            "fecha": "2024-01-01",
            "total_accesos": 50,
            "accesos_exitosos": 45,
            "logouts": 42
        }
    ],
    "top_usuarios_accesos": [
        {
            "actor__username": "admin",
            "actor__id": 1,
            "total_accesos": 150
        }
    ],
    "top_usuarios_logouts": [
        {
            "actor__username": "admin",
            "actor__id": 1,
            "total_logouts": 145
        }
    ],
    "estadisticas_dispositivos": {
        "desktop": 150,
        "mobile": 45,
        "tablet": 12
    },
    "estadisticas_navegadores": {
        "Chrome": 120,
        "Firefox": 35,
        "Safari": 25,
        "Edge": 15,
        "Otro": 12
    },
    "resumen_general": {
        "total_accesos": 207,
        "total_logouts": 195,
        "accesos_exitosos": 200,
        "ratio_logout_acceso": 0.94
    },
    "periodo_dias": 30
}
```

#### 5.3 Búsqueda General de Bitácora (Mejorada)
```
GET /api/bitacora/buscar/
```

**Nuevos parámetros:**
- `tipo_acceso`: Filtrar por tipo de acceso (login, logout)

### 6. Estructura de Datos de los Logs

Cada log de acceso incluye:

```json
{
    "id": 123,
    "username": "juan",
    "user_id": 456,
    "tipo_acceso": "Login Exitoso",
    "fecha_hora": "2024-01-01 10:30:45",
    "detalles": "Login exitoso para usuario juan",
    "user_agent": "Mozilla/5.0 (X11; Linux x86_64)...",
    "timestamp": "2024-01-01T10:30:45Z"
}
```

### 7. Tipos de Acceso Registrados

- **Login Exitoso**: Acceso exitoso con credenciales normales
- **Login Google**: Acceso exitoso con Google OAuth
- **Login Admin**: Acceso exitoso desde el admin de Django
- **Logout**: Cierre de sesión desde cualquier fuente

## Implementación Técnica

### 1. Middleware de Auditoría

El sistema utiliza el `AuditMiddleware` existente que:
- Asocia el usuario autenticado con todas las acciones
- Registra la información en cada log

### 2. Signals de Django

Se han agregado signal receivers que capturan **TODOS** los accesos:

```python
@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    # Captura logins exitosos de cualquier fuente
    # Incluye user_agent en additional_data

@receiver(user_logged_out)
def log_user_logout(sender, request, user, **kwargs):
    # Captura logouts de cualquier fuente
    # Incluye user_agent en additional_data
```

### 3. Vistas de Autenticación Mejoradas

Se han modificado las vistas de login/logout para registrar logs:

- `LoginView`: Registra logins exitosos
- `LogoutView`: Registra cierres de sesión
- `GoogleLoginView`: Registra logins con Google OAuth

### 4. Serializers Especializados

- `LogEntrySerializer`: Serializer general con campos adicionales
- `LogAccesoSerializer`: Serializer específico para logs de acceso con user_agent

### 5. Funciones de Análisis de User Agent

```python
def detect_device_type(user_agent):
    # Detecta: mobile, tablet, desktop

def detect_browser(user_agent):
    # Detecta: Chrome, Firefox, Safari, Edge, Opera, Otro
```

## Configuración

### Permisos Requeridos

Para acceder a los logs de acceso, el usuario debe tener el permiso:
```
core.view_logentry
```

### Configuración de Logging

El sistema utiliza la configuración de logging existente en `settings/base.py` y `settings/production.py`.

## Uso en el Frontend

### Ejemplo de Consulta de Logs

```javascript
// Obtener logs de acceso de hoy
const response = await fetch('/api/bitacora/accesos/?fecha_inicial=2024-01-01&fecha_final=2024-01-01', {
    headers: {
        'Authorization': `Bearer ${token}`,
        'Content-Type': 'application/json'
    }
});

const logs = await response.json();
console.log(logs.results);

// Cada log incluye información completa
logs.results.forEach(log => {
    console.log(`Usuario: ${log.username} (ID: ${log.user_id})`);
    console.log(`Tipo: ${log.tipo_acceso}`);
    console.log(`User Agent: ${log.user_agent}`);
});
```

### Ejemplo de Estadísticas

```javascript
// Obtener estadísticas de los últimos 7 días
const response = await fetch('/api/bitacora/estadisticas_accesos/?dias=7', {
    headers: {
        'Authorization': `Bearer ${token}`,
        'Content-Type': 'application/json'
    }
});

const stats = await response.json();
console.log(stats.estadisticas_diarias);
console.log(stats.estadisticas_dispositivos);
console.log(stats.estadisticas_navegadores);
```

## Seguridad

### Información Sensible

- Las contraseñas nunca se registran en los logs
- No se registran IPs por privacidad
- **User Agent se registra para auditoría de seguridad**

### Retención de Datos

Los logs se mantienen indefinidamente en la base de datos. Para optimizar el rendimiento, se recomienda:

1. Implementar limpieza periódica de logs antiguos
2. Configurar índices en la base de datos para las consultas frecuentes
3. Considerar el uso de particionamiento de tablas para logs muy antiguos

## Monitoreo y Alertas

### Logs Críticos a Monitorear

2. **Patrones de acceso inusuales**
3. **Accesos desde usuarios no autorizados**
4. **Accesos desde dispositivos/navegadores sospechosos**

## Mantenimiento

### Limpieza de Logs Antiguos

```python
# Ejemplo de script para limpiar logs antiguos
from datetime import datetime, timedelta
from ewoa.audit.models import LogEntry

# Eliminar logs de más de 1 año
fecha_limite = datetime.now() - timedelta(days=365)
LogEntry.objects.filter(timestamp__lt=fecha_limite).delete()
```

### Optimización de Consultas

```python
# Índices recomendados para la tabla LogEntry
# - timestamp (para filtros de fecha)
# - actor (para filtros de usuario)
# - changes (para filtros de tipo de acceso)
# - additional_data (para consultas de user_agent)
```

## Funcionalidades Futuras

### Posibles Mejoras

1. **Alertas automáticas** por patrones sospechosos
2. **Dashboard de seguridad** con métricas en tiempo real
3. **Exportación de logs** en formatos específicos (CSV, Excel)
4. **Análisis de patrones** de acceso por hora del día
5. **Integración con sistemas de SIEM** para análisis avanzado
6. **Geolocalización** de accesos (si se requiere en el futuro)
7. **Análisis de comportamiento** de usuarios
8. **Reportes automáticos** de seguridad

## Conclusión

El sistema de logs de acceso implementado proporciona una solución completa y robusta para el monitoreo y auditoría de accesos al sistema. Con las nuevas funcionalidades de User Agent y estadísticas detalladas, se puede realizar un análisis profundo de los patrones de acceso y detectar posibles amenazas de seguridad.

La implementación es escalable, segura y fácil de mantener, proporcionando información valiosa para la administración del sistema y la seguridad de la información. 