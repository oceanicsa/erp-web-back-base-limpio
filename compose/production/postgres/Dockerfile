FROM postgres:18.1

# Scripts de inicialización (solo se ejecutan si el volumen está vacío)
COPY ./compose/production/postgres/init-unaccent.sql /docker-entrypoint-initdb.d/
COPY ./compose/production/postgres/init-pgbouncer-auth.sql /docker-entrypoint-initdb.d/

COPY ./compose/production/postgres/maintenance /usr/local/bin/maintenance
RUN chmod +x /usr/local/bin/maintenance/*
RUN mv /usr/local/bin/maintenance/* /usr/local/bin \
    && rmdir /usr/local/bin/maintenance
