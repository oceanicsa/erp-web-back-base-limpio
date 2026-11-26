# Stack `testing.local.yml` (PostgreSQL local)

## `InconsistentMigrationHistory` en **`default`** (BD admin `ewoa`)

En Django, **`default`** es el alias de la conexión que usa **`python manage.py migrate`** para el login/admin (`POSTGRES_DB` en compose, habitualmente **`ewoa`**). Es **distinto** de la BD física **empresa** (nombre tipo `s1012182320260212`), que migra aparte con **`migrate_empresa`**.

Los mensajes típicos implican filas **`django_migrations`** incoherentes (restauraciones, dumps viejos, parches SQL parciales).

### Ver qué migraciones registra Postgres (app `users`)

```bash
cd /ruta/al/erp-web-back

docker compose -f testing.local.yml exec -T postgres bash -lc \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
   -c "SELECT name FROM django_migrations WHERE app = '\''users'\'' ORDER BY name;"'
```

### Importante: `migrate … --fake` suele NO arreglar nada aquí

Django ejecuta **`check_consistent_history` al inicio** de cualquier **`migrate`**; si falta alguna migración anterior en cadena (p. ej. **`0007` sin `0006`**, **`0006` sin `0005`**, etc.), **aborta** antes del `--fake`.

Insertar sólo **`0006`** en `django_migrations` puede producir después el siguiente error: **`0006` aplicada antes que `0005`** (como ya te pasó). Sigues igual de encadenamiento roto hasta **rellenar toda la cadena** manualmente (*frágil*) o **resetear**.

### Opción rápida (parche incremental, sólo si entiendes el riesgo)

Sólo tiene sentido si **no quieres** borrar **`ewoa`** y estás dispuesto a **insertar todas** las migraciones **`users`** que falten antes de **`0007`**, hasta que **`SELECT`** muestre `0001`…`0007` ordenadas coherentemente con tu código actual.

Ejemplo típico de cadena antes de **`0007_restablecerpass…`** incluye **`0005_alter_usuarioimprimirmarcado_configuracion`**. Solo metadatos; el esquema **debe coincidir** con lo que esas migraciones crearían:

```bash
echo "INSERT INTO django_migrations (app, name, applied)
SELECT 'users', '0005_alter_usuarioimprimirmarcado_configuracion', NOW()
WHERE NOT EXISTS (
  SELECT 1 FROM django_migrations
  WHERE app = 'users' AND name = '0005_alter_usuarioimprimirmarcado_configuracion'
);" | docker compose -f testing.local.yml exec -T postgres bash -lc \
  'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'

docker compose -f testing.local.yml run --rm django python manage.py migrate --noinput
```

Si tras eso sale **otra** dependencia (p. ej. falta `0004`), **deja de parchear** y pasa a **reset** (abajo).

### Opción robusta: recrear **solo** la BD admin `ewoa` y migrar de cero

Script (desde la raíz del repo):

```bash
./scripts/testing-local-reset-ewoa-db.sh
```

Hace: terminar sesiones en `POSTGRES_DB`, **`DROP DATABASE` + `CREATE DATABASE`**, luego **`manage_prod.py migrate`** y **`manage.py migrate`** (como el arranque del contenedor).

**Pierdes** todo lo que vivía en **`ewoa`**: usuarios de login, **`SuscriptorEmpresa`**, etc. Archivos de **otras bases** en el mismo Postgres (p. ej. una BD empresa con otro nombre) **no** se borran con esto, pero pueden quedar **huérfanas** respecto al admin vacío: habrá que **registrar de nuevo** la empresa o **restaurar admin** (`testing-local-restore-admin.sh` si lo usas) y alinear credenciales.

### Opción nuclear: borrar **todo** el volumen Postgres del compose

Pierdes **admin + todas** las BD creadas en ese volumen:

```bash
docker compose -f testing.local.yml down -v
docker compose -f testing.local.yml up --build
```

Luego tus scripts de poblar/restaurar dumps si los necesitas.

### “Borrar la BD **empresa**” y usar solo migraciones (tenant)

Va por **otro** camino sobre la BD física cuyo nombre está en **`bd_schema`** (admin). Ejemplo muy resumido (ajusta **`NOMBRE_BD`** y **`ID_EMPRESA`**):

```bash
docker compose -f testing.local.yml up -d postgres
# Credenciales: .envs/.local/.postgres
source ./.envs/.local/.postgres
export PGPASSWORD="$POSTGRES_PASSWORD"

docker compose -f testing.local.yml exec -T postgres psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'NOMBRE_BD' AND pid <> pg_backend_pid();"
docker compose -f testing.local.yml exec -T postgres dropdb -U "$POSTGRES_USER" --if-exists NOMBRE_BD
docker compose -f testing.local.yml exec -T postgres createdb -U "$POSTGRES_USER" -O "$POSTGRES_USER" NOMBRE_BD

docker compose -f testing.local.yml run --rm django python manage.py migrate_empresa ID_EMPRESA --noinput
```

Esta vía **no** arregla el historial de **`default`/ewoa**. Si **`manage.py migrate` sigue fallando**, primera prioridad sigue siendo **`ewoa`** o el **reset volumen**.

## PostgreSQL: “database system was interrupted / recovery”

Al subir los contenedores tras un paro brusco, Postgres puede hacer recuperación WAL en el arranque. Es habitual y no indica pérdida de datos por sí solo.

## `ecommerce_mostrar does not exist` en `/api/inventario/productos/`

Suele ser **una de estas dos cosas** (a veces ambas):

1. **Falta `migrate_empresa`** en la BD tenant (columna solo existe tras `inventory.0058`):

   ```bash
   docker compose -f testing.local.yml exec django python manage.py migrate_empresa 15 --noinput
   ```

   (Cambia `15` por el `empresa_id` con el que entras. Si falla la contraseña, ajusta credenciales como en `testing-local-restore-company.sh`.)

2. **El router usa `default` (`ewoa`)** porque la BD empresa quedó marcada como muerta tras fallos de conexión (p. ej. password RDS incorrecto). En `ewoa` existe `inp_producto` pero **sin** columnas e-commerce → mismo error.

   Preferir el comando (limpia prefijo `:1:` de django-redis y reintenta conexión):

   ```bash
   docker compose -f testing.local.yml exec django python manage.py clear_tenant_db_dead_marks --list
   docker compose -f testing.local.yml exec django python manage.py clear_tenant_db_dead_marks --empresa-id 15 --verify
   ```

   En servidor `testing.yml`: mismo comando en `ewoa_testing_django`. El login también **auto-reintenta** si la BD responde aunque Redis la tenga marcada.

   Manual Redis: `KEYS '*dead_db_schema*'` y `DEL` solo si el comando no está disponible.

## Mensajes Compose: variables AWS/SQS sin definir

`WARN ... variable is not set. Defaulting to a blank string` salen porque el `compose` interpola `${AWS_ACCESS_KEY_ID}` etc.; en local puedes ignorarlos o definir placeholders en `.env` si molestan los avisos.

## Script histórico: `fix-users-migration-0006-fake.sh`

Útil como **primer intento automático solo para el hueco 0006 ↔ 0007**. Si aparecen más huecos (**0006 vs 0005**, etc.), mejor **`testing-local-reset-ewoa-db.sh`** o volumen nuevo.
