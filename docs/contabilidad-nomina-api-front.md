# API — Contabilización de nómina (back → front)

Contrato HTTP para parametrización (**concepto × centro de costo**) y proceso
**liquidar → cola → motor → hasta 3 comprobantes** (NOM, PRV, PAR).

**Base contabilidad:** `{VITE_API_BASE_URL}/api/contabilidad/nomina/`  
**Base nómina (estado en listados):** `{VITE_API_BASE_URL}/api/nomina/…` (ver §7).  
**Auth:** sesión tenant (`IsAuthenticated`).  
**Multi-tenant:** una BD por empresa; no enviar `tenant_id` en el body.  
**Idioma:** cabecera `Accept-Language` (`en`, …). Errores `NOMCTB_*` con
`message` / `solution` traducibles vía `django.po`.

**Permisos Django:**

| Acción | Permiso |
|--------|---------|
| Listar / catálogo / preview / candidatas | `contabilidad.view_nominareglacontable` |
| Guardar reglas / contabilizar | `contabilidad.change_nominareglacontable` |
| Devolver nómina a borrador (reversión CT) | `nomina.reabrir` |
| Módulo contabilidad activo en plan | obligatorio para preview/encolar |

---

## 1. Modelo mental

1. **Liquidación** persiste **CC del empleado** en `nomina_detalle.centro_costo`
   (snapshot; cambios en contrato no alteran liquidaciones ya hechas).
2. **Motor:** cada `nomina_concepto_calculado` + CC → regla en
   `ctb_nomina_regla_contable` → línea débito/crédito + tercero.
3. **Tres bloques / comprobantes:** `nom` | `prv` | `par` (tabs UI).
4. **Sin regla** → `pendientes` en preview; consumidor deja interfaz `2`.
5. **Descuadre sin contrapartida** → encolar bloqueado; consumidor `NOMCTB_012`
   e interfaz `2`.
6. **Cola:** HU-CTB-002 — `contabilizar.documento`, payload `origen: "nomina"`,
   `documento_id` = `nomina_encabezado.id`.

### Comprobantes y tipos

Hasta **3 `DocumentoCt`** (solo bloques con líneas). FKs en encabezado.
Tipos sembrados en `ctp_tipo_comprobante`:

| Bloque | Código tipo | Clase (valor) |
|--------|-------------|----------------|
| `nom` | `NOM` | 107 |
| `prv` | `PRV` | 108 |
| `par` | `PAR` | 109 |

Consumidor necesita **bodega activa con prefijo** y consecutivo por tipo (`NOMCTB_020`/`021`).

### Reversión

`devolver_borrador` (nómina liquidada) encola `revertir.contabilidad` con
`origen: nomina`, anula comprobantes vigentes e **interfaz → `0`**.

### Hub parametrización global

`GET /api/contabilidad/parametros-resumen/` → área `nomina-reglas`
(`total`, `configuradas`, `pendientes`, `resumenTexto`, …).

Reglas de negocio: [reglas-nomina-contabilidad.md](./reglas-nomina-contabilidad.md).

---

## 2. Parametrización — reglas

### `GET /api/contabilidad/nomina/reglas/`

| Query | Descripción |
|-------|-------------|
| `bloque` | `nom` \| `prv` \| `par` |
| `solo_pendientes` | `1` / `true` / `yes` |

Respuesta: `data[]` + `resumen` (`total_reglas`, `configuradas`, `pendientes`, …).

Campos regla: `centro_costo`, `bloque`, `codigo_concepto`, `tipo_regla`,
`cuenta_contable`, `naturaleza` (`D`|`C`), `tercero_modo`, `configurado`.

### `POST /api/contabilidad/nomina/reglas/`

Crear o actualizar (`id` opcional). Body mínimo:

```json
{
  "centro_costo": 10,
  "bloque": "nom",
  "codigo_concepto": "SALARIO",
  "nomina_concepto": 3,
  "tipo_regla": "devengo",
  "cuenta_contable": 501,
  "naturaleza": "D",
  "tercero_modo": "empleado"
}
```

**`tercero_modo`:** `empleado` | `entidad` | `segun_asiento`  
**`tipo_regla`:** `devengo` | `deduccion` | `gasto` | `provision` | `por_pagar` | `contrapartida`

### `GET /api/contabilidad/nomina/reglas/catalogo/`

Plantilla de reglas esperadas (sin cruce CC en back; front × CC activos):

```json
{
  "message": "Catálogo de reglas esperadas",
  "data": [
    {
      "bloque": "nom",
      "codigo_concepto": "SALARIO",
      "tipo_regla": "devengo",
      "nombre": "…",
      "nomina_concepto_id": 3
    }
  ]
}
```

---

## 3. Contabilizar

### `estado_interfaz_contabilidad` (encabezado)

| Valor | UI sugerido |
|-------|-------------|
| `0` | Sin contabilizar |
| `5` | En cola / procesando |
| `2` | Pendiente (reglas o fallo consumidor) |
| `1` | Contabilizada — ver `documento_ct_*` |

Constantes alineadas con inventario/CxC (`estado_interfaz_contabilidad.py`).

Tras encolar, back marca **`5`**. Si consumidor falla por reglas/cuadre → **`2`**.
Éxito → **`1`** + IDs comprobante.

**Candidatas** incluye todo lo que **no** está en `1` (también `5` y `2`); filtrar en UI si no queréis reencolar en proceso.

### `GET …/contabilizar/candidatas/`

```json
{
  "message": "Nóminas por contabilizar",
  "data": [
    {
      "id": 12,
      "nombre": "Noviembre 2026",
      "fecha_fin": "2026-11-30",
      "empleados": 45,
      "neto_total": "12500000.00",
      "estado_interfaz_contabilidad": 0
    }
  ]
}
```

### `POST …/contabilizar/preview/`

```json
{
  "encabezado_ids": [12],
  "fecha_contable": "2026-11-30"
}
```

`fecha_contable` opcional en preview (solo informativa en respuesta).

```json
{
  "message": "Vista previa asientos nómina",
  "data": {
    "documentos": [
      {
        "encabezado_id": 12,
        "nombre": "Noviembre",
        "fecha_contable": "2026-11-30",
        "bloques": {
          "nom": [
            {
              "bloque": "nom",
              "centro_costo_id": 10,
              "codigo_concepto": "SALARIO",
              "cuenta_contable_id": 501,
              "naturaleza": "D",
              "valor": "1000000.00",
              "tercero_id": 20,
              "empleado_id": 5,
              "descripcion": "…",
              "detalle_id": 99
            }
          ],
          "prv": [],
          "par": []
        },
        "totales_debito": { "nom": "1000000.00" },
        "totales_credito": { "nom": "1000000.00" },
        "diferencia": { "nom": "0" },
        "pendientes": [],
        "cuadra": true
      }
    ]
  }
}
```

`pendientes[]`: objetos con `tipo` (`sin_regla`, `sin_cc`, …) y datos de concepto/CC.

**Encolar** solo si **todas** las nóminas del request tienen `cuadra === true`.

### `POST …/contabilizar/`

Mismo body; **`fecha_contable` obligatoria** (400 si falta).

```json
{
  "message": "Contabilización de nómina encolada",
  "data": {
    "encolados": [
      {
        "encabezado_id": 12,
        "correlation_id": "nomina-12",
        "evento_cola_id": 99
      }
    ],
    "preview": { "documentos": [ "…" ] }
  }
}
```

Payload cola (referencia):

```json
{
  "origen": "nomina",
  "documento_id": 12,
  "fecha_contable": "2026-11-30",
  "usuario_disparador_id": 1
}
```

Nóminas ya en interfaz `1` se **omiten** del encolado (idempotente).

**Front:** tras POST, polling `GET /api/nomina/encabezados/{id}/` o listado hasta
`estado_interfaz_contabilidad === 1` o `2` (error parametrización).

---

## 4. Errores (`NOMCTB_*`)

Formato estándar: `{ "message", "errors": [{ "code", "message", "solution", "field" }] }`.

| Código | Cuándo |
|--------|--------|
| `NOMCTB_001` | Sin permiso |
| `NOMCTB_002` | Regla no encontrada |
| `NOMCTB_003` | Campo obligatorio (POST reglas) |
| `NOMCTB_010` | Nómina no liquidada / no válida (preview/encolar) |
| `NOMCTB_011` | Parametrización incompleta (preview/encolar/consumidor) |
| `NOMCTB_012` | Asiento no cuadra (encolar o consumidor) |
| `NOMCTB_013` | Sin fecha contable (consumidor) |
| `NOMCTB_020` | Sin tipo comprobante activo para bloque |
| `NOMCTB_021` | Sin bodega activa con prefijo |

---

## 5. Integración UI

1. **Parámetros contables** → tab Nómina: `reglas/` + `catalogo/`; cruce CC × bloque.
2. **Progreso global** → `parametros-resumen` área `nomina-reglas`.
3. **Contabilizar** → `candidatas` → `preview` → `POST contabilizar/` con fecha.
4. **Badges** en lista nómina: usar `estado_interfaz_contabilidad` (§7).
5. **Enlaces comprobantes:** con `documento_ct_nom|prv|par` (PK) abrir módulo
   contabilidad (`/api/contabilidad/documentos-ct/{id}/`).
6. **Devolver borrador:** advertir que revierte CT async; refrescar estado interfaz.

---

## 6. Referencias código

| Pieza | Ruta |
|-------|------|
| Rutas | `ewoa/contabilidad/urls.py` (`nomina/…`) |
| Modelo reglas | `ewoa/contabilidad/models/nomina_regla_contable.py` |
| Motor | `ewoa/contabilidad/services/motor_reglas_contables/nomina_reglas.py` |
| Encolar / preview | `ewoa/contabilidad/services/nomina_contabilizar_service.py` |
| Consumidor | `contabilizar_documento_service._procesar_nomina` |
| Reversión borrador | `nomina_interfaz_contabilidad_service` + cola revertir |
| CC en liquidación | `ewoa/nomina/services/motor/etapas.py` |

---

## 7. API nómina — campos contabilidad en encabezado

En serializers de encabezado (`NominaEncabezadoSerializer`,
`NominaEncabezadoProcesoSerializer`) el front recibe:

| Campo | Tipo | Uso |
|-------|------|-----|
| `estado_interfaz_contabilidad` | `0\|1\|2\|5` | Badge / acciones |
| `documento_ct_nom` | `number \| null` | PK comprobante NOM |
| `documento_ct_prv` | `number \| null` | PK comprobante PRV |
| `documento_ct_par` | `number \| null` | PK comprobante PAR |

No incluyen detalle de líneas contables; usar preview o comprobante CT.