# Builds Angular. The result is only files, which Caddy serves next to the API.
FROM node:24.24.0-alpine AS build
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM caddy:2.11.9-alpine
COPY Caddyfile /etc/caddy/Caddyfile
# A mistake should stop the build, not the server.
RUN SITE_ADDRESS=localhost caddy validate --config /etc/caddy/Caddyfile
COPY --from=build /build/dist/plantops-frontend/browser /srv
