# Respuesta ERP → Nefer — inconsistencias OceanicIA

Documento de respuesta a la revisión de Nefer del 2026-09-21 sobre
`NEFER_TAREAS_INCONSISTENCIAS_OCEANICIA.md` y la lista corta de cambios pendientes.

**Referencias oficiales en el ERP (repo `erp-web-back`):**

- [`ewoa/ia/data/creacion_payloads_nefer.json`](../data/creacion_payloads_nefer.json)
- [`ewoa/ia/data/schema_metadata_nefer.json`](../data/schema_metadata_nefer.json)
- [`ewoa/ia/docs/NEFER_TAREAS_INCONSISTENCIAS_OCEANICIA.md`](NEFER_TAREAS_INCONSISTENCIAS_OCEANICIA.md) (corregido en esta misma entrega)

---

## Resumen de acuerdos

| Tema | Posición ERP |
|------|----------------|
| `confirmado=true` desde Nefer | De acuerdo: Nefer no debe enviarlo. El ERP lo ignora salvo confirmación vía front (`erp_confirmed=True`). |
| Confirmación por chat ("confirmo", "sí") | De acuerdo: Nefer debe orientar al botón Confirmar; no re-emitir action. |
| Post-confirmación / no repetir IVA | De acuerdo: pendiente en Nefer (prompt + estado sesión). |
| Mensajes propositivos, sin re-envolver error ERP | De acuerdo. El ERP ya ajustó mensajes en `ewoa/ia/errors/mensajes.py`. |
| Precio factura sin preguntar | De acuerdo. ERP completa con lista #1 o `costo_ultimo`. |
| Estado entre turnos | De acuerdo en que Nefer debe persistir por `session_id`. Mejora futura opcional: metadata en historial (ver pregunta 3). |
| Terceros sin `docType` en action | **Contrato vigente ERP:** Nefer omite `docType`; **el ERP infiere** `docType` y `naturalezaJuridica` desde la identificación. No es inferencia de Nefer. |

---

## Respuestas a las 6 preguntas

### 1. Evidencia del caso «no crea tras confirmar»

**Estado:** no tenemos en este hilo el payload exacto de `IaConsultaAuditoria` del turno fallido ni el commit de Nefer en producción.

**Lo que confirma el código ERP hoy:**

- La confirmación **no pasa por Nefer**. El front envía `confirmar_accion: true` + `accion_propuesta` al endpoint de chat del ERP; el orquestador ejecuta `IaActionService.resolve(..., erp_confirmed=True)` sin llamar a `/interpret`.
- Si Nefer envía `confirmado: true` en params, el ERP **lo elimina** salvo `erp_confirmed=True` (ver `IaActionService.resolve` y test `test_resolve_ignora_confirmado_sin_erp_confirmed`).
- Síntoma compatible con la hipótesis de Nefer: usuario escribe «confirmo» → ERP llama `/interpret` → Nefer re-emite action → nueva tarjeta, sin ejecutar creación.

**Para cerrar el incidente pedimos a operaciones / QA:**

1. Registro en `cia_consulta_auditoria` del turno (campos `metadata`, `resultado_resumen`, `error_message`) filtrando por `conversacion_id` y fecha.
2. Versión/commit del microservicio Nefer desplegado en el entorno donde se reprodujo.
3. Captura de red del front: distinguir POST con `confirmar_accion: true` vs POST con `pregunta: "confirmo"`.

**Acción ERP:** ningún cambio de código bloqueante; seguimos con fixes de front (no marcar tarjeta confirmada si `metadata.error` + `retryable`) y mensajes.

---

### 2. Terceros: ¿ERP acepta `crear_tercero` sin `docType` y `naturalezaJuridica`?

**Sí.** Contrato oficial en `creacion_payloads_nefer.json`:

- Nefer envía mínimo **identificación + nombre**.
- Nefer **omite `docType`** en el action.
- El ERP infiere en `EntidadCreacionService._inferir_doc_type_tercero()`:
  - `codigo_dian` desde dígitos (8/9/900–904 → 31; resto → 13).
  - `docType` (FK) y `naturalezaJuridica` (`N` / `J`).

**No pedimos que Nefer infiera `docType` ni naturaleza.** Eso contradice el feedback de agosto **solo si Nefer lo hace en el microservicio**. La inferencia es responsabilidad del ERP al confirmar.

Si falta identificación, Nefer debe una sola pregunta: *«¿Cuál es la identificación de {nombre}?»* (sin mencionar tipo de documento).

---

### 3. ¿El historial incluye `metadata.accion_propuesta`?

**No hoy.** El ERP envía a `/interpret` solo:

```json
{ "rol": "user|assistant", "contenido": "..." }
```

Implementación: `IaSessionService.historial_para_microservicio()` — no serializa `metadata`.

**Sí guardamos metadata en BD** (`IaMensaje.metadata`), incluyendo `accion_propuesta` cuando hay error reintentable o propuesta pendiente. Eso alimenta el front (tarjeta Confirmar), no el payload a Nefer.

**Conclusión:** hasta extender historial, **Nefer debe persistir estado por `session_id`** como proponen.

**Mejora futura ERP (opcional, no bloqueante):** incluir en historial un subconjunto de metadata (`accion_propuesta`, `requires_confirmation`) en mensajes `assistant`. Documentado en §10 de tareas Nefer. **No lo implementamos ahora**; esperamos sus cambios de prompt/estado.

---

### 4. Factura: ¿nombres/NIT/códigos o solo IDs?

**Dos capas:**

| Capa | Comportamiento |
|------|----------------|
| **Contrato Nefer (recomendado)** | Resolver FKs con `type=query` sobre tablas allowlisted y enviar **IDs numéricos** en `type=action` (ver `ejemplo_minimo` en `creacion_payloads_nefer.json`). |
| **Runtime ERP (tolerancia)** | Si Nefer envía NIT, nombre o código en `documento.tercero`, `items[].producto`, `items[].bodega`, etc., el ERP resuelve en `fk_resolver_service` (`resolver_tercero_fk`, `resolver_producto_fk`, …). |

**Corrección al doc de tareas:** el ejemplo de §7 con strings (`"Enterizos"`, `"Principal"`) era **ilustrativo de tolerancia ERP**, no el shape ideal para Nefer. El ejemplo oficial sigue siendo con IDs. Actualizamos `NEFER_TAREAS_INCONSISTENCIAS_OCEANICIA.md` en esta entrega.

Nefer **no necesita** enviar nombres si ya resolvió con query; ahorra ambigüedad y una ronda de error.

---

### 5. ¿El ERP vuelve a llamar a Nefer tras `status=created`?

| Camino | ¿Llama Nefer? |
|--------|----------------|
| Usuario pulsa **Confirmar** en tarjeta | **No.** Solo ERP (`confirmar_accion` → `_ejecutar_accion_confirmada`). |
| Tras éxito, usuario **escribe otro mensaje** en el chat | **Sí.** Nuevo `/interpret` con historial textual (sin metadata). |
| Tras éxito, usuario **no escribe nada** | **No.** |

Nefer **no debe** participar en el paso de confirmación ni asumir que recibirá un callback post-`created`. Si el usuario escribe después del éxito, Nefer verá el mensaje de éxito del assistant en `contenido` y debe **no relanzar** la misma creación ni pedir campos ya cubiertos (regla post-confirmación / post-éxito).

---

### 6. Archivos de contrato

**Disponibles en el repo ERP** (ruta relativa a `erp-web-back`):

| Archivo | Uso |
|---------|-----|
| `ewoa/ia/data/creacion_payloads_nefer.json` | Shapes de creación, reglas de tono, ejemplos mínimos |
| `ewoa/ia/data/schema_metadata_nefer.json` | Tablas/columnas allowlisted para `type=query` |

**No incluimos en schema v1.3:**

- `inp_producto_precio` (consulta SQL del §4 del doc de tareas era incorrecta).
- Columna `cab_req_vendedor` en `inp_tipo_documento` (el ERP descubre requisitos al validar; Nefer puede omitir vendedor hasta que el ERP lo pida).

Si Nefer necesita una versión empaquetada con tag de release, indiquen rama/commit del ERP que despliegan y la exportamos con el mismo contenido.

---

## Errores del doc de tareas — correcciones ERP

Aceptamos las observaciones de Nefer. Corregimos en `NEFER_TAREAS_INCONSISTENCIAS_OCEANICIA.md`:

1. §6: `ttp_tercero` → **`common_tercero`**
2. §4: ejemplo SQL sin `inp_producto_precio`; usar `inp_producto.costo_ultimo` (precio lista lo resuelve el ERP internamente)
3. §7: ejemplo factura alineado a IDs; nota de tolerancia a nombres vía `fk_resolver_service`
4. Notas `cab_req_vendedor`: aclarar que no está en schema SQL allowlisted
5. §2 / §3: reforzar que Nefer no interviene en `confirmar_accion`
6. Terceros: alinear con `creacion_payloads_nefer.json` — omitir `docType` en action; inferencia en ERP

---

## Próximos pasos

| Responsable | Acción |
|-------------|--------|
| **Nefer** | Implementar ítems acordados (prompt, estado sesión, post-confirmación, mensajes, precio factura). |
| **ERP** | Doc corregido (este PR). Sin cambios de código bloqueantes; opcional futuro: metadata en historial. |
| **QA conjunto** | Escenarios §9 del doc de tareas + evidencia pregunta 1 si el bug persiste en prod. |

---

*Elaborado: 2026-09-21 — equipo ERP OceanicIA (`ewoa/ia`).*
