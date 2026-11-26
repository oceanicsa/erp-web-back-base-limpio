FROM traefik:v2.9

RUN mkdir -p /etc/traefik/acme /etc/traefik/certs \
 && touch /etc/traefik/acme/acme.json \
 && chmod 600 /etc/traefik/acme/acme.json

COPY ./compose/operaciones/traefik/traefik.yml /etc/traefik/traefik.yml
