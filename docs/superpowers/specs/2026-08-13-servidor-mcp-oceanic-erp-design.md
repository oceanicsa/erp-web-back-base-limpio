# Servidor MCP para Oceanic ERP — Diseño

**Fecha:** 2026-08-13
**Estado:** Aprobado para planificación
**Rama:** `feature/mcp-server` (en `erp-web-back` y `erp-web-front`)
**Revisión del protocolo:** MCP `2026-07-28`

---

## 1. Objetivo

Permitir que un usuario de Oceanic ERP conecte su cuenta a un asistente de IA externo
(ChatGPT, Claude, Gemini u otro cliente compatible con MCP) y consulte información del
ERP en lenguaje natural, sin entrar al ERP y sin poder ver más de lo que sus permisos
ya le autorizan.

**Alcance de la Fase 1: solo lectura.** El servidor no crea, modifica ni elimina datos
del ERP. La escritura queda explícitamente fuera de este diseño.

---

## 2. Decisiones tomadas

| Decisión | Elección | Motivo |
|---|---|---|
| Ubicación | App Django `ewoa/mcp/` dentro de `erp-web-back` | El enrutamiento multi-tenant es un middleware que registra alias de BD desde `user.empresa_id`; un proceso externo tendría que replicarlo o duplicar credenciales Fernet de todas las empresas |
| Despliegue | Contenedor propio desde la misma imagen | Mismo patrón que `contabilidad_worker`; aísla el tráfico externo sin fragmentar el código |
| Transporte | Streamable HTTP, respuesta `application/json` | La revisión `2026-07-28` eliminó las sesiones y el stream GET, así que basta una vista POST síncrona |
| Escritura | No, solo lectura | Reduce la superficie de riesgo a cero en operaciones destructivas |
| Gobernanza | El usuario conecta su cuenta sin aprobación previa del admin | Decisión del negocio; se compensa con revocación administrativa |
| Clientes | Web remotos (ChatGPT, Claude.ai, Gemini) | Obliga OAuth 2.1 y descubrimiento estándar |

### 2.0 Revisiones del protocolo admitidas

El servidor acepta tres revisiones: `2025-06-18`, `2025-11-25` y `2026-07-28`. La nativa,
con la que se responde y que se anuncia, es `2026-07-28`.

El motivo es de interoperabilidad, no de gusto. Al verificar contra los clientes reales
antes de construir el Authorization Server, Anthropic anunciaba el soporte de
`2026-07-28` como "en despliegue" mientras su documentación de conectores personalizados
seguía listando las revisiones de 2025. Un servidor que solo aceptara la nueva no
conectaría con Claude.

La diferencia que importa entre ellas es el transporte:

| | Hasta `2025-11-25` | Desde `2026-07-28` |
|---|---|---|
| Handshake | `initialize` obligatorio | Eliminado; `server/discover` opcional |
| Sesión | `Mcp-Session-Id` opcional | Eliminada |
| Headers espejo | No existen | `Mcp-Method` y `Mcp-Name` obligatorios |
| Versión en el cuerpo | No | En `params._meta`, debe coincidir con el header |

No se admite `2025-03-26`, que es la única que no define el header
`MCP-Protocol-Version` y obligaría a adivinar la versión de las peticiones que lo omiten.

El servidor no emite `Mcp-Session-Id` en ninguna revisión: operar sin sesión es válido
también en las antiguas, y mantiene un único modelo de ejecución sin estado.

**Restricción operativa para quien configure el gateway.** Aceptar revisiones antiguas
tiene un coste que conviene tener presente. Un cliente puede declarar `2025-06-18` y no
enviar ningún header espejo, porque en esa revisión son opcionales. Una regla del borde
escrita como "bloquea si `Mcp-Name` está en esta lista" no encontraría el header y dejaría
pasar la petición, mientras que con `2026-07-28` el servidor exige que exista.

Esto **no permite saltarse ninguna comprobación del servidor**: la autorización, los
ámbitos, los permisos y el tenant salen del token, no de los headers, y se aplican igual
en las tres revisiones. Los headers espejo son defensa en profundidad para el borde, nunca
la decisión de autorización. La regla es que ninguna política puede vivir solo en el
gateway. Si aun así se necesita una, debe condicionarse a la versión declarada: exigir el
espejo cuando sea `2026-07-28` o posterior, e inspeccionar el cuerpo en las anteriores.

### 2.1 Por qué el endpoint puede ser una vista Django síncrona

La revisión `2026-07-28` del protocolo introdujo tres cambios que eliminan la necesidad
de un servidor ASGI dedicado o del SDK asíncrono:

- Se eliminó el endpoint GET de streaming.
- Se eliminaron las sesiones de protocolo y el handshake `initialize`/`initialized`.
- El servidor puede responder `Content-Type: application/json` con un único objeto.

En consecuencia, `POST /mcp` es una petición HTTP corriente. Puede resolverse con una
vista Django normal, que atraviesa `DynamicDatabaseMiddleware` y obtiene el enrutamiento
al tenant sin ningún trabajo adicional. Esta es la simplificación estructural del diseño.

---

## 3. Arquitectura

### 3.1 Topología

```
Cliente IA (ChatGPT / Claude / Gemini)
        │  HTTPS
        ▼
   Traefik  ──────────────────────────────────────────┐
        │ mcp.<dominio>                               │ <dominio del ERP>
        ▼                                             ▼
  Contenedor "mcp" (uvicorn, imagen erp-web-back)   Contenedor "django"
        │                                             │
        ├── POST /mcp                  ← Resource     ├── /oauth/authorize
        └── /.well-known/...             Server       ├── /oauth/token
        │                                             └── /oauth/register
        ▼                                             (Authorization Server)
  Middleware Django (Dynamic DB → empresa_<id>)
        │
        ▼
  ewoa/mcp/  →  services existentes  →  BD de la empresa
```

**Por qué el Authorization Server no tiene dominio propio.** La pantalla de consentimiento
reutiliza la sesión Django del usuario, para que quien ya está trabajando en el ERP no
tenga que volver a escribir sus credenciales solo para autorizar un asistente. Esa cookie
de sesión está atada al dominio del ERP y no viajaría a uno distinto. El endpoint de datos
sí se aísla, porque es el que recibe tráfico automatizado y conviene que no compita por los
workers que atienden a las personas.

Los nombres de host se resuelven por entorno mediante variables de configuración
`MCP_RESOURCE_URL` y `MCP_ISSUER_URL`. En producción son `https://mcp.pymesoftware.co/mcp`
y `https://auth.pymesoftware.co`, alineados con el dominio que ya usa el front en
`VITE_AUTH_DOMAIN`. En pruebas se usan los equivalentes del entorno de testing. Ningún
valor de host queda escrito en el código.

### 3.2 Estructura de la app

Sigue el patrón `models / serializers / services / views` del repositorio.

```
ewoa/mcp/
├── __init__.py
├── apps.py
├── models/
│   ├── cliente.py            McpClient (cliente OAuth registrado)
│   ├── conexion.py           McpConexion (consentimiento usuario↔cliente↔empresa)
│   ├── refresh.py            McpRefreshToken (rotativo, con detección de reuso)
│   └── auditoria.py          McpAuditEntry
├── oauth/
│   ├── metadata.py           RFC 8414 y RFC 9728
│   ├── registro.py           RFC 7591 Dynamic Client Registration
│   ├── autorizacion.py       /oauth/authorize con PKCE e iss (RFC 9207)
│   ├── token.py              /oauth/token, rotación de refresh
│   ├── revocacion.py         RFC 7009
│   └── jwt.py                emisión y verificación RS256
├── protocol/
│   ├── dispatcher.py         enrutado JSON-RPC 2.0
│   ├── headers.py            Mcp-Method, Mcp-Name, MCP-Protocol-Version, Origin
│   ├── errores.py            códigos JSON-RPC y de dominio
│   └── envelope.py           construcción de respuestas
├── registry/
│   ├── tools.py              catálogo de tools y sus JSON Schema
│   ├── resources.py          catálogo de resources
│   └── prompts.py            plantillas de consulta
├── tools/
│   ├── base.py               McpTool: contrato común
│   ├── productos.py
│   ├── terceros.py
│   ├── movimientos.py
│   └── resolucion.py         resolver_entidad
├── selectors/
│   ├── productos.py
│   ├── terceros.py
│   └── documentos.py         filtros por vendedor y producto que el REST no tiene
├── context/
│   └── ejecucion.py          McpExecutionContext
├── security/
│   ├── scopes.py             scope OAuth ∩ permiso Django
│   ├── throttling.py         token bucket en Redis
│   └── periodos.py           resolución de "este_mes", "ultimos_30_dias"
├── views.py                  McpEndpointView
├── urls.py
└── tests/
```

### 3.3 Regla estructural

**Ningún tool consulta el ORM directamente para lógica ya implementada.** Los cálculos
de existencias y cartera delegan en los servicios que ya existen:

| Necesidad | Servicio existente | Ruta |
|---|---|---|
| Existencias a fecha | `SaldosDetalladoService` | `ewoa/inventory/services/saldos_detallado_service.py:106` |
| Listado con saldo | `ProductoSaldoListadoService` | `ewoa/inventory/services/producto_saldo_listado_service.py:26` |
| Facturas con saldo | `FacturasConSaldoService` | `ewoa/cxc/services/catalogos_cxc_service.py:711` |
| Cartera por edades | `CarteraEdadesCxcService` | `ewoa/cxc/services/cartera_edades_cxc_service.py:68` |
| Movimiento de cartera | `MovimientoCxcService` | `ewoa/cxc/services/movimiento_cxc_service.py:55` |
| Informes de documentos | `InformesVariosService` | `ewoa/inventory/services/informes_varios_service.py:246` |

Los `selectors` de `ewoa/mcp/` existen solo para armar querysets de consulta que hoy no
son expresables con los filtros REST disponibles.

---

## 4. Pilar 1 — Autenticación y seguridad

### 4.1 Punto de partida

El ERP hoy autentica con sesión Django y `TokenAuthentication` de DRF. **No existe
JWT ni OAuth2 en el repositorio.** El Authorization Server hay que construirlo.

### 4.2 Authorization Server

Implementación propia sobre `PyJWT`, sin `django-oauth-toolkit`.

El motivo es concreto: la revisión `2026-07-28` exige tres cosas que esa biblioteca no
trae listas — registro dinámico de clientes (RFC 7591), el parámetro `iss` en la respuesta
de autorización (RFC 9207) y la validación de indicador de recurso (RFC 8707). Usarla
obligaría a sobrescribir sus vistas de autorización y token para los tres casos, con lo
que se paga el peso de la dependencia sin ahorrar el trabajo. El flujo que necesitamos es
uno solo, `authorization_code` con PKCE, y cabe en unas doscientas líneas propias que
podemos cubrir con pruebas de principio a fin.

El código de autorización es efímero y vive en Redis con vigencia de sesenta segundos.
Los refresh tokens sí se persisten, porque duran treinta días y deben poder revocarse.

Esto exige una regla nueva en `DynamicDatabaseRouter` (`ewoa/core/routers.py:256`) que
envíe la app `mcp` a `default`, salvo el modelo `McpAuditEntry`:

| Modelo | Base de datos | Motivo |
|---|---|---|
| `McpClient` | `default` | Un cliente OAuth es global, no pertenece a una empresa |
| `McpConexion` | `default` | Vincula usuario, cliente y empresa; el usuario vive en `default` |
| `McpRefreshToken` | `default` | Referencia la conexión, que vive en `default` |
| `McpAuditEntry` | `empresa_<id>` | Es dato operativo de la empresa, junto a `ewoa.audit` |

- Flujo único: `authorization_code` con PKCE `S256` obligatorio. Sin `implicit`, sin
  `password grant`.
- Access token: JWT RS256, vigencia 15 minutos.
- Refresh token: 30 días, rotativo, con detección de reuso. Si un refresh ya consumido
  se reutiliza, se revoca toda la cadena y se registra en auditoría.
- Revocación inmediata: lista de `jti` revocados en Redis, consultada en cada petición.

Claims del access token:

```json
{
  "iss": "https://auth.<dominio>",
  "sub": "<user.id>",
  "aud": "https://mcp.<dominio>/mcp",
  "empresa_id": 42,
  "scope": "erp:productos:read erp:terceros:read",
  "jti": "<uuid>",
  "exp": 1234567890
}
```

### 4.3 El tenant se fija en el token

La empresa no viaja en un header ni se deduce del host: sale de `user.empresa_id`.
Un usuario puede tener acceso a varias empresas mediante `switch-company`.

**Decisión:** la pantalla de consentimiento incluye un selector de empresa cuando el
usuario tiene acceso a más de una, y la empresa elegida queda grabada en el claim
`empresa_id`. Un token vale para exactamente una empresa. Cambiar de empresa exige una
nueva autorización.

Esto elimina la posibilidad de que una instrucción manipulada dentro del prompt haga
saltar de tenant, porque el tenant no es un parámetro de entrada de ningún tool.

### 4.4 Permisos en dos capas

El acceso efectivo es la intersección de:

1. **Scope OAuth** (grueso, elegido por el usuario al conectar):
   `erp:productos:read`, `erp:terceros:read`, `erp:movimientos:read`, `erp:cartera:read`.
2. **Permiso Django del usuario** (fino, ya existente):
   `inventory.view_producto`, `common.view_tercero`, `inventory.view_documento`, etc.

Caso concreto ya presente en el ERP: `inventory.view_producto_precios`. Si el usuario no
lo tiene, los tools devuelven el catálogo con los campos de precio y costo omitidos y una
nota explícita en la respuesta, en vez de fallar por completo.

Cuando falta un permiso, la respuesta nombra cuál falta, para que el asistente pueda
decírselo al usuario en lugar de reintentar a ciegas.

### 4.5 Cumplimiento de la revisión 2026-07-28

Requisitos que deben implementarse de forma explícita:

- `iss` en la respuesta de autorización (RFC 9207).
- Validación de `resource` en la petición de token y rechazo de cualquier access token
  cuyo `aud` no sea el endpoint MCP (RFC 8707). Cierra el problema del *confused deputy*.
- Metadata en `/.well-known/oauth-protected-resource` (RFC 9728) y
  `/.well-known/oauth-authorization-server` (RFC 8414).
- Dynamic Client Registration con `application_type` (RFC 7591). El protocolo ya lo marcó
  como obsoleto en favor de Client ID Metadata Documents, pero ChatGPT y Claude todavía
  dependen de DCR, así que se implementa DCR ahora y CIMD queda como evolución posterior.
- Validación del header `Origin`; respuesta `403` si está presente y no es válido.
- Los headers `Mcp-Method` y `Mcp-Name` deben concordar con el cuerpo JSON-RPC. Si no
  concuerdan, respuesta `400` con código JSON-RPC `-32020`.
- Header `MCP-Protocol-Version` obligatorio en cada petición.

### 4.6 Auditoría

Cada llamada genera una fila en `McpAuditEntry`, almacenada en la BD de la empresa junto
a `ewoa.audit`: usuario, empresa, cliente OAuth, tool invocado, parámetros sanitizados,
número de filas devueltas, latencia, resultado y `jti` del token.

Las consultas de cartera, por tratarse de información financiera sensible, además invocan
`create_log_manual` (`ewoa/audit/utils.py:11`) para que aparezcan en la bitácora que los
administradores ya consultan en `/api/bitacora/`.

### 4.7 Límites de uso

No hay throttling de DRF configurado hoy. Se implementa con Redis, que ya está disponible:

| Nivel | Límite |
|---|---|
| Por token | 60 peticiones por minuto |
| Por empresa | 600 peticiones por minuto |
| Tools de informe agregado | 10 peticiones por minuto por token |

Al excederse: HTTP `429` con `Retry-After`, y el cuerpo JSON-RPC explica el límite para
que el asistente espere en lugar de reintentar en bucle.

### 4.8 Protección de datos

Al conectar el ERP a un asistente externo, los datos que devuelvan los tools salen de la
infraestructura propia hacia el proveedor de IA. Medidas del diseño:

- La pantalla de consentimiento advierte explícitamente qué categorías de datos se
  expondrán y a qué proveedor.
- Los scopes permiten conectar sin exponer cartera ni costos.
- Los tools nunca devuelven contraseñas, hashes, certificados, tokens ni XML de
  facturación electrónica.
- Límite de filas por respuesta: 100 por defecto, 500 como máximo absoluto.
- Toda respuesta incluye el nombre de la empresa consultada, para que el usuario detecte
  de inmediato si está viendo el tenant equivocado.

---

## 5. Pilar 2 — Resources

Los resources exponen **esquema y muestra representativa**, no volcados completos. Un
resource que devuelva el catálogo entero agota la ventana de contexto del modelo y
degrada la calidad de las respuestas. Los datos en volumen se obtienen por tools con
paginación.

| URI | Contenido |
|---|---|
| `erp://productos` | Esquema del catálogo, campos disponibles, conteo total, 20 productos de muestra |
| `erp://terceros` | Esquema, distinción cliente/proveedor, conteo, 20 de muestra |
| `erp://vendedores` | Lista completa de vendedores activos (conjunto naturalmente pequeño) |
| `erp://formas-pago` | Lista completa de formas de pago activas |
| `erp://facturas-venta` | Esquema del documento de venta, rango de fechas disponible, 10 recientes |
| `erp://facturas-compra` | Igual, para compras |

Cada resource respeta el scope y los permisos del token. Si el scope no lo incluye, el
resource no aparece en `resources/list`.

---

## 6. Pilar 3 — Tools

### 6.1 Convenciones

- Nombres en español, sin tildes, en `snake_case`. El dominio es español y el modelo
  razona mejor cuando el nombre del tool coincide con el vocabulario del usuario.
- Esquemas de entrada en JSON Schema 2020-12, que la revisión `2026-07-28` admite con
  composición (`oneOf`, `anyOf`).
- Toda respuesta trae dos partes: `datos` estructurados y `resumen` en texto natural.
  El resumen reduce la alucinación al interpretar cifras.
- Paginación con `limite` y `cursor`; la respuesta indica `hay_mas`.

### 6.2 Catálogo de tools

**Productos** — scope `erp:productos:read`, permiso `inventory.view_producto`

| Tool | Entrada | Salida |
|---|---|---|
| `buscar_productos` | `texto`, `solo_activos`, `limite`, `cursor` | Código, descripción, referencia, unidad, IVA, precio 1, saldo en bodega del usuario |
| `consultar_precio_producto` | `producto_id` o `codigo` | Todas las listas de precio con su etiqueta |
| `consultar_existencias_producto` | `producto_id` o `codigo`, `bodega_id`, `fecha` | Saldo por bodega y total, a la fecha indicada |
| `consultar_costo_producto` | `producto_id` o `codigo` | Último costo y costo promedio. **Requiere `inventory.view_producto_precios`** |

**Terceros** — scope `erp:terceros:read`, permiso `common.view_tercero`

| Tool | Entrada | Salida |
|---|---|---|
| `buscar_terceros` | `texto`, `tipo` (`cliente`/`proveedor`/`ambos`), `limite`, `cursor` | Identificación, razón social, ciudad, vendedor asignado |
| `consultar_tercero` | `tercero_id` o `identificacion` | Ficha: tipo y número de identificación, dígito de verificación, nombres, dirección, teléfonos, correos, direcciones de despacho, forma de pago |
| `consultar_cartera` | `tercero_id` opcional, `fecha_corte`, `saldo_minimo`, `limite` | Saldo total, facturas pendientes con vencimiento, edades |

`consultar_cartera` es el único tool que exige **dos scopes a la vez**:
`erp:terceros:read` para identificar al tercero y `erp:cartera:read` para ver su saldo.
Así un usuario puede conectar el asistente a su directorio comercial sin exponer
información financiera. Sin `tercero_id`, el tool lista los terceros cuyo saldo supera
`saldo_minimo`, que es lo que resuelve la consulta "qué clientes me deben más de 5
millones".

Nota de alcance: `Tercero` **no tiene campo de cupo de crédito** en el modelo actual. No
se expone porque no existe; si el negocio lo necesita, es un cambio de modelo previo y
ajeno a este diseño.

**Movimientos** — scope `erp:movimientos:read`, permiso `inventory.view_documento`

| Tool | Entrada | Salida |
|---|---|---|
| `consultar_facturas` | `clase` (`venta`/`compra`), `periodo` o `fecha_desde`/`fecha_hasta`, `tercero_id`, `vendedor_id`, `producto_id`, `numero_documento`, `prefijo`, `incluir_anuladas`, `limite`, `cursor`, `orden` | Prefijo, número, fecha, tercero, vendedor, forma de pago, total, estado de pago, estado DIAN |
| `consultar_detalle_factura` | `documento_id` | Líneas: producto, cantidad, precio unitario, descuento, impuestos, total |
| `consultar_resumen_ventas` | `agrupar_por` (`vendedor`/`producto`/`cliente`/`mes`/`dia`), `periodo`, filtros opcionales | Totales agregados por grupo, ordenados |

`clase` se traduce internamente a `TipoDocumentoConstants.CLASE_FACTURA_VENTA` (1) o
`CLASE_FACTURA_COMPRA` (4), definidas en
`ewoa/inventory/constants/tipo_documento_constants.py:12`.

**Resolución** — sin scope propio; hereda el del tipo consultado

| Tool | Entrada | Salida |
|---|---|---|
| `resolver_entidad` | `tipo` (`producto`/`tercero`/`vendedor`/`bodega`), `texto` | Hasta 5 candidatos con identificador, etiqueta y puntaje de coincidencia |

### 6.3 Por qué los tools no usan los ViewSets REST

`DocumentoFilter` (`ewoa/inventory/api/filters.py`) no admite filtrar por vendedor ni por
producto, y ambos son criterios de aceptación explícitos. Reutilizar el ViewSet obligaría
a traer páginas completas y filtrar en memoria, lo que rompe la paginación y el
rendimiento. Por eso `ewoa/mcp/selectors/documentos.py` construye el queryset directamente
sobre `Documento` y `DocumentoItem`, con `select_related` y `prefetch_related`
equivalentes a los del `DocumentoViewSet`.

---

## 7. Pilar 4 — Búsqueda inteligente

La interpretación del lenguaje natural la hace el modelo del cliente. El trabajo del
servidor es darle un terreno donde no pueda equivocarse. Cuatro mecanismos:

### 7.1 Resolución difusa de entidades

`resolver_entidad` convierte texto libre en identificadores. Usa la búsqueda sin acentos
que el ERP ya implementa en `SearchableMixin` (`ewoa/core/models/mixins.py:183`) y
devuelve candidatos con puntaje. Si hay empate, el asistente pregunta al usuario en vez
de adivinar. Las descripciones de los tools instruyen al modelo a resolver primero y
consultar después.

### 7.2 Periodos relativos resueltos en el servidor

Parámetro `periodo` con valores `hoy`, `ayer`, `esta_semana`, `este_mes`, `mes_pasado`,
`ultimos_30_dias`, `este_trimestre`, `este_anio`, `anio_pasado`. Se resuelve en
`ewoa/mcp/security/periodos.py` usando la zona horaria de la empresa. El modelo no
calcula fechas, que es donde más se equivoca. Sigue admitiéndose el rango explícito.

### 7.3 Prompts precargados

`prompts/list` expone plantillas que enseñan el patrón de uso, incluidas las cuatro
consultas de referencia:

| Prompt | Cadena de tools |
|---|---|
| `ventas_por_vendedor` | `resolver_entidad(vendedor)` → `consultar_resumen_ventas(agrupar_por=vendedor, periodo)` |
| `inventario_de_producto` | `resolver_entidad(producto)` → `consultar_existencias_producto` |
| `clientes_con_deuda_alta` | `consultar_cartera(saldo_minimo)` |
| `ultimas_facturas` | `consultar_facturas(limite, orden=fecha_desc)` |

### 7.4 Respuestas autoexplicativas

Cada resultado incluye un `resumen` en texto que enuncia qué se consultó, con qué filtros
y sobre qué empresa. Ejemplo: *"12 facturas de venta de Juan Pérez entre el 1 y el 13 de
agosto de 2026, empresa Distribuidora Andina, total 45.320.000."* Esto evita que el modelo
reinterprete mal las cifras y le da al usuario trazabilidad de lo consultado.

---

## 8. Manejo de errores

| Situación | Respuesta |
|---|---|
| JSON malformado | JSON-RPC `-32700` |
| Método desconocido | JSON-RPC `-32601` |
| Parámetros inválidos según el esquema | JSON-RPC `-32602`, indicando el campo |
| Headers en desacuerdo con el cuerpo | HTTP `400`, JSON-RPC `-32020` |
| `Origin` inválido | HTTP `403` |
| Token ausente, vencido o revocado | HTTP `401` con `WWW-Authenticate` apuntando a la metadata |
| `aud` incorrecto | HTTP `401`, sin detalle adicional |
| Scope insuficiente | Resultado con `isError: true`, nombrando el scope faltante |
| Permiso Django faltante | Resultado con `isError: true`, nombrando el permiso |
| Límite de uso excedido | HTTP `429` con `Retry-After` |
| Excepción interna | JSON-RPC `-32603` con identificador de incidente; la traza va al log, nunca a la respuesta |

Ninguna respuesta expone trazas, SQL, nombres de tabla ni credenciales.

---

## 9. Pruebas

Marco: `pytest-django`, ya presente en el repositorio. Reutiliza las factories existentes
en `ewoa/*/tests/factories.py`.

1. **Protocolo:** enrutado JSON-RPC, concordancia de headers, códigos de error, validación
   de `Origin`, rechazo por `MCP-Protocol-Version` ausente.
2. **OAuth:** flujo completo `authorization_code` con PKCE; rechazo de `code_verifier`
   inválido; rechazo de token con `aud` ajeno; rotación de refresh y detección de reuso;
   revocación efectiva vía Redis.
3. **Permisos:** matriz de scope × permiso Django × tool, verificando que la intersección
   se aplica y que la omisión de precios funciona sin `inventory.view_producto_precios`.
4. **Aislamiento multi-tenant:** un token emitido para la empresa A no devuelve jamás
   datos de la empresa B, en todos los tools. **Es la prueba crítica del proyecto** y debe
   existir antes de exponer el servicio a internet.
5. **Contrato:** cada tool valida su entrada y su salida contra el JSON Schema declarado
   en el registry.
6. **Tools:** casos de negocio con datos sembrados, incluidas las cuatro consultas de
   referencia del Pilar 4.
7. **Límites de uso:** el token bucket corta al superar el umbral y se repone.

---

## 10. Fases de entrega

Cada fase produce software desplegable y verificable por sí sola.

| Fase | Entregable | Criterio de aceptación |
|---|---|---|
| 0 | App, protocolo JSON-RPC, negociación de las tres revisiones, `tools/list` vacío, contenedor y ruta Traefik | Un cliente MCP conecta y recibe una lista vacía de tools sin error, tanto si habla `2025-06-18` como `2026-07-28` |
| 1 | Authorization Server, descubrimiento, DCR, `buscar_productos` | ChatGPT y Claude completan el flujo OAuth y consultan productos |
| 2 | Resto de tools de productos y terceros, resources | Los seis resources y siete tools responden con permisos aplicados |
| 3 | Movimientos y resumen de ventas | Facturas filtrables por fecha, cliente, producto, vendedor y documento |
| 4 | `resolver_entidad`, periodos relativos, prompts, UI en el front | Las cuatro consultas de referencia funcionan de extremo a extremo |
| 5 | Endurecimiento: límites finos, auditoría enriquecida, revocación administrativa | Auditoría completa y revocación efectiva en menos de un minuto |

---

## 11. Cambios en el front

Rama `feature/mcp-server` en `erp-web-front`. Dos pantallas, reutilizando los componentes
existentes `TablaModulo.vue` y `ModalEliminar.vue`:

1. **`/oauth/autorizar`** — pantalla de consentimiento. Muestra qué asistente solicita
   acceso, qué ámbitos pide, la advertencia de salida de datos y, si aplica, el selector
   de empresa. Aprovecha la sesión Django existente, de modo que el usuario ya autenticado
   no vuelve a escribir credenciales.
2. **`/configuracion/conexiones-ia`** — listado de conexiones activas del usuario, con
   asistente, fecha de conexión, último uso, ámbitos concedidos y botón de revocación.

La vista encaja junto a `EcommerceIntegracionView.vue`, que es el precedente de
integraciones externas en el producto.

---

## 12. Riesgos

| Riesgo | Mitigación |
|---|---|
| Escribir el Authorization Server a mano en lugar de usar una biblioteca | Se limita a un único flujo (`authorization_code` con PKCE), sin emitir ni validar nada fuera de ese camino, y con pruebas que cubren verificador incorrecto, código reutilizado, audiencia ajena y token revocado |
| Los clientes comerciales van por detrás de la especificación | Se aceptan tres revisiones en vez de una; verificado antes de construir el OAuth, porque Claude todavía anunciaba las de 2025 cuando esto se escribió |
| Los clientes comerciales cambian sus requisitos de conexión | El descubrimiento estándar reduce el acoplamiento; la Fase 1 se valida contra ChatGPT y Claude reales antes de continuar |
| Un resultado grande no cabe en el contexto del cliente | Claude limita el resultado de una herramienta a unos 15.000 tokens y 300 segundos; el tope de 100 filas por defecto y 500 como máximo se fijó con ese margen |
| Fuga entre tenants | El tenant vive en el token, nunca en un parámetro; prueba de aislamiento obligatoria |
| Consultas costosas degradan el ERP | Contenedor separado, límites por tool de informe, tope de filas, `select_related` obligatorio |
| Exposición de datos personales a terceros | Scopes granulares, consentimiento informado, auditoría completa, revocación |
| DCR queda obsoleto frente a CIMD | El registry de clientes se diseña agnóstico al mecanismo de registro |

---

## 13. Fuera de alcance

- Escritura de cualquier tipo sobre el ERP.
- Contabilidad, nómina, activos fijos, POS y facturación electrónica como dominios
  consultables.
- Transporte stdio y servidor MCP local.
- Client ID Metadata Documents.
- Integración con el asistente interno `ewoa/ia`.
