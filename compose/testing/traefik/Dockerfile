FROM traefik:v2.9

# Preparar directorios necesarios y establecer permisos adecuados
RUN mkdir -p /etc/traefik/acme /etc/traefik/certs \
 && touch /etc/traefik/acme/acme.json \
 && chmod 600 /etc/traefik/acme/acme.json

# Copiar archivo de configuración principal
COPY ./compose/testing/traefik/traefik.yml /etc/traefik/traefik.yml
