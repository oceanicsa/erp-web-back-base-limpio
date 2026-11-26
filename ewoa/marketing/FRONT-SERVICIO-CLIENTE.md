# Front: módulo Servicio al Cliente (campañas y cupones)

Guía para **erp-web-front** (tenant) y **erp-web-admin-front** (SaaS). El back ya está listo: no inventar endpoints, campos ni canales.

**Fuera de alcance (fase 1):** SMS, Push, geofencing/GPS, check-in por ubicación. Canal único: **correo AWS SES**.

---

## 1. erp-web-front (ERP tenant)

Base: `/api/marketing/` (sesión tenant, igual que el resto del ERP).

Listados: patrón `ListadoDeRecursos` + `GenericService`. Paginación DRF (`page`, `page_size`, `count`, `results`). `search` y `ordering` donde se indica.

### 1.1 Menú y rutas

Nuevo grupo **Servicio al Cliente**. Sugerencia de rutas Vue:

| Vista | Ruta sugerida | Nombre de ruta |
|---|---|---|
| Configuración | `/servicio-cliente/configuracion` | `ConfiguracionMarketing` |
| Campañas | `/servicio-cliente/campanas` | `CampanasMarketing` |
| Cupones por visitas | `/servicio-cliente/cupones-visitas` | `CuponesPorVisitas` |
| Plantillas | `/servicio-cliente/plantillas` | `PlantillasMensaje` |
| Cupones emitidos | `/servicio-cliente/cupones` | `Cupones` |
| Reportes | `/servicio-cliente/reportes` | `ReportesMarketing` |

Permisos en `menuConfig` (`permissionCodenames`):

| Pantalla | Permiso mínimo |
|---|---|
| Configuración | `view_configuracionmarketing` |
| Plantillas | `view_plantillamensajemarketing` |
| Campañas | `view_reglacampania` |
| Cupones por visitas | `view_programacuponvisita` |
| Cupones emitidos | `view_cupon` |
| Reportes / historial envíos | `view_enviomarketing` |
| Ejecutar campañas | `marketing_enviar` |
| Exportar (si se añade Excel/PDF) | `marketing_export` |

App Django: `marketing`. Codename completo: `marketing.view_cupon`, etc.

### 1.2 Enumeraciones

**Tipo de campaña (`tipo` / `tipo_campania`):**

- `CUMPLEANOS` — cumpleaños (automático, cron diario)
- `INACTIVIDAD` — «Te extrañamos» (manual)
- `FECHA_ESPECIAL` — envío manual a segmento/lista
- `VISITAS` — plantillas para programas de cupones por visitas

**Tipo de descuento:** `PORCENTAJE` | `VALOR`

**Estado cupón:** `EMITIDO` | `REDIMIDO` | `VENCIDO` | `ANULADO`

**Origen visita:** `DOCUMENTO` | `MANUAL`

### 1.3 Configuración (singleton)

`GET /api/marketing/configuracion/`  
`PATCH /api/marketing/configuracion/` (también `PUT`; ambos son parciales)

```json
{
  "id": 1,
  "remitente_email": "ventas@tienda.com",
  "remitente_nombre": "Mi Tienda",
  "created_at": "...",
  "updated_at": "..."
}
```

- Solo **remitente** editable por tenant.
- Texto legal de baja: env `MARKETING_TEXTO_LEGAL_BAJA` (admin/sistema).
- Hora cron Cumpleaños: env `MARKETING_HORA_ENVIO_DEFAULT` (default 0).
- Tope diario: solo plan/admin SaaS.

**Banner de cupo** en esta pantalla: `GET /api/marketing/cupo/`

```json
{
  "activo": true,
  "limite": 100,
  "consumo": 12,
  "consumo_dia": 3,
  "tope_diario": 20,
  "disponibles": 88,
  "puede_enviar": true,
  "funcionalidades": {
    "fecha_especial": true,
    "te_extranamos": true,
    "cupones_visitas": false
  },
  "fuente": "admin_db",
  "error": ""
}
```

Si `puede_enviar` es `false` o `activo` es `false`, mostrar aviso (plan, cupo agotado o admin inalcanzable). `error` trae el detalle cuando no se pudo leer el admin.

Permisos: ver `view_configuracionmarketing` / `view_enviomarketing`; guardar `change_configuracionmarketing`.

### 1.4 Plantillas

CRUD: `/api/marketing/plantillas/`

Filtros: `tipo_campania`, `activa`. Search: `nombre`, `codigo`, `asunto`.

Campos: `codigo` (slug único), `nombre`, `tipo_campania`, `asunto`, `cuerpo`, `activa`.  
Lectura extra: `variables_disponibles` → `["cliente","empresa","visitas","dias_inactividad"]`.

Variables en asunto/cuerpo: `{{cliente}}`, `{{empresa}}`, `{{visitas}}`, `{{dias_inactividad}}`. El descuento del cupón POS se configura en la campaña, no en la plantilla.

**Vista previa (no envía correo):**

`POST /api/marketing/plantillas/{id}/preview/`

```json
{
  "cliente": "Ana",
  "empresa": "Mi Tienda",
  "visitas": "5",
  "dias_inactividad": "45"
}
```

Todos opcionales. Respuesta: `{ "asunto", "html", "texto" }`. Mostrar `html` en un iframe/modal.

Autocomplete: `GET /api/marketing/plantillas/search_display_name/?search=`

### 1.5 Reglas de campaña

CRUD: `/api/marketing/reglas/`

Filtros: `tipo`, `activa`. Search: `nombre`.

Campos de escritura:

| Campo | Notas |
|---|---|
| `nombre` | único |
| `tipo` | ver enum |
| `plantilla` | id; **debe ser del mismo `tipo_campania`** |
| `activa` | bool |
| `tipo_descuento` | `PORCENTAJE` / `VALOR` |
| `valor_descuento` | decimal ≥ 0 |
| `vigencia_cupon_dias` | default 7, mínimo 1 |
| `dias_inactividad` | **obligatorio si tipo = INACTIVIDAD** |
| `visitas_requeridas` | **obligatorio si tipo = VISITAS** |
| `frecuencia_maxima_dias` | default 30 |
| `limite_redenciones_cliente` | `null` = sin límite |

En el formulario: mostrar solo los campos del tipo elegido. Lectura extra: `plantilla_nombre`, `tipo_display`.

**Probar ahora (una regla):**

`POST /api/marketing/reglas/{id}/ejecutar-ahora/`  
Permiso: `marketing_enviar`.  
Respuesta: resumen del motor (ver §1.10).

### 1.6 Cupones (solo lectura + acciones)

List/detail: `/api/marketing/cupones/`  
**No hay POST de alta:** los emite el motor.

Filtros: `estado`, `tercero`, `regla`. Search: código, nombre e identificación del cliente.

**Validar (no consume):** `POST /api/marketing/cupones/validar/`

```json
{ "codigo": "ab12cd34", "tercero": 42 }
```

`tercero` opcional. El back pasa el código a mayúsculas. 200 + cupón; 404 si no existe; 400 si no es válido (ya redimido, vencido, de otro cliente, etc.).

**Redimir:** `POST /api/marketing/cupones/redimir/`

```json
{ "codigo": "AB12CD34", "tercero": 42, "documento": 1001 }
```

`documento` y `tercero` opcionales. Una sola redención. Permiso: `change_cupon`.

Errores de negocio (validar/redimir/visitas) vienen así:

```json
{
  "message": "El cupón ya fue redimido",
  "errors": [
    {
      "code": "MKT_004",
      "message": "El cupón ya fue redimido",
      "solution": "Solicite un cupón vigente al cliente",
      "field": "codigo"
    }
  ]
}
```

Códigos: `MKT_003` no hallado (404), `MKT_004` no válido (400), `MKT_005` límite de redenciones, `MKT_008` visita duplicada.

### 1.7 Visitas

List: `/api/marketing/visitas/`  
Filtros: `tercero`, `origen`. Search: cliente.

Alta **manual:** `POST /api/marketing/visitas/`

```json
{ "tercero": 42, "documento": null }
```

`documento` opcional; si ya hay visita de esa factura → 400 `MKT_008`.

Las visitas por factura de venta/POS las crea el back al cerrar el documento. El front **no** debe registrarlas al facturar.

**Disponibles (no canjeadas):** `GET /api/marketing/visitas/disponibles/?tercero=42`

```json
{ "tercero": 42, "visitas_disponibles": 3 }
```

### 1.8 Envíos (historial)

Solo lectura: `/api/marketing/envios/`  
Filtros: `regla`, `tercero`, `exito`. Search: `email`, `asunto`.

### 1.9 Bajas (opt-out)

CRUD autenticado: `/api/marketing/bajas/` (email, tercero opcional, motivo).

**Público, sin login** (enlace del pie del correo):

`GET /api/marketing/public/baja/?email=cliente@correo.com&empresa={id_empresa}`  
También `POST` con `{ "email": "..." }` y `empresa` en query (o en el JSON).

Idempotente. No hay token: el identificador es el correo. `empresa` (id o NIT) enlaza la BD del tenant.

### 1.10 Campañas fijas / programas de visitas

`GET /api/marketing/campanas/` — tres campañas (Cumpleaños, Te extrañamos, Fecha especial).

`PATCH /api/marketing/campanas/{tipo}/` — actualizar plantilla, descuento (`tipo_descuento`, `valor_descuento`) y parámetros por tipo.

`POST /api/marketing/campanas/{tipo}/ejecutar/` — solo `INACTIVIDAD` y `FECHA_ESPECIAL` (manual).

`GET/POST/PATCH /api/marketing/programas-cupon/` — CRUD programas de fidelización.

`GET /api/marketing/programas-cupon/{id}/participantes/` — progreso por cliente.

`POST /api/marketing/programas-cupon/{id}/registrar-visita/` — `{ "tercero": id }` (programas manuales).

### 1.11 Ejecutar campañas manuales / reportes

`POST /api/marketing/ejecutar/` — solo Te extrañamos + Fecha especial (permiso `marketing_enviar`).

`GET /api/marketing/reportes/resumen/` — métricas del **mes calendario**:

```json
{
  "periodo_inicio": "2026-08-01",
  "periodo_fin": "2026-08-18",
  "envios_total": 10,
  "envios_exitosos": 8,
  "envios_fallidos": 2,
  "cupones_emitidos": 8,
  "cupones_redimidos": 2,
  "cupones_vencidos": 1,
  "cupones_anulados": 0,
  "cupones_vigentes": 5,
  "tasa_redencion": 25.0
}
```

`tasa_redencion` = redimidos / emitidos del mes, en %. Tarjetas + tabla de envíos (`/envios/`).

### 1.11 Terceros (imprescindible para campañas)

El detalle/alta de tercero ya expone (camelCase, igual que el resto del formulario):

- `fechaNacimiento` (`YYYY-MM-DD` o `null`)
- `fechaAniversario` (`YYYY-MM-DD` o `null`)

En cada fila de `correos` solo se usa la dirección de correo (sin campo de consentimiento).

Las campañas omiten clientes dados de baja en `/servicio-cliente/bajas` o vía enlace del pie del correo.

### 1.12 POS / factura: aplicar cupón

Botón opcional **Aplicar cupón**:

1. `POST /api/marketing/cupones/validar/` con código + `tercero` del documento.
2. Si 200, mostrar descuento (`tipo_descuento` + `valor_descuento`) y vigencia.
3. Tras confirmar la venta: `POST /api/marketing/cupones/redimir/` con `codigo`, `tercero` y `documento` (id de la factura).

No redimir si la validación falló. El back no aplica el descuento a ítems: eso es UI/lógica de documento; el módulo solo marca el cupón como redimido.

### 1.13 Servicios TS sugeridos

Extender `GenericService` con resource:

- `marketing/configuracion` + `marketing/cupo` (no son ViewSet de lista)
- `marketing/plantillas` (+ `preview`)
- `marketing/reglas` (+ `ejecutar-ahora`)
- `marketing/cupones` (+ `validar`, `redimir`)
- `marketing/visitas` (+ `disponibles`)
- `marketing/envios`
- `marketing/reportes/resumen`
- `marketing/ejecutar`

Tipos en `src/types/marketing.ts` alineados a los JSON de arriba (snake_case en marketing; camelCase solo en tercero).

---

## 2. erp-web-admin-front (SaaS)

Los límites viven en admin. El ERP consulta admin y, si no hay cupo, **bloquea envíos**.

### 2.1 Plan de suscripción

CRUD: `/api/plan_suscripcion_limite_marketing/`  
Filtro: `?plan=<id>`. Relación 1:1 con el plan.

```json
{
  "id": 1,
  "plan": 3,
  "plan_titulo": "Pro",
  "marketing_activo": true,
  "correos_incluidos_mes": 500,
  "tope_diario_correos": 40,
  "fecha_especial_activo": true,
  "te_extranamos_activo": true,
  "cupones_visitas_activo": true
}
```

- `null` en `correos_incluidos_mes` / `tope_diario_correos` = sin tope.
- Sección **Servicio al Cliente / Marketing** en `PlanForm.vue` (mismo patrón que módulos: GET por plan al cargar; POST si no existe, PATCH si ya hay fila).

### 2.2 Override por empresa

Clonar el modal de WhatsApp.

`GET /api/suscriptor_empresa/{id}/marketing-estado/`  
`PATCH /api/suscriptor_empresa/{id}/marketing-estado/`

PATCH:

```json
{
  "marketing_activo": true,
  "marketing_limite_envios_mensual": 200
}
```

`null` en cualquiera = **heredar del plan**.

Respuesta GET/PATCH (consumo leído en la BD tenant):

```json
{
  "empresa_id": 12,
  "marketing_activo": true,
  "marketing_limite_envios_mensual": 200,
  "tope_diario_correos": 40,
  "consumo_periodo": 15,
  "consumo_dia": 2,
  "consumo_periodo_inicio": "2026-08-01",
  "disponibles": 185,
  "puede_enviar": true,
  "bloqueado_por_limite": false,
  "bloqueado_por_tope_diario": false,
  "bloqueado": false,
  "funcionalidades": {
    "fecha_especial": true,
    "te_extranamos": true,
    "cupones_visitas": true
  },
  "consumo_fuente": "tenant_db",
  "consumo_error": ""
}
```

Abrir el modal desde el menú de acciones de `EmpresaSuscriptorList.vue`. En el modal: barra de uso del mes (`consumo_periodo` / límite) y aviso si `consumo_error` no está vacío.

El endpoint interno `/api/internal/empresas/{id}/marketing-cupo/` es **solo para erp-web-back** (token de servicio). El admin-front usa `marketing-estado`.

---

## 3. Qué no hacer

- No enviar SMS/Push ni pedir GPS.
- No crear cupones a mano por API (no existe alta).
- No registrar visita al guardar una FV: el back lo hace al cerrar edición.
- No enviar campañas si el cupo dice `puede_enviar: false` (salvo envíos excedentes cuando el plan lo permite).
- No usar `reglas/{id}/ejecutar/` (la acción es `ejecutar-ahora`).

---

## 4. Checklist de pantallas

**Tenant**

- [ ] Menú Servicio al Cliente + rutas + permisos
- [ ] Configuración + banner de cupo
- [ ] Plantillas CRUD + chips `{{variable}}` + preview
- [ ] Reglas CRUD con campos según tipo + «Ejecutar ahora»
- [ ] Cupones listado/filtros + validar/redimir
- [ ] Visitas listado + registro manual
- [ ] Reportes (tarjetas del resumen + tabla de envíos)
- [ ] Tercero: fechas de nacimiento y aniversario en el formulario
- [ ] POS/factura: aplicar cupón (validar → redimir)

**Admin**

- [ ] Bloque Marketing en el formulario de plan
- [ ] Modal cupo marketing por empresa (clon WhatsApp)
- [ ] Indicador de consumo del mes en el modal (y en listado si se desea, sin N+1 extra)
