# Módulo Contabilidad (`ewoa.contabilidad`)

Dominio: plan de cuentas, comprobantes contables, centros de costo, reportes y cierres.

## Arquitectura (igual que CxC / CxP / inventario)

| Capa | Carpeta |
|------|---------|
| Modelos | `models/` → tablas en **BD empresa** (`empresa_<id>`) vía `DynamicDatabaseRouter` |
| API | `views/` + `urls.py` |
| Validación HTTP | `serializers/` |
| Reglas de negocio | `services/` |
| Errores al front | `errors/` — `PUC_xxx` (plan de cuentas), `TPCPCON_xxx` / `TIPCOMP_xxx` (consecutivos), `CONT_xxxx` (resto) |
| Tests | `tests/` (pytest + factories cuando haya modelos) |

## API

- Prefijo: **`/api/contabilidad/`** (registrado en `config/api_router.py`).
- Autenticación: sesión o token DRF (`IsAuthenticated` por defecto).
- Permisos: permisos Django por modelo y/o `PlanActivoPermission` en `core` cuando aplique.

## Despliegue de esquema

Cuando existan modelos y migraciones:

1. `python manage.py migrate` (BD admin/default).
2. `python manage.py migrate_empresa [id]` en cada tenant.

## Flujo para nueva funcionalidad

1. Modelo + migración en `models/`.
2. Serializer(s).
3. Service con la regla de negocio.
4. ViewSet o APIView + registro en `urls.py`.
5. Excepciones en `errors/`.
6. Tests en `tests/`.

Ver también: `docs/ARQUITECTURA_ERP_BACK.md`.
