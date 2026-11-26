# API — Integración ERP Web ↔ Oceanic ERP Pyme (Contabilidad)

> Documento para **equipo front** (`erp-web-front`).  
> Back: HU #1 — envío automático de facturas a pasarela sistext Oceanic.  
> Prefijo API tenant: **`/api/`** · módulo: **`/api/contabilidad/`**

---

## Resumen

| Pregunta | Respuesta |
|----------|-----------|
| ¿Dónde va la UI? | **Configuración general → Contabilidad** — sección ERP Pyme + historial |
| ¿El front llama a Oceanic? | **No.** Solo API del ERP Web back |
| ¿Cuándo se envía? | Automático al **emitir FV** (cerrar edición / pagar en inventario). v1 **solo factura venta** |
| ¿Cuándo bloquea edición? | Historial **`estado === 1`** (contabilizado en Oceanic) |
| ¿Token? | **Client secret** sistext (`SISTEXT_ClientSecret` en Oceanic). Se guarda cifrado; nunca se devuelve en GET |
| ¿URL API? | Fija: **`http://api.oceanicsa.com:8000/`** (sugerida en GET si vacía) |
| ¿Permisos? | `contabilidad.view_plandecuentas` (ver) · `contabilidad.change_plandecuentas` (guardar/reintentar/consultar) |

---

## Arquitectura (v1)

```text
ERP Web emite FV
  → back arma JSON sistext (tipo_documento: "fv")
  → POST {url_api}/sistext/documentos/v1.1/?transaccion=1
  → guarda uuid en historial (estado 3 = En proceso)
  → POST .../envios/{id}/consultar/ (manual o desde UI)
  → si Oceanic responde codigo "0" + id → estado 1 (bloquea edición)
```

El **NIT** para firmar lo toma el back de `SuscriptorEmpresa.nit` del tenant (debe coincidir con `X-OC-Empresa` en Oceanic).

---

## Estados (`estado`)

| Valor | `estado_display` | UI |
|-------|------------------|-----|
| `0` | Pendiente de envío | Registro creado |
| `3` | En proceso | Pasarela aceptó uuid |
| `1` | Enviado correctamente | Registrado en Oceanic — **bloquea edición** |
| `2` | Error en el envío | Mostrar `mensaje`; botón reintento |

Orígenes: **`inventory`** · **`cxc`** (recibos deshabilitados en v1 back).

---

## Configuración por empresa (tenant)

Cada tenant tiene su fila en `ctp_erp_pyme_integracion_config` (BD PostgreSQL de la empresa).

### `GET /api/contabilidad/configuracion/erp-pyme/`

```json
{
  "message": "Configuración integración ERP Pyme",
  "data": {
    "activo": false,
    "url_api": "http://api.oceanicsa.com:8000/",
    "webhook_url": "https://{tenant}/api/contabilidad/erp-pyme/webhook/",
    "tiene_token": false,
    "recibos_caja_habilitado": false,
    "codigo_documento_oceanic": "",
    "patron_contable_oceanic": "",
    "tipos_documento_habilitados": [],
    "tipos_documento_disponibles": [
      { "id": 12, "codigo": "FV", "descripcion": "Factura Venta" }
    ]
  }
}
```

| Campo | UI | Notas |
|-------|-----|-------|
| `activo` | Toggle | Si true, exige `url_api` + token al guardar |
| `url_api` | Text | Default sugerido `http://api.oceanicsa.com:8000/` |
| `token` | Password | Client secret Oceanic. Solo enviar al crear/rotar. GET usa `tiene_token` |
| `webhook_url` | Text | Informativo v1; webhook real en proyecto IPC (fuera de scope front) |
| `codigo_documento_oceanic` | Text opcional | Override transacción Oceanic (ej. `FV`). **Si vacío, back usa `TipoDocumento.codigo`** |
| `patron_contable_oceanic` | Text | **Obligatorio configurar por empresa** (ej. `01`). No existe campo equivalente en documento ERP Web |
| `tipos_documento_ids` | Multiselect | IDs de tipos habilitados para envío |
| `recibos_caja_habilitado` | Checkbox | v1 back responde `recibos_no_soportado_v1` — dejar off |

### `PATCH /api/contabilidad/configuracion/erp-pyme/`

```json
{
  "activo": true,
  "url_api": "http://api.oceanicsa.com:8000/",
  "token": "client-secret-oceanic",
  "codigo_documento_oceanic": "FV",
  "patron_contable_oceanic": "01",
  "tipos_documento_ids": [12]
}
```

Reglas: `activo: true` → `url_api` obligatoria. `token` omitir si no cambia.

---

## Historial

### `GET /api/contabilidad/erp-pyme/envios/`

Query: `estado`, `origen`, `prefijo`, `numero` (máx. 200).

```json
{
  "message": "Historial de envíos ERP Pyme",
  "data": [
    {
      "id": 45,
      "numero_documento": "1024",
      "prefijo": "FV",
      "tipo_documento_codigo": "FV",
      "tipo_documento_descripcion": "Factura Venta",
      "fecha_envio": "2026-09-09T15:45:00+00:00",
      "estado": 3,
      "estado_display": "En proceso",
      "mensaje": "Documento registrado en pasarela ERP Pyme.",
      "uuid_pasarela": "5ddd406d2efa49959c8dd39a4600cb7a",
      "origen": "inventory",
      "documento_id": 9876
    }
  ]
}
```

Tabla HU: `# doc` · tipo · fecha · estado (badge) · mensaje · acciones.

### `GET /api/contabilidad/erp-pyme/envios/{id}/`

Incluye `respuesta_api` (JSON crudo Oceanic / consulta).

### `POST /api/contabilidad/erp-pyme/envios/{id}/reintentar/`

Body `{}`. Solo si `estado === 2`. No si ya `estado === 1`.

### `POST /api/contabilidad/erp-pyme/envios/{id}/consultar/`  ← **nuevo**

Consulta pasarela Oceanic por `uuid_pasarela` guardado.

```json
{
  "message": "Consulta estado ERP Pyme",
  "data": {
    "consultado": true,
    "envio_id": 45,
    "estado": 1,
    "respuesta": {
      "codigo": "0",
      "id": 24942,
      "tipo Documento": "FV",
      "prefijo": "01",
      "consecutivo": 5396
    }
  }
}
```

Mostrar botón **Consultar estado** cuando `estado === 3` y hay `uuid_pasarela`.

---

## Respuestas operativas — campo `erp_pyme`

El front **no** dispara el envío; solo lee el resultado.

### Inventario — `POST .../documentos-inv/{id}/cerrar_edicion/`

```json
{
  "data": {
    "documento": 9876,
    "erp_pyme": {
      "aplica": true,
      "enviado": true,
      "envio_id": 45,
      "uuid_pasarela": "5ddd406d...",
      "estado": 3
    }
  }
}
```

### Inventario — `POST .../documentos-inv/{id}/pagar/`

Mismo objeto `erp_pyme` en `data`.

### Valores `motivo` (`aplica: false`)

| `motivo` | Significado |
|----------|-------------|
| `integracion_inactiva` | Off o sin token/URL |
| `tipo_no_habilitado` | Tipo no en config |
| `recibos_no_soportado_v1` | Recibos aún no implementados |
| `payload_invalido` | Error armando JSON (ej. sin ítems, no es FV) |
| `documento_anulado` / `documento_no_emitido` / `ya_enviado` | Validaciones negocio |

---

## Errores

### Config / historial

| Código | HTTP | Significado |
|--------|------|-------------|
| `ERPPYME_001` | 403 | Sin permiso |
| `ERPPYME_002` | 400 | Datos inválidos |
| `ERPPYME_003` | 400 | Integración inactiva (reintento) |
| `ERPPYME_004` | 404 | Envío no encontrado |

### Bloqueo edición inventario

| Código | Mensaje |
|--------|---------|
| `DOCINV_ERPPYME_001` | *Este documento no puede ser editado porque ya fue enviado a Contabilidad en el ERP Pyme.* |

Campo error: **`erp_pyme`**.

---

## Propuesta pantalla

### Configuración (compacta)

1. Toggle integración activa  
2. URL API (precargar `http://api.oceanicsa.com:8000/`)  
3. Client secret (password; placeholder si `tiene_token`)  
4. Código documento Oceanic (opcional — hint: si vacío usa código tipo doc ERP)  
5. Patrón contable (ej. `01`) — **requerido operativamente**  
6. Multiselect tipos documento (v1: marcar solo FV)  
7. Guardar → PATCH  

### Historial

- Filtros estado / prefijo / número  
- Detalle fila  
- Reintento si `estado === 2`  
- **Consultar** si `estado === 3`  

---

## Servicios TypeScript sugeridos

```typescript
const BASE = '/contabilidad';

export async function getErpPymeConfig() {
  return api.get(`${BASE}/configuracion/erp-pyme/`);
}

export async function patchErpPymeConfig(payload: {
  activo?: boolean;
  url_api?: string;
  webhook_url?: string;
  token?: string;
  codigo_documento_oceanic?: string;
  patron_contable_oceanic?: string;
  recibos_caja_habilitado?: boolean;
  tipos_documento_ids?: number[];
}) {
  return api.patch(`${BASE}/configuracion/erp-pyme/`, payload);
}

export async function listErpPymeEnvios(params?: {
  estado?: number;
  origen?: string;
  prefijo?: string;
  numero?: string;
}) {
  return api.get(`${BASE}/erp-pyme/envios/`, { params });
}

export async function getErpPymeEnvio(id: number) {
  return api.get(`${BASE}/erp-pyme/envios/${id}/`);
}

export async function reintentarErpPymeEnvio(id: number) {
  return api.post(`${BASE}/erp-pyme/envios/${id}/reintentar/`, {});
}

export async function consultarErpPymeEnvio(id: number) {
  return api.post(`${BASE}/erp-pyme/envios/${id}/consultar/`, {});
}

export const ERP_PYME_ESTADO = {
  PENDIENTE: 0,
  ENVIADO_OK: 1,
  ERROR: 2,
  EN_PROCESO: 3,
} as const;
```

---

## Migraciones tenant

Aplicar en BD empresa:

```text
0063_erp_pyme_integracion
0064_erp_pyme_config_oceanic
```

Tablas: `ctp_erp_pyme_integracion_config`, `ctp_erp_pyme_tipo_documento_habilitado`, `ctp_erp_pyme_envio`.

---

## Limitaciones v1

1. Solo **factura venta** (`clase_documento` FV → `tipo_documento: "fv"`).  
2. Ítems envían **`codigo_externo`** = `Producto.codigo` en UNNO; Oceanic resuelve vía `PRODUCTOS_DATOS` (`CODIGO_EXTERNO`).  
3. Recibos CxC, NC, compras, POS, CxP: **no** en v1.  
4. Sin botón “enviar manual” — solo automático + reintento.  
5. Bloqueo edición solo con **`estado === 1`**, no con `3`.  
6. Webhook IPC en otro proyecto; consulta estado vía endpoint **consultar**.

---

## Checklist front

- [ ] Pantalla config GET/PATCH con campos nuevos (`codigo_documento_oceanic`, `patron_contable_oceanic`)
- [ ] Tabla historial + detalle
- [ ] Reintento (`estado === 2`)
- [ ] Consultar estado (`estado === 3`)
- [ ] Toast/badge opcional con `erp_pyme` en cerrar/pagar
- [ ] Error `DOCINV_ERPPYME_001` al editar bloqueado
- [ ] No persistir token en cliente

---

## Prueba back (referencia QA)

1. En Oracle (DBeaver, usuario empresa NIT `10121823`): ejecutar  
   `scripts/oracle_setup_erp_pyme_prueba.sql`  
   Crea mapeo `PRODUCTOS_DATOS` (`EWO-TEST-001` → producto activo) y verifica `SISTEXT_ClientSecret`.

2. Script HTTP:

```bash
ERP_PYME_SECRET=... ERP_PYME_NIT=10121823 \
ERP_PYME_VENDEDOR=VC ERP_PYME_PATRON=01 \
  docker compose -f testing.local.yml exec django \
  python scripts/test_erp_pyme_oceanic.py --enviar
```

Variables opcionales: `ERP_PYME_CODIGO_EXTERNO` (default `EWO-TEST-001`), `ERP_PYME_VENDEDOR`, `ERP_PYME_PATRON`.
