# Limpieza on-prem — guía para front y operaciones

Repositorio: **erp-web-back-base-limpio** (ERP sin SaaS Oceanic / sin `erp-web-admin-back`).

## 1. Qué es este proyecto

| Antes (SaaS) | Ahora (on-prem) |
|--------------|-----------------|
| Catálogo admin + BD por empresa | **Una** PostgreSQL (`DATABASE_URL`) |
| Planes, provisioning, `/api/internal/*` | Eliminados |
| Menú suscripción, DIAN SaaS, marketing | Ocultos vía perfil |
| Faclatam/SQS (FE) | Apagado por flag (sin DIAN) |

## 2. Variables de entorno clave

```env
ERP_SINGLE_TENANT=true
ERP_FACTURACION_ELECTRONICA_ENABLED=false
ERP_ADMIN_INTEGRATION_ENABLED=false
DATABASE_URL=postgres://USER:PASS@HOST:5432/ewoa
```

Plantilla: [.env.example](.env.example). No commitear secretos reales.

## 3. Arranque backend

```bash
docker compose -f testing.local.yml up -d --build
# Con RUN_DEFAULT_MIGRATE=1 el contenedor ya ejecuta migrate_on_prem al arrancar.
# Instalación nueva (recomendado, un solo paso):
docker compose -f testing.local.yml exec -T django bash /app/scripts/setup_on_prem.sh \
  --email admin@empresa.local --password 'TU_CLAVE'
# O manual:
docker compose -f testing.local.yml exec -T django python manage.py migrate_on_prem
docker compose -f testing.local.yml exec -T django python manage.py bootstrap_on_prem \
  --nit 900123456 --razon-social "Mi Empresa" --link-superusers
docker compose -f testing.local.yml exec -T django python manage.py ensure_on_prem_administrator \
  --email admin@empresa.local --password 'TU_CLAVE'
```

Puerto local típico: **8090** → API `http://localhost:8090/api/`.

## 4. API imprescindible para el front

### `GET /api/deployment-profile/` (público)

Define qué mostrar en menú sin hardcodear SaaS.

```json
{
  "mode": "on_prem",
  "single_tenant": true,
  "facturacion_electronica_habilitada": false,
  "ui_visible": {
    "inventario_documentos": true,
    "pos": true,
    "cxc": true,
    "cxp": true,
    "terceros_productos": true,
    "informes_operativos": true,
    "suscripcion": false,
    "cambiar_empresa": false,
    "dian": false
  },
  "administracion": {
    "gestion_usuarios": true,
    "api_usuarios": "/api/all_users/",
    "rol_administrador": "is_superuser | is_staff | grupo Administrador"
  }
}
```

**Flujo front:** al boot, llamar `deployment-profile` → ocultar rutas con `ui_visible.* === false`.

### Login

- `POST /api/auth/login/` — igual que ERP tenant.
- `empresas_disponibles`: siempre `[]` en on-prem.
- `POST /api/auth/switch-company/` → **403** (`AUTH_011`).

### Administración de usuarios (on-prem)

Guía detallada: **[ADMINISTRADOR_ON_PREM.md](ADMINISTRADOR_ON_PREM.md)**.

- CRUD: **`/api/all_users/`** en la **misma BD**.
- Admin: `ensure_on_prem_administrator` o `bootstrap_on_prem --admin-email ...`.
- **staff/superuser** gestionan usuarios sin tope de plan SaaS.

## 5. Rutas que ya no existen

No llamar desde el front:

- `/api-admin/*`, `/api/provisioning/*`
- `/api/planes/`, `/api/anuncios/*`
- `/api/empresa/cobro-moneda/`, onboarding plan, datos facturación SaaS
- `/api/internal/*`
- `/api/marketing/`, `/api/conciliacion/` (módulos SaaS retirados del router)
- SSO: `conciliacion-sso`, `mensajeria-sso`, `osd-sso`

## 6. Módulos operativos (back)

Sí están montados: `inventario/`, `pos/`, `cxc/`, `cxp/`, `contabilidad/`, `general/`, `tablas/`, etc.

## 7. Compose

Solo **`testing.yml`** y **`testing.local.yml`**. Redis sigue para canales/eventos.

## 8. Documentación relacionada

- [DEPLOY_ON_PREM.md](DEPLOY_ON_PREM.md) — resumen operativo corto.

## 9. Próximo front (recomendado)

1. Clonar `erp-web-front` → consumir `deployment-profile`.
2. Pantalla usuarios contra `/api/all_users/` solo si el usuario es administrador.
3. Quitar flujos provisioning, planes, suscripción, cambiar empresa.