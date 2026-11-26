# Precuenta POS - Backend

## Endpoint

`GET /api/pos/documento/{id}/precuenta`

## Query params

- `imprimir` (opcional, booleano)
  - `false` (default): devuelve JSON estructurado para frontend
  - `true`: genera/retorna PDF de precuenta

## Comportamiento

### `imprimir=false`

Retorna `200` con estructura JSON (no texto plano):

```json
{
  "message": "Precuenta generada exitosamente",
  "data": {
    "cabecera": {
      "empresa": "Oceanic SAS",
      "nit": "900123456-7",
      "almacen": "Bodega Principal",
      "vendedor": "Juan Perez",
      "mesa": "Mesa 10",
      "tipo_documento": "FE",
      "prefijo": "POS",
      "numero": 123,
      "anulado": false,
      "fecha": "2026-03-25",
      "hora": "14:30:22"
    },
    "items": [],
    "resumen_items": {
      "cantidad_items": 0,
      "total_unidades": 0.0,
      "total_unidades_fmt": "0"
    },
    "impuestos": {
      "iva": {
        "base": 0.0,
        "porcentaje": 0.0,
        "valor": 0.0,
        "base_fmt": "0,00",
        "porcentaje_fmt": "0,00",
        "valor_fmt": "0,00"
      },
      "inc": {
        "base": 0.0,
        "porcentaje": 0.0,
        "valor": 0.0,
        "base_fmt": "0,00",
        "porcentaje_fmt": "0,00",
        "valor_fmt": "0,00"
      },
      "ibua": { "tarifa": 0.0, "valor": 0.0 },
      "icui": { "tarifa": 0.0, "valor": 0.0 },
      "licor": { "tarifa": 0.0, "valor": 0.0 },
      "cigarrillo": { "tarifa": 0.0, "valor": 0.0 }
    },
    "totales": {
      "total_gravado": 0.0,
      "total_documento": 0.0,
      "descuento": 0.0,
      "propina_porcentaje": 10.0,
      "propina_valor": 0.0,
      "total_inc_propina": 0.0,
      "total_documento_fmt": "0,00",
      "descuento_fmt": "0,00",
      "propina_valor_fmt": "0,00",
      "total_inc_propina_fmt": "0,00"
    },
    "footer": ""
  }
}
```

Ejemplo con ítems:

```json
{
  "message": "Precuenta generada exitosamente",
  "data": {
    "cabecera": {
      "empresa": "Oceanic SAS",
      "nit": "900123456-7",
      "almacen": "Bodega Principal",
      "vendedor": "Juan Perez",
      "mesa": "Mesa 10",
      "tipo_documento": "FE",
      "prefijo": "POS",
      "numero": 124,
      "anulado": false,
      "fecha": "2026-03-25",
      "hora": "14:35:10"
    },
    "items": [
      {
        "codigo": "P001",
        "descripcion": "Producto 1",
        "cantidad": 2.0,
        "precio_unitario": 15000.0,
        "total": 30000.0
      },
      {
        "codigo": "P002",
        "descripcion": "Producto 2",
        "cantidad": 1.0,
        "precio_unitario": 20000.0,
        "total": 20000.0
      }
    ],
    "resumen_items": {
      "cantidad_items": 2,
      "total_unidades": 3.0
    },
    "totales": {
      "total_documento": 50000.0,
      "propina_porcentaje": 10.0,
      "propina_valor": 5000.0,
      "total_inc_propina": 55000.0
    }
  }
}
```

### `imprimir=true`

- Marca `inm_documento.precuenta_generada = true`
- Registra auditoría en `inm_documento_auditoria`:
  - `accion = modificar_documento`
  - `motivo = "Imprime precuenta"`
- Retorna PDF (`FileResponse`) con plantilla de precuenta POS.

## Configuración usada

- `pos_propina_porcentaje` para cálculo de propina
- `ancho_impresora_pos` para ancho de tirilla PDF (fallback: `80mm`)

## Notas frontend

- Para previsualización en UI: consumir `imprimir=false`
- Para imprimir/descargar PDF: consumir `imprimir=true`
- La respuesta de `imprimir=true` es binaria (PDF), no JSON

---

# Pagar POS - Backend

## Endpoint

`POST /api/pos/documento/{id}/pagar`

## Request

```json
{
  "documento": 123,
  "pagos": [
    {
      "forma_pago": 1,
      "valor_pago": 50000,
      "valor_recibido": 60000,
      "valor_cambio": 10000,
      "propina": 5000
    }
  ],
  "imprimir": false
}
```

## Response `200`

```json
{
  "message": "Documento pagado exitosamente",
  "data": {
    "documento": 123,
    "pagos": [
      {
        "forma_pago": 1,
        "valor_pago": 50000.0,
        "valor_recibido": 60000.0,
        "valor_cambio": 10000.0,
        "propina": 5000.0
      }
    ]
  }
}
```

## Reglas de negocio

- Reutiliza validaciones existentes de `DocumentoService.pagar_documento`.
- Si documento ya está pagado: error `DOCINV_012`.
- Registra auditoría POS en `inm_documento_auditoria` con motivo `Paga documento POS`.
- Si `imprimir=true`, retorna PDF (precuenta POS) en lugar de JSON.

---

# Anular documento POS - Backend

## `POST` explícito

`POST /api/pos/documento/{id}/anular`

Sin body obligatorio. Marca el documento con `anulado = true` y devuelve el documento serializado.

### Response `200`

```json
{
  "message": "Documento anulado exitosamente",
  "data": { }
}
```

(`data` corresponde al serializer de lectura del documento, mismo criterio que en otros endpoints POS.)

### Auditoría

En `inm_documento_auditoria`:

- `accion = modificar_documento`
- `motivo = "Anulación documento POS"`
- `datos_anteriores` / `datos_nuevos` incluyen el cambio de `anulado`

### Errores habituales

- Documento ya anulado
- Tipo de documento inactivo (no editable)
- Período contable cerrado para la fecha del documento
- Sin permiso de actualización sobre documentos (`update`)
- Documento no encontrado

(Reutiliza `DocumentoService._validar_documento_para_anular`.)

## `DELETE` (misma operación funcional)

`DELETE /api/pos/documento/{id}/`

No borra el registro físicamente: también pone `anulado = true` y audita el cambio.

- Body opcional: `{"motivo": "texto libre"}`. Si no se envía o viene vacío, el motivo en auditoría es `"Eliminación documento POS (DELETE)"`.

### Response `200`

```json
{
  "message": "Documento eliminado exitosamente",
  "data": { }
}
```

### Frontend / precuenta

Tras anular, la cabecera de precuenta (`GET …/precuenta`) expone `cabecera.anulado: true` cuando corresponda; conviene bloquear pago u operaciones que el negocio restrinja para documentos anulados.

