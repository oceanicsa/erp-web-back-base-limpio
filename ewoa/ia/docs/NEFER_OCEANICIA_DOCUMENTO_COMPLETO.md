# OceanicIA — documento único para Nefer

**Para:** equipo microservicio Nefer (`POST /v1/interpret`)  
**De:** equipo ERP OceanicIA (`erp-web-back/ewoa/ia`)  
**Fecha:** 2026-09-21  
**Versión:** 1.0 (consolidado)

Este archivo reúne en un solo lugar:

1. Respuesta a la revisión de Nefer del 2026-09-21  
2. Tareas pendientes en Nefer  
3. Reglas de contrato, payloads y QA  

---

## Referencias oficiales (repo `erp-web-back`)

| Archivo | Contenido |
|---------|-----------|
| [`ewoa/ia/data/creacion_payloads_nefer.json`](../data/creacion_payloads_nefer.json) | Shapes de creación, reglas de tono, ejemplos mínimos |
| [`ewoa/ia/data/schema_metadata_nefer.json`](../data/schema_metadata_nefer.json) | Tablas/columnas allowlisted para `type=query` |
| [`ewoa/ia/README.md`](../README.md) | Integración general OceanicIA |

**No están en schema v1.3 (no usar en SQL Nefer):**

- Tabla `inp_producto_precio`  
- Columna `cab_req_vendedor` en `inp_tipo_documento` (el ERP descubre requisitos al validar)

---

## 1. Resumen ejecutivo

### Lo que Nefer reportó (2026-09-21)

| # | Tema | Estado según Nefer | Acción |
|---|------|-------------------|--------|
| 1 | No enviar `confirmado=true` | Ya bloqueado en Nefer + tests | ERP confirma; pedir evidencia si persiste bug en prod |
| 2 | No repetir IVA / no relanzar `crear_producto` tras confirmar | Falta regla prompt | **Nefer corrige** |
| 3 | Terceros: inferir `docType` | Contradice feedback ago-2024 | **Ver §8 — contrato ERP actual** |
| 4 | Conservar params tras error | Nefer no guarda estado | **Nefer corrige** |
| 5 | Mensajes: una frase, tono propositivo | Correcto | **Nefer corrige** |
| 6 | Factura: no preguntar precio | Correcto | **Nefer corrige** |

### Posición ERP (acuerdos)

| Tema | Posición |
|------|----------|
| `confirmado=true` desde Nefer | Prohibido. ERP lo elimina salvo confirmación front (`erp_confirmed=True`). |
| Usuario escribe «confirmo» / «sí» | Nefer orienta al **botón Confirmar**; no re-emite action. |
| Post-confirmación / IVA | Pendiente Nefer (prompt + estado `session_id`). |
| Mensajes | ERP ya ajustó tono en `mensajes.py`; Nefer no re-envuelve errores ERP. |
| Precio factura | ERP completa con lista #1 o `costo_ultimo`; Nefer no pregunta si catálogo tiene precio. |
| Historial → Nefer | Solo `rol` + `contenido`; **Nefer persiste estado por `session_id`**. |
| Terceros | Nefer **omite `docType`** en action; **ERP infiere** al confirmar. |

### División de trabajo

| Responsable | Qué |
|-------------|-----|
| **Nefer** | Prompt, estado sesión, post-confirmación, mensajes, precio factura, confirmación por chat |
| **ERP** | Contrato y mensajes (hecho); opcional futuro: metadata en historial |
| **QA conjunto** | Escenarios §12 + evidencia §2.1 si bug «no crea tras confirmar» persiste |

---

## 2. Respuestas a las 6 preguntas de Nefer

### 2.1 Evidencia «no crea tras confirmar»

**No tenemos** en este hilo el payload exacto de `IaConsultaAuditoria` ni el commit de Nefer en producción.

**Código ERP confirma:**

- Confirmación **no pasa por Nefer**. Front envía `confirmar_accion: true` + `accion_propuesta`; ERP ejecuta `IaActionService.resolve(..., erp_confirmed=True)` sin `/interpret`.
- Si Nefer manda `confirmado: true`, ERP **lo elimina** (test `test_resolve_ignora_confirmado_sin_erp_confirmed`).
- Síntoma compatible: usuario escribe «confirmo» → ERP llama `/interpret` → Nefer re-emite action → nueva tarjeta, sin crear.

**Para cerrar incidente (operaciones/QA):**

1. Registro `cia_consulta_auditoria` del turno (`metadata`, `resultado_resumen`, `error_message`, `conversacion_id`).
2. Versión/commit Nefer en el entorno afectado.
3. Captura red: POST con `confirmar_accion: true` vs `pregunta: "confirmo"`.

---

### 2.2 Terceros: ¿ERP acepta `crear_tercero` sin `docType`?

**Sí.**

- Nefer envía mínimo **identificación + nombre**.
- Nefer **omite `docType`** en el action.
- ERP infiere en `EntidadCreacionService._inferir_doc_type_tercero()`:
  - `codigo_dian`: 8/9/900–904 → 31; resto → 13
  - `docType` (FK) y `naturalezaJuridica` (`N` / `J`)

**No pedimos que Nefer infiera `docType`.** La inferencia es del ERP al confirmar (feedback agosto aplica a Nefer, no al ERP).

Si falta identificación, una sola pregunta:

> «¿Cuál es la identificación de {nombre}?»

(Sin mencionar cédula, NIT, tipo doc, naturaleza, cliente ni proveedor.)

---

### 2.3 ¿Historial incluye `metadata.accion_propuesta`?

**No hoy.** Payload a `/interpret`:

```json
{
  "historial": [
    { "rol": "user", "contenido": "..." },
    { "rol": "assistant", "contenido": "..." }
  ]
}
```

(`IaSessionService.historial_para_microservicio()` — sin metadata.)

Metadata sí existe en BD (`IaMensaje.metadata`) para el front (tarjeta Confirmar), no para Nefer.

**Conclusión:** Nefer **debe persistir estado por `session_id`**.

**Mejora futura ERP (opcional):** incluir subset metadata en historial (§13). No bloqueante; no implementado aún.

---

### 2.4 Factura: ¿nombres/NIT o solo IDs?

| Capa | Comportamiento |
|------|----------------|
| **Recomendado Nefer** | `type=query` → **IDs numéricos** en `type=action` |
| **Tolerancia ERP** | NIT/nombre/código en `documento.tercero`, `items[].producto`, etc. → `fk_resolver_service` resuelve |

Preferir IDs tras query. Evita ambigüedad y rondas extra de error.

---

### 2.5 ¿ERP llama Nefer tras `status=created`?

| Camino | ¿Llama Nefer? |
|--------|----------------|
| Usuario pulsa **Confirmar** en tarjeta | **No** |
| Tras éxito, usuario **escribe** en chat | **Sí** (`/interpret`, historial textual) |
| Tras éxito, sin mensaje nuevo | **No** |

Nefer no participa en confirmación. Si el usuario escribe después del éxito, **no relanzar** creación ni pedir campos ya cubiertos.

---

### 2.6 Archivos de contrato

En repo ERP (rutas relativas a `erp-web-back`):

- `ewoa/ia/data/creacion_payloads_nefer.json`
- `ewoa/ia/data/schema_metadata_nefer.json`

Si necesitan export con tag de release, indiquen rama/commit ERP desplegado.

---

## 3. Qué cambió en el ERP (contexto para Nefer)

| Cambio ERP | Efecto Nefer |
|------------|--------------|
| Mensajes sin prefijo «Para completar la acción…» | No re-envolver con frases similares |
| Sin sufijo «Ajustemos ese dato…» | Una instrucción directa por dato |
| `accion_propuesta` en metadata al fallar | Front reintenta; Nefer debe **reusar params** |
| Precio sugerido en confirmación factura | No pedir precio si catálogo lo tiene |

---

## 4. Mapa de inconsistencias → Nefer

| # | Inconsistencia | ¿Nefer? | Acción |
|---|----------------|---------|--------|
| 1 | Redundancia al pedir datos | Parcial | Alinear tono (§5) |
| 2 | Repite IVA tras confirmar producto | **Sí** | No re-pedir campos confirmados |
| 3 | No crea producto tras confirmar | **Sí** | No `confirmado=true`; orientar botón |
| 4 | Factura no sugiere precio | Parcial | ERP sugiere; Nefer no pregunta precio |
| 5 | Mensajes repetitivos | Parcial | Igual §5 |
| 6 | No retiene datos tras error | **Sí** | Estado + merge por `session_id` |

---

## 5. Reglas de mensajes (`type=text`)

### Prohibido

- Encabezados: «Para completar la acción…», «Ajustemos esto…», «Ajustemos ese dato…»
- Duplicar la misma idea en un mensaje
- Empezar con «No se pudo» / «No» cuando falta un dato

### Formato correcto

**Una sola instrucción directa por dato faltante.**

| Situación | Mal | Bien |
|-----------|-----|------|
| Falta IVA producto | «Para completar la acción… indícame IVA…» | «Indícame la tarifa de IVA (ej. 19 % o 5 %) para crear el producto.» |
| Falta vendedor factura | Texto largo con prefijos | «Este tipo de documento requiere vendedor. ¿Cuál asignamos?» |
| Error config ERP | Parafrasear con más cortesía | Repetir mensaje ERP tal cual |

### Regla de oro

> Si el historial ya trae error del assistant (ERP), **no parafrasear ni ampliar**. Solo pedir el dato que falta o el siguiente paso.

---

## 6. Producto — no repetir IVA tras confirmación

```mermaid
sequenceDiagram
    participant U as Usuario
    participant N as Nefer
    participant E as ERP

    U->>N: Crea producto Vestidos IVA 19%
    N->>E: type=action crear_producto
    E->>U: pending_confirmation + tarjeta
    U->>E: confirmar_accion=true front NO Nefer
    E->>U: status=created
    Note over N: Solo si usuario escribe de nuevo
    N->>U: type=text breve sin pedir IVA otra vez
```

**Nefer debe:**

1. Resolver `tarifa_iva` con `type=query` en `ttp_dian_tarifa_iva` antes del action.
2. Incluir `tarifa_iva` (ID) en `params.payload`.
3. Tras confirmación, **no volver a preguntar IVA**.
4. No relanzar `crear_producto` sin cambios tras confirmación en tarjeta.

**Nefer no debe:**

- Mensajes tipo «Preparo creación con IVA 19 %…» **después** de confirmación UI.
- Nueva action pidiendo IVA si ya estaba en la propuesta.

---

## 7. Confirmación — Nefer nunca confirma

Contrato (`creacion_payloads_nefer.json`):

> **Nefer NUNCA envía `confirmado=true`.** Confirmación = usuario vía ERP/front.

| Acción | Permitido | Prohibido |
|--------|-----------|-----------|
| Proponer creación | `type=action` sin `confirmado` | `params.confirmado = true` |
| Usuario dice «sí», «confirmo» | `type=text` → usar botón Confirmar | Re-enviar action con `confirmado=true` |
| Tras `status=created` | `type=text` resumen | Volver a pedir datos creados |

Front confirma así (Nefer **no** interviene):

```json
{
  "pregunta": "",
  "confirmar_accion": true,
  "accion_propuesta": {
    "action_name": "crear_producto",
    "params": { "payload": { "...": "..." } }
  }
}
```

---

## 8. Terceros — aclaración contrato vs feedback agosto

| Actor | Responsabilidad |
|-------|-----------------|
| **Nefer** | Identificación + nombre. **Omitir `docType`**. Una pregunta si falta ID. |
| **ERP** | Inferir `docType`, `naturalezaJuridica`, defaults (`esCliente`, `esProveedor`). |

Reglas Nefer en payload (`creacion_payloads_nefer.json`):

- Si el usuario dice «cédula 1088…» o «NIT 900…», usarlo solo para extraer el número en `nit`.
- **Omitir siempre** `docType` y `naturalezaJuridica` en action (aunque el usuario nombre el tipo). ERP infiere desde dígitos del `nit` (8/9/900–904→31; resto→13).

---

## 9. Factura — precio del producto

### ERP (implementado)

Sin `precio_unitario` en ítem:

1. Precio lista #1 (`ProductoPrecio`, `numero_precio=1`)
2. Si no hay → `costo_ultimo`
3. Muestra en confirmación: *«Precio sugerido del catálogo: …»*

### Nefer debe

1. **No preguntar precio** si usuario no lo dijo y producto existe.
2. Action con `{ producto, bodega, cantidad }` **sin** `precio_unitario`.
3. Pedir precio solo si ERP dice que no hay en catálogo.

### Query opcional (allowlist)

```sql
SELECT id, descripcion, costo_ultimo
FROM inp_producto
WHERE descripcion ILIKE '%enterizos%' AND activo = true
LIMIT 5;
```

Informar `costo_ultimo` como dato, no como pregunta obligatoria. Precio lista lo resuelve ERP al confirmar.

---

## 10. Retención de contexto (`session_id`)

Historial ERP **no** trae metadata. Nefer persiste:

```json
{
  "session_id": 123,
  "accion_en_curso": {
    "action_name": "crear_factura_venta",
    "params_parciales": {
      "documento": { "tercero": 10, "tipo_de_documento": 12 },
      "items": [{ "producto": 5, "bodega": 1, "cantidad": "5", "precio_unitario": "90000" }]
    },
    "campos_confirmados": ["tercero", "tipo_de_documento", "producto", "bodega", "cantidad", "precio_unitario"],
    "ultimo_error": null
  }
}
```

**Reglas merge:**

1. **Merge, no reset** en cada turno.
2. **No re-preguntar** campos ya en estado.
3. Tras error config (ej. resolución FEP): conservar params; reintentar action completa.
4. Tras `pending_confirmation`: congelar params; cambios solo si usuario los indica.

**Ejemplo bug factura + FEP:**

| Turno | Usuario | Nefer correcto | Nefer incorrecto |
|-------|---------|----------------|------------------|
| 1 | Factura 5 enterizos $90k Lisandro | Guarda tercero, producto, cantidad, precio | — |
| 2 | Error resolución FEP | Conserva estado; informa error | Olvida precio |
| 3 | Usuario reintenta | Re-emite action con precio 90000 | «¿Precio unitario?» |

Si historial trae `metadata.accion_propuesta` en mensajes assistant, usarla como fuente de verdad (mejora futura ERP).

---

## 11. Resolución FKs antes de `type=action`

Nefer **nunca inventa IDs**.

```mermaid
flowchart LR
    A[Usuario lenguaje natural] --> B{type=query}
    B --> C[ERP SQL allowlisted]
    C --> D[Nefer recibe filas]
    D --> E{type=action con IDs}
```

| Campo | Tabla |
|-------|-------|
| `tarifa_iva` | `ttp_dian_tarifa_iva` |
| `tercero` | `common_tercero` |
| `producto` | `inp_producto` |
| `bodega` | `inp_bodega` |
| `vendedor` | `ttp_vendedor` |
| `tipo_de_documento` | `inp_tipo_documento` |

Falta FK → `type=text` pidiendo **solo ese dato**.

---

## 12. Payloads de referencia

### Producto — mínimo

```json
{
  "type": "action",
  "action_name": "crear_producto",
  "params": {
    "payload": {
      "descripcion": "Vestidos",
      "tarifa_iva": 3,
      "activo": true,
      "maneja_existencias": true,
      "usar_en_facturacion": true
    }
  }
}
```

### Factura venta — mínimo (precio opcional)

```json
{
  "type": "action",
  "action_name": "crear_factura_venta",
  "params": {
    "documento": {
      "tipo_de_documento": 12,
      "tercero": 45,
      "vendedor": 3
    },
    "items": [
      {
        "producto": 88,
        "bodega": 1,
        "cantidad": "5"
      }
    ]
  }
}
```

**Notas:**

- No enviar `numero_documento` ni `confirmado`.
- `vendedor` solo si ERP lo exige al validar.
- Tolerancia ERP: NIT/nombre → `fk_resolver_service`. Preferir IDs.

### Tercero — mínimo

```json
{
  "type": "action",
  "action_name": "crear_tercero",
  "params": {
    "payload": {
      "nit": "901234567",
      "primerNombre": "Jose",
      "apellido": "Uhia"
    }
  }
}
```

(Sin `docType` — ERP infiere.)

---

## 13. Checklist implementación Nefer

- [ ] Mensajes: una frase por dato; sin prefijos/sufijos redundantes
- [ ] Estado por `session_id`: merge params; no reset tras error
- [ ] Post-confirmación: no repetir IVA ni campos confirmados
- [ ] Confirmación: nunca `confirmado=true`; orientar botón front
- [ ] «Confirmo» por chat: `type=text`, no re-emitir action
- [ ] Precio factura: no preguntar si catálogo tiene precio
- [ ] FKs: `type=query` antes de `type=action`
- [ ] Errores ERP: mostrar tal cual; no re-envolver
- [ ] Prompts alineados con `creacion_payloads_nefer.json`

---

## 14. QA sugerido

| Escenario | Esperado |
|-----------|----------|
| Producto sin IVA | Un mensaje pidiendo IVA (19 % o 5 %) |
| IVA → tarjeta → Confirmar | Creado; Nefer no menciona IVA de nuevo |
| Factura, producto con precio lista | Nefer no pregunta precio; ERP sugiere en tarjeta |
| Error FEP → reintento | Nefer conserva tercero, producto, cantidad, precio |
| Usuario escribe «confirmo» | Nefer indica botón Confirmar; no `confirmado=true` |
| Tercero solo nombre | Una pregunta identificación; sin tipo doc |
| Tras `created`, nuevo mensaje | Nefer no relanza misma creación |

---

## 15. Mejora futura ERP (opcional)

Extender historial a Nefer con metadata:

```json
{
  "historial": [
    {
      "rol": "assistant",
      "contenido": "...",
      "metadata": {
        "accion_propuesta": { "action_name": "...", "params": {} },
        "requires_confirmation": true
      }
    }
  ]
}
```

Hasta entonces: **estado local Nefer por `session_id`**.

---

## 16. Correcciones aceptadas (doc ERP previo)

Errores señalados por Nefer — ya corregidos en contrato ERP:

1. `ttp_tercero` → **`common_tercero`**
2. SQL sin `inp_producto_precio`; usar `inp_producto.costo_ultimo`
3. Ejemplo factura con IDs, no strings como contrato Nefer
4. `cab_req_vendedor` no está en schema SQL allowlisted
5. Nefer no interviene en `confirmar_accion`
6. Terceros: omitir `docType` en action; inferencia ERP

---

## 17. Contacto y seguimiento

- **Bloqueante Nefer:** §13 checklist (prompt + estado sesión + confirmación chat).
- **ERP:** sin cambios código bloqueantes; contrato en JSON del repo.
- **Cierre bug confirmación:** evidencia §2.1 si reproduce en prod.

---

*Documento único ERP → Nefer. Sustituye para envío externo a los borradores `NEFER_TAREAS_INCONSISTENCIAS_OCEANICIA.md` y `NEFER_RESPUESTA_OCEANICIA.md` (contenido consolidado aquí).*
