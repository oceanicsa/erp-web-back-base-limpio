# API integraciones — sistemas externos

Referencia para integradores (sin sesión ERP). Prefijo: **`/api/integraciones/`**
(rutas actuales sin `/v1/`; equivalente spec: `/api/v1/entrada/{entidad}/`).

Legado sistext: `Oceanicapi/oceanicapi/docs/sistext/README.md`.

---

## Autenticación HMAC (cliente)

| Header | Uso |
|--------|-----|
| `X-Client-Id` | Id público |
| `X-Timestamp` | Unix segundos; ventana ±5 min |
| `X-Firma` | Base64 HMAC-SHA256(secret, material) |
| `Idempotency-Key` | Obligatorio en POST entrada |
| `Content-Type` | `application/json` |

Material:

- **POST:** `timestamp + "." +` bytes exactos del body
- **GET:** `timestamp + "." +` ruta con `/` final

**Scopes** (en credencial, separados por espacio):

`documentos.crear`, `documentos.leer`, `terceros.crear`, `terceros.leer`,
`productos.crear`, `productos.leer`, `recibos_caja.crear`, `recibos_caja.leer`,
`mensajes.leer`.

## Compat Sistext

`compat_sistext_headers=true`: `X-OC-Empresa` (NIT), POST `X-OC-Firma`, GET `X-OC-Firma2`.

---

## Entrada push (asíncrono)

| Entidad | Ruta | Scope | Body |
|---------|------|-------|------|
| Documentos | `POST entrada/documentos/` | `documentos.crear` | Array sistext (máx. 100) |
| Terceros | `POST entrada/terceros/` | `terceros.crear` | Array; `identificacion` obligatorio |
| Productos | `POST entrada/productos/` | `productos.crear` | Array; `codigo`, `descripcion` |
| Recibos caja | `POST entrada/recibos-caja/` | `recibos_caja.crear` | Array; payload CxC interno |

**Legacy:** `POST documentos/` = `entrada/documentos/`.

**Respuestas:** **202** + `creado: true` o **200** idempotencia. Estructura inválida → **422**
con `errores[]` (`indice`, `campo`, `code`, `message`).

```json
{
  "mensaje_id": "uuid",
  "estado": "pendiente",
  "operacion": "documentos.crear",
  "llave_idempotencia": "...",
  "recibido_en": "ISO-8601",
  "creado": true
}
```

## Consulta mensaje

`GET mensajes/{uuid}/` — scope `mensajes.leer`.

## Salida lectura (síncrono)

`GET salida/{entidad}/` — `terceros`, `productos`, `documentos`, `recibos-caja`.

Query: `page`, `pageSize` (máx. 200), `q`, `updated_since`, `fecha_desde`, `fecha_hasta`.

OAuth2/JWT spec: **pendiente**; misma firma HMAC hoy.

---

## Procesamiento

Worker Redis `consume_integraciones --loop`. Consultar mensaje hasta `aplicado` o `rechazado`.

| Entidad | Reglas aplicación |
|---------|-------------------|
| Documentos | REST `DocumentoSerializer` + ítems; tercero id o NIT; ver rechazos en HTML referencia |
| Terceros | `TerceroCreateSerializer`; rechaza duplicado por NIT |
| Productos | `ProductoSerializer`; `tarifa_iva` / alias `porcentaje_iva` |
| Recibos | `ReciboCxcService.create_recibo`; cuentas y tercero con alias documentados |

Usuario servicio: `integracion_usuario_servicio` (config general) o `usuario_integracion_id`.

## Errores frecuentes

| Código HTTP | `code` | Causa |
|-------------|--------|--------|
| 401 | `INTEGRACION_AUTH` | Firma/timestamp |
| 403 | `INTEGRACION_SCOPE` | Scope insuficiente (`scope_requerido` en body) |
| 422 | `INTEGRACION_VALIDACION` | Obligatorios / JSON |
| — | `INTEGRACION_PERMISO_USUARIO` | Usuario integración sin permiso Django (mensaje `rechazado`) |
| 400 | `INTEGRACION_*` | Regla ERP (mensaje `rechazado`; ver catálogo en HTML referencia § rechazos) |

Webhook opcional: eventos `mensaje.aplicado` / `mensaje.rechazado` firmados (si URL configurada).

---

## UNNO → Oceanic ERP Pyme (pasarela sistext)

Flujo distinto a **entrada push** HMAC: el tenant UNNO envía documentos cerrados
desde **Configuración → Conexión ERP Pyme** (token + URL sistext + tipos
habilitados). Implementación: `ErpPymeEnvioService` /
`ErpPymePayloadBuilder`. Referencia Oceanic:
`Oceanicapi/oceanicapi/docs/sistext/documentos.md`.

**Permisos (EZG):** ver/editar con `core.view/change_configuraciongeneral` o,
por compatibilidad, `contabilidad.view/change_plandecuentas`. No exige módulo
contabilidad para enviar.

**Fase operativa:** iniciar con **facturas de venta**; el resto de clases ya
tiene builder y tests, se habilita por tipo en config.

### Origen

| Campo | Valor |
|-------|--------|
| `origen` (pasarela) | `52` (constante `ERP_PYME_ORIGEN_UNNO`, sistema externo sistext) |
| `info_json.sistema_origen` | `"UNNO"` |
| `info_json.documento_unno_id` | Id documento en UNNO |

La integración UNNO usa `origen` **52** en pasarela; el vínculo con UNNO va en `info_json` (`sistema_origen`, `documento_unno_id`).

### `tipo_documento` (sistext)

| sistext | Clase UNNO (resumen) |
|---------|----------------------|
| `fv` | Factura venta |
| `nc_fv` | NC factura venta |
| `fc` | Factura compra |
| `nc_fc` | NC factura compra |
| `inv` | Movimiento inventario / producción |

`rem`, `nc` (genérico) y otros no forman parte del envío UNNO v1.

### `codigo_documento`

- **FV:** config global o por tipo habilitado (`codigo_documento_oceanic`).
- **INV (clase movimiento):** mismo criterio; si no hay override, se usa el
  **código del tipo de documento** en UNNO (debe coincidir con Pyme, ej. `PRO`).

### Ítems

```json
"documento_items": [
  {
    "codigo_externo": "código producto en Pyme",
    "bodega_externa": "código bodega en Pyme"
  }
]
```

En maestros UNNO: ítems usan `Producto.codigo` y `Bodega.codigo_externo` (si
vacío, prefijo de bodega).

### Fuera de alcance (por definir)

- **Consumo de kits** (documento derivado de producción): regla de envío pendiente.
- **Push HMAC** (`/api/integraciones/entrada/…`): no es el canal UNNO→Pyme;
  sigue para otros integradores.
