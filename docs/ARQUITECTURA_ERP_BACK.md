# Mapa de arquitectura — ERP Web Back (`erp-web-back`)

Documento orientado al **backend Django** del ERP Oceanic. No describe el árbol de carpetas; resume **módulos**, **flujos**, **bases de datos** y **convenciones** del proyecto.

---

## 1. Visión general

`erp-web-back` es la API principal del ERP: inventario, POS, CxC/CxP, usuarios operativos, facturación electrónica, integraciones y notificaciones en tiempo real. Está construido con:

- **Django** + **Django REST Framework (DRF)** para la API REST (`/api/...`).
- **Django Channels** + **Redis** para WebSockets (`/ws/notificaciones/`).
- Modelo **multi-tenant por base de datos**: cada empresa (suscriptor) tiene su propia BD PostgreSQL; la BD **default** concentra login, metadatos de empresas y tablas compartidas de administración.

El front principal es **`erp-web-front`** (Vue). **`erp-web-admin-back`** es un servicio aparte: catálogo de suscriptores, planes, aprovisionamiento de BDs y algunos datos que el ERP consulta por HTTP interno.

### Organización conceptual (sin árbol de carpetas)

El repositorio se divide en dos bloques lógicos:

| Bloque | Rol |
|--------|-----|
| **`config/`** | Arranque del proyecto: `settings` por entorno, `urls` raíz, `api_router`, ASGI/WSGI, credenciales AWS |
| **`ewoa/`** | Código de negocio: una **app Django por dominio** (`inventory`, `pos`, `users`, …), cada una con el mismo patrón de capas (ver §4 y §9) |

Toda feature nueva de negocio vive en **`ewoa/<dominio>/`**. Lo transversal (tenant, planes, errores HTTP) vive en **`core`** y **`utils`**.

---

## 2. Bases de datos y multi-tenant

### 2.1 Dos niveles de datos

| Alias / rol | Contenido típico | Cuándo se usa |
|-------------|------------------|---------------|
| **`default`** | Usuarios de login (`users.User` con prefijo empresa), `SuscriptorEmpresa`, sesiones, tokens QR globales, índices admin compartidos | Login, cambio de empresa, endpoints `/api/internal/`, lectura de metadatos de tenant |
| **`empresa_<id>`** | Tablas operativas del ERP: inventario, documentos, POS, CxC, auditoría de empresa, etc. | Casi toda la API autenticada del día a día |

La configuración de `default` suele apuntar a la **misma BD que admin** (`ADMIN_DATABASE_URL` o `ADMIN_POSTGRES_*`). Las BDs de empresa se resuelven en runtime con credenciales por suscriptor (`bd_schema`, `bd_user_name`, password cifrada con Fernet).

Variables relevantes:

- `COMPANY_DB_HOST` / `COMPANY_DB_PORT`: host/puerto común para todas las BDs de empresa (típico RDS o PgBouncer en Docker).
- `POSTGRES_*`: conexión base / pruebas locales.

### 2.2 Cómo se elige la BD en cada request

1. **`DynamicDatabaseMiddleware`** (tras autenticación) guarda en *thread locals* el usuario, la `SuscriptorEmpresa` y el alias `empresa_<id>`.
2. **`DynamicDatabaseRouter`** (`DATABASE_ROUTERS`) redirige cada modelo ORM a `default` o a la BD de empresa según reglas fijas, por ejemplo:
   - `User` y `RestablecerPass` → **default**
   - `LogAcceso`, modelos de inventario, POS, etc. → **BD empresa**
   - `Suscriptor`, `SuscriptorEmpresa` → **default**
3. **`CompanyDbResolver` / `ensure_company_database`**: registra en `settings.DATABASES` la conexión dinámica `empresa_<id>` desencriptando credenciales del suscriptor.

Casos especiales sin login de usuario ERP:

- **QR público** (`pos_qr`): middleware fija tenant por token.
- **Webhooks WooCommerce**: middleware fija tenant por cabecera/ruta.
- **`/api/internal/`**: `InternalApiMiddleware` fuerza **default** (llamadas servicio-a-servicio desde admin).

### 2.3 Sincronización usuario ↔ BD empresa

Al crear o actualizar usuarios, **`sync_user_to_company_db`** replica la fila en la BD de la empresa para que FKs (logs, favoritos, audit) resuelvan el mismo `id`. El login sigue validando contra **default**.

### 2.4 Migraciones

- **`python manage.py migrate`**: aplica sobre la BD configurada como default (admin).
- **`python manage.py migrate_empresa [id]`**: aplica migraciones **solo** en la BD física de esa empresa, sin tocar otras. Imprescindible al desplegar cambios de esquema en tenants.

---

## 3. Flujo general: front → API → datos

```mermaid
flowchart LR
  subgraph cliente
    FE[erp-web-front Vue]
  end
  subgraph erp_back
    TRA[Traefik / ALB]
    DJ[Django + DRF]
    MW[Middleware tenant]
    RT[DynamicDatabaseRouter]
    CH[Channels / Redis]
  end
  subgraph datos
    ADM[(BD default / admin)]
    TEN[(BD empresa_N)]
  end
  subgraph admin_svc
    AB[erp-web-admin-back]
  end

  FE -->|HTTPS /api/ cookies CSRF| TRA
  TRA --> DJ
  DJ --> MW --> RT
  RT -->|login metadata| ADM
  RT -->|operación ERP| TEN
  FE -->|WSS /ws/notificaciones/| CH
  CH --> TEN
  DJ -->|ADMIN_API_BASE_URL token| AB
  AB --> ADM
```

### 3.1 Conexión del front (breve)

El front **no elige la BD**; solo llama al API con sesión (cookies) + CSRF.

- **Local**: `VITE_API_BASE_URL` → p. ej. `http://localhost:8085/api/`.
- **Producción CDN** (`erp.oceanicunno.com`): por defecto `https://apiv2.oceanicunno.com/api/` (ver `erp-web-front/src/config/apiBaseUrl.ts`).
- **Subdominio empresa** (`*.oceanicunno.com`): suele usar la URL del build o el mismo host con proxy al back.

WebSocket de notificaciones: mismo origen de cookies que el API cuando es posible; path fijo **`/ws/notificaciones/`**, alineado con `ewoa/core/websocket_urls.py` y `NotificationConsumer` (grupos `empresa_<id>`).

Autenticación API:

- **SessionAuthentication** (navegador) + **TokenAuthentication** (scripts/integraciones).
- Login: endpoints en `ewoa/users/api/views.py` (`LoginView`, Google, cambio de empresa `SwitchCompanyView`).

### 3.2 Rol de `erp-web-admin-back` (breve)

| Responsabilidad | Cómo lo usa el ERP back |
|-----------------|-------------------------|
| Alta de suscriptor / empresa, BD física, planes | El admin crea filas en BD admin; el ERP lee `SuscriptorEmpresa` en **default** |
| Login centralizado (según despliegue) | Usuarios en BD admin; prefijo `empresaId_` en username/email |
| Planes, folios, resultado de pago | Cliente HTTP `ewoa/core/services/admin_api_client.py` → `ADMIN_API_BASE_URL` + `ADMIN_SERVICE_TOKEN` → rutas `/api/internal/...` |
| Provisioning | Vistas en `ewoa/core/views/provisioning_views.py` coordinan con admin |

El ERP **no sustituye** al admin para gestión comercial de suscriptores; **consume** su API y comparte la BD admin como `default`.

---

## 4. Capas dentro de `erp-web-back`

Patrón habitual por dominio (app Django bajo `ewoa/`):

| Capa | Responsabilidad |
|------|-----------------|
| **`models/`** | Modelos ORM y reglas de datos |
| **`views/`** o **`api/views.py`** | ViewSets y APIViews DRF; validación HTTP, permisos |
| **`serializers/`** | Entrada/salida JSON, validaciones de campo |
| **`services/`** | Lógica de negocio, transacciones, orquestación (documentos, POS, integraciones) |
| **`errors/`** | Excepciones de dominio con códigos (`USR_xxxx`, etc.) |
| **`urls.py`** | Rutas adicionales fuera del router central |
| **`management/commands/`** | Tareas operativas (migraciones por empresa, carga WS, sync) |

La API REST se centraliza en **`config/api_router.py`** (`/api/...`) y se complementa con `include()` en `config/urls.py` por app (`inventory`, `pos`, etc.).

---

## 5. Responsabilidad de cada módulo (`ewoa.*`)

| Módulo | Responsabilidad principal |
|--------|---------------------------|
| **`core`** | Tenant (middleware, router, resolver BD), suscriptor/empresa en default, planes, configuración general, provisioning, habilitación DIAN, permisos de plan, WebSocket notificaciones, endpoints internos |
| **`users`** | Usuarios ERP, login/logout, permisos/grupos, favoritos, reset password, SSO/mensajería, sincronización a BD empresa |
| **`common`** | Catálogos transversales (país, ciudad, actividad económica, terceros base), tablas genéricas, versión API |
| **`inventory`** | Productos, bodegas, documentos de inventario/venta, consecutivos, Faclatam/DIAN, dashboard, adjuntos, WhatsApp (cliente microservicio) |
| **`pos`** | Punto de venta táctil, mesas, comandas, KDS, documentos POS, impresoras/monedero |
| **`pos_qr`** | Pedidos por QR sin login; índice de tokens en default, operación en BD empresa |
| **`cxc` / `cxp`** | Cuentas por cobrar y por pagar, interfaces con documentos, verificación de saldos |
| **`contabilidad`** | Plan de cuentas, comprobantes contables, reportes y cierres (BD empresa) |
| **`customers`** | Clientes / datos comerciales asociados al ERP |
| **`audit`** | Bitácora y middleware de auditoría en BD empresa |
| **`importer`** | Importación masiva desde Excel |
| **`ia`** | Chat/orquestador, consultas seguras SQL, integración con microservicio de IA |
| **`woocommerce`** | Conexión e-commerce, sync productos/pedidos, webhooks con tenant |
| **`pdf_templates`** | Plantillas PDF |
| **`utils`** | Subdominios Route53, XSS, handlers de error, helpers compartidos |

Apps de soporte Django: `audit`, `constance` (config en BD), `channels`, `rest_framework`, etc.

---

## 6. API, permisos y errores

### 6.1 REST

- Prefijo global: **`/api/`**.
- Router DRF en `config/api_router.py` (usuarios, bitácora, versión, etc.).
- Rutas por dominio: p. ej. `/api/inventario/...`, `/api/pos/...` (definidas en cada app).
- Paginación por defecto: 20 ítems; filtros con `django-filter`.
- Permisos: `IsAuthenticated` por defecto; muchos ViewSets añaden permisos Django (`users.add_user`, etc.) o **`PlanActivoPermission`** / validadores de plan en `core`.

### 6.2 Formato de errores

`EXCEPTION_HANDLER` → `ewoa.utils.exception_handler.exception_handler`. Las excepciones de negocio suelen devolver JSON estructurado:

```json
{
  "message": "...",
  "errors": [{ "code": "USR_0002", "message": "...", "solution": "...", "field": "..." }]
}
```

Errores de plan pueden incluir `is_plan_error` para que el front muestre banner de suscripción.

### 6.3 Endpoints internos (`/api/internal/`)

Llamados por **admin-back** u otros servicios con token de servicio. Siempre en BD **default**. Ejemplos: invalidar caché de BD empresa, notificar resultado de pago, registrar folios.

---

## 7. Tiempo real y colas

| Mecanismo | Uso |
|-----------|-----|
| **WebSocket** `NotificationConsumer` | Notificaciones UI, resultado de pago, eventos KDS, datos tercero; grupo `empresa_<empresa_id>` |
| **Redis** | Backend de `CHANNEL_LAYERS` |
| **SQS / Faclatam** (env) | Facturación electrónica asíncrona (callbacks) |

Prueba de carga WS in-process: `python manage.py ws_notificaciones_carga` (ver docstring del comando).

---

## 8. Integraciones externas (resumen)

| Integración | Dónde vive | Notas |
|-------------|------------|--------|
| **Admin API** | `admin_api_client.py` | `ADMIN_API_BASE_URL`, `ADMIN_SERVICE_TOKEN` |
| **Route53** | `utils/subdomain_service.py` | `DEFAULT_IP_DESTINO`, subdominios `*.oceanicunno.com` |
| **Faclatam / DIAN** | `inventory/views/faclatam.py`, servicios relacionados | Colas y callbacks |
| **WhatsApp** | `inventory/services/whatsapp_*` | Microservicio vía HTTP |
| **IA** | `ia/services/` | Orquestador + cliente microservicio |
| **Wompi / pagos** | Flujo admin → webhook → WS al front | |
| **Google OAuth** | `users` | Login social |

---

## 9. Convenciones usadas en el proyecto

Esta sección resume **cómo se escribe y se organiza el código** en `erp-web-back`. Junto con §4 (capas), define la “estructura” del back sin enumerar cada carpeta.

### 9.1 Organización por dominio

- **Una app Django = un bounded context** (`inventory`, `pos`, `cxc`, …) bajo `ewoa/`.
- Dentro de cada app, el flujo esperado es:

  **Request → View/ViewSet → Serializer (validar) → Service (reglas) → Model (persistir) → Response**

- **No** meter reglas de negocio largas en serializers ni en `save()` del modelo salvo validaciones propias del modelo.
- **Sí** usar **`services/`** para crear documentos, calcular totales, llamar microservicios, orquestar varios modelos.
- Vistas muy grandes existen (legado en inventario/POS); lo nuevo debería delegar en services.

### 9.2 API REST (DRF)

| Convención | Detalle |
|------------|---------|
| Prefijo | Todas las APIs públicas bajo **`/api/`** |
| Registro central | ViewSets comunes en `config/api_router.py` |
| Rutas de dominio | Cada app expone su `urls.py` (ej. `/api/inventario/...`) |
| CRUD | `ModelViewSet` o `ReadOnlyModelViewSet` cuando aplica |
| Acciones extra | `@action(detail=True/False, methods=[...])` en el ViewSet |
| Autenticación | Sesión (front) + Token (scripts); por defecto `IsAuthenticated` |
| Permisos | Permisos Django (`app.action_model`) y/o `PlanActivoPermission` en `core` |
| Paginación | `PageNumberPagination`, tamaño 20 |
| Filtros | `django-filter` en listados |
| Metadata FK | `FkMetadata` en `ewoa.core.api.serializers` para autocompletados |

### 9.3 Errores y respuestas al front

- Handler global: `ewoa.utils.exception_handler.exception_handler`.
- Por dominio, excepciones en **`errors/errores_<tema>.py`**, heredando de `APIException` (DRF).
- Códigos estables para el front, por prefijo de módulo: `USR_`, códigos de documento, QR, WooCommerce, etc.
- Formato habitual:

```json
{
  "message": "Resumen legible",
  "errors": [
    {
      "code": "MOD_0001",
      "message": "Qué falló",
      "solution": "Qué hacer",
      "field": "campo_opcional"
    }
  ]
}
```

- Restricciones de **plan/suscripción**: respuesta con `is_plan_error` (y a veces `code` tipo `plan_no_activo`) para que el front muestre banner o redirija a pago.
- Validaciones de serializer: `ValidationError` de DRF; el handler las normaliza cuando puede.

### 9.4 Base de datos y tenant

| Regla | Convención |
|-------|------------|
| Lectura de empresa | `SuscriptorEmpresa` siempre con `.using("default")` si se busca por id |
| Escritura operativa | Dejar que el **router** envíe a `empresa_<id>`; no hardcodear alias salvo casos excepcionales |
| Forzar admin | Rutas `/api/internal/` o flags de middleware → solo **default** |
| Transacción explícita | `tenant_transaction.atomic(using=...)` cuando el service recibe user y debe garantizar BD correcta |
| Usuario en dos BDs | Crear/actualizar en default + `sync_user_to_company_db` |
| Migraciones | Cambio de modelo → `migrate` (admin) + **`migrate_empresa`** en cada tenant |
| SQL crudo en empresa | Usar alias resuelto (`get_company_db_name`, `connections[alias]`) |

### 9.5 Modelos y datos maestros

- Muchos catálogos usan mixin **`ActivoModel`** (`activo=True/False`) en `core.models.mixins`.
- Import/export Excel: modelos que implementan **`ModeloImportableExportable`** (columnas export, campos import).
- Códigos y descripciones: validadores en `core.utils.validators` (`normalizar_codigo`, `validar_descripcion`, …).
- Nombres de tablas: prefijos por dominio (`inm_` inventario, etc.) según app.

### 9.6 Usuarios, empresas y sesión

- En BD **default**, `username` y `email` con prefijo **`{empresa_id}_`** (ej. `12_juan`, `12_correo@dominio.com`).
- UI y correos usan **correo base** sin prefijo (`username_sin_prefijo`, helpers en views/serializers).
- Un mismo correo en varias empresas: misma contraseña efectiva (hash compartido), `SwitchCompanyView`, correo de bienvenida según primer alta global.
- Cierre de sesión en otro dispositivo: código `SESSION_STARTED_ELSEWHERE` (consumido por el front).

### 9.7 Configuración y entornos

- **Base común**: `config/settings/base.py`.
- **Por entorno**: `local.py`, `production.py`, `test.py` (heredan de base).
- Secretos y URLs **solo en env** (`.env`, `.envs/.testing/.django`, variables en `testing.yml`).
- No commitear credenciales; `FERNET_KEY` para passwords de BD de empresas en admin.
- `DJANGO_SETTINGS_MODULE` típico en Docker: `config.settings.production` o `test`.

### 9.8 WebSockets y eventos

- Path único de notificaciones: **`/ws/notificaciones/`**.
- Enviar al grupo **`empresa_{empresa_id}`** con clave **`type`** en el payload (`notificacion`, `RESULTADO_PAGO`, `KDS_COMANDA`, …).
- El consumer mapea `type` del evento Channels al handler (`notificacion`, `resultado_pago`, …).
- El front normaliza `type` a mayúsculas al recibir.

### 9.9 Tests

- Framework: **pytest** + `pytest-django`.
- Factories: `factory_boy` en `ewoa/<app>/tests/factories.py`.
- Tests de API: cliente DRF o `APIClient` con usuario/empresa de factory.
- Tests de services: preferir unitarios con mocks de BD externa o `@pytest.mark.django_db`.
- CI (Azure): `migrate` + `pytest --create-db` contra settings de test.

### 9.10 Cómo añadir una funcionalidad (flujo recomendado)

1. Identificar **app** (`ewoa/<dominio>/`).
2. Modelo + migración (pensar si la tabla va a BD **empresa** — casi siempre sí).
3. Serializer(s) de entrada/salida.
4. Service con la regla de negocio.
5. ViewSet o APIView + registro en `urls` o `api_router`.
6. Excepciones en `errors/` con códigos estables.
7. Tests de service y, si aplica, test de API.
8. Desplegar: migrar admin + `migrate_empresa` en tenants.

### 9.11 Despliegue y operación

- Contenedores: `testing.yml` / `production.yml`; proceso ASGI para HTTP + WS.
- Delante: Traefik o ALB (`infrastructure/aws/balanceador-alb-asg-cpu.yaml`).
- Comandos útiles: `migrate_empresa`, `ws_notificaciones_carga` (prueba WS), scripts en `scripts/`.

---

## 10. Checklist mental para cambios

1. ¿El modelo vive en **default** o en **BD empresa**? → router / `using("default")`.
2. ¿La vista debe forzar default? → ruta bajo `/api/internal/` o `is_force_default_db_request`.
3. ¿Hay migración nueva? → `migrate` en admin + `migrate_empresa` por tenant.
4. ¿Afecta al front? → CORS/CSRF solo si entran por IP nueva; dominios suelen bastar.
5. ¿Notificación UI? → `channel_layer.group_send("empresa_<id>", {...})` con `type` que el consumer entienda.
6. ¿Nueva excepción? → clase en `errors/`, código documentado, mensaje + `solution` para el front.
