# Integración Rappi × Oceanic ERP/POS — Documento técnico

> **Audiencia:** equipo de desarrollo, arquitectura y QA.  
> **Fuentes:** [Dev Portal Rappi (ES)](https://dev-portal.rappi.com/es/), [API Reference](https://dev-portal.rappi.com/es/api-reference/), [Self-Onboarding](https://dev-portal.rappi.com/es/self-onboarding/), [Webhooks](https://dev-portal.rappi.com/es/webhook-events/), [Merchants CO — POS + delivery](https://merchants.rappi.com/es-co/integrar-pos-plataformas-delivery).  
> **Estado Oceanic:** no existe módulo `rappi` en codebase; patrón reutilizable en `ewoa/woocommerce`.

---

## 1. Contexto y modelo de integración

Oceanic es **proveedor POS/ERP multi-tenant** (muchos restaurantes clientes). Rappi distingue:

| Actor | Rol |
|-------|-----|
| **Restaurante cliente** | Aliado comercial Rappi (vende en la app). Se registra en [merchants.rappi.com](https://merchants.rappi.com/es-co/). |
| **Oceanic** | **Integrador POS** certificado. Una integración técnica sirve a N restaurantes vía Self-Onboarding. |

La documentación pública **no otorga credenciales automáticamente**. Requiere contacto con Rappi Integrations → aprobación → sandbox → certificación → producción.

---

## 2. Arquitectura objetivo

```
┌─────────────┐     NEW_ORDER webhook      ┌──────────────────────┐
│  Rappi API  │ ─────────────────────────► │  erp-web-back        │
│  (CO prod)  │                            │  ewoa/rappi/         │
└─────────────┘                            │  - webhook receiver  │
       ▲                                   │  - order import      │
       │ REST (take, ready, menu, stock)   │  - token manager     │
       └───────────────────────────────────│  - sync jobs         │
                                            └──────────┬───────────┘
                                                       │
                                            documento POS + inventario
                                                       │
                                            ┌──────────▼───────────┐
                                            │  Touch POS + KDS     │
                                            │  (erp-web-front)     │
                                            └──────────────────────┘
```

**Referencia interna:** flujo análogo a `ewoa/woocommerce` (`OrderWebhookService` → `OrderImportService` → `DocumentoService`).

---

## 3. Dominios y entornos (Colombia)

| Entorno | Dominio API (Colombia) |
|---------|-------------------------|
| Producción | `https://api.rappi.com.co` |
| Servicios (auth legacy) | `https://services.rappi.com` |
| Desarrollo | `https://api.dev.rappi.com` |

**Path base Self-Onboarding / webhooks legacy:**

```
/api/v2/restaurants-integrations-public-api
```

**Path base Rests API (NEW — recomendada para órdenes, menú, disponibilidad):**

```
/restaurants/orders/v1/...
/restaurants/menu/v1/...
/restaurants/auth/v1/...
```

---

## 4. Autenticación

### 4.1 Token integrador (M2M)

Credenciales tras onboarding: `client_id`, `client_secret`.

```http
POST https://api.dev.rappi.com/restaurants/auth/v1/token/login/integrations
Content-Type: application/json

{
  "client_id": "...",
  "client_secret": "..."
}
```

Respuesta: `access_token` (renovar **mínimo semanal**).

Header en requests API:

```http
x-authorization: bearer {access_token}
```

Alternativa documentada (API v1.24.5 legacy):

```http
POST https://rests-integrations-dev.auth0.com/oauth/token   # dev
POST https://rests-integrations.auth0.com/oauth/token       # prod
```

### 4.2 Token merchant (Self-Onboarding — OAuth2 PKCE)

Para operar tiendas de un restaurante cliente:

| Header | Valor |
|--------|--------|
| `X-Authorization` | `Bearer {token_integrador_M2M}` |
| `Authorization-Partners` | `Bearer {JWT_merchant}` |

**OAuth Partners (Colombia):**

| Entorno | Authorization | Token |
|---------|---------------|-------|
| Producción | `https://login.partners.rappi.com/authorize` | `https://login.partners.rappi.com/oauth/token` |
| Desarrollo | `https://login.partners.dev.rappi.com/authorize` | `https://login.partners.dev.rappi.com/oauth/token` |

Flujo: generar PKCE → redirect merchant → `authorization_code` → intercambio por JWT (sin `client_secret` en cliente público).

`client_id` y `redirect_uri` deben estar registrados por TAM Rappi.

---

## 5. Self-Onboarding (multi-sede)

Prerrequisito: TAM crea entidad `Integration` + `clientId` en Auth0.

### 5.1 Configurar webhook de aprovisionamiento (una vez)

```http
POST /api/v2/restaurants-integrations-public-api/clients/{clientId}/webhooks
X-Authorization: Bearer {token_M2M}

{
  "event": "STORE_PROVISIONING_STATUS",
  "url": "https://{erp-public}/api/rappi/provisioning/webhook/",
  "secret": "hmac-secret-opcional"
}
```

### 5.2 Consultar tiendas del merchant

```http
GET /api/v2/restaurants-integrations-public-api/stores/integration-status
X-Authorization: Bearer {token_M2M}
Authorization-Partners: Bearer {JWT_merchant}
```

Respuesta: lista `stores[]` con `store_id`, `name`, `integrated`, `children[]`.

### 5.3 Aprovisionar tiendas (async, max 20 por request)

```http
POST /api/v2/restaurants-integrations-public-api/stores/provisioning
X-Authorization: Bearer {token_M2M}
Authorization-Partners: Bearer {JWT_merchant}

{
  "stores": [
    {
      "store_id": "10",
      "name": "Sede Principal",
      "status": "ACTIVE",
      "store_integration_id": "OCEANIC-BODEGA-001",
      "cancellation_events": true
    }
  ]
}
```

Respuesta: `202 Accepted` + `batch_id`. Resultado final vía webhook `STORE_PROVISIONING_STATUS`.

### 5.4 Desaprovisionar

```http
POST /api/v2/restaurants-integrations-public-api/stores/deprovisioning
```

---

## 6. Webhooks — eventos

Base URL por tienda:

```
https://{COUNTRY_DOMAIN}/api/v2/restaurants-integrations-public-api/webhook/{EVENT}
```

### 6.1 Eventos disponibles

| Evento | Uso Oceanic |
|--------|-------------|
| `NEW_ORDER` | **Crítico.** Crear documento POS + comanda KDS + auto-accept |
| `NEW_ORDER_SCHEDULED` | Aviso orden programada (montos en cero; esperar `NEW_ORDER`) |
| `NEW_ORDER_SCHEDULED_CANCELLED` | Cancelación pre-liberación |
| `ORDER_EVENT_CANCEL` | Anular/reversar en ERP |
| `ORDER_OTHER_EVENT` | Cambios de estado Rappi |
| `MENU_APPROVED` | Menú publicado |
| `MENU_REJECTED` | Corregir y reenviar menú |
| `PING` | Health check |
| `STORE_CONNECTIVITY` | Tienda online/offline |
| `ORDER_RT_TRACKING` | Tracking repartidor |
| `STORE_PROVISIONING_STATUS` | Resultado Self-Onboarding |

### 6.2 Gestión de webhooks (por evento)

| Método | Endpoint |
|--------|----------|
| GET | `webhook/{event}` |
| POST | `webhook` — crear para lista de tiendas |
| PUT | `webhook/{event}/add-stores` |
| PUT | `webhook/{event}/change-url` |
| PUT | `webhook/{event}/reset-secret` |
| PUT | `webhook/{event}/change-status` |
| DELETE | `webhook/{event}/remove-stores` |

Ejemplo registrar URL pedidos:

```http
PUT https://api.dev.rappi.com/api/v2/restaurants-integrations-public-api/webhook/NEW_ORDER/add-stores
```

Body típico:

```json
{
  "event": "NEW_ORDER",
  "stores": [
    {
      "store_id": "1000",
      "url": "https://{erp-public}/api/rappi/orders/webhook/?empresa={nit}",
      "state": "ENABLE"
    }
  ]
}
```

### 6.3 Seguridad webhook

Header: `Rappi-Signature`

```
t=1234567890,sign={hmac_sha256_hex}
```

Validación: HMAC-SHA256 con `secret` del webhook. Patrón idéntico a WooCommerce (`X-WC-Webhook-Signature`) ya implementado en `ewoa/woocommerce/views/order_webhook.py`.

---

## 7. Rests API — Órdenes (NEW)

Base dev: `https://api.dev.rappi.com/restaurants/orders/v1/`

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `orders` | Listar órdenes |
| GET | `stores/{storeId}/orders` | Órdenes por tienda |
| GET | `orders/status/sent` | Órdenes en estado SENT |
| PUT | `stores/{storeId}/orders/{orderId}/take` | Aceptar orden |
| PUT | `stores/{storeId}/orders/{orderId}/cooking_time/{cookingTime}/take` | Aceptar con tiempo prep (min) |
| POST | `stores/{storeId}/orders/{orderId}/ready-for-pickup` | Lista para Rappitendero |
| PUT | `stores/{storeId}/orders/{orderId}/cancel_type/{cancelType}/reject` | Rechazar |
| GET | `stores/{storeId}/orders/{orderId}/handoff` | Info entrega |
| POST | `stores/{storeId}/orders/{orderId}/bag-drink-confirmation` | Confirmación bolsa/bebida |

### Flujo mínimo pedido

```
NEW_ORDER webhook
  → importar documento ERP (idempotente: documento_externo = RAPPI-{order_id})
  → PUT .../take o .../cooking_time/{n}/take  (SLA ~4:30 min)
  → comanda KDS / impresión
  → POST .../ready-for-pickup (cuando cocina termina)
```

**Polling backup:** solo si webhook falla. Mínimo **45 seg** entre requests de polling.

---

## 8. Rests API — Menú (NEW)

Base: `https://api.dev.rappi.com/restaurants/menu/v1/stores/{storeId}/`

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `store-menu` | Menú completo tienda |
| POST | `store-menu` | Subir menú completo |
| GET/POST | `menu` | Menús por tienda |
| GET/POST | `categories` | Categorías |
| GET/POST | `items` | Artículos |
| DELETE | `menu`, `categories`, `items` | Eliminar |

Menú requiere **aprobación Rappi** (`MENU_APPROVED` / `MENU_REJECTED`). Productos con **imágenes** obligatorias para publicación.

Mapeo crítico: SKU Oceanic ↔ SKU Rappi (`store_integration_id`, códigos producto).

---

## 9. Rests API — Disponibilidad (NEW)

Base: `https://api.dev.rappi.com/restaurants/menu/v1/stores/{storeId}/`

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| PATCH | `products/{identityType}/stock` | Apagar/encender producto por SKU o ID |
| POST | `products/{identityType}/stock/status` | Validar disponibilidad productos |
| PATCH | `toppings/{identityType}/stock` | Modificadores/toppings |
| POST | `toppings/{identityType}/stock/status` | Validar toppings |
| PATCH | `items/{identityType}/stock` | Artículos |
| POST | `items/{identityType}/stock/status` | Validar artículos |

`identityType`: `sku` o `id` (según mapeo).

Hook Oceanic: al descontar inventario bajo umbral → PATCH stock unavailable.

### API legacy disponibilidad (v1.24.5)

| Método | Endpoint |
|--------|----------|
| PUT | `availability/stores/items` — por SKU |
| PUT | `availability/stores/items/rappi` — por Item ID Rappi |
| PUT | `availability/stores` — tienda completa |

Preferir Rests API NEW en integraciones nuevas.

---

## 10. API legacy v1.24.5 (referencia)

Documentación interactiva: [dev-portal.rappi.com/api](https://dev-portal.rappi.com/api/)

| Recurso | Endpoints principales |
|---------|----------------------|
| Menus | GET/POST `menu`, GET `menu/approved/{storeId}` |
| Orders | GET `orders`, PUT `orders/{id}/take/{cookingTime}`, POST `orders/{id}/ready-for-pickup`, PUT `orders/{id}/reject` |
| Stores | GET `stores-pa`, PUT `stores-pa/{storeId}/status` |
| Availability | PUT `availability/stores/items`, PUT `availability/stores` |
| Webhooks | CRUD por evento |
| Financial | GET `restaurants/finance/v1/stores/{id}/payments` — conciliación |

Etiquetas portal: `NEW`, `STABLE`, `DEPRECATED`. Evitar endpoints `DEPRECATED` en código nuevo.

---

## 11. Estándares de integración (obligatorios)

Fuente: [Integration Standards](https://dev-portal.rappi.com/integration-standards/)

| Regla | Detalle |
|-------|---------|
| Token | Renovar/login mínimo **1 vez por semana** |
| Polling órdenes | **≥ 45 seg** entre requests |
| Success rate | **≥ 98%** — incumplimiento → revocación API o tienda offline |
| Flujo órdenes | Seguir flujo oficial; rechazar solo si operación realmente afectada |
| Datos | Precios, totales, stock e información completos y correctos |

---

## 12. Propuesta módulo `ewoa/rappi`

Estructura sugerida (espejo WooCommerce):

```
ewoa/rappi/
├── models/
│   ├── connection.py          # credenciales cifradas, store_id, bodega POS
│   └── sync_log.py
├── services/
│   ├── auth_service.py        # M2M token + refresh
│   ├── oauth_partners_service.py
│   ├── provisioning_service.py
│   ├── webhook_order_service.py
│   ├── order_import_service.py
│   ├── menu_sync_service.py
│   ├── availability_service.py
│   └── rappi_client.py        # HTTP wrapper
├── views/
│   ├── order_webhook.py       # POST /api/rappi/orders/webhook/
│   ├── provisioning_webhook.py
│   └── connection.py          # panel config tenant
├── urls.py
└── tests/
```

### Configuración por tenant (campos mínimos)

- `client_id` / `client_secret` (integrador — posible global Oceanic vs por tenant)
- `store_id` Rappi
- `store_integration_id` → bodega/sede Oceanic
- `pedido_tipo_documento_id`, `pedido_bodega_id`, `forma_pago_rappi_id`
- `auto_accept`, `default_cooking_time_min`
- `webhook_secret`
- URL pública ERP (`api_url`)

### Idempotencia

```python
documento_externo = f"RAPPI-{order_id}"
```

---

## 13. Fases de implementación

| Fase | Entregable | Semanas est. |
|------|------------|--------------|
| 0 | Onboarding Rappi + sandbox | 3–4 |
| 1 | Webhook `NEW_ORDER` + import POS + take + KDS | 6–8 |
| 2 | Self-Onboarding UI + provisioning | 3–4 |
| 3 | Menú sync + disponibilidad stock | 4–6 |
| 4 | ready-for-pickup + cancelaciones + forma pago | 3–4 |
| 5 | Financial API + certificación prod | 3–4 |

**Total estimado:** 4–5 meses hasta producción certificada.

---

## 14. Checklist QA pre-producción

Basado en [Merchants — monitoreo y pruebas](https://merchants.rappi.com/es-co/integrar-pos-plataformas-delivery):

- [ ] 5–10 pedidos prueba: simple, modificadores, combo, notas
- [ ] Ingreso automático POS + impresión/KDS
- [ ] Out-of-stock: pausar producto → desaparece en Rappi
- [ ] Cambio precio → reflejo en minutos
- [ ] Cancelación → asiento correcto ERP
- [ ] Cierre caja: total POS = reporte Rappi (menos comisiones)
- [ ] Fallback documentado si API cae
- [ ] Success rate ≥ 98% en sandbox 2 semanas

---

## 15. Enlaces oficiales

- Portal: https://dev-portal.rappi.com/es/
- Intro API: https://dev-portal.rappi.com/es/api-reference/
- Autenticación: https://dev-portal.rappi.com/es/api-reference/authentication/
- Órdenes (NEW): https://dev-portal.rappi.com/es/api-reference/rests-api-orders/
- Menú (NEW): https://dev-portal.rappi.com/es/api-reference/rests-api-menu/
- Disponibilidad: https://dev-portal.rappi.com/es/api-reference/rests-api-availability/
- Webhooks: https://dev-portal.rappi.com/es/api-reference/webhooks/
- Eventos webhook: https://dev-portal.rappi.com/es/webhook-events/
- Self-Onboarding: https://dev-portal.rappi.com/es/self-onboarding/
- Guía comercial CO: https://merchants.rappi.com/es-co/integrar-pos-plataformas-delivery
