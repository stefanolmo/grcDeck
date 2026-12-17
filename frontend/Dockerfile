FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
# --no-audit/--no-fund: niente chiamate extra al registro (in reti filtrate si bloccano e npm va in crash);
# i tentativi ripetuti assorbono le interruzioni di rete brevi.
RUN npm ci --no-audit --no-fund --fetch-retries=5 --fetch-retry-mintimeout=2000 --fetch-retry-maxtimeout=60000
COPY . .
RUN npm run build

FROM caddy:2-alpine
COPY --from=build /app/dist /srv
COPY Caddyfile /etc/caddy/Caddyfile
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
EXPOSE 80 443 443/udp
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
