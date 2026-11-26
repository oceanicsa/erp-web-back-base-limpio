# API conexiones tenant — guía front (`erp-web-front`)

Contrato HTTP para configurar conexiones **pull** (entrada desde API ajena) y **envío**
(salida hacia API ajena). Solo **`erp-web-back`**, sesión **staff** del tenant.

**Prefijo:** `{VITE_API_BASE_URL}/integraciones/admin/...`  
(equivalente a `/api/integraciones/admin/...` según proxy local.)

**Cabeceras habituales:** cookies de sesión, CSRF en POST/PATCH, `Accept-Language: es|en`.

---

## Tipos de conexión

| Acción en UI | `modo` | `metodo` | Endpoint de prueba / ejecución |
|--------------|--------|----------|--------------------------------|
| Sincronizar desde partner | `entrada` | `pull` | POST `.../ejecutar-pull/` |
| Enviar al partner | `salida` | `api` | POST `.../ejecutar-envio/` |

**Entidades pull:** `terceros`, `productos`, `documentos`, `recibos-caja`.

---

## Tabla de rutas

| Método | Ruta | Para qué |
|--------|------|----------|
| GET | `conexiones/` | Listar conexiones |
| POST | `conexiones/` | Crear conexión + destino + campos |
| GET | `conexiones/{id}/` | Detalle (destino sin secretos) |
| PATCH | `conexiones/{id}/` | Actualizar conexión |
| POST | `conexiones/{id}/ejecutar-pull/` | **Probar / ejecutar** pull |
| POST | `conexiones/{id}/ejecutar-envio/` | **Probar / ejecutar** envío |
| GET | `conexiones/{id}/ejecuciones/` | **Historial** de ejecuciones |
| GET | `ejecuciones/{ejecucion_id}/items/` | Detalle por registro / lote |

---

## GET `conexiones/`

**Respuesta 200:**

```json
{
  "data": [
    {
      "id": "550e8400-e29b-41d4-a716-446655440000",
      "nombre": "CRM terceros",
      "modo": "entrada",
      "metodo": "pull",
      "entidad": "terceros",
      "estado": "borrador",
      "activo": true,
      "credencial_client_id": "oc_cli_abc",
      "esquema_version": "v1",
      "programacion_habilitada": false,
      "programacion_hora": null,
      "programacion_cada_dias": 1,
      "programacion_ultima_ejecucion": null
    }
  ]
}
```

Listado y detalle incluyen los mismos campos de **programación** (ver § Programación).

`estado`: `borrador` | `activa` | `pausada`.

---

## GET `conexiones/{id}/`

**Respuesta 200** (campos principales):

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "nombre": "CRM terceros",
  "modo": "entrada",
  "metodo": "pull",
  "entidad": "terceros",
  "estado": "borrador",
  "activo": true,
  "credencial_client_id": "oc_cli_abc",
  "esquema_version": "v1",
  "programacion_habilitada": false,
  "programacion_hora": null,
  "programacion_cada_dias": 1,
  "programacion_ultima_ejecucion": null,
  "filtros_alcance": {},
  "cursor": {},
  "destino": {
    "url_base": "https://api.partner.com",
    "endpoint": "/v1/clientes",
    "metodo_http": "GET",
    "tipo_auth": "bearer",
    "tiene_credenciales": true,
    "tiene_secreto_firma": false,
    "ruta_datos": "data.items",
    "filtro_incremental": "",
    "paginacion": {},
    "headers_extra": [],
    "formato_cuerpo": "oceanic",
    "plantilla_cuerpo": {}
  },
  "campos": [
    {
      "id": "…",
      "campo_oceanic": "identificacion",
      "origen": "nit",
      "tipo_origen": "campo",
      "obligatorio": true,
      "habilitado": true,
      "equivalencias": {}
    }
  ]
}
```

No se devuelven `credenciales` ni `secreto_firma`. Si el usuario los cambia, enviarlos otra vez en POST/PATCH.

`programacion_ultima_ejecucion` es **solo lectura** (la escribe el job programado). El resto de
campos `programacion_*` se editan con PATCH (§ Programación).

---

## POST `conexiones/` — crear

**Body:** mismo shape que el detalle GET (incluye `destino`, `campos`).

**Pull — ejemplo mínimo:**

```json
{
  "nombre": "CRM pull",
  "modo": "entrada",
  "metodo": "pull",
  "entidad": "terceros",
  "credencial_client_id": "oc_cli_…",
  "esquema_version": "v1",
  "destino": {
    "url_base": "https://api.partner.com",
    "endpoint": "/v1/clientes",
    "metodo_http": "GET",
    "tipo_auth": "bearer",
    "credenciales": { "token": "…" },
    "ruta_datos": "data.items"
  },
  "campos": [
    {
      "campo_oceanic": "identificacion",
      "origen": "nit",
      "tipo_origen": "campo",
      "obligatorio": true,
      "habilitado": true
    }
  ]
}
```

**Envío — ejemplo mínimo:**

```json
{
  "nombre": "Tienda productos",
  "modo": "salida",
  "metodo": "api",
  "entidad": "productos",
  "esquema_version": "productos.v1",
  "destino": {
    "url_base": "https://api.tienda.com",
    "endpoint": "/oceanic/productos",
    "metodo_http": "POST",
    "tipo_auth": "api_key",
    "credenciales": { "api_key": "…", "header": "X-Api-Key" }
  },
  "campos": []
}
```

**Respuesta 201:** objeto conexión (igual que GET detalle).

### `destino` — campos que el front debe poder editar

| Campo | Uso |
|-------|-----|
| `url_base`, `endpoint`, `metodo_http` | URL HTTPS del partner (obligatorio) |
| `tipo_auth` | `none`, `api_key`, `bearer`, `basic` |
| `credenciales` | Según auth (solo en POST/PATCH) |
| `ruta_datos` | Pull: ruta JSON con puntos, ej. `data.items` |
| `filtro_incremental` | Pull: plantilla URL con `{url}`, `{updated_since}` |
| `headers_extra` | Lista `[{ "nombre", "valor" }]` o mapa clave→valor |
| `formato_cuerpo` | Envío: `oceanic` (default) o `plantilla` |
| `plantilla_cuerpo` | Envío: JSON con `{{data}}`, `{{lote}}`, etc. |
| `secreto_firma` | Envío opcional (solo POST/PATCH); firma `X-OC-Firma` |
| `paginacion` | JSON guardado; hoy **una sola página** por ejecución pull |

`credencial_client_id` (pull): id de cliente integración fase 1 con permiso de crear la entidad.

---

## PATCH `conexiones/{id}/`

**Body:** cualquier subconjunto de `nombre`, `estado`, `activo`, `filtros_alcance`, `destino`, `campos`, `programacion_habilitada`, `programacion_hora`, `programacion_cada_dias`, `programacion_frecuencia` (`diario` \| `semanal` \| `intervalo`), `programacion_dias_semana` (lista 0=dom … 6=sáb), `programacion_zona_horaria`, `envio_alcance` (`cambios` \| `completo`).

**Respuesta 200:** detalle actualizado.

Tras guardar configuración, el implementador suele dejar `estado: "borrador"` hasta pasar la prueba (ver § Probar conexión).

---

## Programación (solo ERP tenant, no admin)

El usuario define en **erp-web-front** (PATCH conexión):

- **Hora:** selector **solo hora** (0–23), sin minutos → API `programacion_hora`: `"HH:00:00"`.
- **Frecuencia:** `diario` (cada_dias=1), `semanal` (cada_dias=7) o `intervalo` (cada_dias personalizado 1–365).
- **Días de la semana:** `programacion_dias_semana`; el runner no ejecuta fuera de esos días.
- **Qué enviar:** `envio_alcance` `cambios` (incremental vía cursor) o `completo`.

El índice `integraciones_conexiones_programadas_activo` en catálogo se actualiza **solo desde el tenant** al guardar programación (no se opera desde admin-front).

### Campos GET / PATCH

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `programacion_habilitada` | bool | Activa la programación |
| `programacion_hora` | `"HH:00:00"` | Hora local tenant (en punto) |
| `programacion_cada_dias` | int **1–365** | `1` = cada día; `2` = cada 2 días… |
| `programacion_ultima_ejecucion` | date o null | Solo lectura |

```json
{
  "programacion_habilitada": true,
  "programacion_hora": "08:00:00",
  "programacion_cada_dias": 1
}
```

Solo corre en automático con `estado: activa`. Historial: `modo_ejecucion` = `programado`.

### Infra recomendada: **cron horario** (como otros jobs del servidor)

**No mezclar con Redis:** `consume_integraciones --loop` es la cola fase 1; las conexiones programadas van en un **cron aparte**, igual que correo FC o verificación de planes.

Ejemplo (una vez por hora, minuto 5):

```cron
5 * * * * COMPOSE_FILE=operaciones.yml COMPOSE_PROJECT=ewoa_operaciones docker compose exec -T django python manage_prod.py run_integraciones_conexiones_programadas >> /home/ubuntu/logs/integraciones_conexiones_programadas.log 2>&1
```

El comando solo abre tenants con `integraciones_conexiones_programadas_activo=true` y ejecuta pull/envío si toca **esa hora** y el intervalo en días.

Prueba ops: `... run_integraciones_conexiones_programadas --empresa=317`.

Opcional (no recomendado): `--con-programacion` en `consume_integraciones --loop`.

---

## Probar conexión (validar que la API quedó bien)

No hay ruta aparte de “test”: la **prueba** es la misma ejecución manual que usará el usuario después.

### Cuándo mostrar en UI

- Conexión con `destino.url_base` + credenciales (`tiene_credenciales`) y, en pull, al menos un `campo` habilitado.
- Botón sugerido: **«Probar conexión»** (pull) o **«Probar envío»** (salida).

### Pull — POST `conexiones/{id}/ejecutar-pull/`

**Body:** `{}`  
**Condición:** `modo=entrada`, `metodo=pull`.

**Respuesta 201** (ejecución registrada y terminada OK o parcial):

```json
{
  "id": 12,
  "codigo": "EJ-000012",
  "conexion_id": "550e8400-e29b-41d4-a716-446655440000",
  "modo_ejecucion": "manual",
  "usuario_id": 5,
  "inicio": "2026-10-30T15:00:00+00:00",
  "fin": "2026-10-30T15:00:02+00:00",
  "resultado": "exitosa",
  "total": 5,
  "exitosos": 5,
  "fallidos": 0,
  "omitidos": 0,
  "error_general": null,
  "trace_id": "…"
}
```

`resultado`: `exitosa` | `parcial` | `fallida` | `en_proceso` (raro en manual).

**422** si falla antes o durante (URL, auth, HTTP partner, mapeo). Cuerpo típico:

```json
{
  "code": "INTEGRACION_DESTINO_4XX",
  "message": "Destino respondió HTTP 401"
}
```

Aun con **422**, el back suele haber creado una fila en historial con `resultado: fallida` y `error_general`. El front debe **refrescar el listado de ejecuciones** tras cualquier intento.

**Interpretación para el implementador:**

| `resultado` | UI |
|-------------|-----|
| `exitosa` | Prueba OK; ofrecer activar (`PATCH estado: activa`) |
| `parcial` | Revisar ítems con error; corregir mapeo/datos |
| `fallida` | Revisar `error_general` e ítems |

### Envío — POST `conexiones/{id}/ejecutar-envio/`

**Body:** `{}`  
**Condición:** `modo=salida`, `metodo=api`.

**Respuesta:** mismo objeto ejecución que pull (201 / 422 análogo).

El back lee datos del ERP (hasta 500 registros), los envía al partner en lotes POST. En prueba con pocos datos, `total` puede ser 0 y aún así `exitosa` (conexión HTTP OK).

---

## Historial de pruebas y ejecuciones

Todas las llamadas a `ejecutar-pull` / `ejecutar-envio` quedan en **`integracion_ejecucion`**. La pantalla **Historial** usa estas rutas (incluye pruebas en `borrador` y ejecuciones en producción).

### GET `conexiones/{id}/ejecuciones/`

**Query:**

| Parámetro | Tipo | Descripción |
|-----------|------|-------------|
| `page` | int | Default 1 |
| `pageSize` o `page_size` | int | Default 10, máx 100 |
| `desde` | ISO date/datetime | Filtro inicio ≥ |
| `hasta` | ISO date/datetime | Filtro inicio ≤ |
| `resultado` | string | `exitosa`, `parcial`, `fallida`, … |

**Respuesta 200:**

```json
{
  "data": [
    {
      "id": 12,
      "codigo": "EJ-000012",
      "conexion_id": "550e8400-e29b-41d4-a716-446655440000",
      "modo_ejecucion": "manual",
      "usuario_id": 5,
      "inicio": "2026-10-30T15:00:00+00:00",
      "fin": "2026-10-30T15:00:02+00:00",
      "resultado": "parcial",
      "total": 10,
      "exitosos": 8,
      "fallidos": 2,
      "omitidos": 0,
      "error_general": null,
      "trace_id": "…",
      "alcance": { "url": "https://…", "duracion_ms": 1200 },
      "respuesta_partner": {
        "http_status": 200,
        "cuerpo": { "data": { "items": [] } }
      }
    }
  ],
  "page": 1,
  "page_size": 10,
  "total": 1
}
```

**UI sugerida:** tabla con `codigo`, fecha `inicio`, `resultado`, contadores; clic abre detalle de ítems.

#### Qué significa cada bloque (partner vs ERP)

| Campo | Pull (GET partner) | Envío (POST partner) |
|-------|--------------------|----------------------|
| `respuesta_partner` (en **ejecución**) | JSON/texto **literal** de la respuesta HTTP del GET (ok o error). Puede llevar `truncado: true` si es muy grande. | Vacío `{}` salvo error antes de lotes. |
| `respuesta_partner` (en **ítem**) | No se usa (`{}`). | **Por cada lote POST:** `http_status` + `cuerpo` (JSON del partner) o `cuerpo_texto` si no es JSON. |
| `error_detalle` (ítem) | Error al **mapear o grabar en el ERP** (no es la respuesta HTTP global). | Resumen corto si falló el HTTP (`HTTP 403`); el detalle del partner va en `respuesta_partner`. |
| `datos_origen` (ítem) | Registro **crudo** que venía en el GET cuando el ERP **rechazó** ese registro. | `{}` en envío. |

El front puede mostrar: pestaña **Respuesta API** (`respuesta_partner.cuerpo`) y pestaña **Error ERP** (`error_detalle` + `datos_origen`).

### GET `ejecuciones/{ejecucion_id}/items/`

**Query:** `page`, `pageSize`, `resultado` (filtro por ítem).

**Respuesta 200:**

```json
{
  "ejecucion": { "...": "mismo shape que una fila del listado" },
  "data": [
    {
      "id": 101,
      "secuencia": 0,
      "referencia": "90012345",
      "registro_id": "uuid-o-id",
      "accion": "creado",
      "resultado": "ok",
      "error_codigo": null,
      "error_detalle": null,
      "duracion_ms": 120,
      "respuesta_partner": {},
      "datos_origen": {}
    },
    {
      "id": 102,
      "secuencia": 1,
      "referencia": "90012346",
      "registro_id": null,
      "accion": null,
      "resultado": "rechazado",
      "error_codigo": "INTEGRACION_ENTRADA",
      "error_detalle": "Tercero no coincide con factura",
      "duracion_ms": 45,
      "respuesta_partner": {},
      "datos_origen": { "nit": "90012346", "factura_id": 99001 }
    },
    {
      "id": 103,
      "secuencia": 0,
      "referencia": "lote-1",
      "registro_id": null,
      "accion": "enviado",
      "resultado": "ok",
      "error_codigo": null,
      "error_detalle": null,
      "duracion_ms": 200,
      "respuesta_partner": {
        "http_status": 201,
        "cuerpo": { "accepted": 50, "jobId": "abc-123" }
      },
      "datos_origen": {}
    }
  ],
  "page": 1,
  "page_size": 10,
  "total": 2
}
```

En **envío**, `referencia` puede ser `lote-1`, `lote-2`, etc.

---

## Flujo front recomendado (solo referencia de pantallas)

1. **GET** listado → abrir detalle **GET** `{id}`.
2. Formulario **POST** o **PATCH** para guardar destino, auth, campos.
3. **Probar:** POST `ejecutar-pull` o `ejecutar-envio` → mostrar resumen del JSON respuesta (o error 422).
4. **Historial:** GET `ejecuciones` → fila → GET `items` para ver qué falló.
5. Si la prueba convence: **PATCH** `{ "estado": "activa" }` y opcional programación (§ Programación).
6. Historial distingue `modo_ejecucion`: `manual` (Probar) vs `programado` (job automático).

---

## Errores HTTP

| Código | Cuándo |
|--------|--------|
| 403 | Usuario no `is_staff` |
| 400 | Sin `empresa_id` en sesión |
| 422 | Regla de negocio / partner (`code`, `message`) |
| 201 | Ejecución pull/envío completada (aunque `resultado` sea `parcial`) |

Códigos frecuentes: `INTEGRACION_CONEXION`, `INTEGRACION_DESTINO_4XX`, `INTEGRACION_MAPEO_OBLIGATORIO`, `INTEGRACION_PULL_CONFIG`, `INTEGRACION_EJECUCION`.

---

## Fase 1 (otras rutas admin integraciones)

Credenciales integrador y bandeja de mensajes (sin cambiar):

- `GET/POST/PATCH` `admin/clientes/`
- `GET` `admin/mensajes/` (+ reintentos según doc fase 1)

Referencia integradores externos: `docs/integraciones/API-SISTEMA-EXTERNO.md`.
