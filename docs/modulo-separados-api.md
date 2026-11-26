# Módulo Separados — API backend (integración front)

Documento para **`erp-web-front`**: rutas, permisos, cuerpos y respuestas.  
Base URL tenant (local): `{VITE_API_BASE_URL}` → prefijo **`/api/inventario/`**.

---

## ¿Back “completo” para UI operativa?

| Área | Estado |
|------|--------|
| Documento Separado (clase **22**), ítems, cerrar edición, anular | Listo (flujo documento estándar) |
| Inventario comprometido (sin salida física) | Listo |
| Abonos, recibo PDF, cuadre caja (RC POS) | Listo |
| Conversión Separado → FV (`documento-generacion`) | Listo |
| Tipos FV permitidos al cerrar venta | Listo |
| Contabilidad / anticipo cliente (CTB) | **Fuera de alcance** |
| Aplicar abonos como `DocumentoPago` al generar FV (evita doble cobro) | Listo |
| Cron vencimiento / estado VENCIDO | **Pendiente** |
| Informes saldos detallado — query `incluir_separado` | Listo (PDF/Excel) |
| Sync tipo clase 22 en admin / provisioning | Revisar por entorno |

La UI puede implementar **crear separado, abonar, imprimir recibo y facturar** con lo de abajo.

---

## Identificación del documento

- **Clase tipo documento:** `clase_documento = 22` (`CLASE_SEPARADO_VENTA`).
- **Cabecera** (`GET/PUT` documento): campos modelo expuestos en `DocumentoReadSerializer`:
  - `estado_separado` — `1` Activo, `2` Completado, `3` Facturado, `4` Cancelado, `5` Vencido
  - `fecha_limite_separado` (opcional, `YYYY-MM-DD`)
  - `documento_factura_separado` — id FV generada (cuando facturado)
- **Totales:** `tot_gran_total` = total a abonar; saldo vía endpoint de abonos.

---

## Flujo documento estándar

Mismo ViewSet que otras facturas/movimientos:

| Acción | Método | Ruta |
|--------|--------|------|
| CRUD cabecera / detalle | REST habitual | `/api/inventario/documentos-inv/` … |
| Cerrar edición (compromete stock) | `POST` | `/api/inventario/documentos-inv/{id}/cerrar_edicion/` |
| Anular (libera compromiso) | flujo anulación existente | según pantalla movimientos |
| Imprimir documento | `GET` | `/api/inventario/documentos-inv/{id}/imprimir/` |

Al **cerrar edición** el back pone `estado_separado = 1` (Activo) y compromete cantidades por línea.

---

## Abonos (acciones en `documentos-inv`)

Permisos DRF dinámicos:

| Endpoint | Método | Permiso |
|----------|--------|---------|
| `…/separado-abonos/` | `GET` | `inventory.view_documentopago` |
| `…/registrar-separado-abono/` | `POST` | `inventory.add_documentopago` |
| `…/anular-separado-abono/` | `POST` | `inventory.change_documento` |
| `…/separado-abono-recibo-pdf/` | `GET` | `inventory.view_documentopago` |
| `…/separado-tipos-destino-fv/` | `GET` | `inventory.view_documento` |

`{id}` = id del **documento separado**.

### `GET …/separado-abonos/`

**Respuesta 200:**

```json
{
  "message": "Abonos del separado",
  "data": {
    "abonos": [
      {
        "id": 1,
        "documento_id": 100,
        "forma_pago_id": 3,
        "forma_pago_descripcion": "Efectivo",
        "valor": "5000.000000",
        "numero_recibo": "RC-0002",
        "anulado": false,
        "observacion": "",
        "bodega_id": 1,
        "usuario_id": 2,
        "fecha": "2026-05-10",
        "created_at": "2026-05-10T15:30:00+00:00",
        "estado_separado": 2
      }
    ],
    "total_abonado": "10000.000000",
    "saldo_pendiente": "0.000000"
  }
}
```

### `POST …/registrar-separado-abono/`

**Body (JSON):**

```json
{
  "valor": "5000",
  "forma_pago_id": 3,
  "bodega_id": 1,
  "observacion": "opcional"
}
```

- `forma_pago_id` obligatorio; forma activa y `para_ventas = true`.
- `bodega_id` opcional si las líneas tienen bodega.
- Valida día abierto (proceso diario) y que `valor` ≤ saldo pendiente.
- Genera `numero_recibo` tipo **`RC-####`** (consecutivo POS ingreso por bodega).

**Respuesta 201:**

```json
{
  "message": "Abono registrado",
  "data": { /* mismo shape que un ítem en abonos[] */ }
}
```

Si el abono cubre el total → `estado_separado` pasa a **2 (Completado)**.

### `POST …/anular-separado-abono/`

**Body:**

```json
{
  "abono_id": 1,
  "observacion": "opcional"
}
```

**Respuesta 200:** `message`: `"Abono anulado"`, `data` con `anulado: true`.  
No permitido si separado **Facturado** o **Cancelado**.

### `GET …/separado-abono-recibo-pdf/?abono_id={id}`

- Respuesta: **`application/pdf`** (inline).
- Tirilla POS (misma familia que recibo ingreso).

### `GET …/separado-tipos-destino-fv/`

Lista tipos **factura venta** activos para el modal “cerrar venta”:

- Si hay filas en `TipoDocumentoGeneracionDestino` para el tipo origen → solo esos.
- Si no hay filas → todas las FV activas.

**Respuesta 200:**

```json
{
  "message": "Tipos de factura de venta permitidos para cerrar el separado",
  "data": [
    {
      "id": 10,
      "codigo": "FV",
      "descripcion": "Factura venta",
      "clase_documento": 1
    }
  ]
}
```

---

## Convertir a factura de venta

ViewSet **`documento-generacion`** (no está bajo `documentos-inv`):

| Acción | Método | Ruta |
|--------|--------|------|
| Mapa conversiones | `GET` | `/api/inventario/documento-generacion/conversiones/` |
| Buscar orígenes | `POST` | `/api/inventario/documento-generacion/buscar/` |
| Ítems pendientes | `GET` | `/api/inventario/documento-generacion/items-pendientes/?documento_origen_id=` |
| Generar FV | `POST` | `/api/inventario/documento-generacion/generar/` |

**Reglas Separado → FV:**

- Origen con `estado_separado = 2` (Completado) y saldo abonos **0**.
- Tras generar: origen **Facturado**, compromiso consumido, `documento_factura_separado` apunta a la FV.

**Ejemplo `POST …/generar/`** (crear FV nueva):

```json
{
  "documento_origen_id": 100,
  "bodega_id": 1,
  "crear_nuevo": true,
  "tipo_documento_destino_id": 10,
  "prefijo": "FV",
  "items": [
    { "item_origen_id": 501, "cantidad_a_procesar": "1.000000" }
  ]
}
```

Usar `tipo_documento_destino_id` devuelto por `separado-tipos-destino-fv`.  
Errores: contrato `DOCGEN_*` (y validación separado vía mensaje conversión).

---

## Errores abonos (`SEPAB_*`)

Formato estándar:

```json
{
  "message": "…",
  "errors": [
    {
      "code": "SEPAB_030",
      "message": "…",
      "solution": "…",
      "field": "valor"
    }
  ]
}
```

**Idioma:** enviar `Accept-Language: en` para mensajes en inglés (traducciones en `locale/en`).  
Códigos frecuentes: `SEPAB_001` permiso, `SEPAB_002` abono no existe, `SEPAB_020` no es separado, `SEPAB_021` estado no permite abono, `SEPAB_030` excede saldo.

Inventario insuficiente al agregar línea: error ítem documento (existencia disponible = físico − comprometido).

---

## Informe saldos detallado — incluir separados

Export PDF/Excel existente; el front envía el toggle como query param:

| Endpoint | Parámetro |
|----------|-----------|
| `GET /api/inventario/saldos-detallado-export/pdf` | `incluir_separado=true\|false` (default `false`) |
| `GET /api/inventario/saldos-detallado-export/excel` | mismo |

Con `incluir_separado=true` el informe añade por producto/bodega:

- **Stock físico** (saldo a fecha de corte, igual que “Cantidad” hoy)
- **Comprom. sep.** — suma de `DocumentoInventarioCompromiso` activos
- **Disponible** — físico − comprometido

El comprometido es **estado actual** al generar el informe (no histórico a fecha de corte).

---

## Servicio HTTP front (sugerencia)

Rutas relativas al proxy axios (`/inventario/…`):

```text
GET    /inventario/documentos-inv/{id}/separado-abonos/
POST   /inventario/documentos-inv/{id}/registrar-separado-abono/
POST   /inventario/documentos-inv/{id}/anular-separado-abono/
GET    /inventario/documentos-inv/{id}/separado-abono-recibo-pdf/?abono_id=
GET    /inventario/documentos-inv/{id}/separado-tipos-destino-fv/
POST   /inventario/documento-generacion/generar/
```

---

## Tests back de referencia

```bash
docker compose -f testing.local.yml exec -T django pytest \
  ewoa/inventory/tests/test_separado_*.py -q --tb=short
```
