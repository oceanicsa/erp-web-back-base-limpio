# Módulo Agenda / Citas — Contrato API (backend tenant)

Documento para **erp-web-front**. Solo back en `erp-web-back` (`ewoa.agenda`).

**Rama:** `feature/agendamiento-citas`  
**Zona horaria:** fija `America/Bogota` (sin selector por usuario).  
**Código público cita:** `CITA-{secuencial}` por tenant (único).

**Estado back (tenant):** API autenticada y pública, sedes/servicios/config, transiciones
de cita, cron recordatorios (flag admin), tercero al crear (mismo formulario que tienda
virtual). **Pendiente:** envío WhatsApp real al micro (hoy stub + timestamps).

---

## Decisiones cerradas (negocio + técnica)

| Tema | Decisión |
|------|----------|
| Confirmación al agendar | Tras reservar hay `tercero_id` (checkout tienda virtual). WA: stub marca `confirmacion_enviada_at` si hay teléfono WA; envío al micro **pendiente**. |
| Cliente al reservar | Mismo **datos de checkout** que tienda virtual; `resolve_or_create` (`FacturacionQrTerceroService`). Interna: buscar por doc; link: enviar formulario completo. |
| Recordatorio 1 h antes | **Cron** en servidor (patrón `scripts/cron-*.sh` + `manage.py`). Empresas habilitadas vía flag en **admin** (`Suscriptor` / empresa; mismo estilo que correos FC). |
| Sede | Entidad **Agenda sede** propia; cada sede enlaza **una o más `Bodega`** para horario y operación. |
| Profesional | **`Vendedores`** (`ewoa.common.models.Vendedores`). Solo aplica si config `pedir_profesional=true`. |
| Cobro POS | **Opción B:** API devuelve **payload** (tercero, tipo documento, ítems, metadata cita); el front crea/abre POS como hoy. Tras pagar, front llama `marcar-pagada` con `documento_id`. |
| Link reservas | **Un token por empresa** (tenant). El cliente elige sede solo si hay >1 sede activa. |
| Antelación mínima | **Configurable** en Config › Agenda; default **2 horas** para reservar, reprogramar y cancelar (mismo valor por defecto; campos separados en config). |
| Concurrencia | Reserva con **bloqueo transaccional**; si pierde carrera, error API + **WS al usuario** que intentó. **WS a empresa** cuando se agenda/cambia/cancela. |
| Estados finales inmutables | `PAGADA`, `ATENDIDA`, `CANCELADA`, `NO_ASISTIO` (RA-11). |

---

## Arquitectura back

- App Django: `ewoa.agenda`
- Rutas autenticadas: bajo `/api/agenda/...` (registro en `config/api_router.py`)
- Rutas públicas: `/api/public/agenda/{token}/...` + middleware tenant (patrón `pos_qr`)
- WebSocket: grupo `empresa_{empresa_id}` vía `enviar_notificacion_empresa` /
  `enviar_notificacion_usuario` (`evento`: `cita_creada`, `cita_actualizada`,
  `cita_cancelada`, `slot_ocupado_conflicto`)
- Secuencia código: tabla/campo con `select_for_update` al crear cita

---

## Modelos (resumen para front)

### `AgendaConfig` (1 por tenant)

- `facturar_desde_agenda: bool`
- `tipo_documento_id: int | null` (obligatorio si facturar)
- `pedir_profesional: bool`
- `cupos_simultaneos: int` (si `pedir_profesional=false`, por sede)
- `antelacion_reserva_horas: int` (default 2)
- `antelacion_cancelar_horas: int` (default 2)
- `antelacion_reprogramar_horas: int` (default 2)
- `token_reserva_publico: str` (UUID, estable por empresa)
- `nombre_negocio_link: str` (opcional, UI link)

### `AgendaSede`

- `nombre`, `direccion`, `activa`
- M2M o FK múltiple a `Bodega` (ids)

### `AgendaHorarioSede` (por sede)

- Por día semana (`0=lun` … `6=dom`): `hora_apertura`, `hora_cierre`, `cerrado: bool`
- `descanso_inicio`, `descanso_fin` (nullable; ej. 12:00–13:00)

### `AgendaServicioConfig` (por producto servicio)

- `producto_id` → `inventory.Producto`
- `duracion_minutos: int`
- `agendable: bool`
- Precio **solo lectura** en API (viene del producto)

### `AgendaVendedorSede` (si pide profesional)

- `vendedor_id`, `sede_id`, `activo`

### `Cita`

- `codigo` (`CITA-123`)
- `sede_id`, `vendedor_id` (nullable si no pide profesional)
- `producto_id` (servicio principal)
- `tercero_id` (asignado al **crear** cita vía checkout cliente)
- Copia en cita: `documento_identidad`, `celular`, `nota` (denormalizado para listados)
- `inicio` (datetime aware Bogotá), `fin` (calculado)
- `estado`: `RESERVADA` | `EN_ATENCION` | `PAGADA` | `ATENDIDA` | `NO_ASISTIO` | `CANCELADA`
- `documento_id` (nullable, si pagada con factura)
- `origen`: `AGENDA` | `LINK`
- `confirmacion_enviada_at`, `recordatorio_enviado_at`
- token gestión cliente: `gestion_token` (hash, para cancelar/reprogramar desde link)

### `CitaLineaExtra` (opcional v1)

Ítems adicionales en atención antes de cobrar (productos/servicios); si v1 solo POS, puede omitirse y todo va por payload POS.

---

## Estados y transiciones

```
RESERVADA → EN_ATENCION → PAGADA   (facturar_desde_agenda=true)
RESERVADA → EN_ATENCION → ATENDIDA (facturar_desde_agenda=false)
RESERVADA → CANCELADA
RESERVADA → NO_ASISTIO (solo después de inicio)
RESERVADA → RESERVADA (reprogramar; revalida disponibilidad; reenvía confirmación WA)
```

---

## Errores API

Formato estándar ERP (`message`, `solution`, `code` opcional). Códigos propuestos:

| Código | HTTP | Cuándo |
|--------|------|--------|
| `AGD_001` | 409 | Slot no disponible (otra cita o cupo) |
| `AGD_002` | 400 | Servicio no agendable o sin duración |
| `AGD_003` | 400 | Fuera de horario o cruza descanso |
| `AGD_004` | 400 | Antelación mínima no cumplida |
| `AGD_005` | 400 | Cita terminal no editable |
| `AGD_006` | 400 | Profesional obligatorio |
| `AGD_014` | 400 | Profesional no asignado a la sede |
| `AGD_015` | 404 | Cita no encontrada (detalle, nota, POS, estados) |
| `AGD_007` | 404 | Token público inválido |
| `AGD_008` | 409 | Conflicto concurrencia (retry otra hora) |
| `AGD_009` | 400 | Facturación desde agenda inactiva (payload POS) |
| `AGD_010` | 400 | `acepta_datos` requerido (link público) |
| `AGD_011` | 400 | No asistió antes de hora de inicio |
| `AGD_012` | 403 | Token de gestión inválido (cancelar/reprogramar link) |
| `FQR_002` | 400 | Validación formulario cliente (reutilizado de tienda virtual) |

`Accept-Language` es/en vía `gettext` en back (códigos `AGD_*`).

---

## API autenticada (usuarios ERP)

Base: `/api/agenda/`  
Auth: sesión/token ERP habitual. **No hay permiso de plan/módulo:** cualquier usuario autenticado del tenant (`IsAuthenticated`). El módulo se usa cuando la empresa lo activa en operación (config + link); el cron de recordatorios depende del flag **por empresa** en admin (ver abajo).

### Configuración

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/config/` | Lee `AgendaConfig` + resumen sedes |
| `PUT` | `/config/` | Guarda switches, tipo documento, cupos, antelaciones, vendedores por sede |
| `GET` | `/config/link-reservas/` | `{ url_publica, token, copiar_texto }` |
| `POST` | `/config/regenerar-token/` | Rota token (invalida links viejos) |

### Sedes y horarios

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/sedes/` | Lista sedes activas + bodegas ligadas |
| `POST` | `/sedes/` | Crea sede |
| `PUT` | `/sedes/{id}/` | Actualiza |
| `GET` | `/sedes/{id}/horario/` | Horario semanal + descanso |
| `PUT` | `/sedes/{id}/horario/` | Reemplaza horario |

### Servicios agendables

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/servicios/` | Productos servicio ERP + overlay duración/agendable |
| `PUT` | `/servicios/` | Batch update `{ items: [{ producto_id, duracion_minutos, agendable }] }` |

### Disponibilidad

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/disponibilidad/fechas/` | Query: `bodega_id`, `producto_id`, `fecha_desde`, `fecha_hasta`, `vendedor_id?` → `{ fechas: [YYYY-MM-DD] }` (solo días con al menos un slot disponible) |
| `GET` | `/disponibilidad/slots/` | Query: `sede_id`, `fecha` (YYYY-MM-DD), `producto_id`, `vendedor_id?`, `excluir_cita_id?` → lista slots `{ inicio, fin, disponible }` (paso = duración del servicio en minutos) |

Reglas RA-02/RA-03 en servicio único `AgendaDisponibilidadService`.

### Cliente (checkout, igual tienda virtual)

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/checkout-opciones/` | Query `buscar_ciudad?` → `tipos_identificacion`, `ciudades`, `campos_opcionales` (desde `FacturacionQrConfig`) |
| `GET` | `/clientes/por-documento/` | Query `documento` → `{ tercero_id, nombre, correo, visitas, inasistencias }` (RA-05; buscar antes de crear en agenda interna) |

Campos obligatorios en `POST /citas/`: `tipo_identificacion_id`, `documento_identidad`,
`nombre` (o `primer_nombre`), `correo`, `celular`, `ciudad_id`, más sede/servicio/slot.
Opcionales según config: `direccion`, `telefono_fijo`, `fecha_nacimiento`,
`observacion_pedido`, `apellido`, `nota`.

### Citas

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/citas/` | Filtros: `fecha_desde`, `fecha_hasta`, `sede_id`, `vendedor_id`, `estado` |
| `GET` | `/citas/resumen-dia/` | KPIs mock UI: total citas, espacios libres aprox, estimado cobro |
| `POST` | `/citas/` | Crear (agenda interna). Body abajo. |
| `GET` | `/citas/{id}/` | Detalle + historial cliente (visitas, inasistencias) |
| `PATCH` | `/citas/{id}/` | Reprogramar nota (si permitido) |
| `POST` | `/citas/{id}/reprogramar/` | Nuevo `inicio` (+ `vendedor_id`); RA-13 |
| `POST` | `/citas/{id}/llego/` | → `EN_ATENCION` |
| `POST` | `/citas/{id}/no-asistio/` | → `NO_ASISTIO` (validar después de inicio) |
| `POST` | `/citas/{id}/cancelar/` | → `CANCELADA` |
| `GET` | `/citas/{id}/payload-pos/` | **Payload POS** (opción B) |
| `POST` | `/citas/{id}/marcar-atendida/` | Sin facturación |
| `POST` | `/citas/{id}/marcar-pagada/` | Body: `{ documento_id }` |

#### `POST /citas/` (interno)

```json
{
  "tipo_identificacion_id": 1,
  "documento_identidad": "1093775410",
  "nombre": "María",
  "apellido": "López",
  "correo": "maria@example.com",
  "celular": "3112223344",
  "ciudad_id": 42,
  "producto_id": 123,
  "sede_id": 1,
  "vendedor_id": 5,
  "inicio": "2026-11-07T14:30:00-05:00",
  "nota": "opcional"
}
```

Respuesta `201`: objeto cita + `cliente_encontrado: { tercero_id, nombre, correo, visitas, inasistencias }` (`tercero_id` siempre que el checkout haya resuelto/ creado tercero).

Concurrencia: si falla `AGD_008`, el front muestra el mensaje; el usuario autenticado puede recibir WS `evento: slot_ocupado_conflicto`.

---

## API pública (link reservas)

Base: `/api/public/agenda/{token}/`  
Sin login. Tenant por token (middleware).

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/` | Meta negocio, flags `multisede`, `pedir_profesional` |
| `GET` | `/checkout-opciones/` | Igual que interno (`buscar_ciudad?`) |
| `GET` | `/sedes/` | Sedes activas (UI si multisede) |
| `GET` | `/servicios/` | Agendables con precio/duración |
| `GET` | `/vendedores/` | Query `sede_id` si `pedir_profesional` |
| `GET` | `/disponibilidad/slots/` | Igual query que interno |
| `POST` | `/citas/` | Mismo body cliente + cita que interno + `acepta_datos: true` |
| `GET` | `/citas/{codigo}/` | Resumen; query `gestion_token` obligatorio |
| `POST` | `/citas/{codigo}/cancelar/` | Body `gestion_token` + antelación |
| `POST` | `/citas/{codigo}/reprogramar/` | Body `gestion_token`, `inicio`, `vendedor_id?` |

Respuesta `POST /citas/` pública: `{ cita, gestion_token }` (guardar token para gestión).

---

## Payload POS — `GET /citas/{id}/payload-pos/`

Solo si `EN_ATENCION` o `RESERVADA` (según regla UI) y `facturar_desde_agenda=true`.

```json
{
  "cita_id": 99,
  "codigo": "CITA-4821",
  "tipo_documento_id": 42,
  "bodega_id": 3,
  "tercero": {
    "id": 123,
    "documento_identidad": "...",
    "celular": "...",
    "nombre_pendiente": false
  },
  "items": [
    {
      "producto_id": 123,
      "descripcion": "Corte dama",
      "cantidad": 1,
      "precio_unitario": "45000.00",
      "origen": "cita"
    }
  ],
  "metadata": {
    "texto_cabecera": "Desde la cita de las 9:00 — Mateo Ríos"
  }
}
```

El front abre POS, crea documento, al pagar llama `marcar-pagada`.

---

## Confirmación y recordatorio por correo

1. Al crear o reprogramar cita: `AgendaCorreoNotificacionService.enviar_confirmacion_si_aplica` (SES transaccional) si el tercero tiene email.
2. Sin correo: no error; `confirmacion_enviada_at` queda `null`.
3. Recordatorio (cron): `scripts/cron-recordatorios-agenda.sh` → `enviar_recordatorios_agenda`; empresas con `agenda_recordatorios_cron_activo`; ventana `[now+55m, now+65m]`; marca `recordatorio_enviado_at`.

WhatsApp al cliente queda fuera de alcance; el stub `AgendaWhatsappConfirmacionService` ya no usa el cron.

---

## WebSocket

Grupo: `empresa_{empresa_id}` (existente).  
Usuario perdedor carrera: `usuario_{user_id}`.

### Eventos (payload en `NOTIFICACION` existente)

```json
{
  "type": "NOTIFICACION",
  "evento": "cita_creada | cita_actualizada | cita_cancelada | agenda_actualizada",
  "cita_id": 99,
  "sede_id": 1,
  "inicio": "2026-11-07T14:30:00-05:00",
  "fin": "2026-11-07T15:30:00-05:00",
  "vendedor_id": 5,
  "estado": "RESERVADA"
}
```

Conflicto reserva (solo usuario que falló):

```json
{
  "type": "NOTIFICACION",
  "evento": "slot_ocupado_conflicto",
  "sede_id": 1,
  "inicio": "2026-11-07T14:30:00-05:00",
  "mensaje": "Ese horario acaba de ser reservado. Elige otro."
}
```

Toast opcional vía `NOTIFICACION` existente: “Nueva cita agendada — {codigo}”.

Front: al recibir eventos, refrescar slots del día/sede o invalidar caché local.

---

## Concurrencia (obligatorio en tests)

Al `POST` citas (interno o público):

1. `transaction.atomic`
2. Bloqueo lógico por `(sede_id, vendedor_id|NONE, franja)` — implementación con `select_for_update` sobre filas de cita solapadas o tabla `AgendaSlotLock`
3. Segundo commit simultáneo → `AGD_008` + WS conflicto al `user_id` del request autenticado (público: sin WS usuario)

Tests pytest:

- Dos creates mismo slot → uno 201, uno 409
- Reprogramar dos citas al mismo slot → uno gana
- WS: `ChannelsLiveServerTestCase` o mock `channel_layer` (ver `test_websocket_notifications.py`)

---

## Admin (erp-web-admin-back) — fuera de este repo pero requerido

Campo en `Suscriptor` o `SuscriptorEmpresa`:

- `agenda_recordatorios_cron_activo: bool` (default false)

Script: `scripts/cron-recordatorios-agenda.sh` → `manage.py enviar_recordatorios_agenda`.

El command recorre empresas activas del catálogo con `agenda_recordatorios_cron_activo=True` (mismo patrón que correo FC / integraciones programadas).

**Activación automática (tenant):** al crear la primera sede de agenda (`POST /agenda/bodegas/`) o la primera cita, el ERP marca `agenda_recordatorios_cron_activo=true` en catálogo y espeja al tenant (mismo patrón que `correo_fc_buzon_activo`).

**Activación manual (admin):** `PATCH /api/suscriptor_empresa/{id}/agenda-recordatorios-cron/` si hace falta forzar o desactivar. Tenants que ya usaban agenda antes de este cambio: una vez `python manage.py sync_agenda_recordatorios_catalog` o crear una cita nueva.

**Una línea de crontab por stack** (`COMPOSE_FILE` + `COMPOSE_PROJECT`), por ejemplo:

```cron
*/10 * * * * COMPOSE_FILE=operaciones.yml COMPOSE_PROJECT=ewoa_operaciones /home/ubuntu/apps/erp-web-back/scripts/cron-recordatorios-agenda.sh >> /home/ubuntu/logs/recordatorios-agenda.log 2>&1

*/10 * * * * COMPOSE_FILE=testing.yml COMPOSE_PROJECT=ewoa_testing /home/ubuntu/apps/erp-web-back/scripts/cron-recordatorios-agenda.sh >> /var/log/recordatorios-agenda.log 2>&1
```

Ventana de envío en servicio: inicio de la cita entre ~55 y 65 minutos desde ahora (zona `America/Bogota`).

---

## Checklist tests (`ewoa/agenda/tests`)

- [x] Slots respetan horario, descanso, duración servicio (`test_disponibilidad`)
- [ ] Cupos simultáneos sin profesional
- [x] Profesional obligatorio si flag (`test_agenda_profesional_requerido_en`)
- [ ] Antelación 2h default y custom config
- [x] Estados terminales no editables (`test_estados_cita`)
- [x] No asistió solo post-inicio (`test_estados_cita`)
- [x] Código secuencial único (`test_codigo_secuencial`)
- [x] Concurrencia doble POST (`test_cita_concurrencia`)
- [x] Errores i18n incl. token / acepta_datos (`test_agenda_i18n`)
- [x] Tercero resolve/create al reservar (`test_tercero_checkout`)
- [ ] Payload POS condicionado a config (HTTP)
- [ ] WA confirmación con micro mockeado

---

Última revisión doc alineada con rutas en `ewoa/agenda/urls.py` y `urls_public.py`.
