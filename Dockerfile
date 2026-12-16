# Railway image: serves only the public web files (no scripts or services).
FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY index.html gun.html why.html /srv/
COPY css /srv/css
COPY js /srv/js
COPY data /srv/data
COPY img /srv/img
