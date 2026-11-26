# API nómina electrónica DIAN (NEL) — referencia para front

Documento de **contrato HTTP**: qué hace cada endpoint, qué lee/escribe en back y qué
significan los campos de respuesta. No describe pantallas ni flujos de implementación UI.

**Base:** `{VITE_API_BASE_URL}/api/nomina/envio-electronico/`  
**Auth:** sesión tenant (`IsAuthenticated`), cookies como resto del ERP.  
**Permiso:** `nomina.liquidar` + plan con módulo nómina. Sin permiso → **403**.

**Idioma:** cabecera **`Accept-Language`** (`en`, `en-US`, …). Los campos
`message` y `solution` de errores (`NEL_*`, `NOM_003` en 404) responden en inglés
si el locale activo es `en`; por defecto español. El front no traduce códigos por
catálogo propio.

**Transporte DIAN:** igual que factura electrónica en EWO — no hay HTTP directo al front
hacia Apidian. El back encola **FacLatam** (`FaclatamPeticion` + SQS); la respuesta real
de Apidian/DIAN llega por **callback** y actualiza `NominaElectronica`. Referencia de
comportamiento FacLatam: `ewo-nel-I.md`, `ewo-nel-II.md` e IPC (`nomina_info_faclatam.py`,
`extraer_respuesta.py`).

---

## Modelo mental (equivalente IPC → EWO)

| IPC (oceanicipc) | EWO (`erp-web-back`) |
|------------------|----------------------|
| `NominaEnviarDocumentos.enviar(proceso_uuid)` | **POST enviar** materializa docs + encola lote |
| Documentos ya en BD con `proceso_uuid` | **POST enviar** crea `NominaElectronica` y asigna `proceso_uuid` |
| POST síncrono `payroll` / `payroll-adjust-note` | Cola → worker → mismo endpoint Apidian |
| Polling 6×10 s `status/zip` en el worker de envío | **POST consultar-dian** (manual o UI) encola `status/zip` o `status/document` |
| `NominaConsultarDocumento` batch pendientes | No hay job automático equivalente aún |
| `FaclatamExtractorRespuesta` | `NominaFaclatamRespuestaParser` + callback NEL |
| `RespuestaEnviar` persistido en fila nómina | Campos `estado_envio`, `cune`, `trackid`, `response_*`, `reglas_rechazo`, XML |

Endpoints Apidian usados (vía cola):

| Operación | Endpoint cola |
|-----------|----------------|
| Soporte individual | `payroll` (`type_document_id` 9) |
| Nota ajuste / eliminación | `payroll-adjust-note` (`type_document_id` 10) |
| Consulta zipkey | `status/zip/{zipkey}` + `is_payroll: true` |
| Consulta CUNE | `status/document/{cune}` + `is_payroll: true` |

Interpretación respuesta (cuando `message` contiene «generada con éxito»):

- `SendNominaSyncResponse` → autorizado o rechazo sync.
- `SendTestSetAsyncResponse` → `ZipKey` en `trackid`, estado **pendiente autorización**.
- `GetStatusZipResponse` → resultado consulta zipkey (autorizado, batch pendiente, rechazo).
- `GetStatusResponse` → consulta por CUNE (`CUFE` → `cune`).

Si `message` **no** trae «generada con éxito» → error FacLatam (validación JSON, `errors.*`, etc.).

---

## Códigos de error API (`NominaError`)

| Código | Significado |
|--------|-------------|
| `NEL_001` | Periodo sin encabezados **liquidadas** |
| `NEL_002` | Liquidadas pero sin empleados pendientes de materializar/envío |
| `NEL_003` | Reintento no permitido (doc no rechazado / no sin enviar) |
| `NEL_004` | Consulta DIAN sin `trackid`, `cune` ni petición previa |
| `NEL_005` | Tenant sin `company_id` resoluble |
| `NEL_006` | Reajuste sobre doc que no es soporte aceptado (estado 1 + CUNE) |
| `NEL_007` | No se pudo crear nota reemplazo/eliminación (sin CUNE, nota previa, etc.) |
| `NEL_008` | **POST nota-eliminacion/** sobre doc que no es soporte aceptado |
| `NEL_009` | Credenciales FacLatam faltantes o token inválido (previo a encolar) |
| `NEL_010` | Sin folios DIAN disponibles para nómina (`asegurar_folios`) |
| `NEL_011` | Error al **armar** payload JSON (concepto sin mapeo FacLatam, datos maestro, etc.) |

Formato: `{ "message", "errors": [{ "code", "message", "solution", "field" }] }`.

**Acciones `reajustar` y `nota-eliminacion`:** el body usa `nomina_electronica_id` del
**documento soporte** (type 9 en Apidian) ya **aceptado**. Las filas `NOTA_REEMPLAZO` /
`NOTA_ELIMINACION` tienen otro `id`; el front debe ofrecer reintento/reajuste/nota solo
sobre soporte (`tipo_documento` **0** en JSON de `documentos/`).

---

## Estados que ve el front

### `estado_envio` (entero en BD / JSON)

| Valor | Significado |
|------:|-------------|
| 0 | Sin enviar |
| 1 | Enviado OK (DIAN autorizó) |
| 2 | Pendiente autorización (zipkey / cola DIAN) |
| 9 | Error o rechazada |

### `estado_dian` (string derivado)

`sin_enviar` | `pendiente_autorizacion` | `aceptada` | `rechazada` | `pendiente` (sin doc).

En **preview** por encabezado también: `parcial` (mezcla aceptadas + pendientes/rechazos).

---

## Endpoints

### GET `preview/`

**Qué hace:** Lee encabezados de nómina cuyo periodo cae en `mes`/`anio` (por
`fecha_inicio` / `fecha_fin`). **No** envía nada a DIAN. Agrega por encabezado cuántos
empleados están liquidados, neto, estado DIAN agregado y si entra en un eventual lote.

**Query:** `mes` (1–12), `anio` (2000–2100).

**Respuesta 200:** `mes`, `anio`, `encabezados[]`, `resumen`.

Campos útiles por encabezado:

- `incluir_en_envio`: `true` solo si encabezado **liquidada** y hay detalles liquidados.
- `estado_dian`: agregado de los últimos `NominaElectronica` por empleado.
- `pendientes_envio`: empleados sin doc o con doc aún sin enviar (estado 0).

---

### GET `documentos/`

**Qué hace:** Lista **todos** los registros `NominaElectronica` del periodo (historial
por empleado: reintentos, rechazos previos). **No** llama a FacLatam.

**Query:** `mes`, `anio`.

**Respuesta 200:** `{ "documentos": [ … ] }`.

| Campo | Origen |
|-------|--------|
| `id` | PK `NominaElectronica` |
| `tipo_documento` | `0` soporte, `1` nota reemplazo, `2` nota eliminación |
| `estado_envio`, `estado_dian` | Persistido / derivado |
| `cune`, `trackid` | Respuesta DIAN vía callback |
| `prefijo`, `numero` | Numeración NEL (config `nel_prefijo_documento`, default `NE`) |
| `response_mensaje` | Mensaje FacLatam/DIAN resumido |
| `reglas_rechazo` | Reglas DIAN / `ErrorMessage` (texto largo rechazo) |
| `faclatam_peticion_id`, `faclatam_peticion_estado` | Última petición cola |
| `proceso_uuid` | Lote de envío al que perteneció |

---

### POST `enviar/`

**Qué hace:**

1. Filtra encabezados **liquidadas** del periodo (opcional `encabezado_ids`).
2. **Materializa** un `NominaElectronica` por cada detalle liquidado que no tenga ya doc
   en estado 0, 2 o 1 (rechazo 9 **sí** permite nuevo consecutivo).
3. Arma JSON Apidian por empleado, crea `FaclatamPeticion` y **encola SQS** (`payroll` o
   `payroll-adjust-note` según tipo doc).
4. Devuelve contadores; errores de armado JSON marcan doc en 9 y siguen con el siguiente.

**Body:**

```json
{ "mes": 12, "anio": 2027, "encabezado_ids": [15] }
```

`encabezado_ids` opcional; omitido o `[]` = todas las liquidadas del mes.

**Respuesta 202:**

```json
{
  "proceso_uuid": "uuid-del-lote",
  "documentos_creados": 12,
  "encolados_ok": 11,
  "encolados_error": 1
}
```

El estado DIAN definitivo llega **después**, vía callback (no en esta respuesta).

---

### POST `reajustar/`

**Qué hace:** Tras un **soporte aceptado** (estado 1, con CUNE), crea nota tipo
**reemplazo** (`type_document_id` 10, `type_note` 1) referenciando el soporte,
arma payload con liquidación actual del detalle y **encola** `payroll-adjust-note`.

**Body:** `{ "nomina_electronica_id": 42 }` (id del **soporte**, no de la nota).

**Respuesta 202:** petición FacLatam encolada (igual que reintentar).

**400 `NEL_006`:** no es soporte aceptado. **400 `NEL_007`:** sin CUNE, nota activa
previa, etc.

---

### POST `nota-eliminacion/`

**Qué hace:** Tras un **soporte aceptado** (estado 1, con CUNE), crea nota tipo
**eliminación** (`type_document_id` 10, `type_note` 2) referenciando el soporte y
**encola** `payroll-adjust-note` (payload mínimo, sin detalles de liquidación).

**Body:** `{ "nomina_electronica_id": 42 }` (id del **soporte**).

**Respuesta 202:** petición FacLatam encolada.

**400 `NEL_008`:** no es soporte o no está aceptado. **400 `NEL_007`:** sin CUNE,
nota de eliminación activa previa, etc.

---

### POST `reintentar/`

**Qué hace:** Doc en estado **0** o **9**: resetea a sin enviar, rearma JSON y **encola**
(`payroll` o `payroll-adjust-note`). Mismo prefijo/número del registro.

**Body:** `{ "nomina_electronica_id": 42 }` · **202** petición cola · **400 `NEL_003`**
si está aceptado o pendiente (usar **reajustar** si ya aceptó).

---

### GET `preview-payload/`

**Qué hace:** Construye el JSON que iría a Apidian **sin encolar**. Sirve para soporte /
validar datos empleado-contrato-conceptos.

**Query:** `nomina_electronica_id`

**Respuesta 200:** `{ "payload": { … } }` — mismo shape que `nomina_info_faclatam` /
`ewo-nel-II.md` (type 9 individual, type 10 nota con `type_note` y `predecessor`).

---

### POST `consultar-dian/`

**Qué hace:** Encola consulta DIAN para un doc ya enviado:

- Si hay `trackid` → `status/zip/{trackid}` (`is_payroll: true`).
- Si no hay trackid pero hay `cune` → `status/document/{cune}`.
- Si solo hay `faclatam_peticion_id` → devuelve estado de esa petición (sin nueva cola).

**Body:** `{ "nomina_electronica_id": 42 }`

**Respuesta 202:** resultado de `crear_peticion_y_enviar_a_cola` (consulta).

**400 `NEL_004`:** sin trackid, cune ni petición usable.

El callback de esa consulta actualiza el mismo `NominaElectronica` (parser
`GetStatusZipResponse` / `GetStatusResponse`).

---

### GET `estado-peticion/`

**Qué hace:** Lee estado local de una `FaclatamPeticion` (payload guardado, respuesta si
ya procesó, estado cola). **No** dispara consulta DIAN.

**Query:** `peticion_id`

**Respuesta 200:** mismo criterio que estado FacLatam de inventario (`FaclatamService.consultar_estado`).

---

## Payload FacLatam (qué exige el back hoy)

Alineado parcialmente a `nomina_info_faclatam.py`:

**Implementado en envío individual:** salario, auxilio transporte, horas extra
(`HEDO`, `HENO`, `HEDF`, `HENF`, `HODF`, `HONF`, `RN` → claves FacLatam IPC),
incapacidades (`INCAPACIDAD_COMUN`/`LABORAL`), licencias (`LICENCIA_*`, `LICENCIA_LUTO`),
bonos con código `BONO_*` (salarial / no salarial → `bonuses`), cuota sindical
`CUOTA_SINDICAL` → `labor_union`, comisiones `COMISION` / `COMISION_*`, EPCTV
(`EPCTV_PAGO_S`, `EPCTV_PAGO_NS`, `EPCTV_ALIM_S`, `EPCTV_ALIM_NS`), compensaciones,
`OTRO_CONCEPTO_*` / `OTRO_DEV_*`, anticipo, dotación, bono retiro, sanciones,
`LIBRANZA` / `LIBRANZA_*`, `OTRA_DEDUCCION`, `DED_MANUAL`, pagos a terceros,
establecimiento, worker, payment, period, `payroll_period_id` desde
`numero_periodos_mes`.

**Nota eliminación:** armado con `predecessor` + `period` del doc referenciado (sin worker/
accrued). **Nota reemplazo:** modelo/tipo existe; flujo API de creación aún limitado.

**Sin mapeo → error de armado (doc 9):** conceptos devengo/deducción sin código
FacLatam reconocido (p. ej. códigos custom fuera de prefijos documentados).

**Datos maestros:** `Ciudad.faclatam_id`, medio pago DIAN en contrato, tipo cotizante /
identificación DIAN.

---

## Paridad IPC / FacLatam — implementado vs pendiente

| Funcionalidad IPC | EWO |
|-------------------|-----|
| Envío lote por `proceso_uuid` | Sí (**POST enviar**) |
| JSON payroll / adjust-note | Sí (cola) |
| Parser envío sync + zipkey async | Sí |
| Parser consulta zip / CUNE | Sí (callback consulta) |
| Mensajes extra Server Error / tipo cotizante | Sí en parser |
| Validar token operador nómina antes de enviar | **Sí** (`NEL_009`, probe `numbering-range`; config `nel_validar_token_faclatam`) |
| Folios DIAN en producción | **Sí** (`NEL_010`, `inc_folio` en doc; ambiente habilitación `nel_faclatam_ambiente=2` omite folio) |
| Polling zip (6 intentos) | **Sí** callback + cron `consultar_nomina_electronica_pendientes` |
| `scrap_for_cune` + reconsulta «procesado anteriormente» | **Sí** (`cune_scraper` + consulta CUNE encolada) |
| Horas extra, cesantías/prima/vacaciones pagadas (devengo empleado) | **Sí** en `accrued` |
| Incapacidades, licencias, bonos `BONO_*`, cuota sindical `CUOTA_SINDICAL` | **Sí** (`work_disabilities`, `maternity_leave`, `paid_leave`, `non_paid_leave`, `bonuses`, `labor_union`) |
| Reajuste nota tipo 1 | **Sí** **POST reajustar/** |
| Nota eliminación tipo 2 | **Sí** **POST nota-eliminacion/** |
| Comisiones, EPCTV, sanciones, libranzas, otros conceptos | **Sí** (tabla códigos arriba) |
| Folios producción nómina dedicados en EWO | Mismo pool `IncFolio` que factura (asignación al encolar) |
| Bonificaciones agregadas IPC, huelgas, teletrabajo, AFC, cooperativa, etc. | **Sí** (migración conceptos + payload `accrued`/`deductions`) |

---

## Relación con liquidación

| Recurso | Ruta |
|---------|------|
| Liquidar / encabezados | `/api/nomina/liquidaciones/` |
| Envío DIAN | `/api/nomina/envio-electronico/` |

La liquidación no crea `NominaElectronica`; el envío electrónico **sí** depende de
detalle **liquidado**.
