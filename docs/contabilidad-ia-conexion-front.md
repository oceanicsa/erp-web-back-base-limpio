# Contabilización con IA — API tenant (erp-web-back)

Contrato HTTP para **erp-web-front** y cualquier cliente del ERP por empresa.  
Configuración global (modelo, prompt, mapa PUC, cupo en catálogo admin): **erp-web-admin-back** → ver `erp-web-admin-back/docs/contabilidad-ia-admin-api.md`.

## Decisiones de producto (afectan respuestas)

| Tema | Comportamiento |
|------|----------------|
| Modo | Solo `parametrizacion` **o** `ia` en tenant. Sin híbrido ni memoria. |
| Contabilización async | Tras el pago, el puente HU-CTB-002 puede contabilizar en cola; el usuario no espera al LLM. |
| Cupo | Límite mensual por empresa (admin). El tenant expone `consumo_usado` / `consumo_limite` en método IA. |
| Sin cupo / baja confianza | Según `sin_cupo` y `bajo_umbral`; si aplica, entrada en cola **por revisar** (`estado_interfaz_contabilidad` pendiente en el documento origen). |

Prompt de referencia: `docs/Prompt_base_contabilizacion_IA_v1.md`.

### Alcance por origen del puente (HU-CTB-002)

| Origen | Documentos | Contabilización hoy | ¿Pasa por LLM (`metodo=ia`)? |
|--------|------------|---------------------|------------------------------|
| **Inventario** | FV, compras, gastos, NC/ND **de inventario**, etc. | Motor `inventario_v1` **o** flujo IA (`ContabilidadIaContabilizarInventarioService`) | **Sí**, si el tenant tiene `metodo=ia` y hay cupo |
| **CxC** | Recibo de caja, nota crédito/débito **cartera** | Motor **`cxc_v1`** **o** flujo IA (`ContabilidadIaContabilizarCxcService`; líneas fijas desde motor) | **Sí**, si `metodo=ia` (LLM confirma; asiento = `cxc_v1`) |
| **CxP** | Egreso, notas **cartera proveedor** | Motor **`cxp_v1`** + parámetros análogos | **No** — cola `origen=cxp`, comprobante FCP |
| **POS** | Recibos POS | Motor `pos_v1` | **No** |

En el mapa de contexto, **recaudo de cartera** es operación casi cerrada: con `metodo=ia` el asiento lo define **`cxc_v1`** y el LLM solo valida/confirma (sin contrapartida IA adicional). **CxP** sigue solo parametrización hasta `pago_cartera` con IA.

**Front:** método IA, consumo y por revisar aplican a **inventario** y a **recibos CxC** (`origen=cxc` en cola por revisar; auditoría usa `documento_inv_id` = id del recibo). CxP sigue solo parametrización hasta implementar `pago_cartera` con IA.

**Notas:** NC/ND **inventario** → inventario (+ IA opcional). NC/ND **cartera** (recibo CxC) → `cxc_v1` o flujo IA CxC según método del tenant.

---

## Conexión

| Concepto | Valor |
|----------|--------|
| Base URL | Misma que el resto del ERP tenant (`VITE_API_BASE_URL` en local). |
| Prefijo rutas | `/api/contabilidad/` |
| Autenticación | Sesión usuario ERP (`IsAuthenticated`), igual que otras APIs de contabilidad. |
| Content-Type | `application/json` en PUT/POST con cuerpo. |

### Permisos Django (tenant)

| Acción API | Permiso |
|------------|---------|
| GET método IA, GET por revisar, GET detalle por revisar | `contabilidad.view_contabilidadmetodoia` |
| PUT método IA, POST probar, POST reintentar, POST resolver | `contabilidad.change_contabilidadmetodoia` |

Sin permiso → **403** con código `CTBIA_001` (ver errores).

### Variables de entorno (servidor tenant, no front)

El worker tenant llama al admin para config y cupo:

| Variable | Uso |
|----------|-----|
| `ADMIN_API_BASE_URL` | Base del admin (ej. `https://apiv2…/api`). |
| `ADMIN_SERVICE_TOKEN` | Mismo valor que `ERP_SERVICE_TOKEN` en admin-back. |

Si falla la lectura de config admin → **503** `CTBIA_005` en flujos que dependan de OpenRouter.

---

## Formato de errores

Errores de contabilidad IA usan el formato estándar `ContabilidadError`:

```json
{
  "message": "Texto principal",
  "errors": [
    {
      "code": "CTBIA_002",
      "message": "Texto principal",
      "solution": "Qué corregir",
      "field": "umbral"
    }
  ]
}
```

| HTTP | Código | Cuándo |
|------|--------|--------|
| 403 | `CTBIA_001` | Sin permiso método IA |
| 400 | `CTBIA_002` | Validación body (umbral, enums, sin documentos en probar, etc.) |
| 403 | `CTBIA_003` | Empresa sin IA activa en admin (contabilizar / cupo) |
| 403 | `CTBIA_004` | Cupo mensual agotado (si no aplica respaldo por revisar) |
| 503 | `CTBIA_005` | Admin config IA no disponible |
| 404 | `CTBIA_020` | Documento no está en cola por revisar abierta |
| 400 | `CTBIA_021` | Reintentar con `metodo` distinto de `ia` |
| 400 | `CTBIA_022` | Query `origen` distinto de `inventario` o `cxc` |

Otros errores de reglas contables (ej. tipo comprobante inactivo al reintentar) pueden usar códigos `CTBEVT_*` / `CTBIA_012` (operación no soportada aún).

---

## Enumeraciones

### `metodo`

| Valor | Significado |
|-------|-------------|
| `parametrizacion` | Motor clásico por parametrización |
| `ia` | Propuesta OpenRouter + validador |

### `bajo_umbral`

| Valor | Significado |
|-------|-------------|
| `por_revisar` | Confianza &lt; umbral → cola por revisar |
| `cuenta_comodin` | Reservado producto; validación sigue umbral para contabilizar automático |

### `sin_cupo`

| Valor | Significado |
|-------|-------------|
| `por_revisar` | Cupo agotado → cola por revisar (no contabiliza con parametrización) |

Si el cliente envía `parametrizacion` en PUT, el back **normaliza** a `por_revisar` (sin híbrido).

### Estado ítem cola `estado`

| Valor | Significado |
|-------|-------------|
| `por_revisar` | Revisión humana (confianza, cupo, etc.) |
| `descuadrado` | Validador / cuadre falló |

### Estado objeto `asiento` (probar / detalle)

| Valor | Significado |
|-------|-------------|
| `contabilizado` | `confianza_global` ≥ umbral/100 (solo semántica de preview en probar) |
| `por_revisar` | Por debajo de umbral |
| `descuadrado` | Confianza muy baja (&lt; 0.5) en mapeo |
| `contabilizando` | Reservado contrato front; el back no lo emite hoy en estas rutas |

### `lineas[].origen` (asiento)

| Valor | Significado |
|-------|-------------|
| `ia` | Línea propuesta por el modelo |
| `linea_fija` | Forma de pago, fiscal, retenciones, etc. |

El JSON del LLM puede traer `forma_pago`, `motor_fiscal`, `regla_impuesto`; el API las expone como `linea_fija`.

---

## Endpoints

### GET / PUT — `/api/contabilidad/metodo-ia/`

Preferencias de contabilización de la empresa (singleton en BD tenant).

**GET 200** — cuerpo plano (sin wrapper `data`):

```json
{
  "metodo": "parametrizacion",
  "umbral": 90,
  "bajo_umbral": "por_revisar",
  "sin_cupo": "por_revisar",
  "instrucciones": "",
  "consumo_usado": 2,
  "consumo_limite": 50
}
```

| Campo | Tipo | Notas |
|-------|------|--------|
| `umbral` | int | 70–99 |
| `instrucciones` | string | Máx. 2000; se envían al prompt como contexto empresa |
| `consumo_usado` / `consumo_limite` | int | Mes calendario actual; origen admin internal cupo |

**PUT 200** — mismo shape que GET. Body parcial permitido (solo campos enviados se actualizan):

```json
{
  "metodo": "ia",
  "umbral": 88,
  "bajo_umbral": "por_revisar",
  "sin_cupo": "por_revisar",
  "instrucciones": "Honorarios siempre 5110"
}
```

---

### POST — `/api/contabilidad/metodo-ia/probar/`

Ejecuta **una propuesta IA** sobre el último `Documento` inventario (mayor `id`), sin persistir `DocumentoCt` ni consumir cupo de producción igual que contabilizar real (sí llama OpenRouter vía config admin).

**Body:** vacío.

**POST 200** — asiento mapeado:

```json
{
  "estado": "por_revisar",
  "confianza_global": 0.92,
  "pregunta_al_contador": null,
  "alertas": [],
  "prompt_version": "",
  "modelo": "",
  "lineas": [
    {
      "cuenta": "519595",
      "naturaleza": "D",
      "valor": 100000.0,
      "origen": "ia",
      "origen_detalle": "contrapartida compra",
      "confianza": null,
      "razon": "…",
      "centro_costo": null
    }
  ],
  "lineas_fijas": 3
}
```

| Campo extra | Tipo | Notas |
|-------------|------|--------|
| `lineas_fijas` | int | Cantidad de líneas no-IA en la propuesta completa (fiscales + FP) |

**400** si no hay ningún documento inventario (`CTBIA_002`, `field`: `documento`).

---

### GET — `/api/contabilidad/ia/por-revisar/`

Lista cola abierta (`resuelto=false`), hasta **500** filas, orden `-created_at`.

**GET 200** — **arreglo JSON** (no objeto con `data`):

```json
[
  {
    "documento_id": 12345,
    "tipo": "FC",
    "numero": "PV001234",
    "fecha": "2026-06-15",
    "tercero": "Cliente SA",
    "total": 1190000.0,
    "pregunta_al_contador": "Confianza por debajo del umbral.",
    "estado": "por_revisar",
    "origen": "inventario"
  }
]
```

| `origen` | `documento_id` |
|----------|----------------|
| `inventario` (defecto) | PK documento inventario |
| `cxc` | PK `ReciboCaja` |

---

### GET — `/api/contabilidad/ia/por-revisar/{documento_id}/`

Detalle de una fila abierta + última auditoría + asiento reconstruido.

**Query:** `origen=inventario` (defecto) o `origen=cxc`.

**GET 200:**

```json
{
  "cola": {
    "documento_id": 12345,
    "tipo": "FC",
    "numero": "PV001234",
    "fecha": "2026-06-15",
    "tercero": "Cliente SA",
    "total": 1190000.0,
    "pregunta_al_contador": "…",
    "estado": "por_revisar"
  },
  "asiento": {
    "estado": "por_revisar",
    "confianza_global": 0.55,
    "pregunta_al_contador": "…",
    "alertas": [],
    "prompt_version": "3",
    "modelo": "anthropic/claude-3.5-sonnet",
    "lineas": [ … ]
  },
  "auditoria": {
    "id": 1,
    "documento_inv_id": 12345,
    "documento_ct_id": null,
    "operacion": "compra_inventario",
    "prompt_version": "3",
    "modelo": "anthropic/claude-3.5-sonnet",
    "tokens_entrada": 1200,
    "tokens_salida": 400,
    "iteraciones": 2,
    "exito": false,
    "created_at": "2026-06-15T14:30:00+00:00"
  }
}
```

`auditoria` es `null` si no hubo intento persistido. El JSON crudo del LLM **no** se expone en esta ruta (solo metadatos + líneas mapeadas en `asiento`).

**404** — `CTBIA_020` si no hay fila abierta para ese `documento_id` y `origen`.

---

### POST — `/api/contabilidad/ia/por-revisar/{documento_id}/reintentar/`

Vuelve a ejecutar contabilización IA (inventario o recibo CxC según `origen`). Requiere `metodo=ia`.

**Query:** `origen=inventario` | `origen=cxc`.

**Body:** vacío.

**POST 200** — resultado del servicio de contabilización (no envuelto):

```json
{
  "procesado": true,
  "documento_ct_id": 987,
  "lineas": 8,
  "confianza_global": 0.94
}
```

O bien:

```json
{
  "procesado": false,
  "por_revisar": true,
  "confianza_global": 0.6
}
```

Si `procesado=true`, la fila se marca resuelta en cola automáticamente.

**400** `CTBIA_021` si método ≠ `ia`. **404** `CTBIA_020`. Errores de reglas contables → 400 con códigos del módulo contabilizar.

---

### POST — `/api/contabilidad/ia/por-revisar/{documento_id}/resolver/`

Cierra el caso en cola sin contabilizar (revisión manual / asiento hecho fuera de IA).

**Query:** `origen=inventario` | `origen=cxc`.

**Body:** vacío.

**POST 200:**

```json
{
  "resuelto": true,
  "documento_id": 12345,
  "origen": "inventario"
}
```

**404** si no hay fila abierta.

---

## Flujo back (contexto para interpretar estados)

No es una ruta HTTP; describe qué ocurre cuando `metodo=ia` y el puente contabiliza inventario:

1. Líneas fijas (fiscal, forma de pago, IVA AF en mixtas, etc.).
2. Candidatas PUC según `mapa_contexto` del admin + cuentas de líneas fijas.
3. OpenRouter → JSON → validador (cuentas permitidas, cuadre, reintentos según config admin).
4. Si confianza ≥ umbral y cuadra → `DocumentoCt` + interfaz contable OK.
5. Si no → registro en `ContabilidadIaPorRevisar` + `ContabilidadIaAuditoria`.

Operaciones IA inventario: `compra_inventario`, `venta`, `gasto_servicio`, `compra_activo` (y mixtas producto+AF). **CxC (método IA):** `recaudo_cartera`, `nota_credito_cartera`, `nota_debito_cartera` — asiento desde motor `cxc_v1` como líneas fijas; el LLM confirma (sin contrapartida adicional). `pago_cartera` (CxP) → `CTBIA_012` hasta implementarse.

---

## Referencia tipos en front

Los tipos en `erp-web-front/src/types/contabilidadIa.ts` deben alinearse con este contrato; campos como `lineas_fijas` en probar o `auditoria` en detalle pueden requerir ampliar interfaces si aún no están.
