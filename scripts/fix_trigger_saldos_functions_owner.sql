-- Transfiere ownership de TODAS las funciones public owned by postgres
-- al dueño de inm_documento (usuario de la app del tenant).
-- Ejecutar como superuser (postgres) en la BD del tenant.
--
-- Causa típica: triggers/funciones creados como postgres; luego
-- instalar_triggers_empresa conecta como el usuario del tenant
-- → "must be owner of function ...".

DO $$
DECLARE
    app_user TEXT;
    fn RECORD;
    n INT := 0;
BEGIN
    SELECT tableowner INTO app_user
    FROM pg_tables
    WHERE schemaname = 'public' AND tablename = 'inm_documento'
    LIMIT 1;

    IF app_user IS NULL THEN
        SELECT tableowner INTO app_user
        FROM pg_tables
        WHERE schemaname = 'public' AND tablename = 'users_user'
        LIMIT 1;
    END IF;

    IF app_user IS NULL THEN
        RAISE EXCEPTION
            'No se encontró owner de public.inm_documento ni public.users_user';
    END IF;

    RAISE NOTICE 'Asignando funciones public (owner postgres) a %', app_user;

    FOR fn IN
        SELECT p.oid::regprocedure AS sig
        FROM pg_proc p
        JOIN pg_namespace nsp ON nsp.oid = p.pronamespace
        WHERE nsp.nspname = 'public'
          AND pg_get_userbyid(p.proowner) = 'postgres'
          AND p.prokind IN ('f', 'p')
    LOOP
        EXECUTE format('ALTER FUNCTION %s OWNER TO %I', fn.sig, app_user);
        n := n + 1;
    END LOOP;

    RAISE NOTICE 'Funciones transferidas: %', n;
END $$;
