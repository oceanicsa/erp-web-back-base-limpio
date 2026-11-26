# Cola de eventos Redis — guía rápida

> Infraestructura genérica (`ewoa/core/queue/`) creada en **HU-CTB-002 F0**.  
> La contabilización automática (F2–F7) es el **primer consumidor**; cualquier otro módulo puede reutilizar la misma cola.

**Documento completo de la HU:** [HU-CTB-002-puente-contabilizacion.md](./HU-CTB-002-puente-contabilizacion.md)

---

## ¿Qué se hizo? (resumen)

| Pieza | Ubicación | Para qué sirve |
|-------|-----------|----------------|
| Bus Redis Streams | `ewoa/core/queue/` | Publicar y consumir eventos entre módulos |
| Outbox PostgreSQL | `ewoa/core/models/evento_cola.py` | Historial, reintentos y auditoría |
| Publicadores | inventario, CxC, CxP | Encolan documentos al cerrar/pagar/crear |
| Consumidor contabilidad | `contabilizar_documento_service.py`, `revertir_contabilidad_service.py` | Lee eventos y genera o revierte `DocumentoCt` |
| API reintentos | `/api/contabilidad/eventos-cola/` | Consulta y reintento manual |
| Worker | `manage.py consume_eventos_contabilidad` | Proceso que lee Redis en bucle |

**Estado:** backend **terminado** (inventario + CxC + CxP + POS + API eventos + reversión al anular).  
**API integradores:** [contabilidad-automatica-api.md](./contabilidad-automatica-api.md).  
**Tú aplicas** (por empresa tenant con `migrate_empresa <id>`):

`inventory 0071` + `0072` · `core 0015` · `cxc 0016` · `cxp 0003` · `contabilidad 0018`

---

## Idea en una frase

El módulo origen **no hace el trabajo pesado**: guarda en BD, deja un registro en `EventoCola` y manda un **mensaje pequeño** a Redis. Otro proceso (consumidor) lee ese mensaje y actúa.

```
Origen (inventario, CxC, …)  →  PostgreSQL (outbox)  →  Redis Stream  →  Consumidor
```

Redis es el **cartero** (rápido, desacoplado). PostgreSQL es el **cuaderno** (no se pierde nada si Redis falla un momento).

---

## Configuración mínima

En `.env` o settings:

```bash
REDIS_EVENTS_URL=redis://localhost:6379/2    # db /2, separada de caché y WebSocket
REDIS_EVENTS_STREAM_DEFAULT=erp_events       # prefijo base
# Opcional: stream concreto para contabilidad (default erp_events:contabilidad)
REDIS_EVENTS_STREAM_CONTABILIDAD=
```

Comprobar conexión (desde shell Django):

```python
from ewoa.core.queue import ping_events_redis
ping_events_redis()  # OK si no lanza excepción
```

---

## Los 4 bloques que reutilizas

### 1. `EventEnvelope` — el mensaje

Solo datos mínimos. El consumidor debe **volver a leer el agregado en BD** (no mandar el documento entero).

```python
from ewoa.core.queue import EventEnvelope

envelope = EventEnvelope.create(
    "mi_modulo.algo_ocurrio",      # tipo de evento (string libre)
    tenant_id=42,                   # empresa / tenant (obligatorio)
    payload={"pedido_id": 1001},    # JSON pequeño
    correlation_id="ped-1001-crear", # único para idempotencia / trazas
)
```

### 2. `EventPublisher` — mandar a Redis

**Opción A — directo** (sin transacción ORM o ya hiciste commit):

```python
from ewoa.core.queue import EventEnvelope, EventPublisher
from ewoa.core.queue.client import default_stream_name

stream = f"{default_stream_name()}:notificaciones"
envelope = EventEnvelope.create("email.enviar", tenant_id=1, payload={"user_id": 5})
msg_id = EventPublisher.publish(stream, envelope)
```

**Opción B — tras commit** (recomendado dentro de `atomic()`):

```python
EventPublisher.publish_on_commit(stream, envelope)
# El XADD solo se ejecuta si la transacción hace commit
```

### 3. `EventOutboxService` — outbox + Redis (recomendado en producción)

Inserta fila en `EventoCola` **en la misma transacción** que tu operación de negocio; publica a Redis **después** del commit.

```python
from django.db import transaction
from ewoa.core.queue import EventEnvelope, EventOutboxService
from ewoa.core.queue.client import default_stream_name
from ewoa.core.queue.constants import DOMINIO_NOTIFICACIONES

stream = f"{default_stream_name()}:notificaciones"

with transaction.atomic():
  # ... tu lógica de negocio ...
  envelope = EventEnvelope.create(
      "email.enviar",
      tenant_id=empresa_id,
      payload={"user_id": user.id, "plantilla": "bienvenida"},
      correlation_id=f"welcome-{user.id}",
  )
  EventOutboxService.registrar_y_publicar_on_commit(
      stream,
      envelope,
      dominio=DOMINIO_NOTIFICACIONES,  # o un string nuevo: "reportes"
      origen="usuarios",
      referencia_id=user.id,
  )
```

Si Redis falla al publicar, la fila queda en estado **publicación fallida** y se puede reintentar (como hace la API de contabilidad).

### 4. `EventConsumer` — leer y confirmar

Patrón con **consumer group** (varios workers sin duplicar trabajo):

```python
from ewoa.core.queue import EventConsumer

STREAM = "erp_events:notificaciones"
GROUP = "notificaciones_workers"
CONSUMER = "worker-1"

def manejar(envelope):
    if envelope.event_type != "email.enviar":
        return
    user_id = envelope.payload.get("user_id")
    # ... enviar email, leer más datos de BD con envelope.tenant_id ...

# Opción simple: un lote con ACK automático si el handler no falla
EventConsumer.process_batch(STREAM, GROUP, CONSUMER, manejar, count=10)

# Opción manual: leer y confirmar tú mismo
EventConsumer.ensure_group(STREAM, GROUP)
for msg in EventConsumer.read(STREAM, GROUP, CONSUMER, count=10, block_ms=5000):
    try:
        manejar(msg.envelope)
        EventConsumer.ack(STREAM, GROUP, msg.message_id)
    except Exception:
        pass  # sin ACK → Redis reintenta / queda en PEL
```

Comando de referencia en contabilidad:

```bash
python manage.py consume_eventos_contabilidad --once   # un lote
python manage.py consume_eventos_contabilidad --loop   # bucle continuo
```

---

## Convenciones de nombres

| Concepto | Ejemplo | Notas |
|----------|---------|-------|
| Stream base | `erp_events` | `REDIS_EVENTS_STREAM_DEFAULT` |
| Stream por dominio | `erp_events:contabilidad` | Sufijo libre (`:notificaciones`, `:sync`) |
| `event_type` | `contabilizar.documento` | Punto como separador; el consumidor filtra por esto |
| `dominio` (outbox) | `contabilidad`, `notificaciones` | Filtro en tabla `EventoCola` |
| `origen` (outbox) | `inventory`, `cxc`, `cxp` | Quién publicó |
| `correlation_id` | `inv-doc-123-cerrar` | Único por operación; evita duplicados |

---

## Ejemplo real: contabilización (ya implementado)

**Publicar** al cerrar una factura (`documento_interfaz_contabilidad_service.py`):

```python
envelope = EventEnvelope.create(
    "contabilizar.documento",
    tenant_id=empresa_id,
    payload={
        "origen": "inventory",
        "documento_id": documento.id,
        "momento": "cerrar",
    },
    correlation_id=f"inv-doc-{documento.id}-cerrar",
)
EventOutboxService.registrar_y_publicar_on_commit(
    stream_contabilidad(),  # → erp_events:contabilidad
    envelope,
    dominio=DOMINIO_CONTABILIDAD,
    origen="inventory",
    referencia_id=documento.id,
)
```

**Consumir** (worker → `ContabilizarDocumentoService.procesar_envelope`):

1. Lee `tenant_id` y `payload.origen` del envelope.
2. Abre BD de la empresa.
3. Carga el `Documento` / `ReciboCaja` / `EgresoPago` completo.
4. Motor de reglas → `DocumentoCt`.
5. Marca `estado_interfaz_contabilidad = 1`.

**Prerrequisitos de negocio** (no son parte de la cola; ver HU §7.2–7.3 y [reglas-forma-pago-contabilidad.md](./reglas-forma-pago-contabilidad.md)):

| Origen | Debe existir en BD tenant antes de consumir |
|--------|-----------------------------------------------|
| `inventory` | `modo_interfaz_contabilidad = 1`; `TipoComprobante` vinculado; `FormaPagoCuentaContable` + `TipoInventarioCuentaContable` (proceso) |
| `cxc` | `TipoComprobante` con `cxc_recibo_de_caja=True`; `CuentaBancariaCajaCuentaContable`; `FormaPagoCuentaContable` cartera |
| `cxp` | `TipoComprobante` con `cxp_comprobante_de_egreso=True`; misma tesorería; obligaciones pagadas cuadradas con caja |

Si falta parametrización, el evento se encola pero el consumidor responde con error de regla (`CTBEVT_xxx`) y el documento queda en **`estado_interfaz_contabilidad = 2` (`PENDIENTE_CONTABILIDAD`)**. Se notifica por WebSocket solo al **usuario del documento** (`documento.usuario` / `recibo.usuario` / `egreso.usuario`). Detalle: [notificaciones-websocket-usuario.md](./notificaciones-websocket-usuario.md). Tras corregir datos o cuentas, se puede reencolar desde ese estado.

---

## Multitenant y consumidor (importante)

1. **BD del tenant:** el consumidor debe resolver `tenant_id` → alias (`empresa_N`) y fijar contexto **antes** de leer `EventoCola` o modelos de negocio (`set_current_db_name`). Si no, el outbox y el documento pueden buscarse en `default`.

2. **Thread-local se limpia:** al terminar `procesar_envelope` se llama `clear_current_db_name()`. Si en el mismo proceso encadenas otra operación (script, reintento manual en lote), vuelve a fijar el alias del tenant.

3. **Mensajes nuevos vs pendientes (PEL):** `process_batch` / `XREADGROUP` con `>` solo lee mensajes **nuevos**. Los que quedaron sin ACK (worker caído, tenant inválido) permanecen en la PEL del grupo. El comando de contabilidad puede leer pendientes; en scripts de prueba conviene procesarlos explícitamente si hace falta.

4. **`correlation_id` único:** `(tenant_id, correlation_id)` es único en `EventoCola`. Reencolar el mismo documento sin limpiar el evento previo falla con violación de unicidad; si ya está `COMPLETADO`, no hace falta volver a publicar (idempotencia vía `DocumentoCt` origen).

---

## Estados de `EventoCola` (resumen)

| Valor | Nombre | Significado breve |
|-------|--------|-------------------|
| 0 | Pendiente publicar | Insertado; espera `on_commit` |
| 1 | Publicado | En Redis; listo para consumir |
| 2 | Publicación fallida | Redis caído; reintentar publicación (API F7) |
| 4 | Procesando | Consumidor en curso |
| 5 | Error | Regla de negocio o fallo; ver `ultimo_error` |
| 3 | Completado | Asiento generado (o idempotente) |

Consulta y reintento manual: `/api/contabilidad/eventos-cola/` (detalle en HU §7.4).

---

## Pruebas E2E en Docker (testing)

Scripts manuales (empresa 13 verificada):

```bash
# Inventario (doc FEP)
docker exec ewoa_testing_django python /app/scripts/prueba_puente_contabilidad_empresa.py

# CxC + CxP (ajusta parametrización mínima si falta)
docker exec ewoa_testing_django python /app/scripts/prueba_puente_contabilidad_cxc_cxp_empresa.py

# Worker
docker exec ewoa_testing_django python manage.py consume_eventos_contabilidad --once
```

Variables útiles: `EMPRESA_ID`, `DOCUMENTO_ID`, `RECIBO_ID`, `EGRESO_ID`.

Migrar **cada tenant** antes de probar:

```bash
docker exec ewoa_testing_django python manage.py migrate_empresa 13 --noinput
```

---

## ¿Cuándo usar qué?

| Situación | Usar |
|-----------|------|
| Script o tarea sin transacción Django | `EventPublisher.publish` |
| Dentro de `transaction.atomic()` sin historial | `EventPublisher.publish_on_commit` |
| Operación de negocio + auditoría + reintentos | `EventOutboxService.registrar_y_publicar_on_commit` |
| Proceso en background | `EventConsumer` + management command propio |

---

## Añadir otro módulo (cola genérica)

La infra en `ewoa/core/queue/` es **agnóstica del negocio**: no sabe si el mensaje es contabilidad, un email o una sincronización. Solo transporta `EventEnvelope` por Redis y opcionalmente persiste en `EventoCola`.

Cada módulo nuevo aporta **dos piezas** (pueden vivir en apps distintas):

| Pieza | Responsabilidad | Dónde suele ir |
|-------|-----------------|----------------|
| **Publicador** | Tras la operación de negocio (commit), crea envelope + outbox | `mi_app/services/…_evento_service.py` |
| **Consumidor** | Worker que lee un stream, filtra `event_type` y ejecuta la lógica | `mi_app/services/…_consumer_service.py` + `management/commands/consume_eventos_mi_modulo.py` |

Contabilidad es el **primer ejemplo completo** (publicadores en inventario/CxC/CxP; consumidor en `contabilidad/`). Copia el patrón, no acoples tu módulo al de contabilidad salvo que realmente compartáis el mismo `event_type` y stream.

### Enrutamiento: quién decide qué hacer

```
Stream Redis          →  Worker (management command)  →  event_type  →  lógica de negocio
erp_events:contabilidad    consume_eventos_contabilidad    contabilizar.documento    ContabilizarDocumentoService
erp_events:notificaciones  consume_eventos_notificaciones  email.enviar              EnviarEmailService
```

- **Redis** no enruta por tipo: solo guarda mensajes en el stream que indiques al publicar.
- **El worker** elige qué stream leer (settings o constante del módulo).
- **El handler** filtra por `envelope.event_type` y descarta o procesa.
- **`payload`** lleva datos mínimos; el consumidor **relee el agregado en BD** con `tenant_id`.

Si publicas en `erp_events:contabilidad` un `event_type` que ese worker no conoce, se **ignora y se hace ACK** (el mensaje desaparece de Redis sin tocar `EventoCola`). Usa **stream propio** o un consumidor que enrute todos los tipos de ese dominio.

### Pasos concretos (nuevo dominio, p. ej. `reportes`)

**1. Convenciones**

- Stream: `erp_events:reportes` (sufijo tras `default_stream_name()`).
- `event_type`: `reportes.generar` (punto como separador, string estable).
- `dominio` outbox: añadir constante en `core/queue/constants.py` si quieres filtrar en histórico.
- `correlation_id`: único por tenant y operación (`reporte-2026-06-ventas`).

**2. Publicador** (dentro del servicio que ya escribe en BD)

```python
from django.db import transaction
from ewoa.core.queue import EventEnvelope, EventOutboxService
from ewoa.core.queue.client import default_stream_name

STREAM_REPORTES = f"{default_stream_name()}:reportes"

def encolar_generacion_reporte(user, informe_id: int) -> None:
    empresa_id = user.empresa_id
    envelope = EventEnvelope.create(
        "reportes.generar",
        tenant_id=empresa_id,
        payload={"informe_id": informe_id},
        correlation_id=f"reporte-{informe_id}",
    )
    with transaction.atomic():
        # ... marcar informe EN_PROCESO, etc. ...
        EventOutboxService.registrar_y_publicar_on_commit(
            STREAM_REPORTES,
            envelope,
            dominio="reportes",
            origen="reportes",
            referencia_id=informe_id,
        )
```

**3. Consumidor**

```python
class ReportesEventConsumerService:
    @classmethod
    def handle_envelope(cls, envelope: EventEnvelope) -> None:
        if envelope.event_type != "reportes.generar":
            return  # ignorado; process_batch hará ACK
        db_alias = get_company_db_name(envelope.tenant_id)
        set_current_db_name(db_alias)
        try:
            # idempotencia, leer informe_id del payload, generar archivo, etc.
            ...
        finally:
            clear_current_db_name()

    @classmethod
    def process_batch(cls, count: int = 10) -> int:
        return EventConsumer.process_batch(
            STREAM_REPORTES,
            "reportes_workers",
            "worker-1",
            cls.handle_envelope,
            count=count,
        )
```

**4. Management command** — `python manage.py consume_eventos_reportes --loop` (igual que contabilidad).

**5. Settings opcionales** — `REDIS_EVENTS_STREAM_REPORTES`, grupo y batch (mismo patrón que `CONTABILIDAD_EVENTS_*`).

**6. Tests** — `test_event_queue` / `test_event_outbox` para la infra; tests del módulo con mock de Redis o integración; marker propio si creas suite larga.

**7. Multitenant** — en el consumidor: `get_company_db_name(tenant_id)` + `set_current_db_name` **antes** de ORM y outbox; `clear_current_db_name` en `finally`.

### Dos caminos habituales

| Objetivo | Qué hacer |
|----------|-----------|
| **Nuevo proceso en background** (emails, reportes, sync externa) | Stream + worker + `event_type` nuevos. Reutiliza solo `core/queue/`. |
| **Nuevo origen de contabilización** (p. ej. POS) | Mismo stream `erp_events:contabilidad` y `event_type` `contabilizar.documento`; añadir publicador en POS y rama `origen=pos` en `ContabilizarDocumentoService` (ver HU §7). |

### Errores e idempotencia (recomendado)

- **Regla de negocio** (dato mal parametrizado): capturar, marcar `EventoCola` en error si usas outbox, **no** relanzar → ACK (sin reintento infinito).
- **Fallo transitorio** (BD caída, tenant inválido): relanzar excepción → **sin ACK** → Redis reintenta vía PEL.
- **Mismo `correlation_id` dos veces**: unicidad en BD; el handler debe comprobar si el efecto ya se aplicó antes de repetir.

---

## Checklist para un módulo nuevo

1. Definir `event_type`, stream (`erp_events:mi_dominio`) y `dominio` outbox.
2. Publicador con `EventOutboxService.registrar_y_publicar_on_commit` si hay escritura en BD en la misma operación.
3. Consumidor propio: filtrar `event_type`, resolver tenant, releer agregado en BD.
4. Management command `--once` / `--loop` para el worker.
5. Handler **idempotente** (`correlation_id` + comprobación en BD).
6. Tests: infra en `core/tests/`; lógica del módulo con mock o Redis real.
7. No mezclar dominios en un stream sin un consumidor que enrute todos sus `event_type`.

---

## Tests de referencia

```bash
pytest ewoa/core/tests/test_event_queue.py -q      # publisher / consumer
pytest ewoa/core/tests/test_event_outbox.py -q     # outbox
```

---

*Última actualización: 2026-06-24 — guía módulo nuevo, prerrequisitos tenant, PEL, estados outbox y scripts E2E.*
