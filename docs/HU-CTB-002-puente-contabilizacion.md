# HU-CTB-002 — Puente de contabilización automática mediante eventos

> **Documento de reglas y arquitectura** para implementación incremental.  
> Usar junto con la regla Cursor: `.cursor/rules/hu-ctb-002-puente-contabilizacion.mdc`  
> **Alcance de este repositorio:** solo **backend** (`erp-web-back`). Sin pantallas ni cambios en `erp-web-front`.  
> **Guía rápida cola Redis:** [cola-eventos-redis-guia.md](./cola-eventos-redis-guia.md)  
> **API HTTP (operativos + eventos cola + reversión):** [contabilidad-automatica-api.md](./contabilidad-automatica-api.md)

---

## 1. Historia de usuario

**Como** sistema ERP,  
**quiero** enviar automáticamente a un proceso de contabilización todos los documentos generados en Facturación, CxC, CxP y POS,  
**para que** los asientos contables se generen de forma automática, desacoplada y escalable mediante un motor de reglas contables.

---

## 2. Criterios de aceptación (obligatorios)

| ID | Regla |
|----|--------|
| **CA-01** | Tras crear exitosamente un documento de Facturación, CxC, CxP o POS, el sistema **publica un evento** en la cola de procesamiento. |
| **CA-02** | El evento solo se publica si la empresa tiene **módulo Contabilidad activo** (`PlanActivo` / permiso de plan). Sin módulo → **no evento**. |
| **CA-03** | El consumidor de contabilización, al procesar el evento, **recupera toda la información** necesaria del documento origen (no confiar solo en el payload mínimo del evento). |

---

## 3. Alcance funcional (v1)

### 3.1 Orígenes que contabilizan

| Origen | Documentos / operaciones | Notas |
|--------|--------------------------|--------|
| **Inventario / Facturación** | Tipos con `modo_interfaz_contabilidad = 1` | Al **cerrar** o **pagar** documento (primer momento que aplique). |
| **CxC** | Recibos de caja, notas crédito | Patrón análogo a interfaz CxC existente (`DocumentoInterfazCxcService`). |
| **CxP** | Comprobantes de egreso | Patrón análogo a interfaz CxP existente (`DocumentoInterfazCxpService`). |
| **POS** | Recibos ingreso / egreso | Encola al crear; motor `pos_v1` (ver §7.5). Tickets de venta vía inventario. |

### 3.2 Condición de negocio

Solo se contabiliza cuando:

1. La empresa adquirió el **módulo de contabilidad**.
2. El **tipo de documento** (o operación CxC/CxP) está configurado para contabilizar.

### 3.3 Estados de interfaz contable (documento origen)

Campo: **`estado_interfaz_contabilidad`** en `inm_documento`, `ReciboCaja`, `EgresoPago` (y POS cuando aplique).

| Valor | Constante | Significado | Cuándo |
|-------|-----------|-------------|--------|
| `0` | `SIN_INTERFAZAR` | Sin interfazar | Inicial; documento aún no encolado o sin módulo CTB |
| `1` | `INTERFAZADO` | Interfazado | Tras contabilización exitosa (`DocumentoCt` creado) |
| `2` | **`PENDIENTE_CONTABILIDAD`** | **Pendiente contabilidad** | El consumidor evaluó reglas y **faltan datos o parametrización** (error `CTBEVT_xxx`). Requiere acción del contador antes de reintentar |
| `5` | `EN_PROCESO` | En proceso interfaz | Al publicar el evento / mientras el consumidor trabaja |

**Regla de oro:** primero el **documento origen** queda en `PENDIENTE_CONTABILIDAD` (`2`); después notificación WebSocket al **usuario del documento** (`NOTIFICACION`, nivel `warning`). Ver [notificaciones-websocket-usuario.md](./notificaciones-websocket-usuario.md).

**Reencolado:** desde `SIN_INTERFAZAR` (`0`) o `PENDIENTE_CONTABILIDAD` (`2`) → `EN_PROCESO` (`5`) al publicar o reintentar manualmente (`EventoCola`).

**No confundir** con `pendiente_contab` (nombre informal en borradores): el valor formal es **`PENDIENTE_CONTABILIDAD`** en `estado_interfaz_contabilidad`.

---

## 4. Arquitectura objetivo

### 4.1 Principio rector: cola genérica + consumidor especializado

```
┌─────────────┐     ┌──────────────────────┐     ┌─────────────────────────┐
│ Módulo      │     │ Cola Redis genérica  │     │ Consumidor contabilidad │
│ origen      │────▶│ (event bus / stream) │────▶│ (motor de reglas)       │
│ inv/cxc/cxp │     │ multi-servicio       │     │                         │
│ pos         │     └──────────────────────┘     └─────────────────────────┘
└─────────────┘
```

- **La cola NO es solo para contabilidad.** Debe poder usarse por otros dominios (notificaciones, analytics, sync, etc.).
- **Contabilidad es un consumidor** suscrito a tipos de evento concretos (`contabilizar.documento`, etc.).
- **Redis Streams** (o lista + workers) como transporte; patrón de referencia en admin: `catalog_sync_redis.py`.

### 4.2 Hoy vs escala (decisión consciente)

| Enfoque | Cuándo | Implicación |
|---------|--------|-------------|
| **Síncrono directo** | Volumen bajo, un solo despliegue | Origen espera; fallo contable puede afectar UX |
| **Redis + async** | **Objetivo HU-CTB-002** | Desacoplamiento, reintentos, historial; consistencia eventual |

**Regla:** implementar **publicación en cola** desde el inicio aunque el primer consumidor corra en el mismo proceso (worker embebido). Evitar acoplar la lógica contable dentro de `DocumentoService.create()` más allá de *publicar evento + marcar estado 5*.

### 4.3 Flujo del puente (resumen)

```mermaid
sequenceDiagram
    participant U as Usuario
    participant O as Módulo origen
    participant PG as EventoCola (PostgreSQL)
    participant Q as Cola Redis
    participant C as Consumidor CTB
    participant M as Motor reglas

    U->>O: Crear / cerrar / pagar documento
    O->>O: Validar módulo contabilidad activo
    O->>O: estado_interfaz_contabilidad = 5
    O->>PG: Insertar fila outbox (dominio, origen, payload)
    O-->>U: Respuesta OK (sin esperar asiento)
    Note over O,Q: tras commit de la transacción ORM
    O->>Q: XADD evento (on_commit)

    Q->>C: Entregar evento
    C->>PG: marcar procesando / completado / error
    C->>O: Cargar documento + contexto completo (CA-03)
    C->>M: Forma pago, tercero, tipo inventario, ítems...
    M->>C: Líneas / asiento propuesto
    C->>C: Persistir DocumentoCt
    C->>O: estado_interfaz_contabilidad = 1
```

### 4.4 Outbox persistente (`EventoCola`)

Redis transporta; **PostgreSQL recuerda**. Tabla genérica en BD tenant:

| Campo | Uso |
|-------|-----|
| `dominio` | Área de negocio: `contabilidad`, `notificaciones`, `sincronizacion`, … |
| `origen` | Módulo emisor: `inventory`, `cxc`, `cxp`, `pos` |
| `event_type` | Tipo técnico, ej. `contabilizar.documento` |
| `referencia_id` | Id del agregado origen (ej. `documento_id`) |
| `correlation_id` | Único por `(tenant_id, correlation_id)` — trazabilidad e idempotencia |
| `estado` | Ver tabla abajo |
| `payload` | JSON mínimo (el consumidor relee el agregado en BD) |
| `redis_message_id` | Id del mensaje en el stream tras publicar |
| `intentos` / `ultimo_error` | Reintentos del consumidor y último fallo |

**Estados `EventoCola`:**

| Valor | Significado |
|-------|-------------|
| `0` | Pendiente publicar (insertado, aún no en Redis) |
| `1` | Publicado en cola |
| `2` | Procesando |
| `3` | Completado |
| `4` | Error (regla de negocio o agotados reintentos) |
| `5` | Fallo publicación Redis (reintentable con `reintentar_publicacion`) |

**Paquetes:** `ewoa/core/models/evento_cola.py`, `ewoa/core/queue/outbox.py` (`EventOutboxService`).

---

## 5. Reglas de implementación (NO negociables)

### 5.1 Desacoplamiento

1. **El módulo origen no genera asientos contables.** Solo valida, marca estado y publica evento.
2. **El consumidor contable no modifica el documento de origen** salvo `estado_interfaz_contabilidad` y campos de trazabilidad acordados (ej. `documento_ct_id`).
3. **Payload del evento = mínimo e idempotente:** `event_type`, `tenant_id` / `empresa_id`, `origen` (`inventory`|`cxc`|`cxp`|`pos`), `documento_id`, `correlation_id`, `timestamp`. El resto se lee de BD en el consumidor (CA-03).

### 5.2 Multi-tenant

1. Todo evento lleva **identificador de tenant** explícito.
2. El consumidor **abre contexto de BD empresa** (`DynamicDatabaseRouter`, `atomic_tenant`) antes de leer o escribir.
3. **Nunca** procesar un evento sin resolver la BD correcta (mismo criterio que CxC/CxP interfaz).

### 5.3 Idempotencia y reintentos

1. Mismo `correlation_id` + mismo `documento_id` + mismo `origen` → **no duplicar** `DocumentoCt`.
2. Reintentos automáticos (N veces) con backoff; tras agotar → estado `0` + log/alerta para contador (**Opción A** del diagrama).
3. **No revertir** el documento origen automáticamente en v1 (**Opción C** descartada por complejidad).

### 5.4 Transacciones

1. **Insertar en `EventoCola` + marcar estado `5` en la misma transacción** que cierra/paga el documento origen.
2. **Publicar a Redis DESPUÉS** del `commit` (`EventOutboxService.registrar_y_publicar_on_commit`).
3. Si falla la publicación a Redis → fila queda en estado `5` (publicación fallida); reintento con `EventOutboxService.reintentar_publicacion`. El documento origen permanece en `estado_interfaz_contabilidad = 5` hasta que el consumidor termine o falle por regla.

### 5.5 Módulo contabilidad (CA-02)

1. Reutilizar mecanismo existente de plan activo (`PlanActivoPermission` / `core`).
2. Si contabilidad inactiva → **return silencioso** (sin evento, sin error al usuario).

### 5.6 Motor de reglas

1. Extraer contexto: **forma de pago**, **tercero**, **tipo inventario** (producto/servicio), ítems, impuestos, centros de costo.
2. Reglas en **servicio dedicado** (`contabilidad/services/motor_reglas_contables/` o similar), no en views.
3. Errores con códigos `CONT_xxx` en `contabilidad/errors/`.

### 5.7 Cola genérica (infra compartida)

1. Paquete transversal: p. ej. `ewoa/core/queue/` o servicio Redis aparte con API estable.
2. API mínima: `publish(event)`, `subscribe(stream, handler)`, `ack(message_id)`.
3. **No** acoplar nombres de streams a contabilidad en el cliente genérico; el stream/topic se configura por settings (`REDIS_EVENT_STREAM_CONTABILIDAD`, etc.).
4. URL Redis **dedicada** para colas de eventos (no reutilizar caché Django Channels sin decisión explícita).

### 5.8 Observabilidad

1. Log estructurado con `correlation_id`, `tenant_id`, `origen`, `documento_id`.
2. Métricas: publicados, procesados, fallidos, latencia cola → asiento.
3. **Histórico en `EventoCola`** (implementado) — consulta SQL/API futura en F7; no depender de Redis para auditoría.

### 5.9 API y permisos

1. Endpoints manuales (reintentar contabilización, consultar estado) bajo `contabilidad/` con permisos explícitos.
2. No exponer Redis directamente al front.

### 5.10 Tests

1. Unit: publicador, validación plan activo, motor de reglas con fixtures.
2. Integración: documento creado → evento en Redis (mock o Redis de test) → consumidor → `DocumentoCt` + estado `1`.
3. Multitenancy: evento de empresa A no escribe en BD de empresa B.
4. Idempotencia: doble entrega del mismo evento → un solo asiento.

---

## 6. Referencias en el código actual

| Patrón / componente | Ubicación | Uso para HU-CTB-002 |
|---------------------|-----------|---------------------|
| Cola Redis genérica (F0) | `ewoa/core/queue/` | `EventEnvelope`, `EventPublisher`, `EventConsumer` |
| Outbox PostgreSQL | `ewoa/core/models/evento_cola.py`, `ewoa/core/queue/outbox.py` | Histórico + publicación tras commit |
| Constantes eventos CTB | `ewoa/contabilidad/constants/eventos_contabilidad.py` | `contabilizar.documento`, streams, orígenes |
| Publicador inventario (F2) | `ewoa/inventory/services/documento_interfaz_contabilidad_service.py` | Hooks en `cerrar_edicion` / `pagar_documento` |
| Consumidor + motor v1 (F3) | `ewoa/contabilidad/services/contabilizar_documento_service.py` | Procesa eventos inventario/CxC/CxP → `DocumentoCt` |
| Motor reglas inventario v1 | `motor_reglas_contables/inventario_v1.py` + `forma_pago_reglas_v1.py` + `terceros_reglas_v1.py` | Forma de pago + retenciones + proceso tipo inventario |
| Publicador CxC (F4) | `ewoa/cxc/services/recibo_interfaz_contabilidad_service.py` | Hook en `ReciboCxcService.create_recibo` |
| Motor reglas CxC v1 | `ewoa/contabilidad/services/motor_reglas_contables/cxc_v1.py` | Tesorería + cartera (`CuentaBancariaCajaCuentaContable`) |
| Publicador CxP (F5) | `ewoa/cxp/services/egreso_interfaz_contabilidad_service.py` | Hook en `ComprobanteEgresoCxpService.crear` |
| Motor reglas CxP v1 | `ewoa/contabilidad/services/motor_reglas_contables/cxp_v1.py` | Tesorería (crédito) + obligación CxP (débito) |
| Worker contabilidad | `manage.py consume_eventos_contabilidad` | Lee stream Redis en bucle o un lote |
| Interfaz CxC síncrona | `cxc/services/documento_interfaz_cxc_service.py` | Validaciones y estados de referencia; **no** copiar acoplamiento síncrono |
| Interfaz CxP síncrona | `cxp/services/documento_interfaz_cxp_service.py` | Ídem |
| `modo_interfaz_contabilidad` | `inventory/models/tipo_documento.py` (migración `0071`/`0072`) | `0` sin interfaz · `1` interfaz a contabilidad |
| Redis Streams (admin) | `erp-web-admin-back/.../catalog_sync_redis.py` | Patrón de conexión y `XADD` |
| Arquitectura capas | `contabilidad/README.md`, `docs/ARQUITECTURA_ERP_BACK.md` | Modelo → service → view → errors → tests |

---

## 7. Fases sugeridas de trabajo

| Fase | Entregable | Prioridad | Estado |
|------|------------|-----------|--------|
| **F0** | Infra cola genérica Redis + tests | Alta | **Hecho** — `ewoa/core/queue/` |
| **F1** | Campos `modo_interfaz_contabilidad` / `estado_interfaz_contabilidad` + migración | Alta | **Hecho** — `0071` |
| **F2** | Publicador inventario (cerrar/pagar) + outbox `EventoCola` + CA-01/CA-02 | Alta | **Hecho** |
| **F3** | Consumidor contabilidad + motor reglas v1 (inventario) | Alta | **Hecho** (v1 básico, ver §7.1) |
| **F4** | CxC recibos / notas crédito | Media | **Hecho** (v1 básico, ver §7.2) |
| **F5** | CxP comprobantes egreso | Media | **Hecho** (v1 básico, ver §7.3) |
| **F6** | POS recibos ingreso/egreso | Media | **Hecho** (v1 básico, ver §7.5) |
| **F7** | API consulta `EventoCola` + reintento manual | Media | **Hecho** (ver §7.6) |
| **F8** | Worker desacoplado (proceso aparte) si volumen lo exige | Baja | Parcial — comando `consume_eventos_contabilidad` |

**Regla de fases:** cada fase debe ser desplegable sin romper flujos actuales (feature flag / plan activo).

### 7.1 Detalle implementado (inventario — F2 + F3)

#### Disparadores (F2)

| Acción HTTP / servicio | Momento evento | Condición tipo documento |
|------------------------|----------------|---------------------------|
| `DocumentoService.cerrar_edicion` | `momento=cerrar` | `modo_interfaz_contabilidad = 1` |
| `DocumentoService.pagar_documento` | `momento=pagar` | `modo_interfaz_contabilidad = 1` |
| `pagar_documento` (cierra edición en el mismo flujo) | `momento=cerrar` adicional | Solo si edición estaba abierta; idempotente por `estado_interfaz_contabilidad` |

**No encola:** crear documento en edición, abrir edición, revertir pago, anulados, sin ítems, sin módulo contabilidad, `estado_interfaz_contabilidad ≠ 0`.

**Payload mínimo publicado:**

```json
{
  "origen": "inventory",
  "documento_id": 12345,
  "momento": "cerrar"
}
```

**`correlation_id`:** `inv-doc-{documento_id}-{momento}`

#### Consumidor (F3)

1. `ContabilidadEventConsumerService` lee stream `REDIS_EVENTS_STREAM_CONTABILIDAD` (default `erp_events:contabilidad`).
2. `ContabilizarDocumentoService.procesar_envelope` resuelve BD tenant, carga `Documento` inventario completo.
3. **Idempotencia:** si ya existe `DocumentoCt` con `documento_inv_origen_id` → ACK sin duplicar.
4. `MotorReglasInventarioV1`: **validar** (forma de pago → retenciones → tipo inventario) y luego **generar** líneas; sin persistir hasta el final.
5. `DocumentoCtService.adicionar` → ítems → `cerrar_edicion` → `estado_interfaz_contabilidad = 1`.

> Detalle reglas forma de pago: [reglas-forma-pago-contabilidad.md](./reglas-forma-pago-contabilidad.md)  
> Detalle retenciones por tercero: [reglas-terceros-contabilidad.md](./reglas-terceros-contabilidad.md)  
> Detalle tipo inventario por capas: [reglas-tipo-inventario-contabilidad.md](./reglas-tipo-inventario-contabilidad.md)

#### Motor reglas v1 — alcance actual

| Incluido | No incluido (fases posteriores) |
|----------|----------------------------------|
| Arquitectura **validar → generar** (`contexto_motor_inventario`) | NC, ND, clases distintas a FV/FC probadas en motor |
| `FormaPagoCuentaContable` — pago único y **pago múltiple** | ReteIVA, autoretenedores |
| **Retenciones** — `terceros_reglas_v1` | ReteIVA, autoretenedores |
| **Tipo inventario por capas** — base, IVA, impuestos especiales (mercancía), inventario/costo FV | Tickets POS (vía inventario F2/F3) |
| `TipoInventarioTarifaIvaCuentaContable` por tarifa IVA del ítem | |
| Estado `PENDIENTE_CONTABILIDAD` (`2`) ante fallo de regla | |
| **Notificación WebSocket** al usuario del documento (`NOTIFICACION`, warning) | |
| Naturaleza D/C por `clase_documento` | |
| Cuadrado débitos = créditos | |
| Trazabilidad `pago_id` / capa TI en observaciones | |

Errores de regla: prefijo **`CTBEVT_xxx`** → documento origen pasa a **`PENDIENTE_CONTABILIDAD` (2)**, `EventoCola` en error, reencolable desde `0` o `2`.

#### Migraciones

| App | Migración | Contenido |
|-----|-----------|-----------|
| `inventory` | `0071` / `0072` / `0073` | `modo_interfaz_contabilidad`, `estado_interfaz_contabilidad`, retenciones y `tipo_operacion` en documento |
| `core` | `0015` | Tabla `core_evento_cola` (`EventoCola`) |
| `cxc` | `0016` | `estado_interfaz_contabilidad` en `ReciboCaja` |
| `cxp` | `0003` | `estado_interfaz_contabilidad` en `EgresoPago` |
| `contabilidad` | `0018` | `CuentaBancariaCajaCuentaContable` (tesorería CxC/CxP) |

### 7.2 Detalle implementado (CxC — F4)

#### Disparador (F4)

| Acción HTTP / servicio | Momento evento | Condición |
|------------------------|----------------|-----------|
| `ReciboCxcService.create_recibo` | al crear | `TipoComprobante.cxc_recibo_de_caja=True`, tipos `recibo` / `nota_credito` |

**No encola:** anulados, sin movimiento contable, sin módulo contabilidad, `estado_interfaz_contabilidad ≠ 0`, notas débito.

**Payload mínimo publicado:**

```json
{
  "origen": "cxc",
  "documento_id": 12345,
  "tipo_documento_recibo": "recibo"
}
```

**`correlation_id`:** `cxc-{tipo}-{id}`

#### Consumidor (F4)

1. Rama `origen=cxc` en `ContabilizarDocumentoService`.
2. **Idempotencia:** `DocumentoCt.recibo_origen_id`.
3. `MotorReglasCxcV1`: débito tesorería / crédito cartera (recibo); invertido para NC con caja.
4. Éxito → `ReciboCaja.estado_interfaz_contabilidad = 1`.

#### Motor reglas CxC v1 — alcance actual

| Incluido | No incluido (fases posteriores) |
|----------|----------------------------------|
| Recibo con caja + facturas pagadas | Anticipo aplicado / solo excedente |
| NC con caja + facturas (D/C invertidos) | NC sin caja/banco |
| `CuentaBancariaCajaCuentaContable` + `FormaPagoCuentaContable` | Descuentos, retenciones por línea |

### 7.3 Detalle implementado (CxP — F5)

#### Disparador (F5)

| Acción HTTP / servicio | Momento evento | Condición |
|------------------------|----------------|-----------|
| `ComprobanteEgresoCxpService.crear` | al crear | `TipoComprobante.cxp_comprobante_de_egreso=True`, tipos pago/egreso y NC |

**Payload mínimo publicado:**

```json
{
  "origen": "cxp",
  "documento_id": 12345,
  "tipo_documento_egreso": "comprobante_egreso"
}
```

**`correlation_id`:** `cxp-{tipo}-{id}`

#### Consumidor (F5)

1. Rama `origen=cxp` en `ContabilizarDocumentoService`.
2. **Idempotencia:** `DocumentoCt.comp_egreso_origen_id`.
3. `MotorReglasCxpV1`: crédito tesorería / débito obligación CxP.
4. Éxito → `EgresoPago.estado_interfaz_contabilidad = 1`.

#### Motor reglas CxP v1 — alcance actual

| Incluido | No incluido (fases posteriores) |
|----------|----------------------------------|
| Comprobante egreso con caja + obligaciones | NC CxP, anticipo, solo excedente |
| Misma parametrización tesorería que CxC | Descuentos y retenciones por línea |

### 7.5 Detalle implementado (POS recibos — F6)

#### Disparador (F6)

| Acción HTTP / servicio | Momento evento | Condición |
|------------------------|----------------|-----------|
| `ReciboIngresoPosService.create_recibo` | al crear | `TipoComprobante.pos_recibo_ingreso=True`, forma de pago, no anulado |
| `ReciboEgresoPosService.create_recibo` | al crear | `TipoComprobante.pos_recibo_egreso=True`, forma de pago, no anulado |

**No encola:** anulados, sin forma de pago, sin módulo contabilidad, `estado_interfaz_contabilidad` no reencolable.

**Payload mínimo publicado:**

```json
{
  "origen": "pos",
  "documento_id": 12345,
  "tipo_recibo_pos": "ingreso"
}
```

**`correlation_id`:** `pos-{tipo}-{id}`

#### Consumidor (F6)

1. Rama `origen=pos` en `ContabilizarDocumentoService`.
2. **Idempotencia:** `DocumentoCt.pos_recibo_ingreso_origen` / `pos_recibo_egreso_origen`.
3. `MotorReglasPosV1`: ingreso D caja / C contrapartida; egreso C caja / D contrapartida.
4. Éxito → `PosRecibo*.estado_interfaz_contabilidad = 1`.

#### Parametrización POS v1

| Tabla / comando | Uso |
|-----------------|-----|
| `ttp_pos_recibo_cuenta_contable` | Cuenta contrapartida por tipo (ingreso `429533`, egreso `519595` por defecto) |
| `poblar_pos_recibo_cuenta_contable` | Carga defaults tras crear empresa |
| `TipoComprobante` RI / RE | Flags `pos_recibo_ingreso` / `pos_recibo_egreso` (catálogo 12 tipos) |
| `FormaPagoCuentaContable` (clase FV) | Cuenta caja/banco del recibo |

#### Motor reglas POS v1 — alcance actual

| Incluido | No incluido (fases posteriores) |
|----------|----------------------------------|
| Recibo ingreso/egreso con forma de pago | Recibos sin caja parametrizada |
| Contrapartida fija por tipo en `PosReciboCuentaContable` | Centros de costo por línea |
| Tickets de venta POS | Ya cubiertos por F2/F3 inventario |

### 7.6 Detalle implementado (API eventos cola — F7)

#### Endpoints

| Método | Ruta | Permiso | Descripción |
|--------|------|---------|-------------|
| `GET` | `/api/contabilidad/eventos-cola/` | `contabilidad.view_documentoct` | Listado filtrado por tenant |
| `GET` | `/api/contabilidad/eventos-cola/{id}/` | `contabilidad.view_documentoct` | Detalle de un evento |
| `POST` | `/api/contabilidad/eventos-cola/{id}/reintentar-publicacion/` | `contabilidad.change_documentoct` | Reenvío a Redis (solo `PUBLICACION_FALLIDA`) |
| `POST` | `/api/contabilidad/eventos-cola/{id}/reintentar-procesamiento/` | `contabilidad.change_documentoct` | Consumo síncrono: `contabilizar.documento` → `ContabilizarDocumentoService`; `revertir.contabilidad` → `RevertirContabilidadService` |

**Query params listado:** `origen`, `referencia_id`, `estado`, `correlation_id`, `limite` (1–100, default 50).

**Errores API:** prefijo `CONT_EVT_001`–`004` en `contabilidad/errors/errores_evento_cola_contabilidad.py`.

#### Reintento manual

| Estado `EventoCola` | Acción permitida |
|---------------------|------------------|
| `PUBLICACION_FALLIDA` | `reintentar-publicacion` → `EventOutboxService.reintentar_publicacion` |
| `ERROR`, `PUBLICADO`, `PROCESANDO` | `reintentar-procesamiento` → `procesar_envelope` (contabilizar o revertir según `event_type`; solo contabilizar marca origen en `5`) |
| `COMPLETADO` | Ninguna (ya procesado) |
| `PENDIENTE_PUBLICAR` | Ninguna (esperar `on_commit` o publicación automática) |

**Archivos:** `contabilidad/services/evento_cola_contabilidad_service.py`, `contabilidad/views/evento_cola.py`, `contabilidad/serializers/evento_cola.py`.

> **Fuera de alcance aquí:** pantallas en front; consumen estos endpoints desde `erp-web-front` u otro cliente.  
> **API resumida (contabilizar + reversión + operativos):** [contabilidad-automatica-api.md](./contabilidad-automatica-api.md).

### 7.7 Reversión automática al anular (implementado)

No hay endpoints REST nuevos: se encola `revertir.contabilidad` en `on_commit` tras anular el documento origen.

| Módulo | Hook (servicio) | Condición encolado |
|--------|-----------------|-------------------|
| Inventario / POS documento | `DocumentoService.anular_documento` | `INTERFAZADO` + `DocumentoCt` activo |
| CxC | `ReciboCxcService.anular_recibo` | ídem |
| CxP | `ComprobanteEgresoCxpService.anular` | ídem |
| POS recibos | `PosReciboIngreso/EgresoService.anular_recibo` | ídem |

**Consumidor:** `RevertirContabilidadService` → `DocumentoCtService.anular` (archiva ítems, revierte saldos).  
**Payload:** `{ "origen", "documento_id" [, "tipo_recibo_pos"] }`.  
**`correlation_id`:** `rev-{origen}-{id}` (POS: `rev-pos-{ingreso|egreso}-{id}`).

Script E2E: `scripts/prueba_reversion_contabilidad_empresa.py`.

---

## 8. Anti-patrones (prohibido)

- Llamar `generar_asiento()` directamente desde `DocumentoService` en el request HTTP del usuario.
- Payload del evento con JSON completo del documento (riesgo de desincronización y tamaño).
- Un stream Redis por cada línea de documento.
- Ignorar tenant al consumir.
- Duplicar lógica de validación de período abierto fuera del dominio contable.
- Mezclar cola de contabilidad con Channel Layers de WebSocket sin separación de URL.

---

## 9. Manejo de errores (política v1)

Alineado con diagrama «¿Qué pasa si algo falla?»:

| Situación | Acción |
|-----------|--------|
| Error transitorio (Redis, BD lock) | Reintento automático N veces |
| Error de regla de negocio (cuenta no configurada) | Estado `0`, log, **no** reintento infinito |
| Error tras agotar reintentos | Estado `0`, documento origen **intacto**, contador resuelve manual |
| Usuario consulta documento | Debe ver estado interfaz contable claro |

---

## 10. Preguntas abiertas (registrar decisión antes de codificar)

- [x] **POS:** recibos ingreso/egreso — encolar al crear, motor `pos_v1`, tipos RI/RE, tabla `ttp_pos_recibo_cuenta_contable`.
- [x] **Momento inventario:** `modo_interfaz_contabilidad` — `0` sin interfaz, `1` interfaz a contabilidad (encola al cerrar o al pagar; un solo evento por documento).
- [ ] **Worker en producción:** mismo contenedor Django vs proceso dedicado / Celery (comando `consume_eventos_contabilidad` disponible).
- [x] **Outbox PostgreSQL:** sí — tabla genérica `EventoCola` en `core` (migración `0015`), campo `dominio` para filtrar por área.
- [x] **Reversión de contabilización al anular documento origen** — evento `revertir.contabilidad`, ver §7.7 y [contabilidad-automatica-api.md](./contabilidad-automatica-api.md).

---

## 11. Comandos y convenciones de código

### Settings (`config/settings/base.py`)

| Variable | Default | Uso |
|----------|---------|-----|
| `REDIS_EVENTS_URL` | `redis://localhost:6379/2` | Redis db `/2` dedicado a eventos |
| `REDIS_EVENTS_STREAM_DEFAULT` | `erp_events` | Stream base genérico |
| `REDIS_EVENTS_STREAM_CONTABILIDAD` | `""` → `erp_events:contabilidad` | Stream contabilidad |
| `REDIS_EVENTS_CONSUMER_BLOCK_MS` | `5000` | Bloqueo `XREADGROUP` |
| `CONTABILIDAD_EVENTS_CONSUMER_GROUP` | `contabilidad_workers` | Consumer group |
| `CONTABILIDAD_EVENTS_CONSUMER_NAME` | `""` → hostname | Nombre consumidor |
| `CONTABILIDAD_EVENTS_BATCH_SIZE` | `10` | Mensajes por lote |

### Migraciones

```bash
python manage.py migrate inventory 0071
python manage.py migrate inventory 0072
python manage.py migrate core 0015
python manage.py migrate cxc 0016
python manage.py migrate cxp 0003
python manage.py migrate contabilidad 0020
```

### Tests (marker `contabilidad_puente`)

```bash
pytest ewoa/core/tests/test_event_queue.py -q
pytest ewoa/core/tests/test_event_outbox.py -q
pytest ewoa/inventory/tests/test_interfaz_contabilidad_fields.py -q
pytest ewoa/inventory/tests/test_documento_interfaz_contabilidad_evento.py -q
pytest ewoa/contabilidad/tests/test_motor_forma_pago_reglas_v1.py -q
pytest ewoa/contabilidad/tests/test_contabilizar_documento_service.py -q
pytest ewoa/cxc/tests/test_recibo_interfaz_contabilidad_evento.py -q
pytest ewoa/contabilidad/tests/test_contabilizar_recibo_cxc_service.py -q
pytest ewoa/cxp/tests/test_egreso_interfaz_contabilidad_evento.py -q
pytest ewoa/contabilidad/tests/test_contabilizar_egreso_cxp_service.py -q
pytest ewoa/pos/tests/test_pos_recibo_interfaz_contabilidad_evento.py -q
pytest ewoa/contabilidad/tests/test_contabilizar_pos_recibo_service.py -q
pytest ewoa/contabilidad/tests/test_poblar_tipos_comprobante_contabilidad.py -q
pytest ewoa/contabilidad/tests/test_poblar_pos_recibo_cuenta_contable.py -q
```

### Worker consumidor contabilidad

```bash
# Un lote y termina
python manage.py consume_eventos_contabilidad --once

# Bucle continuo (despliegue worker)
python manage.py consume_eventos_contabilidad --loop
```

### Convenciones

- Servicios publicador: módulo origen (`inventory/services/…`).
- Servicios consumidor y motor: `ewoa/contabilidad/services/`.
- Outbox transversal: `ewoa/core/queue/outbox.py`.
- Errores consumidor: `CTBEVT_xxx` en `contabilidad/errors/errores_contabilizar_documento.py`.
- Errores API contabilidad: prefijo `CONT_xxx`.

---

## 12. Checklist antes de cada PR de esta HU

- [ ] ¿Respeta CA-01, CA-02, CA-03?
- [ ] ¿Evento publicado en `on_commit`?
- [ ] ¿Idempotente?
- [ ] ¿Tenant correcto en consumidor?
- [ ] ¿Sin lógica contable en el módulo origen más allá de publicar?
- [ ] ¿Tests de regresión en inventario/CxC/CxP?
- [ ] ¿Documentación de settings y despliegue Redis actualizada?

---

*Última actualización: 2026-06-17 — F0–F7 incl. F6 POS recibos; outbox `EventoCola`. Solo backend en este repo.*
