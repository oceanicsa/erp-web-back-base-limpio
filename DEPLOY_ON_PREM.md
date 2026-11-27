# ERP base limpia (on-prem)

- Una sola BD: `DATABASE_URL` + `ERP_SINGLE_TENANT=true`.
- Facturación electrónica apagada por defecto (`ERP_FACTURACION_ELECTRONICA_ENABLED=false`): no hay envío a DIAN/Faclatam.
- Menú futuro: `GET /api/deployment-profile/`.
- Compose: `testing.yml` (servidor) y `testing.local.yml` (Postgres en Docker).

```bash
docker compose -f testing.local.yml up -d
# Arranque con RUN_DEFAULT_MIGRATE=1 ya corre migrate_on_prem en start.
docker compose -f testing.local.yml exec -T django bash /app/scripts/setup_on_prem.sh \
  --email admin@empresa.local --password 'cambiar-me'
```

- Una sola BD: no uses `migrate_empresa` ni `ADMIN_POSTGRES_*`.
- Catálogos: `migrate_on_prem` (migrate + triggers + `poblar_*`). Solo catálogos:
  `migrate_on_prem --skip-migrate`. Listar: `migrate_on_prem --list-catalogs`.
- `POST /api/auth/switch-company/` responde **403** con `ERP_SINGLE_TENANT=true`.
- Login devuelve `empresas_disponibles: []`.
- Sin rutas SaaS: no hay `/api-admin/*`, `/api/provisioning/*`, `/api/planes/`,
  `/api/internal/*`, conciliación marketing ni SSO mensajería/OSD.
- Plan y módulos: todo habilitado vía `plan_admin_service` local (sin admin-back).