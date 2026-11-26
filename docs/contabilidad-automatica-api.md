# API — Contabilización automática y reversión

> Complemento de [HU-CTB-002-puente-contabilizacion.md](./HU-CTB-002-puente-contabilizacion.md) y [cola-eventos-redis-guia.md](./cola-eventos-redis-guia.md).  
> Notificaciones WebSocket: [notificaciones-websocket-usuario.md](./notificaciones-websocket-usuario.md).

---

## Resumen para integradores (front / QA)

| Pregunta | Respuesta |
|----------|-----------|
| ¿Hay endpoints nuevos solo para contabilizar? | **No.** La contabilización se encola en segundo plano al usar los endpoints operativos habituales (cerrar, pagar, crear recibo, etc.). |
| ¿Hay endpoints nuevos solo para revertir? | **No.** La reversión se encola al **anular** el documento origen por los mismos endpoints de anulación de cada módulo. |
| ¿Qué API nueva sí existe? | **`/api/contabilidad/eventos-cola/`** — consulta del histórico outbox y reintentos manuales (F7). |
| ¿Cómo se procesan los eventos? | Worker Redis: `python manage.py consume_eventos_contabilidad` (o consumo automático en el mismo entorno de pruebas). |

Prefijo global de API: `/api/`.

---

## 1. Arquitectura en dos capas

```
┌─────────────────────────────────────────────────────────────────┐
│  Capa HTTP (endpoints operativos existentes)                    │
│  cerrar / pagar / crear recibo / anular …                       │
└───────────────────────────┬─────────────────────────────────────┘
                            │ on_commit (no bloquea al usuario)
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│  Outbox PostgreSQL (EventoCola) + Redis Stream                  │
│  event_type: contabilizar.documento | revertir.contabilidad       │
└───────────────────────────┬─────────────────────────────────────┘
                            │ consume_eventos_contabilidad
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│  ContabilizarDocumentoService | RevertirContabilidadService     │
│  → DocumentoCt (+ ítems)        → DocumentoCt.anulado (reversa) │
└─────────────────────────────────────────────────────────────────┘
```

**Requisito de plan:** la empresa debe tener el módulo **Contabilidad** activo (`empresa_tiene_modulo_contabilidad`).

---

## 2. Endpoints operativos que disparan contabilización

No cambian de contrato HTTP salvo campos opcionales en la respuesta (inventario al pagar/cerrar). El encolado es **asíncrono**; el `DocumentoCt` aparece tras consumir la cola.

### 2.1 Inventario / facturación

Base: `/api/inventario/documentos-inv/{id}/`

| Método | Ruta | Servicio | Evento encolado |
|--------|------|----------|-----------------|
| `POST` | `…/cerrar_edicion/` | `DocumentoService.cerrar_edicion` | `contabilizar.documento` con `momento=cerrar` |
| `POST` | `…/pagar/` | `DocumentoService.pagar_documento` | `contabilizar.documento` con `momento=pagar` (y a veces `cerrar` si abría edición) |

**Condiciones (resumen):** tipo con `modo_interfaz_contabilidad=1`, documento no anulado, con ítems, `estado_interfaz_contabilidad` reencolable (`0` o `2`), módulo contabilidad activo.

**Respuesta `pagar` (campo opcional):**

```json
{
  "message": "...",
  "data": {
    "contabilidad": {
      "pagar": {
        "aplica": true,
        "encolado": true,
        "correlation_id": "inv-doc-1234-pagar",
        "stream": "erp_events:contabilidad",
        "evento_cola_id": 42,
        "momento": "pagar"
      },
      "cerrar": { "aplica": false, "encolado": false }
    }
  }
}
```

Si el encolado falla (Redis), `encolado: false` y el documento **no** queda bloqueado; se notifica por WebSocket al usuario del documento.

**Payload Redis / `EventoCola.payload`:**

```json
{
  "origen": "inventory",
  "documento_id": 12345,
  "momento": "cerrar"
}
```

**`correlation_id`:** `inv-doc-{documento_id}-{momento}`

---

### 2.2 Cuentas por cobrar (CxC)

Base: `/api/cxc/recibo/`

| Método | Ruta | Servicio | Evento |
|--------|------|----------|--------|
| `POST` | `/api/cxc/recibo/` (create) | `ReciboCxcService.create_recibo` | `contabilizar.documento` |
| `POST` | `/api/cxc/recibo/{id}/anular/` | `ReciboCxcService.anular_recibo` | `revertir.contabilidad` |

**Payload contabilizar:**

```json
{
  "origen": "cxc",
  "documento_id": 64,
  "tipo_documento_recibo": 1
}
```

**`correlation_id` contabilizar:** `cxc-{tipo_documento_recibo}-{id}`

---

### 2.3 Cuentas por pagar (CxP)

| Método | Ruta | Servicio | Evento |
|--------|------|----------|--------|
| `POST` | `/api/cxp/comprobante-egreso/` (create) | `ComprobanteEgresoCxpService` | `contabilizar.documento` |
| `POST` | `/api/cxp/comprobante-egreso/{id}/anular/` | `ComprobanteEgresoCxpService.anular` | `revertir.contabilidad` |

**Payload contabilizar:**

```json
{
  "origen": "cxp",
  "documento_id": 7,
  "tipo_documento_egreso": "comprobante_egreso"
}
```

**`correlation_id` contabilizar:** `cxp-{tipo_documento_egreso}-{id}`

---

### 2.4 POS

Base: `/api/pos/`

| Método | Ruta | Servicio | Evento |
|--------|------|----------|--------|
| `POST` | `/api/pos/recibo-ingreso/` | `PosReciboIngresoService.create_recibo` | `contabilizar.documento` |
| `POST` | `/api/pos/recibo-ingreso/{id}/anular/` | `PosReciboIngresoService.anular_recibo` | `revertir.contabilidad` |
| `POST` | `/api/pos/recibo-egreso/` | `PosReciboEgresoService.create_recibo` | `contabilizar.documento` |
| `POST` | `/api/pos/recibo-egreso/{id}/anular/` | `PosReciboEgresoService.anular_recibo` | `revertir.contabilidad` |

**Payload contabilizar / revertir (POS):**

```json
{
  "origen": "pos",
  "documento_id": 115,
  "tipo_recibo_pos": "ingreso"
}
```

**`correlation_id` contabilizar:** `pos-{tipo_recibo_pos}-{id}`  
**`correlation_id` revertir:** `rev-pos-{tipo_recibo_pos}-{id}`

**Anular POS:** body con `motivo` obligatorio (reglas POS existentes).

**Documentos de venta POS** (tickets) siguen el flujo de **inventario** (cerrar/pagar + anular documento).

---

## 3. Reversión automática al anular

Implementada como **cola asíncrona** (no endpoint dedicado).

### Comportamiento

1. El usuario anula el documento origen (endpoint de anulación del módulo).
2. Tras commit exitoso, si `estado_interfaz_contabilidad = INTERFAZADO (1)` y existe un `DocumentoCt` activo vinculado, se publica `revertir.contabilidad`.
3. El consumidor ejecuta `DocumentoCtService.anular` sobre el comprobante origen (archiva ítems en `DocumentoCtAnuladoItem`, revierte saldos, `anulado=true`).
4. El documento origen queda `anulado=true` y `estado_interfaz_contabilidad = SIN_INTERFAZAR (0)`.

### Payload reversión

```json
{
  "origen": "inventory",
  "documento_id": 1677
}
```

(POS incluye además `tipo_recibo_pos`.)

**`correlation_id` reversión:**

| Origen | Patrón |
|--------|--------|
| inventory | `rev-inventory-{documento_id}` |
| cxc | `rev-cxc-{documento_id}` |
| cxp | `rev-cxp-{documento_id}` |
| pos | `rev-pos-{ingreso\|egreso}-{documento_id}` |

### Idempotencia

Si el `DocumentoCt` ya está `anulado`, el consumidor responde `idempotente: true` y no genera una segunda reversión.

### Respuesta HTTP de anular

**No** incluye bloque `contabilidad` en la respuesta (a diferencia de `pagar`). El front debe:

- Consultar `estado_interfaz_contabilidad` en el documento origen, o
- Consultar `/api/contabilidad/eventos-cola/?referencia_id=…&origen=…`, o
- Esperar notificación WS solo si en el futuro se añade (hoy las notificaciones WS cubren contabilizar, no reversión exitosa).

---

## 4. API de eventos de cola (única API REST nueva del puente)

Base: `/api/contabilidad/eventos-cola/`

| Método | Ruta | Permiso | Descripción |
|--------|------|---------|-------------|
| `GET` | `/api/contabilidad/eventos-cola/` | `contabilidad.view_documentoct` | Listado filtrado por tenant |
| `GET` | `/api/contabilidad/eventos-cola/{id}/` | `contabilidad.view_documentoct` | Detalle |
| `POST` | `/api/contabilidad/eventos-cola/{id}/reintentar-publicacion/` | `contabilidad.change_documentoct` | Reenvío a Redis (`PUBLICACION_FALLIDA`) |
| `POST` | `/api/contabilidad/eventos-cola/{id}/reintentar-procesamiento/` | `contabilidad.change_documentoct` | Consumo síncrono en el request |

### Query params (listado)

| Param | Tipo | Descripción |
|-------|------|-------------|
| `origen` | string | `inventory`, `cxc`, `cxp`, `pos` |
| `referencia_id` | int | PK del documento origen en el módulo |
| `estado` | int | Ver `EstadoEventoColaChoices` |
| `correlation_id` | string | Ej. `inv-doc-1677-cerrar`, `rev-cxc-64` |
| `limite` | int | 1–100, default 50 |

### Ejemplo listado

```http
GET /api/contabilidad/eventos-cola/?origen=inventory&referencia_id=1677&limite=10
Authorization: Bearer …
```

```json
{
  "message": "Eventos de cola contabilidad",
  "data": [
    {
      "id": 29,
      "dominio": "contabilidad",
      "event_type": "revertir.contabilidad",
      "tenant_id": 13,
      "correlation_id": "rev-inventory-1677",
      "stream": "erp_events:contabilidad",
      "payload": {
        "origen": "inventory",
        "documento_id": 1677
      },
      "origen": "inventory",
      "referencia_id": 1677,
      "estado": 3,
      "estado_desc": "Completado",
      "ultimo_error": "",
      "created_at": "…"
    }
  ]
}
```

### Tipos de evento (`event_type`)

| Valor | Consumidor | Efecto |
|-------|------------|--------|
| `contabilizar.documento` | `ContabilizarDocumentoService` | Crea `DocumentoCt` + ítems |
| `revertir.contabilidad` | `RevertirContabilidadService` | Anula `DocumentoCt` origen |

### Reintento manual

| Estado `EventoCola` | Valor | Acción |
|---------------------|-------|--------|
| `PENDIENTE_PUBLICAR` | 0 | Esperar commit o publicación |
| `PUBLICADO` | 1 | `reintentar-procesamiento` |
| `PROCESANDO` | 2 | `reintentar-procesamiento` (con cautela) |
| `COMPLETADO` | 3 | Ninguna |
| `ERROR` | 4 | `reintentar-procesamiento` |
| `PUBLICACION_FALLIDA` | 5 | `reintentar-publicacion` |

**Nota:** `reintentar-procesamiento` en eventos `revertir.contabilidad` **no** marca el origen en `EN_PROCESO` (5); solo aplica a contabilizar.

**Errores API:** prefijos `CONT_EVT_001`–`004` en `ewoa/contabilidad/errors/errores_evento_cola_contabilidad.py`.

---

## 5. Campo `estado_interfaz_contabilidad` (documento origen)

Presente en inventario, CxC, CxP y recibos POS.

| Valor | Significado |
|-------|-------------|
| `0` | Sin interfazar / reversión completada |
| `1` | Interfazado (hay contabilización exitosa) |
| `2` | Pendiente contabilidad (fallo de regla; reencolable) |
| `5` | En proceso (evento encolado, pendiente de consumidor) |

El front puede mostrar este estado en listados/detalle sin llamar a contabilidad.

---

## 6. Notificaciones WebSocket

Solo para el flujo **contabilizar** (no reversión exitosa en v1):

| Evento | Nivel | Cuándo |
|--------|-------|--------|
| Fallo encolado | `warning` | Redis/outbox falló al publicar |
| Fallo regla contable | `warning` | Motor de reglas (`PENDIENTE_CONTABILIDAD`) |
| Éxito contabilizar | `success` | `DocumentoCt` creado |

Detalle: [notificaciones-websocket-usuario.md](./notificaciones-websocket-usuario.md).

---

## 7. Worker y pruebas E2E

### Consumidor

```bash
python manage.py consume_eventos_contabilidad
# Opciones: --count, --once
```

Stream: `erp_events:contabilidad` (configurable con `REDIS_EVENTS_STREAM_CONTABILIDAD`).

### Scripts manuales (Docker empresa 13)

```bash
# Contabilizar inventario
docker exec -e EMPRESA_ID=13 ewoa_testing_django \
  python /app/scripts/prueba_puente_contabilidad_empresa.py

# Reversión por módulo
docker exec -e EMPRESA_ID=13 -e MODULO=inventory -e DOCUMENTO_ID=1677 \
  ewoa_testing_django python /app/scripts/prueba_reversion_contabilidad_empresa.py

docker exec -e EMPRESA_ID=13 -e MODULO=todos \
  ewoa_testing_django python /app/scripts/prueba_reversion_contabilidad_empresa.py
```

---

## 8. Archivos de referencia (backend)

| Área | Archivos |
|------|----------|
| Constantes eventos | `ewoa/contabilidad/constants/eventos_contabilidad.py` |
| Publicar contabilizar | `*_interfaz_contabilidad_service.py` (inventory, cxc, cxp, pos) |
| Publicar reversión | `ewoa/contabilidad/services/reversion_interfaz_contabilidad_service.py` |
| Consumir contabilizar | `ewoa/contabilidad/services/contabilizar_documento_service.py` |
| Consumir reversión | `ewoa/contabilidad/services/revertir_contabilidad_service.py` |
| Outbox | `ewoa/core/queue/interfaz_contabilidad_outbox.py`, `ewoa/core/queue/outbox.py` |
| API eventos cola | `ewoa/contabilidad/views/evento_cola.py` |
| Router | `ewoa/contabilidad/urls.py` → `eventos-cola` |

---

## 9. Documentos relacionados

- [HU-CTB-002-puente-contabilizacion.md](./HU-CTB-002-puente-contabilizacion.md) — diseño completo, motores de reglas, migraciones
- [cola-eventos-redis-guia.md](./cola-eventos-redis-guia.md) — infra Redis/outbox genérica
- [documentacion-contabilidad.md](./documentacion-contabilidad.md) — módulo contabilidad (CRUD `DocumentoCt`, informes, etc.)
