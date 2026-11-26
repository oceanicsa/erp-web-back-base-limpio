# Verificación saldos CxC — URLs y JSON

Todas cuelgan de **`/api/cxc/`** (más el prefijo de tu API, p. ej. `https://host/api/cxc/...`).

---

## 1. Ejecutar verificación o corrección

**URL:** `POST /api/cxc/verificacion-saldos/ejecutar/`

### Qué envía (body JSON)

**Solo verificar todo el período:**

```json
{
  "anio": 2026,
  "mes": 4,
  "modo_corregir": false
}
```

**Verificar solo unos documentos (`documento_id` de `inm_documento`):**

```json
{
  "anio": 2026,
  "mes": 4,
  "modo_corregir": false,
  "documento_ids": [101, 102]
}
```

**Verificar y corregir en base de datos:**

```json
{
  "anio": 2026,
  "mes": 4,
  "modo_corregir": true
}
```

**Enero 2026 y meses siguientes que existan en catálogo de períodos:**

```json
{
  "anio": 2026,
  "mes": 1,
  "modo_corregir": false,
  "meses_siguientes": true
}
```

| Campo | Obligatorio | Notas |
|-------|-------------|--------|
| `anio` | sí | entero |
| `mes` | sí | entero 1–12 |
| `modo_corregir` | no | default `false` (en JSON, boolean; si se envía por formulario, usar `0`/`1` o cadenas `true`/`false` — nunca el string literal `"false"` como único dato, que en multipart puede interpretarse mal) |
| `documento_ids` | no | array de enteros; si no va, se revisan todos los del período |
| `meses_siguientes` | no | default `false`. Si `true`, procesa el período indicado y cada mes posterior **que exista** en `ttp_periodo` (meses sin período creado se omiten sin error) |

**Auditoría en BD:** el detalle de discrepancias se guarda en la ejecución, pero **solo las primeras 200 filas** si hay más; se exponen `detalle_registros_truncados` y `detalle_cantidad_total` en el listado/detalle de ejecuciones (`GET`). En el **`POST` ejecutar**, las filas van solo en `data.periodos[].detalle` (no hay `detalle` en la raíz de `data`).

### Respuestas JSON (201)

**Caso A — Sin discrepancias**

```json
{
  "message": "Verificación de saldos CxC completada",
  "data": {
    "ejecucion_id": 1,
    "anio": 2026,
    "mes": 4,
    "modo_corregir": false,
    "documentos_revisados": 120,
    "documentos_corregidos": 0,
    "documentos_con_diferencias": 0,
    "meses_siguientes": false,
    "periodos": [
      {
        "anio": 2026,
        "mes": 4,
        "documentos_revisados": 120,
        "documentos_corregidos": 0,
        "documentos_con_diferencias": 0,
        "detalle": []
      }
    ]
  }
}
```

**Caso B — Con discrepancias (cabecera CxC y/o saldo mensual desfasado)**

```json
{
  "message": "Verificación de saldos CxC completada",
  "data": {
    "ejecucion_id": 2,
    "anio": 2026,
    "mes": 4,
    "modo_corregir": false,
    "documentos_revisados": 120,
    "documentos_corregidos": 1,
    "documentos_con_diferencias": 1,
    "meses_siguientes": false,
    "periodos": [
      {
        "anio": 2026,
        "mes": 4,
        "documentos_revisados": 120,
        "documentos_corregidos": 1,
        "documentos_con_diferencias": 1,
        "detalle": [
          {
            "periodo_anio": 2026,
            "periodo_mes": 4,
            "tipo_linea": "documento_cxc",
            "documento_id": 101,
            "clase_documento": 1,
            "prefijo": "FV",
            "numero_documento": 55,
            "saldo_registrado": 100000.0,
            "saldo_calculado": 80000.0,
            "diferencia": 20000.0,
            "anio_periodo": null,
            "mes_periodo": null
          },
          {
            "periodo_anio": 2026,
            "periodo_mes": 4,
            "tipo_linea": "saldo_cxc_mensual",
            "documento_id": 101,
            "clase_documento": 1,
            "prefijo": "FV",
            "numero_documento": 55,
            "saldo_registrado": 100000.0,
            "saldo_calculado": 80000.0,
            "diferencia": 20000.0,
            "anio_periodo": 2026,
            "mes_periodo": 4
          }
        ]
      }
    ]
  }
}
```

**Caso C — Corrigiendo (`modo_corregir: true`)**  
El `detalle` de cada período es el mismo criterio que en verificación: filas donde había diferencia **en el momento de la consulta** (el backend no vuelve a consultar tras escribir en BD).

```json
{
  "message": "Saldos CxC corregidos",
  "data": {
    "ejecucion_id": 3,
    "anio": 2026,
    "mes": 4,
    "modo_corregir": true,
    "documentos_revisados": 120,
    "documentos_corregidos": 2,
    "documentos_con_diferencias": 2,
    "meses_siguientes": false,
    "periodos": [
      {
        "anio": 2026,
        "mes": 4,
        "documentos_revisados": 120,
        "documentos_corregidos": 2,
        "documentos_con_diferencias": 2,
        "detalle": [
          {
            "periodo_anio": 2026,
            "periodo_mes": 4,
            "tipo_linea": "documento_cxc",
            "documento_id": 101,
            "clase_documento": 1,
            "prefijo": "FV",
            "numero_documento": 55,
            "saldo_registrado": 100000.0,
            "saldo_calculado": 80000.0,
            "diferencia": 20000.0,
            "anio_periodo": null,
            "mes_periodo": null
          }
        ]
      }
    ]
  }
}
```

**Caso D — Varios períodos (`meses_siguientes: true`)**

Un solo **HTTP 201** al terminar todos los meses (no hay un JSON por mes). En `data`:

- Los totales de raíz (`documentos_revisados`, etc.) son la **suma** de todos los períodos.
- `periodos[]` es el **único** lugar con el desglose por mes y su `detalle`.

```json
{
  "message": "Verificación de saldos CxC completada",
  "data": {
    "ejecucion_id": 9,
    "anio": 2026,
    "mes": 1,
    "meses_siguientes": true,
    "modo_corregir": false,
    "documentos_revisados": 24,
    "documentos_corregidos": 0,
    "documentos_con_diferencias": 1,
    "periodos": [
      {
        "anio": 2026,
        "mes": 1,
        "documentos_revisados": 8,
        "documentos_corregidos": 0,
        "documentos_con_diferencias": 0,
        "detalle": []
      },
      {
        "anio": 2026,
        "mes": 2,
        "documentos_revisados": 8,
        "documentos_corregidos": 0,
        "documentos_con_diferencias": 1,
        "detalle": [
          {
            "periodo_anio": 2026,
            "periodo_mes": 2,
            "tipo_linea": "documento_cxc",
            "documento_id": 101,
            "clase_documento": 1,
            "prefijo": "FV",
            "numero_documento": 55,
            "saldo_registrado": 100000.0,
            "saldo_calculado": 80000.0,
            "diferencia": 20000.0,
            "anio_periodo": null,
            "mes_periodo": null
          }
        ]
      }
    ]
  }
}
```

Con `meses_siguientes: false`, `periodos` trae **un solo elemento** (el período solicitado).

**Caso E — Error de validación (400), ejemplo falta `mes`**

```json
{
  "message": "Los campos anio y mes son obligatorios.",
  "errors": [
    {
      "code": "CXC_VER_SAL_004",
      "message": "Los campos anio y mes son obligatorios.",
      "solution": "Indique el período contable a revisar.",
      "field": "anio"
    }
  ]
}
```

---

## 2. Listar ejecuciones guardadas

**URL:** `GET /api/cxc/verificacion-saldos/ejecuciones/?limite=20`

- Query opcional: `limite` (default 50, máximo 200).

### Respuesta JSON (200)

```json
{
  "message": "Ejecuciones de verificación CxC",
  "data": [
    {
      "id": 3,
      "created_at": "2026-04-23T15:30:00.123456Z",
      "usuario": 5,
      "anio": 2026,
      "mes": 4,
      "modo_corregir": true,
      "documentos_revisados": 120,
      "documentos_corregidos": 2,
      "filtros_documento_ids": null,
      "detalle": [],
      "detalle_registros_truncados": false,
      "detalle_cantidad_total": null
    },
    {
      "id": 2,
      "created_at": "2026-04-23T15:00:00.123456Z",
      "usuario": 5,
      "anio": 2026,
      "mes": 4,
      "modo_corregir": false,
      "documentos_revisados": 120,
      "documentos_corregidos": 1,
      "filtros_documento_ids": [101, 102],
      "detalle": [
        {
          "tipo_linea": "documento_cxc",
          "documento_id": 101,
          "clase_documento": 1,
          "prefijo": "FV",
          "numero_documento": 55,
          "saldo_registrado": 100000.0,
          "saldo_calculado": 80000.0,
          "diferencia": 20000.0,
          "anio_periodo": null,
          "mes_periodo": null
        }
      ],
      "detalle_registros_truncados": false,
      "detalle_cantidad_total": null
    }
  ]
}
```

---

## 3. Una ejecución por id

**URL:** `GET /api/cxc/verificacion-saldos/ejecuciones/2/`

### Respuesta JSON (200)

```json
{
  "message": "Detalle verificación CxC",
  "data": {
    "id": 2,
    "created_at": "2026-04-23T15:00:00.123456Z",
    "usuario": 5,
    "anio": 2026,
    "mes": 4,
    "modo_corregir": false,
    "documentos_revisados": 120,
    "documentos_corregidos": 1,
    "filtros_documento_ids": [101, 102],
    "detalle": [
      {
        "tipo_linea": "documento_cxc",
        "documento_id": 101,
        "clase_documento": 1,
        "prefijo": "FV",
        "numero_documento": 55,
        "saldo_registrado": 100000.0,
        "saldo_calculado": 80000.0,
        "diferencia": 20000.0,
        "anio_periodo": null,
        "mes_periodo": null
      }
    ],
    "detalle_registros_truncados": false,
    "detalle_cantidad_total": null
  }
}
```

### Respuesta JSON (404)

```json
{
  "message": "Ejecución no encontrada.",
  "errors": [
    {
      "code": "CXC_VER_SAL_404",
      "message": "Ejecución no encontrada.",
      "solution": "Verifique que el identificador exista y pertenezca a la empresa seleccionada.",
      "field": "pk"
    }
  ]
}
```

---

## Resumen de URLs

| Método | Ruta |
|--------|------|
| `POST` | `/api/cxc/verificacion-saldos/ejecutar/` |
| `GET` | `/api/cxc/verificacion-saldos/ejecuciones/` |
| `GET` | `/api/cxc/verificacion-saldos/ejecuciones/<id>/` |
