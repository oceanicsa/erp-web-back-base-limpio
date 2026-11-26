# Nefer — tareas para corregir inconsistencias de OceanicIA

Documento para el equipo del microservicio **Nefer** (`POST /v1/interpret`).  
El ERP (`erp-web-back/ewoa/ia`) ya aplicó cambios en mensajes y retención de contexto; lo que sigue depende de Nefer.

**Respuesta ERP a revisión Nefer (2026-09-21):** [`NEFER_RESPUESTA_OCEANICIA.md`](NEFER_RESPUESTA_OCEANICIA.md)

**Referencias de contrato en el ERP:**

- [`ewoa/ia/data/creacion_payloads_nefer.json`](../data/creacion_payloads_nefer.json)
- [`ewoa/ia/data/schema_metadata_nefer.json`](../data/schema_metadata_nefer.json)
- [`ewoa/ia/README.md`](../README.md)

---

## Contexto: qué cambió en el ERP

| Cambio | Efecto para Nefer |
|--------|-------------------|
| Mensajes de error sin prefijo `"Para completar la acción, ajustemos esto:"` | Nefer **no debe** volver a envolver errores del ERP con frases similares |
| Sin sufijo `"Ajustemos ese dato y lo intentamos de nuevo."` | Un solo mensaje directo por dato faltante |
| `accion_propuesta` en metadata cuando falla una acción | El front puede reintentar; Nefer debe **reusar params acumulados** |
| Precio sugerido visible en confirmación de factura | Nefer **no debe pedir precio** si el producto tiene lista de precios o `costo_ultimo` |

---

## Mapa de inconsistencias → responsabilidad Nefer

| # | Inconsistencia reportada | ¿Nefer? | Acción requerida |
|---|--------------------------|---------|------------------|
| 1 | Redundancia al pedir datos faltantes | Parcial | Nefer genera `type=text` libre; alinear tono con ERP (ver reglas de mensajes) |
| 2 | Repite IVA después de confirmar producto | **Sí** | No volver a pedir campos ya confirmados en `accion_propuesta` |
| 3 | No crea el producto tras confirmar | **Sí** | No emitir `confirmado=true`; dejar confirmación al front/ERP |
| 4 | Factura no sugiere precio del producto | Parcial | ERP ya sugiere; Nefer no debe preguntar precio si catálogo lo tiene |
| 5 | Mensajes repetitivos (igual que #1) | Parcial | Misma regla de tono que #1 |
| 6 | No retiene datos ya ingresados tras error | **Sí** | Mantener estado de sesión y merge de params entre turnos |

---

## 1. Reglas de mensajes (`type=text`)

### Prohibido

- Repetir encabezados: `"Para completar la acción..."`, `"Ajustemos esto..."`, `"Ajustemos ese dato..."`.
- Duplicar la misma idea en un solo mensaje.
- Iniciar con `"No se pudo"` o `"No"` cuando falta un dato (usar tono propositivo del contrato).

### Formato correcto

**Una sola instrucción directa por dato faltante.**

| Situación | Mal | Bien |
|-----------|-----|------|
| Falta IVA al crear producto | "Para completar la acción, ajustemos esto: Para completar la creación del producto, indícame la tarifa de IVA..." | "Indícame la tarifa de IVA para el producto (ej. 19 % o 5 %) para crearlo." |
| Falta vendedor en factura | "Para completar la acción... Para completar la factura, este tipo requiere el vendedor... Ajustemos ese dato..." | "Este tipo de documento requiere vendedor. ¿Cuál asignamos?" |
| Error de configuración ERP | Re-envolver el error técnico con más cortesía | Repetir el mensaje del ERP tal cual (ej. resolución de facturación FEP + bodega Principal) |

### Regla de oro

> Si el ERP ya devolvió un mensaje de error en el historial (`rol: assistant`), Nefer **no lo parafrasea ni lo amplía**. Solo pide el dato que falta o explica el siguiente paso.

---

## 2. Creación de producto — no repetir IVA tras confirmación

### Flujo esperado

```mermaid
sequenceDiagram
    participant U as Usuario
    participant N as Nefer
    participant E as ERP

    U->>N: "Crea producto Vestidos IVA 19%"
    N->>E: type=action crear_producto (payload con tarifa_iva)
    E->>U: pending_confirmation + tarjeta confirmación
    U->>E: confirmar_accion=true (front, NO Nefer)
    E->>U: status=created
    N->>U: type=text confirmación breve (sin pedir IVA otra vez)
```

### Nefer debe

1. Resolver `tarifa_iva` con `type=query` sobre `ttp_dian_tarifa_iva` **antes** de emitir `type=action`.
2. Incluir `tarifa_iva` (ID numérico) en `params.payload` al proponer creación.
3. Tras `pending_confirmation` o confirmación del usuario, **no volver a preguntar IVA**.
4. Si el usuario ya confirmó en la tarjeta, responder con texto de éxito o siguiente paso — **no** relanzar `crear_producto` sin cambios.

### Nefer no debe

- Generar mensajes como *"Preparo la creación del producto X con IVA del 19 %..."* **después** de que el usuario ya confirmó en la UI.
- Emitir otra acción `crear_producto` pidiendo IVA si ese campo ya está en la propuesta confirmada.

---

## 3. Confirmación — Nefer nunca confirma

Regla del contrato (`creacion_payloads_nefer.json`):

> **Nefer NUNCA envía `confirmado=true`.** La confirmación la hace el usuario vía ERP/front.

### Implementación en Nefer

| Acción | Permitido | Prohibido |
|--------|-----------|-----------|
| Proponer creación | `type=action` sin `confirmado` | `params.confirmado = true` |
| Usuario dice "sí", "confirmo", "ok" | `type=text` indicando que use el botón Confirmar de la tarjeta | Re-enviar action con `confirmado=true` |
| Tras `status=created` del ERP | `type=text` con resumen del resultado | Volver a pedir datos ya creados |

El front envía:

```json
{
  "pregunta": "",
  "confirmar_accion": true,
  "accion_propuesta": { "action_name": "...", "params": { ... } }
}
```

Nefer **no participa** en ese paso. Si el usuario escribe "confirmo" en el chat, Nefer debe orientarlo al botón de la tarjeta o esperar el resultado del ERP — no simular la confirmación.

---

## 4. Factura de venta — precio del producto

### Comportamiento del ERP (ya implementado)

Si el ítem no trae `precio_unitario`, el ERP:

1. Busca precio lista #1 (`ProductoPrecio`, `numero_precio=1`).
2. Si no hay, usa `costo_ultimo`.
3. Si encuentra valor, lo aplica y lo muestra en el mensaje de confirmación: *"Precio sugerido del catálogo: Enterizos: $90.000"*.

### Nefer debe

1. **No preguntar precio** si el usuario no lo mencionó y el producto existe en catálogo.
2. Emitir `type=action` con ítems `{ producto, bodega, cantidad }` **sin** `precio_unitario`.
3. Dejar que el ERP complete el precio y lo muestre en la tarjeta de confirmación.
4. Solo pedir precio con `type=text` cuando el ERP responda explícitamente que no hay precio en catálogo.

### Consulta útil antes de la acción (opcional)

```sql
-- type=query sobre schema allowlisted (inp_producto_precio NO está en allowlist v1.3)
SELECT id, descripcion, costo_ultimo
FROM inp_producto
WHERE descripcion ILIKE '%enterizos%' AND activo = true
LIMIT 5;
```

Si hay `costo_ultimo` (o el ERP encuentra precio de lista al confirmar), incluirlo en el mensaje **como información**, no como pregunta obligatoria.

---

## 5. Retención de contexto entre turnos (issue #6)

### Limitación actual del historial ERP → Nefer

El ERP envía en cada `/interpret`:

```json
{
  "historial": [
    { "rol": "user", "contenido": "..." },
    { "rol": "assistant", "contenido": "..." }
  ]
}
```

**No incluye `metadata`** (`accion_propuesta`, `resumen`, etc.). Nefer debe mantener estado propio por `session_id`.

### Estado mínimo que Nefer debe persistir por sesión

```json
{
  "session_id": 123,
  "accion_en_curso": {
    "action_name": "crear_factura_venta",
    "params_parciales": {
      "documento": { "tercero": 10, "tipo_de_documento": "FEP" },
      "items": [{ "producto": 5, "bodega": 1, "cantidad": "5", "precio_unitario": "90000" }]
    },
    "campos_confirmados": ["tercero", "tipo_de_documento", "producto", "bodega", "cantidad", "precio_unitario"],
    "ultimo_error": null
  }
}
```

### Reglas de merge al recibir nuevo input del usuario

1. **Merge, no reset:** cada turno fusiona lo nuevo con `params_parciales` existentes.
2. **No re-preguntar:** si `precio_unitario` ya está en estado y el usuario no lo cambió, no volver a pedirlo.
3. **Tras error de configuración** (ej. resolución FEP + bodega Principal): conservar todos los params; al reintentar, enviar la misma acción completa con los datos ya recolectados.
4. **Tras `pending_confirmation`:** congelar params propuestos; cambios solo si el usuario los indica explícitamente.

### Ejemplo del bug reportado

| Turno | Usuario | Nefer (correcto) | Nefer (incorrecto) |
|-------|---------|------------------|---------------------|
| 1 | "Factura 5 enterizos a $90.000 para Lisandro" | Guarda tercero, producto, cantidad, precio | — |
| 2 | Error ERP: resolución FEP | Conserva estado; informa error de config | Olvida precio |
| 3 | Usuario corrige config / reintenta | Re-emite action con precio 90000 ya guardado | "¿Cuál es el precio unitario?" |

---

## 6. Resolución de FKs — obligatorio antes de `type=action`

Nefer **nunca inventa IDs**. Flujo estándar:

```mermaid
flowchart LR
    A[Usuario da dato en lenguaje natural] --> B{type=query}
    B --> C[ERP ejecuta SQL allowlisted]
    C --> D[Nefer recibe filas]
    D --> E{type=action con ID resuelto}
```

| Campo | Tabla / catálogo |
|-------|------------------|
| `tarifa_iva` | `ttp_dian_tarifa_iva` (filtrar por porcentaje: 5, 19) |
| `tercero` | `common_tercero` (NIT o nombre) |
| `producto` | `inp_producto` (código o descripción) |
| `bodega` | `inp_bodega` (prefijo o descripción) |
| `vendedor` | `ttp_vendedor` (nombre) |
| `tipo_de_documento` | `inp_tipo_documento` (código FEP, FV, etc.) |

Si falta un FK y el usuario no lo dio: `type=text` pidiendo **solo ese dato**, no relanzar toda la acción incompleta.

---

## 7. Payloads de referencia

### Producto — mínimo viable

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

### Factura venta — mínimo viable (precio opcional)

Shape **recomendado para Nefer** (IDs resueltos con `type=query`):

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

- No enviar `numero_documento` (consecutivo lo asigna el ERP).
- No enviar `confirmado`.
- `vendedor` solo si el ERP lo exige al validar (no hay columna `cab_req_vendedor` en schema SQL allowlisted; Nefer lo descubre por el mensaje de error del ERP).
- **Tolerancia ERP:** si Nefer envía NIT/nombre/código en lugar de ID, `fk_resolver_service` intenta resolver antes de crear. Preferir IDs tras query.

---

## 8. Checklist de implementación Nefer

- [ ] **Mensajes:** una sola frase directa por dato faltante; sin prefijos/sufijos redundantes.
- [ ] **Estado por `session_id`:** merge de params entre turnos; no reset tras error.
- [ ] **Post-confirmación:** no repetir IVA ni otros campos ya confirmados.
- [ ] **Confirmación:** nunca `confirmado=true`; orientar al botón del front.
- [ ] **Precio factura:** no preguntar si catálogo tiene precio; dejar al ERP sugerir.
- [ ] **FKs:** resolver con `type=query` antes de `type=action`.
- [ ] **Errores ERP:** mostrar mensaje tal cual; no re-envolver con cortesía extra.
- [ ] **Prompts:** actualizar ejemplos en `creacion_payloads_nefer.json` para reflejar mensajes cortos.

---

## 9. Pruebas sugeridas (QA Nefer)

| Escenario | Resultado esperado |
|-----------|-------------------|
| Crear producto sin IVA | Un solo mensaje pidiendo IVA (19 % o 5 %) |
| Usuario da IVA → confirmación → confirma en tarjeta | Producto creado; Nefer no vuelve a mencionar IVA |
| Factura con producto que tiene precio lista #1 | Nefer no pregunta precio; ERP muestra sugerencia en confirmación |
| Factura con error de resolución FEP → usuario reintenta | Nefer conserva tercero, producto, cantidad y precio |
| Usuario escribe "confirmo" en chat | Nefer indica usar botón Confirmar; no envía `confirmado=true` |

---

## 10. Coordinación ERP ↔ Nefer (opcional, mejora futura)

Hoy el historial no incluye `metadata`. Si Nefer necesita `accion_propuesta` estructurada en cada turno, el ERP podría extender:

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

Hasta que exista ese cambio, **Nefer debe persistir estado local por `session_id`**.

---

*Última actualización: 2026-09-21 — correcciones tras feedback Nefer; respuesta formal en [`NEFER_RESPUESTA_OCEANICIA.md`](NEFER_RESPUESTA_OCEANICIA.md).*
