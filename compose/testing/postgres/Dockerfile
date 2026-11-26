FROM postgres:18.1

# Scripts de inicialización (solo se ejecutan si el volumen está vacío)
COPY ./compose/production/postgres/init-unaccent.sql /docker-entrypoint-initdb.d/
COPY ./compose/production/postgres/init-pgbouncer-auth.sql /docker-entrypoint-initdb.d/

