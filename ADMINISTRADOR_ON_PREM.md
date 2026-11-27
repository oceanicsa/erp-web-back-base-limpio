# Usuario administrador local (on-prem)

**No es** el portal Oceanic `erp-web-admin-back`. Es un **usuario del ERP** en la
**misma base PostgreSQL** que opera el día a día: puede ver usuarios de la empresa y
crearlos vía API.

## Qué hace el administrador

| Capacidad | Cómo |
|-----------|------|
| Ver usuarios de la empresa | `GET /api/all_users/` (`is_staff` o `is_superuser`) |
| Crear usuario | `POST /api/all_users/` |
| Editar / desactivar | `PATCH` / `DELETE` `/api/all_users/{id}/` |
| Sin tope de plan SaaS | `ERP_SINGLE_TENANT` + staff/superuser |
| Misma BD | Tablas `users_*` en `default` (una sola BD) |

Rol expuesto al front: tipo **administrador** (`is_superuser` / `is_staff` / grupo
**Administrador**).

## Crear el primer administrador

### Opción 0 — script completo (BD + empresa + período + admin)

```bash
bash scripts/setup_on_prem.sh \
  --email admin@empresa.local \
  --password 'CLAVE_SEGURA'
```

Con Docker: `docker compose -f testing.local.yml exec -T django bash /app/scripts/setup_on_prem.sh ...`
(`--skip-migrate` si el contenedor ya corrió `migrate_on_prem` en el start).

### Opción A — un solo comando (empresa + admin)

```bash
python manage.py bootstrap_on_prem \
  --nit 900123456 \
  --razon-social "Mi Empresa" \
  --admin-email admin@empresa.local \
  --admin-password 'CLAVE_SEGURA'
```

### Opción B — dos pasos

```bash
python manage.py bootstrap_on_prem --link-superusers
python manage.py ensure_on_prem_administrator \
  --email admin@empresa.local \
  --password 'CLAVE_SEGURA'
```

Variables opcionales: `ON_PREM_ADMIN_EMAIL`, `ON_PREM_ADMIN_PASSWORD`.

## Qué asigna `ensure_on_prem_administrator`

- `is_superuser = True`, `is_staff = True`
- `empresa_id` = empresa principal (`SuscriptorEmpresa`)
- Grupo **Administrador** con todos los permisos en esa BD
- Sincronización del usuario al tenant (`sync_user_to_company_db`; en on-prem = misma BD)

## API para el front

- Base: **`/api/all_users/`**
- Login admin normal: `POST /api/auth/login/`
- Perfil despliegue: `GET /api/deployment-profile/` → `administracion.gestion_usuarios`

Ejemplo crear usuario (campos según `UserCreateSerializer` del tenant):

```http
POST /api/all_users/
Authorization: Session o token según su login
Content-Type: application/json

{
  "email": "vendedor@empresa.local",
  "username": "vendedor",
  "nombre": "Vendedor Uno",
  "role_type": "estandar"
}
```

El backend asigna `empresa_id` de quien crea si no se envía.

## Qué no usar

- `python manage.py crear_superadmin` — obsoleto, claves fijas en código.
- Rutas `/api/provisioning/*`, `/api/planes/*`, admin SaaS (eliminadas).

## Comprobación manual

1. Login con el admin creado.
2. `GET /api/all_users/` → lista usuarios de la misma `empresa_id`.
3. `POST /api/all_users/` con otro correo → 201.
4. Login con el usuario nuevo (tras activación/enlace si aplica).

## Documentación relacionada

- [LIMPIEZA_ON_PREM.md](LIMPIEZA_ON_PREM.md) — menú y rutas para front.
- [DEPLOY_ON_PREM.md](DEPLOY_ON_PREM.md) — Docker y migrate.