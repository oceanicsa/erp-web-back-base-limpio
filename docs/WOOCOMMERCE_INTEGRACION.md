# Integración E-commerce (erp-web-back)

Módulo `ewoa/woocommerce` — APIs bajo `/api/ecommerce/` y `/api/woocommerce/`.

## Panel de conexión (autogestionable)

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `conexion/` | Configuración actual (sin secretos). Incluye **`api_url`** persistida para webhooks. Si `configurado: false`, la respuesta trae igualmente **`api_url`** si existe en BD. |
| POST | `conexion/` | Guardar conexión (prueba credenciales antes de persistir) |
| PATCH | `conexion/ajustes/` | Toggles sync y job programado |
| PATCH | `conexion/erp-api-publica/` | Guardar solo `api_url` en `configuracion` (URL base con `/api` para webhooks; no exige conexión activa) |
| POST | `conexion/probar/` | Probar conexión **sin guardar** |
| GET | `conexion/estado/` | Badge panel: estado, último sync, último log y **`api_url`** guardada |
| POST | `conexion/pausar/` | Pausar integración |
| POST | `conexion/activar/` | Reactivar (re-prueba conexión) |
| POST | `conexion/desconectar/` | Borrar credenciales cifradas |

### URL pública del ERP para webhooks (`api_url`)

WooCommerce debe poder **hacer POST desde el servidor de la tienda** hacia el ERP. La base que se registra en el webhook se toma de (en orden): variable de entorno **`WOOCOMMERCE_ERP_PUBLIC_URL`**, luego **`API_PUBLIC_URL`**, luego la clave **`api_url`** en la tabla **`configuracion`** del tenant (editable desde el panel **Tienda en línea** o vía `PATCH /conexion/erp-api-publica/`). Debe terminar en **`/api`** (ej. `http://host.docker.internal:8085/api`). **Límite 100 caracteres** (columna `valor_texto`). Si definiste `WOOCOMMERCE_ERP_PUBLIC_URL` en el servidor, tiene prioridad sobre lo guardado en panel.

### Desarrollo: ERP Django en Docker y Woo en el host

Desde dentro del contenedor, `localhost` y dominios como **`pao.local`** no resuelven al host. El backend normaliza automáticamente (con `USE_DOCKER=yes`) URLs de desarrollo (`localhost`, `127.0.0.1`, `*.local`, `*.test`) a **`host.docker.internal`** conservando el puerto.

También puedes usar directamente **`http://host.docker.internal:8080`** o la **IP LAN** (`http://192.168.x.x:8080`). Para producción use la URL pública **`https://mitienda.com`**.

Alias manual (Woo en otra máquina de la red): variable de entorno  
`WOOCOMMERCE_STORE_HOST_ALIASES=pao.local=192.168.1.50,tienda.test=10.0.0.8`

En HTTP local el ERP usa **`query_string_auth`** automáticamente; en HTTPS no.

- En **`testing.local.yml`**, el servicio `django` debe incluir `extra_hosts` con `host.docker.internal:host-gateway` (Linux). Tras cambiar compose, **recrea** el servicio: `docker compose -f testing.local.yml up -d --force-recreate django`. Si aparece **`NameResolutionError` / Failed to resolve 'host.docker.internal'**, comprueba dentro del contenedor: `docker exec ewoa_testing_local_django cat /etc/hosts` — debe existir una línea `host.docker.internal`. Si no, el contenedor es antiguo; recréalo como arriba.

### Error: `Invalid signature - provided signature does not match`

La conexión llega a WooCommerce, pero la firma OAuth no coincide si **`siteurl` en la BD no coincide con la URL** que usa el cliente (ej. BD en `localhost` y ERP llamando por `host.docker.internal`).

**Recomendado (woocommerce-local):** el compose define `WORDPRESS_CONFIG_EXTRA` para que **`WP_HOME` / `WP_SITEURL` sigan el `Host`** de cada petición: mismo WP por **localhost** (navegador) y **host.docker.internal** (Django en Docker), sin tener que igualar sólo las opciones de la BD. Tras cambios en compose: `docker compose restart wordpress`.

Alternativa sólo BD (si no usas ese extra): en **`woocommerce-local`** ejecuta `./scripts/sync-wp-url-for-erp-docker.sh` o actualiza opciones (`siteurl`/`home`).

### Error: `relation "woo_ecommerce_connection" does not exist`

`/api/ecommerce/conexion/` opera sobre la **BD de la empresa**. Las tablas **`woo_ecommerce_connection`** y **`woo_sync_log`** se crean con migraciones **`woocommerce`** en ese tenant (`migrate` solo sobre `ewoa`/default **no** basta).

```bash
docker compose -f testing.local.yml exec django python manage.py migrate_empresa 15 --noinput
```

(Sustituye `15` por el `SuscriptorEmpresa.id` que usa tu usuario de login.)

### Parche BD: `store_url` / `wc_host` con localhost (solo si aplica)

Para corregir en BD sólo filas ya guardadas con `localhost` en el puerto típico (ajusta `company_id`):

```bash
docker compose -f testing.local.yml exec django python manage.py shell -c '
from django.db import connections
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.woocommerce.models.connection import EcommerceConnection
cid = 15  # SuscriptorEmpresa id
alias = CompanyDbResolver.resolve_company_db(cid)
for row in EcommerceConnection.objects.using(alias).all():
    u = (row.store_url or "")
    if "localhost" in u and ":8080" in u:
        row.store_url = u.replace("localhost", "host.docker.internal")
        row.save(using=alias)
        print("woo_ecommerce_connection", row.pk, "->", row.store_url)
with connections[alias].cursor() as c:
    c.execute(
        """UPDATE configuracion SET valor_texto =
           REPLACE(valor_texto, %s, %s)
           WHERE configuracion = %s AND valor_texto LIKE %s""",
        ("localhost", "host.docker.internal", "wc_host", "%localhost%"),
    )
    print("configuracion wc_host rows:", c.rowcount)
'
```

### Probar conexión (body)

```json
{
  "platform": "woocommerce",
  "store_url": "https://mitienda.com",
  "credentials": {
    "consumer_key": "ck_...",
    "consumer_secret": "cs_..."
  },
  "query_string_auth": false
}
```

### Guardar conexión (body)

Mismos campos + opcionales:

```json
{
  "platform": "woocommerce",
  "store_url": "https://mitienda.com",
  "credentials": { "consumer_key": "...", "consumer_secret": "..." },
  "activate": true,
  "sync_productos": true,
  "sync_terceros": false,
  "sync_transacciones": true,
  "sync_schedule_enabled": true,
  "sync_schedule_time": "02:00:00",
  "batch_limit": 100,
  "precio_numero": 1,
  "registrar_categorias_grupos": true,
  "bodegas_stock_ids": "1,2",
  "pedido_tipo_documento_id": 3,
  "pedido_bodega_id": 1
}
```

`pedido_tipo_documento_id` y `pedido_bodega_id` se usan para la futura creación automática del documento ERP cuando llegue un pedido de WooCommerce.

### Enviar productos seleccionados (body)

Panel **Tienda en línea → Enviar productos seleccionados** (`POST sync/enviar-productos/`):

```json
{
  "items": [
    { "id": 12, "ecommerce_mostrar": 1 },
    { "id": 34, "ecommerce_mostrar": 2 }
  ]
}
```

`ecommerce_mostrar`: **1** = publicar, **2** = borrador. El backend persiste ese valor y sincroniza solo esos IDs.

## Seguridad

- Credenciales y secreto webhook en `woo_ecommerce_connection` **cifradas con Fernet** (`FERNET_KEY`).
- No se exponen en GET; solo `credentials_configured: true`.
- Fallback legacy: claves `wc_*` en tabla `configuracion` si no hay conexión activa.

## Sincronización manual

| POST | Ruta | Requiere conexión activa + toggle |
|------|------|-----------------------------------|
| `sync/sincronizar-productos/` | `sync_productos` (todos marcados en ERP) |
| `sync/enviar-productos/` | `sync_productos` (lista explícita desde panel) |
| `sync/sincronizar-webhooks/` | `sync_transacciones` |
| `sync/sincronizar-imagenes/` | `sync_productos` |

## Job programado

```bash
python manage.py run_ecommerce_scheduled_sync
```

Cron sugerido cada minuto; ejecuta solo si `sync_schedule_enabled` y la hora coincide con `sync_schedule_time`.

## Webhook pedidos

`POST /api/ecommerce/orders/webhook/?empresa={nit}` — firma `X-WC-Webhook-Signature`.

## Modelos

- `woo_ecommerce_connection` — conexión única por tenant
- `woo_sync_log` — auditoría
- `inp_producto.ecommerce_mostrar`, `peso_kg`, `inp_producto_grupo.ecommerce_id`

## Pendiente

- Shopify (adaptador stub)
- Terceros doble vía
- Pedido → documento venta / pasarela
- Cola async con reintentos (rate limits)
