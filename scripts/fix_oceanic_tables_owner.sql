-- Fix ownership oceanic_* para que migrate_empresa pueda ALTER/DROP.
-- Ejecutar como superuser (postgres) en la BD del tenant que falla.
--
-- Causa típica: scripts/migrate_proposito_users_0014_0019.sql creó las tablas
-- con otro rol y solo hizo GRANT; users.0021_oceanic_cleanup altera
-- oceanic_racha_ventas y exige OWNER.

DO $$
DECLARE
    app_user TEXT;
    tbl TEXT;
    seq TEXT;
BEGIN
    SELECT tableowner INTO app_user
    FROM pg_tables
    WHERE schemaname = 'public' AND tablename = 'users_user'
    LIMIT 1;

    IF app_user IS NULL THEN
        RAISE EXCEPTION 'No se encontró owner de public.users_user';
    END IF;

    RAISE NOTICE 'Asignando ownership oceanic_* a %', app_user;

    FOR tbl IN
        SELECT tablename
        FROM pg_tables
        WHERE schemaname = 'public'
          AND tablename LIKE 'oceanic_%'
    LOOP
        EXECUTE format('ALTER TABLE public.%I OWNER TO %I', tbl, app_user);
    END LOOP;

    FOR seq IN
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relkind = 'S'
          AND c.relname LIKE 'oceanic_%'
    LOOP
        EXECUTE format('ALTER SEQUENCE public.%I OWNER TO %I', seq, app_user);
    END LOOP;
END $$;

-- Verificar:
-- SELECT tablename, tableowner FROM pg_tables
-- WHERE schemaname = 'public' AND tablename LIKE 'oceanic_%';
