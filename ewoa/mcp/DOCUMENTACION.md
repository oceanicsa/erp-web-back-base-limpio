# Documentación del Servidor MCP — Oceanic ERP

> **Módulo:** `ewoa.mcp`  
> **Proyecto:** `erp-web-back` (Django)  
> **Nombre del servidor:** `oceanic-erp`  
> **Última revisión del protocolo soportada:** `2026-07-28`

---

## Índice

1. [Visión general](#1-visión-general)
2. [Estructura de carpetas](#2-estructura-de-carpetas)
3. [Arquitectura y capas](#3-arquitectura-y-capas)
4. [Configuración](#4-configuración)
5. [Endpoints HTTP](#5-endpoints-http)
6. [Protocolo MCP / JSON-RPC](#6-protocolo-mcp--json-rpc)
7. [Flujo de una petición](#7-flujo-de-una-petición)
8. [Autenticación OAuth 2.0](#8-autenticación-oauth-20)
9. [Seguridad y permisos](#9-seguridad-y-permisos)
10. [Tools (herramientas)](#10-tools-herramientas)
11. [Resources (recursos)](#11-resources-recursos)
12. [Selectores y acceso a datos](#12-selectores-y-acceso-a-datos)
13. [Modelos de base de datos](#13-modelos-de-base-de-datos)
14. [Auditoría y throttling](#14-auditoría-y-throttling)
15. [Registro de tools y resources](#15-registro-de-tools-y-resources)
16. [Multi-tenant (empresa)](#16-multi-tenant-empresa)
17. [Tests](#17-tests)
18. [Cómo extender el servidor](#18-cómo-extender-el-servidor)
19. [Diagramas de flujo](#19-diagramas-de-flujo)
20. [Referencias](#20-referencias)

---

## 1. Visión general

### 1.1 ¿Qué es?

El servidor MCP (**Model Context Protocol**) expone datos del ERP Oceanic a asistentes de IA (ChatGPT, Claude, etc.) de forma **solo lectura**. Implementa:

- **Transporte HTTP** con mensajes **JSON-RPC 2.0**
- **OAuth 2.0** con PKCE, refresh tokens y metadatos RFC 8414 / RFC 9728
- **Tools** — acciones consultables por el modelo (`buscar_productos`, `consultar_facturas`, …)
- **Resources** — esquemas y muestras de datos (`erp://productos`, `erp://terceros`, …)

### 1.2 Principios de diseño

| Principio | Descripción |
|-----------|-------------|
| **Solo lectura** | Ningún tool modifica datos del ERP |
| **Sin estado** | Desde la revisión `2026-07-28` no hay sesiones MCP; cada `POST` es autocontenido |
| **Doble barrera** | Scope OAuth **y** permiso Django del usuario deben coincidir |
| **Tenant fijo** | La empresa se fija en el consentimiento OAuth y viaja en el JWT |
| **Aislamiento** | Consultas van a la BD de la empresa, no a `default` |

### 1.3 Versiones de protocolo soportadas

| Versión | Handshake `initialize` | Headers espejo obligatorios |
|---------|------------------------|----------------------------|
| `2025-06-18` | Sí | No (opcionales si llegan) |
| `2025-11-25` | Sí | No (opcionales si llegan) |
| `2026-07-28` | No (`server/discover`) | Sí (`Mcp-Method`, `Mcp-Name`) |

Constante por defecto: `PROTOCOL_VERSION = "2026-07-28"` en `constants.py`.

---

## 2. Estructura de carpetas

```
ewoa/mcp/
├── apps.py                    # Registro de tools/resources al arrancar Django
├── constants.py               # Scopes, URIs, límites, metadatos de consentimiento
├── urls.py                    # Rutas MCP + OAuth + well-known
├── views.py                   # Vista principal POST /mcp/
│
├── protocol/                  # Capa de protocolo MCP
│   ├── dispatcher.py          # Enrutado JSON-RPC → manejadores
│   ├── envelope.py            # Respuestas JSON-RPC ok/error
│   ├── errores.py             # Códigos y excepciones MCP
│   ├── headers.py             # Validación Mcp-Method, Mcp-Name, Origin
│   └── versiones.py           # Negociación de revisión del protocolo
│
├── oauth/                     # Authorization Server
│   ├── autorizacion.py        # GET/POST /oauth/authorize + pantalla consentimiento
│   ├── token.py               # POST /oauth/token (code + refresh)
│   ├── registro.py            # POST /oauth/register (DCR RFC 7591)
│   ├── revoke.py              # POST /oauth/revoke
│   ├── refresh.py             # Emisión y canje de refresh tokens
│   ├── jwt.py                 # Firma/verificación JWT RS256
│   ├── revocacion.py          # Lista de JTIs revocados (Redis)
│   ├── metadata.py            # .well-known OAuth
│   └── util.py                # Helpers OAuth
│
├── registry/                  # Catálogos en memoria
│   ├── tools.py               # Registro y filtrado por scopes
│   └── resources.py           # Registro y filtrado por scopes
│
├── tools/                     # Implementación de tools
│   ├── base.py                # Clase abstracta McpTool
│   ├── productos.py
│   ├── terceros.py
│   ├── movimientos.py
│   ├── cartera.py
│   ├── catalogos.py
│   ├── detalle.py
│   └── analisis.py
│
├── resources/                 # Implementación de resources
│   ├── base.py                # Clase abstracta McpResource
│   ├── productos.py
│   ├── terceros.py
│   ├── vendedores.py
│   ├── formas_pago.py
│   ├── facturas.py
│   ├── cartera.py
│   └── existencias.py
│
├── selectors/                 # Consultas ORM (solo lectura)
│   ├── productos.py
│   ├── terceros.py
│   ├── documentos.py
│   ├── cartera.py
│   ├── cxp.py
│   ├── catalogos.py
│   ├── analisis.py
│   ├── inventario.py
│   ├── tercero_resumen.py
│   └── cartera_filtros.py
│
├── schemas/                   # Esquemas JSON para resources
│   ├── productos.py
│   ├── terceros.py
│   ├── documentos.py
│   ├── cartera.py
│   ├── catalogos.py
│   └── inventario.py
│
├── context/
│   └── ejecucion.py           # McpExecutionContext (usuario, empresa, scopes)
│
├── security/
│   ├── scopes.py              # Claims JWT → contexto + activación BD tenant
│   ├── throttling.py          # Rate limit Redis por token y empresa
│   └── periodos.py            # Resolución de periodos relativos (este_mes, etc.)
│
├── services/
│   └── auditoria_service.py   # Persistencia de bitácora de tools/call
│
├── models/
│   ├── cliente.py             # McpClient (OAuth client)
│   ├── conexion.py            # McpConexion (consentimiento usuario-cliente-empresa)
│   ├── refresh.py             # McpRefreshToken
│   └── auditoria.py           # McpAuditEntry (en BD de empresa)
│
├── utils/
│   ├── paginacion.py          # offset/limite para listados
│   └── db_schema.py             # Introspección de esquema para resources
│
├── templates/mcp/
│   └── consentimiento.html    # Pantalla de consentimiento OAuth
│
├── management/commands/
│   └── apply_mcp_oauth_default.py
│
├── migrations/
│   └── 0001_initial.py
│
└── tests/                     # Suite de pruebas del módulo
    ├── test_endpoint.py
    ├── test_dispatcher.py
    ├── test_autorizacion.py
    ├── test_token.py
    ├── test_tool_*.py
    └── ...
```

---

## 3. Arquitectura y capas

### 3.1 Diagrama de capas

```
┌─────────────────────────────────────────────────────────────┐
│  Cliente MCP (ChatGPT, Claude, Cursor, …)                   │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTPS + Bearer JWT
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  CAPA HTTP          views.py, urls.py                       │
│  - Validación Origin, JSON, headers MCP                     │
│  - Auth Bearer → contexto                                   │
│  - Throttling                                               │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  CAPA PROTOCOLO     protocol/dispatcher.py                  │
│  - initialize / server/discover                             │
│  - tools/list, tools/call                                 │
│  - resources/list, resources/read                         │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  CAPA REGISTRO      registry/tools.py, registry/resources.py│
│  - Filtrado por scopes OAuth                                │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  CAPA DOMINIO       tools/*, resources/*                    │
│  - Validación permisos Django                               │
│  - Orquestación de selectores                               │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  CAPA DATOS         selectors/*                             │
│  - QuerySets ORM contra BD de la empresa                    │
└─────────────────────────────────────────────────────────────┘
```

### 3.2 Responsabilidad por carpeta

| Carpeta | Responsabilidad | No debe hacer |
|---------|-----------------|---------------|
| `views.py` | HTTP, auth, auditoría, errores HTTP | Lógica de negocio ERP |
| `protocol/` | JSON-RPC, versiones, headers | Consultas ORM |
| `oauth/` | Flujo OAuth, JWT, consentimiento | Consultas ERP |
| `tools/` | Contrato MCP + permisos + respuesta | SQL directo |
| `selectors/` | Lectura ORM optimizada | Validación OAuth |
| `models/` | Persistencia OAuth y auditoría | Lógica de tools |
| `security/` | Contexto, límites, periodos | Declaración de tools |

---

## 4. Configuración

Variables en `config/settings/base.py`:

| Variable | Default | Descripción |
|----------|---------|-------------|
| `MCP_PERMITIR_ANONIMO` | `False` | Permite llamar `/mcp/` sin Bearer (solo dev) |
| `MCP_ORIGENES_PERMITIDOS` | `chatgpt.com`, `claude.ai` | Validación header `Origin` |
| `MCP_RESOURCE_URL` | `http://localhost:8085/mcp` | Audiencia JWT (RFC 8707) |
| `MCP_ISSUER_URL` | `http://localhost:8085` | Emisor OAuth/JWT |
| `MCP_OAUTH_LOGIN_URL` | `ERP_LOGIN_URL` | Login Vue del ERP para authorize |
| `MCP_JWT_PRIVATE_KEY` | *(vacío)* | Clave RSA privada para firmar tokens |
| `MCP_JWT_PUBLIC_KEY` | *(vacío)* | Clave RSA pública para verificar |
| `MCP_ACCESS_TOKEN_MINUTOS` | `15` | Vigencia access token |
| `MCP_REFRESH_TOKEN_DIAS` | `30` | Vigencia refresh token |

### 4.1 Integración en Django

- **App instalada:** `ewoa.mcp` (vía `McpConfig`)
- **URLs:** `config/urls.py` incluye `path("", include("ewoa.mcp.urls"))`
- **Arranque:** `McpConfig.ready()` registra todos los tools y resources

---

## 5. Endpoints HTTP

### 5.1 Endpoint MCP principal

| Ruta | Método | Vista | Descripción |
|------|--------|-------|-------------|
| `/mcp/` o `/mcp` | `POST` | `McpEndpointView` | Mensajes JSON-RPC del protocolo MCP |

### 5.2 OAuth y metadatos

| Ruta | Método | Descripción |
|------|--------|-------------|
| `/.well-known/oauth-protected-resource` | GET | Metadatos del recurso protegido (RFC 9728) |
| `/.well-known/oauth-protected-resource/{ruta}` | GET | Variante con sufijo de `MCP_RESOURCE_URL` |
| `/.well-known/oauth-authorization-server` | GET | Metadatos del AS (RFC 8414) |
| `/.well-known/openid-configuration` | GET | Alias del authorization server |
| `/oauth/register` | POST | Registro dinámico de cliente (RFC 7591) |
| `/oauth/authorize` | GET/POST | Autorización + consentimiento |
| `/oauth/token` | POST | Canje de código / refresh token |
| `/oauth/revoke` | POST | Revocación de tokens |

---

## 6. Protocolo MCP / JSON-RPC

### 6.1 Formato de petición

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "buscar_productos",
    "arguments": { "texto": "laptop", "limite": 10 },
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28"
    }
  }
}
```

### 6.2 Métodos implementados

| Método JSON-RPC | Handler | Descripción |
|-----------------|---------|-------------|
| `initialize` | `_manejar_initialize` | Handshake (revisiones ≤ 2025-11-25) |
| `notifications/initialized` | `_manejar_initialized` | Cierre handshake (notificación, sin respuesta) |
| `server/discover` | `_manejar_server_discover` | Descubrimiento sin handshake (2026-07-28) |
| `tools/list` | `_manejar_tools_list` | Lista tools según scopes |
| `tools/call` | `_manejar_tools_call` | Ejecuta un tool |
| `resources/list` | `_manejar_resources_list` | Lista resources según scopes |
| `resources/read` | `_manejar_resources_read` | Lee contenido de un resource |
| `prompts/list` | `_manejar_prompts_list` | Siempre `[]` (no implementado) |

### 6.3 Headers HTTP del protocolo

| Header | Obligatorio (2026-07-28) | Función |
|--------|------------------------|---------|
| `Mcp-Protocol-Version` | Recomendado | Revisión del protocolo |
| `Mcp-Method` | Sí | Espejo de `method` del cuerpo |
| `Mcp-Name` | Sí en `tools/call`, `resources/read` | Espejo de `params.name` o `params.uri` |
| `Authorization` | Sí (salvo anon) | `Bearer <access_token>` |

### 6.4 Códigos de error

| Código | Nombre | HTTP típico |
|--------|--------|-------------|
| `-32700` | `PARSE_ERROR` | 400 |
| `-32600` | `PETICION_INVALIDA` | 400 |
| `-32601` | `METODO_NO_ENCONTRADO` | 404 |
| `-32602` | `PARAMETROS_INVALIDOS` | 400 |
| `-32603` | `ERROR_INTERNO` | 500 |
| `-32020` | `HEADERS_NO_COINCIDEN` | 400 |
| `-32001` | `PERMISO_DENEGADO` | 403 |
| `-32002` | `LIMITE_EXCEDIDO` | 429 |

### 6.5 Formato de respuesta exitosa (`tools/call`)

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "content": [{ "type": "text", "text": "Resumen legible para el modelo..." }],
    "structuredContent": { "productos": [...], "paginacion": {...} },
    "isError": false
  }
}
```

---

## 7. Flujo de una petición

### 7.1 Secuencia (`POST /mcp/`)

1. **Validar `Origin`** contra `MCP_ORIGENES_PERMITIDOS`
2. **Parsear JSON** del cuerpo
3. **Detectar notificación** — si no hay clave `id`, responder `202` sin cuerpo
4. **Validar headers MCP** — versión, espejo method/name
5. **Construir contexto** — Bearer JWT → `McpExecutionContext`
6. **Throttling** — cupo por `jti` y por `empresa_id` (Redis)
7. **Despachar** — `despachar(metodo, parametros, contexto)`
8. **Auditar** — si es `tools/call`, registrar en `McpAuditEntry`
9. **Responder** — sobre JSON-RPC con `respuesta_ok` o `respuesta_error`

### 7.2 Modo anónimo (desarrollo)

Si `MCP_PERMITIR_ANONIMO=True` y no hay `Authorization`, se usa `_ContextoAnonimo` con scopes vacíos. Útil para pruebas locales; **no usar en producción**.

---

## 8. Autenticación OAuth 2.0

### 8.1 Flujo completo

```
Cliente MCP                    Authorization Server (ERP)
     │                                    │
     │  1. GET /.well-known/...           │
     │ ─────────────────────────────────► │
     │  2. Metadatos OAuth                  │
     │ ◄───────────────────────────────── │
     │                                    │
     │  3. POST /oauth/register (opcional)│
     │ ─────────────────────────────────► │
     │  4. client_id                      │
     │ ◄───────────────────────────────── │
     │                                    │
     │  5. GET /oauth/authorize + PKCE    │
     │ ─────────────────────────────────► │
     │  6. Login ERP (si no hay sesión)   │
     │  7. Pantalla consentimiento        │
     │  8. Redirect ?code=...&iss=...     │
     │ ◄───────────────────────────────── │
     │                                    │
     │  9. POST /oauth/token              │
     │     code + code_verifier           │
     │ ─────────────────────────────────► │
     │ 10. access_token + refresh_token   │
     │ ◄───────────────────────────────── │
     │                                    │
     │ 11. POST /mcp/ Bearer token        │
     │ ─────────────────────────────────► │
     │ 12. JSON-RPC result                │
     │ ◄───────────────────────────────── │
```

### 8.2 PKCE

- Método obligatorio: **S256**
- El `code_challenge` se guarda en Redis con el código de autorización (5 min)
- El código se **borra al primer canje** (anti-replay)

### 8.3 Claims del JWT (access token)

| Claim | Contenido |
|-------|-----------|
| `iss` | `MCP_ISSUER_URL` |
| `sub` | ID del usuario ERP |
| `aud` | `MCP_RESOURCE_URL` |
| `client_id` | Cliente OAuth |
| `empresa_id` | Tenant fijado en consentimiento |
| `scope` | Scopes concedidos (espacio-separados) |
| `jti` | ID único del token (revocación) |
| `iat`, `exp` | Emisión y expiración |

### 8.4 Scopes OAuth

| Scope | Dominio |
|-------|---------|
| `erp:productos:read` | Catálogo, precios, existencias |
| `erp:terceros:read` | Clientes y proveedores |
| `erp:movimientos:read` | Facturas, vendedores, formas de pago |
| `erp:cartera:read` | CxC y CxP |

### 8.5 Pantalla de consentimiento

- Template: `templates/mcp/consentimiento.html`
- Muestra scopes con metadatos de `ETIQUETAS_SCOPES`
- Lista tools/resources disponibles por categoría (`CATEGORIAS_FUNCIONES`)
- El usuario elige empresa (normalmente la suya) y acepta/rechaza

---

## 9. Seguridad y permisos

### 9.1 Modelo de doble barrera

```
Acceso efectivo = Scope OAuth ∩ Permiso Django del usuario
```

- **Scope OAuth:** concedido en consentimiento; filtra qué tools/resources aparecen en `tools/list`
- **Permiso Django:** verificado en cada tool/resource (`contexto.exigir_permiso(...)`)

Ejemplo: scope `erp:productos:read` + permiso `inventory.view_producto`.

### 9.2 Contexto de ejecución

Clase `McpExecutionContext` (`context/ejecucion.py`):

| Campo | Descripción |
|-------|-------------|
| `usuario` | Instancia `User` activa |
| `empresa_id` | ID de empresa del token |
| `client_id` | Cliente OAuth |
| `scopes` | `frozenset` de scopes |
| `jti` | ID del access token |

Métodos: `exigir_scope()`, `exigir_permiso()`, `tiene_permiso()`.

### 9.3 Throttling (Redis)

| Clave | Límite | Ventana |
|-------|--------|---------|
| `token:{jti}` | 60 req | 60 s |
| `empresa:{empresa_id}` | 600 req | 60 s |

Al exceder: error `-32002` + header `Retry-After`.

### 9.4 Revocación

- JTIs revocados en Redis (`mcp:revocado:{jti}`)
- TTL = vigencia máxima del access token
- `verificar_access_token` en `oauth/revocacion.py` combina firma + lista negra

### 9.5 Validación de origen

- Clientes no-navegador pueden omitir `Origin`
- Si llega, debe estar en `MCP_ORIGENES_PERMITIDOS`
- Lista mal configurada (string en vez de list) → error 500 interno

---

## 10. Tools (herramientas)

### 10.1 Contrato base (`tools/base.py`)

Toda tool hereda `McpTool` e implementa:

```python
class MiTool(McpTool):
    nombre = "mi_tool"
    descripcion = "..."
    esquema_entrada = { ... }  # JSON Schema
    scope_requerido = "erp:productos:read"
    permisos_requeridos = ("inventory.view_producto",)

    def ejecutar(self, argumentos, contexto) -> dict:
        return {"datos": {...}, "resumen": "texto para el modelo"}
```

### 10.2 Catálogo registrado

#### Productos

| Tool | Scope | Descripción breve |
|------|-------|-------------------|
| `buscar_productos` | `erp:productos:read` | Búsqueda con filtros y paginación |
| `obtener_producto` | `erp:productos:read` | Ficha completa por ID |
| `consultar_existencias` | `erp:productos:read` | Saldos por bodega |
| `analizar_productos` | `erp:productos:read` | Estadísticas del catálogo |

#### Terceros

| Tool | Scope | Descripción breve |
|------|-------|-------------------|
| `buscar_terceros` | `erp:terceros:read` | Búsqueda clientes/proveedores |
| `obtener_tercero` | `erp:terceros:read` | Ficha + resumen opcional |
| `analizar_terceros` | `erp:terceros:read` | Conteos por ciudad, tipo, etc. |

#### Movimientos

| Tool | Scope | Descripción breve |
|------|-------|-------------------|
| `consultar_facturas` | `erp:movimientos:read` | Listado FV/FC con filtros |
| `obtener_factura` | `erp:movimientos:read` | Cabecera + líneas |
| `analizar_documentos` | `erp:movimientos:read` | Agregaciones ventas/compras |
| `analizar_vendedores` | `erp:movimientos:read` | Rendimiento vendedores |
| `analizar_formas_pago` | `erp:movimientos:read` | Mix de medios de pago |

#### Cartera

| Tool | Scope | Descripción breve |
|------|-------|-------------------|
| `consultar_cartera` | `erp:cartera:read` | Saldos CxC/CxP |
| `analizar_cartera` | `erp:cartera:read` | Antigüedad, rankings |

#### Catálogos

| Tool | Scope | Descripción breve |
|------|-------|-------------------|
| `listar_formas_pago` | `erp:movimientos:read` | Medios de pago activos |
| `listar_vendedores` | `erp:movimientos:read` | Vendedores activos |

### 10.3 Paginación

- **Default:** 50 filas (`LIMITE_FILAS_POR_DEFECTO`)
- **Máximo:** 500 filas (`LIMITE_FILAS_MAXIMO`)
- Parámetros: `offset`, `limite`
- Metadatos en respuesta: `paginacion.hay_mas`, `paginacion.cantidad`, etc.

### 10.4 Periodos relativos

Tools de análisis aceptan `periodo` con valores como:

- `hoy`, `ayer`, `esta_semana`, `este_mes`, `mes_pasado`
- `ultimos_30_dias`, `este_trimestre`, `este_anio`, `anio_pasado`

Resolución en `security/periodos.py`.

---

## 11. Resources (recursos)

### 11.1 Contrato base (`resources/base.py`)

```python
class MiResource(McpResource):
    uri = "erp://mi-recurso"
    nombre = "..."
    descripcion = "..."
    mime_type = "application/json"
    scope_requerido = "erp:productos:read"

    def leer(self, contexto) -> dict:
        return { "esquema": ..., "muestra": [...] }
```

### 11.2 URIs registradas

| URI | Constante | Contenido |
|-----|-----------|-----------|
| `erp://productos` | `URI_PRODUCTOS` | Esquema + muestra catálogo |
| `erp://terceros` | `URI_TERCEROS` | Esquema + muestra terceros |
| `erp://vendedores` | `URI_VENDEDORES` | Listado referencia |
| `erp://formas-pago` | `URI_FORMAS_PAGO` | Medios de pago |
| `erp://facturas-venta` | `URI_FACTURAS_VENTA` | Esquema FV |
| `erp://facturas-compra` | `URI_FACTURAS_COMPRA` | Esquema FC |
| `erp://cartera-cxc` | `URI_CARTERA_CXC` | Esquema CxC |
| `erp://cartera-cxp` | `URI_CARTERA_CXP` | Esquema CxP |
| `erp://existencias` | `URI_EXISTENCIAS` | Esquema inventario |

### 11.3 Propósito

Los resources dan al modelo **contexto estructural** (tablas, campos, relaciones) sin ejecutar consultas pesadas. Complementan los tools de búsqueda/análisis.

---

## 12. Selectores y acceso a datos

### 12.1 Patrón

```
Tool.ejecutar()
    → selector_*.buscar() / listar() / analizar()
    → QuerySet en BD de empresa
    → serializar_*() → dict JSON
```

### 12.2 Reglas

- **Solo lectura** — `selectors/` no hace `save()`, `create()`, `update()`
- **Alias de BD** — los querysets usan el alias activado por `ensure_company_database()`
- **Permisos** — los selectores asumen que el tool ya validó permisos; algunos omiten campos sensibles (ej. precios)

### 12.3 Schemas

`schemas/` define estructuras JSON estáticas (`ESQUEMA_COMPLETO`) embebidas en resources para documentar tablas del ERP al modelo.

---

## 13. Modelos de base de datos

### 13.1 Tablas en BD `default`

| Modelo | Tabla | Descripción |
|--------|-------|-------------|
| `McpClient` | `mcp_cliente` | Clientes OAuth registrados |
| `McpConexion` | `mcp_conexion` | Consentimiento usuario + cliente + empresa |
| `McpRefreshToken` | *(ver models/refresh.py)* | Refresh tokens hasheados |

### 13.2 Tablas en BD de empresa

| Modelo | Tabla | Descripción |
|--------|-------|-------------|
| `McpAuditEntry` | `mcp_auditoria` | Bitácora de `tools/call` |

> `usuario_id` y `empresa_id` en auditoría son enteros, **no FK**, porque `User` y `SuscriptorEmpresa` viven en otra base de datos.

### 13.3 McpConexion

- `unique_together`: `(usuario, cliente, empresa_id)`
- `revocada_en IS NULL` → conexión activa
- `scopes` → texto espacio-separado

---

## 14. Auditoría y throttling

### 14.1 Qué se audita

Solo llamadas `tools/call` autenticadas:

| Campo | Descripción |
|-------|-------------|
| `tool` | Nombre del tool |
| `argumentos` | JSON sanitizado (password/token → `***`) |
| `filas_devueltas` | Tamaño de primera lista en `structuredContent` |
| `duracion_ms` | Tiempo de ejecución |
| `exitoso` | `True` / `False` |
| `mensaje_error` | Si falló |
| `jti` | Token usado |

### 14.2 Política de fallos

La auditoría **nunca tumba la respuesta**. Errores al guardar se loguean con `logger.exception`.

---

## 15. Registro de tools y resources

### 15.1 Punto de entrada

`apps.py` → `McpConfig.ready()`:

```python
registro_tools.registrar(BuscarProductos())
registro_resources.registrar(ResourceProductos())
# ... todos los demás
```

### 15.2 API del registro

```python
# tools
registrar(tool: McpTool) -> None
obtener(nombre: str) -> McpTool | None
listar_para(scopes: frozenset[str]) -> list[McpTool]

# resources
registrar(recurso: McpResource) -> None
obtener(uri: str) -> McpResource | None
listar_para(scopes: frozenset[str]) -> list[McpResource]
```

### 15.3 Filtrado por scopes

Un tool aparece en `tools/list` solo si **todos** sus `scopes_necesarios()` están en el token.

---

## 16. Multi-tenant (empresa)

### 16.1 Activación de BD

En `security/scopes.py` → `construir_contexto()`:

1. Valida usuario activo y `empresa_id` del JWT
2. `ensure_company_database(empresa)` — enruta ORM a BD del tenant
3. `set_current_user(usuario)` — thread-local para middleware interno

### 16.2 Por qué la vista es síncrona

El endpoint MCP usa vista **síncrona** (no async) para atravesar el middleware de BD dinámica del ERP sin trabajo adicional.

### 16.3 Empresa inmutable

La empresa se elige en `/oauth/authorize` y queda en el JWT. El cliente **no puede cambiar de tenant** sin re-autorizar.

---

## 17. Tests

Ubicación: `ewoa/mcp/tests/`

| Archivo | Cubre |
|---------|-------|
| `test_endpoint.py` | POST /mcp/ integración |
| `test_dispatcher.py` | Métodos JSON-RPC |
| `test_autorizacion.py` | Flujo OAuth authorize |
| `test_token.py` | Canje de código |
| `test_tool_*.py` | Cada familia de tools |
| `test_resources.py` | Lectura de resources |
| `test_throttling.py` | Rate limits |
| `test_aislamiento_tenant.py` | Separación entre empresas |
| `test_headers.py` | Validación Mcp-* |
| `test_versiones.py` | Negociación de protocolo |

Ejecutar (desde `erp-web-back`):

```bash
python manage.py test ewoa.mcp
```

---

## 18. Cómo extender el servidor

### 18.1 Agregar un tool nuevo

1. Crear clase en `tools/mi_dominio.py` heredando `McpTool`
2. Implementar `ejecutar()` usando selectores existentes o nuevos
3. Agregar selector en `selectors/` si hace falta lógica ORM
4. Registrar en `apps.py` → `registro_tools.registrar(MiTool())`
5. Agregar entrada en `ETIQUETAS_TOOLS` (`constants.py`) para consentimiento
6. Escribir test en `tests/test_tool_mi_dominio.py`

### 18.2 Agregar un resource nuevo

1. Definir URI en `constants.py`
2. Crear schema en `schemas/` si aplica
3. Crear clase en `resources/` heredando `McpResource`
4. Registrar en `apps.py`
5. Agregar `ETIQUETAS_RESOURCES`

### 18.3 Agregar un scope nuevo

1. Añadir a `SCOPES_SOPORTADOS` y `ETIQUETAS_SCOPES` en `constants.py`
2. Asignar `scope_requerido` en tools/resources afectados
3. Actualizar metadatos OAuth (`metadata.py` los expone automáticamente)

### 18.4 Checklist de seguridad

- [ ] Tool es solo lectura
- [ ] `permisos_requeridos` definidos
- [ ] Selector no filtra por empresa manualmente (confía en BD activa)
- [ ] Argumentos validados / límites de paginación
- [ ] Sin datos sensibles en auditoría
- [ ] Test de permiso faltante y scope faltante

---

## 19. Diagramas de flujo

### 19.1 `tools/call` interno

```mermaid
sequenceDiagram
    participant C as Cliente MCP
    participant V as McpEndpointView
    participant D as dispatcher
    participant R as registry/tools
    participant T as McpTool
    participant S as selectors
    participant A as auditoria_service

    C->>V: POST /mcp/ tools/call
    V->>V: validar Origin, JSON, headers
    V->>V: verificar JWT → contexto
    V->>V: throttling
    V->>D: despachar(tools/call, params, ctx)
    D->>R: obtener(name)
    R-->>D: McpTool
    D->>D: validar scopes
    D->>T: ejecutar(arguments, ctx)
    T->>T: exigir_permiso()
    T->>S: consulta ORM
    S-->>T: datos
    T-->>D: {datos, resumen}
    D-->>V: content + structuredContent
    V->>A: registrar_llamada()
    V-->>C: JSON-RPC result
```

### 19.2 Capas de autorización

```mermaid
flowchart TD
    A[Petición tools/call] --> B{Bearer válido?}
    B -->|No| C[401 + WWW-Authenticate]
    B -->|Sí| D{Scope en token?}
    D -->|No| E[403 scope faltante]
    D -->|Sí| F{Permiso Django?}
    F -->|No| G[403 permiso faltante]
    F -->|Sí| H[Ejecutar selector]
    H --> I[Respuesta 200]
```

---

## 20. Referencias

### 20.1 Archivos clave del código

| Archivo | Rol |
|---------|-----|
| `views.py` | Entrada HTTP |
| `protocol/dispatcher.py` | Router JSON-RPC |
| `oauth/autorizacion.py` | Consentimiento |
| `oauth/token.py` | Emisión de tokens |
| `security/scopes.py` | JWT → contexto + tenant |
| `apps.py` | Bootstrap del catálogo |
| `constants.py` | Scopes, URIs, límites |

### 20.2 Especificaciones externas

- [Model Context Protocol](https://modelcontextprotocol.io/)
- JSON-RPC 2.0
- OAuth 2.0 + PKCE (RFC 7636)
- RFC 8414 — Authorization Server Metadata
- RFC 8707 — Resource Indicators
- RFC 9207 — `iss` en authorization response
- RFC 9728 — Protected Resource Metadata

### 20.3 Instrucciones al modelo (servidor)

El dispatcher incluye `_INSTRUCCIONES_SERVIDOR` con el flujo recomendado:

> **Buscar → Obtener → Analizar.** Resolver entidades por texto antes de filtrar por ID.

---

*Documento generado para el módulo `ewoa.mcp`. Mantener sincronizado al agregar tools, resources o scopes.*
