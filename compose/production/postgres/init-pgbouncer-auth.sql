-- Función para PgBouncer auth_query: permite que auth_user (no superuser) obtenga
-- el hash de cualquier rol. Se ejecuta automáticamente en primera init del contenedor.
-- Para Postgres externo (instancia separada): ejecutar este SQL una vez en la base postgres.

CREATE OR REPLACE FUNCTION public.pgbouncer_user_lookup(uname text)
RETURNS TABLE(usename text, passwd text)
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog
STABLE
AS $$
  SELECT rolname::text, rolpassword::text
  FROM pg_authid
  WHERE rolname = uname::name
    AND rolpassword IS NOT NULL;
$$;

COMMENT ON FUNCTION public.pgbouncer_user_lookup(text) IS 'Lookup para PgBouncer auth_query; devuelve usename y passwd para validar conexiones.';
