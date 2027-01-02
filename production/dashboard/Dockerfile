FROM caddy:2.11-alpine
# BEGIN TEMP: JAN_2027_SNOW
COPY SeasonalSnowJan2027.js /usr/share/caddy/
# END TEMP: JAN_2027_SNOW
COPY theme-toggle.js /usr/share/caddy/
COPY index.html landing.html contact.html pricing.html /usr/share/caddy/
COPY solutions/ /usr/share/caddy/solutions/
COPY error.html error-403.html error-404.html error-500.html /usr/share/caddy/
COPY assets/error-403.jpg assets/error-404.jpg assets/error-500.jpg assets/error-session.jpg assets/retainiq-logo-transparent.png assets/retainai-logo-blue.png assets/lock-outline.png /usr/share/caddy/assets/
COPY .well-known/security.txt /usr/share/caddy/.well-known/security.txt
COPY Caddyfile /etc/caddy/Caddyfile
