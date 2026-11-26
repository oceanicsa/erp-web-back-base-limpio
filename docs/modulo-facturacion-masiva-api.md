# Facturación masiva — API backend (integración front)

Documento para **`erp-web-front`**: rutas, permisos, cuerpos y respuestas.  
Base URL tenant: `{VITE_API_BASE_URL}` → prefijo **`/api/inventario/`**.

Cabecera **`Accept-Language: en`** (u otro locale soportado) traduce `message`, `solution` y textos de error API vía `django.po`. Los códigos **`FMAS_*`** no los traduce el front.

---

## Requisitos previos en tenant

| Requisito | Dónde |
|-----------|--------|
| Módulo facturación del plan | `RequireModuloFacturacionPermission` |
| Toggle **Usar facturación masiva** | `ConfiguracionGeneral` → clave `usar_facturacion_masiva` (también en `GET parametros`) |
| Permiso configuración | Django: `inventory.gestionar_facturacion_masiva` |
| Permiso generar / historial | Django: `inventory.generar_facturacion_masiva` |

Si el toggle está apagado: **`FMAS_003`** (400). Sin permiso: **`FMAS_002`** (403).

---

## Prefijo REST

ViewSet registrado como **`facturacion-masiva`**:

```
/api/inventario/facturacion-masiva/<acción>/
/api/inventario/facturacion-masiva/<id>/<acción>/   (detalle por ejecución)
```

Todas las rutas exigen usuario autenticado + plan activo + módulo facturación.

---

## Configuración global y terceros

Permiso: **`gestionar_facturacion_masiva`**.

### `GET …/parametros/`

Devuelve defaults guardados y estado del módulo.

**200:**

```json
{
  "data": {
    "usar_facturacion_masiva": true,
    "tipo_documento_id": 12,
    "prefijo": "BM1",
    "consecutivo_inicial": 1000,
    "observacion_predeterminada": ""
  }
}
```

### `PUT …/parametros/`

Body parcial (todos opcionales):

```json
{
  "usar_facturacion_masiva": true,
  "tipo_documento_id": 12,
  "prefijo": "BM1",
  "consecutivo_inicial": 1000,
  "observacion_predeterminada": "Facturación mensual"
}
```

**200:** mismo shape que `GET`.

### `GET …/terceros/`

Query:

| Param | Descripción |
|-------|-------------|
| `activo` | `true` / `false` / omitido (= todos) |
| `buscar` | Texto en nombre o identificación |

**200:**

```json
{
  "data": [
    {
      "id": 1,
      "tercero_id": 50,
      "tercero_nombre": "Cliente SA",
      "identificacion": "900123456",
      "activo": true,
      "valor_estimado": "150000.00",
      "productos": [
        {
          "id": 10,
          "producto_id": 3,
          "producto_descripcion": "Servicio A",
          "cantidad": "1.00",
          "precio_unitario": null,
          "orden": 0
        }
      ]
    }
  ]
}
```

`precio_unitario` null → el back resuelve precio de venta vigente al generar.

### `POST …/terceros/`

Reemplaza líneas de productos del tercero (upsert config).

```json
{
  "tercero_id": 50,
  "activo": true,
  "productos": [
    {
      "producto_id": 3,
      "cantidad": "2",
      "precio_unitario": "50000",
      "orden": 0
    }
  ]
}
```

**200:** un elemento igual al ítem de `GET terceros`.  
**Errores:** **`FMAS_010`** (tercero), **`FMAS_011`** (producto).

### `POST …/terceros/copiar/`

```json
{
  "origen_config_id": 1,
  "destino_tercero_id": 51
}
```

**200:** config del destino (mismo shape que guardar tercero). **`FMAS_004`** si origen no existe.

### `POST …/terceros/eliminar-masivo/`

```json
{ "config_ids": [1, 2, 3] }
```

**200:** `{ "data": { "eliminados": 3 } }`

### `POST …/terceros/activo-masivo/`

```json
{ "config_ids": [1, 2], "activo": false }
```

**200:** `{ "data": { "actualizados": 2 } }`

### `POST …/terceros/agregar-producto/`

Añade o actualiza un producto en varias configs.

```json
{
  "config_ids": [1, 2],
  "producto_id": 3,
  "cantidad": "1",
  "precio_unitario": "10000"
}
```

**200:** `{ "data": { "agregados": 1, "actualizados": 1 } }` · **`FMAS_011`**

---

## Importación Excel (config terceros)

Permiso: **`gestionar_facturacion_masiva`**.  
Multipart campo **`archivo`** (`.xlsx`).

Columnas plantilla:

| Columna Excel | Significado |
|---------------|-------------|
| Identificación tercero | NIT/CC del tercero activo |
| Código producto | Código ERP |
| Cantidad | Opcional |
| Precio | Opcional (override) |
| Activo (S/N) | S = config activa |

### `GET …/terceros/plantilla-importacion/`

**200:** descarga `plantilla_facturacion_masiva.xlsx`.

### `POST …/terceros/validar-importacion/`

Solo valida, no persiste.

**200 (OK):**

```json
{
  "data": {
    "valido": true,
    "cant_terceros": 5,
    "cant_filas": 12
  }
}
```

**200 (con errores por fila):**

```json
{
  "data": {
    "valido": false,
    "cant_filas": 10,
    "cant_errores": 2,
    "errores": [{ "fila": 3, "message": "…" }]
  }
}
```

**400:** **`FMAS_032`** (sin archivo), **`FMAS_030`**, **`FMAS_031`**.

### `POST …/terceros/importar/`

Mismo upload; si `valido`, persiste configs.

**200:** `{ "data": { "valido": true, "cant_terceros": N, "cant_filas": M } }`

---

## Generación (preview + cola async)

Permiso: **`generar_facturacion_masiva`**.

Por cada tercero el back (worker): **crea documento → paga con forma de pago del tipo doc**; **CxC** en el mismo request; **contabilidad** intenta generar asiento **después de confirmar** la transacción (si falla configuración o reglas, la factura **sí queda creada** y el detalle de la fila añade el error o «Pendiente de contabilizar»); **DIAN** según reglas del tipo. Un tercero fallido **no detiene** el lote.

Solo **factura de venta o remisión** (**`FMAS_021`**). Periodo contable abierto (**`FMAS_022`**).  
Una sola ejecución **`pendiente`** o **`en_proceso`** a la vez (**`FMAS_005`**).

`prefijo` en generar/preview = **prefijo de bodega** (misma regla que movimientos), no el literal del tipo documento.

### `POST …/preview/`

```json
{
  "fecha_factura": "2026-11-15",
  "tercero_ids": [],
  "permitir_repetir_periodo": false
}
```

`tercero_ids` vacío u omitido = todos los configs activos con tercero activo.

`permitir_repetir_periodo` (opcional, default `false`): si es `true`, no omite terceros que ya tuvieron factura masiva en ese **año/mes** (calendario de `fecha_factura`); al generar se actualiza la trazabilidad al documento nuevo.

**200:**

```json
{
  "data": {
    "terceros": 10,
    "items": 25,
    "valor_estimado": "1234567.89",
    "omitidos_periodo": 2,
    "permitir_repetir_periodo": false,
    "anio": 2026,
    "mes": 11
  }
}
```

**400:** **`FMAS_023`** (sin fecha), **`FMAS_022`**, etc.

### `POST …/generar/`

```json
{
  "fecha_factura": "2026-11-15",
  "tipo_documento_id": 12,
  "prefijo": "BM1",
  "consecutivo_inicial": 1000,
  "observacion": "Facturación noviembre",
  "tercero_ids": [],
  "permitir_repetir_periodo": false
}
```

**202:**

```json
{
  "message": "Generación de facturación masiva en cola",
  "data": {
    "id": 7,
    "fecha_factura": "2026-11-15",
    "anio": 2026,
    "mes": 11,
    "permitir_repetir_periodo": false,
    "tipo_documento_id": 12,
    "prefijo": "BM1",
    "estado": "pendiente",
    "usuario_id": 1,
    "creado_en": "2026-11-15T10:00:00+00:00",
    "finalizado_en": null,
    "progreso": {
      "hecho": 0,
      "total": 10,
      "exitos": 0,
      "incidencias": 0,
      "omitidos": 2,
      "valor_facturado": "0.00",
      "estado": "pendiente",
      "tercero_actual": ""
    }
  }
}
```

**400:** **`FMAS_024`**, **`FMAS_025`**, **`FMAS_005`**, **`FMAS_020`**, **`FMAS_021`**, **`FMAS_022`**.

**Polling:** `GET …/{id}/estado/` cada pocos segundos hasta estado terminal.

**WebSocket (opcional):** evento **`facturacion_masiva_ejecucion`** al finalizar (mismo canal notificaciones usuario).

---

## Historial y detalle de ejecución

Permiso: **`generar_facturacion_masiva`**.

### Estados ejecución (`data.estado` / `progreso.estado`)

| Valor | Significado |
|-------|-------------|
| `pendiente` | En cola |
| `en_proceso` | Procesando terceros |
| `completada` | Todo OK |
| `completada_con_errores` | Terminó con incidencias |
| `error` | Fallo global del worker |

### `GET …/ejecuciones/`

Query: `anio`, `estado` (opcionales). Máx. 200 filas.

**200:** `{ "data": [ { …serializar_ejecucion… } ] }`

### `GET …/{id}/estado/`

**200:**

```json
{
  "message": "Estado ejecución facturación masiva",
  "data": {
    "id": 7,
    "progreso": {
      "hecho": 5,
      "total": 10,
      "exitos": 4,
      "incidencias": 1,
      "omitidos": 2,
      "valor_facturado": "500000.00",
      "estado": "en_proceso",
      "tercero_actual": "Último tercero procesado"
    }
  }
}
```

**404:** **`FMAS_004`**

### `GET …/{id}/detalles/`

Query: `estado` (`pendiente`|`omitido`|`correcto`|`error`), `buscar`.

**200:**

```json
{
  "data": [
    {
      "id": 100,
      "tercero_id": 50,
      "tercero_nombre": "Cliente SA",
      "identificacion": "900123456",
      "estado": "correcto",
      "valor_factura": "150000.00",
      "documento_referencia": "FV-1001",
      "detalle": "Creada · CxC · contabilizada/DIAN según tipo documento"
    }
  ]
}
```

Estados detalle: `pendiente`, `omitido`, `correcto`, `error`.  
Campo **`detalle`**: texto libre (errores de negocio o resumen éxito). Se genera en el worker (locale del servidor, normalmente **es**).

---

## Exportes

Permiso: **`generar_facturacion_masiva`**. Respuesta binaria Excel o PDF.

| Método | Ruta | Query |
|--------|------|-------|
| `GET` | `…/ejecuciones/export/excel/` | `anio`, `estado` |
| `GET` | `…/ejecuciones/export/pdf/` | idem |
| `GET` | `…/{id}/export/excel/` | — |
| `GET` | `…/{id}/export/pdf/` | — |

Enviar **`Accept-Language`** para títulos de columnas traducidos.

---

## Contrato de error JSON

```json
{
  "message": "Texto principal",
  "errors": [
    {
      "code": "FMAS_00X",
      "message": "Texto principal",
      "solution": "Opcional",
      "field": "campo_formulario"
    }
  ]
}
```

| Código | HTTP | Cuándo |
|--------|------|--------|
| FMAS_001 | 400 | Genérico |
| FMAS_002 | 403 | Sin permiso (`gestionar` / `generar` en mensaje) |
| FMAS_003 | 400 | Módulo desactivado |
| FMAS_004 | 404 | Ejecución / config no encontrada |
| FMAS_005 | 400 | Ya hay ejecución en curso |
| FMAS_010 | 400 | Tercero inválido |
| FMAS_011 | 400 | Producto inválido |
| FMAS_020 | 400 | Tipo documento inactivo |
| FMAS_021 | 400 | Tipo no permitido (solo FV/remisión) |
| FMAS_022 | 400 | Periodo cerrado o inexistente |
| FMAS_023 | 400 | Falta `fecha_factura` (preview) |
| FMAS_026 | 400 | `fecha_factura` con formato inválido |
| FMAS_024 | 400 | Falta tipo/prefijo (generar) |
| FMAS_025 | 400 | Sin terceros a facturar |
| FMAS_033 | 400 | Producto duplicado en lista tercero |
| FMAS_036 | 400 | Falta vendedor predeterminado en tipo doc |
| FMAS_034 | 400 | Cantidad inválida o ≤ 0 |
| FMAS_035 | 500 | Ejecución no persistió en BD tenant |
| FMAS_030 | 400 | Excel vacío |
| FMAS_031 | 400 | Columna Excel faltante |
| FMAS_032 | 400 | Multipart sin `archivo` |

Errores de fila en import usan `message` traducible sin código `FMAS_*` en el array `errores`.

---

## Flujo UI sugerido

1. **Parámetros:** `GET/PUT parametros` + toggle módulo.
2. **Maestro terceros:** `GET terceros`, CRUD `POST terceros`, acciones masivas, import Excel.
3. **Generar:** formulario → `preview` → confirmar → `POST generar` → poll `GET {id}/estado` (+ WS opcional) → pantalla detalle `GET {id}/detalles`.
4. **Historial:** `GET ejecuciones` + export.

---

## i18n backend

Textos API en **`locale/en/LC_MESSAGES/django.po`** (códigos `FMAS_*` y mensajes de proceso). Tras cambios: `compilemessages -l en` en deploy.  
Test referencia: `ewoa/inventory/tests/test_facturacion_masiva_service.py::test_error_modulo_inactivo_en_ingles`.
