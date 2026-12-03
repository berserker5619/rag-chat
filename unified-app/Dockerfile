FROM node:22-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --legacy-peer-deps

COPY . .

# Build all 3 persona SPAs pointed at local unified-api (http://localhost:3001)
RUN npx ng build --configuration=development --optimization --output-hashing=all --source-map=false --output-path=dist/darkarchive \
 && npx ng build --configuration=otakuai     --optimization --output-hashing=all --source-map=false --output-path=dist/otakuai \
 && npx ng build --configuration=omniverse   --optimization --output-hashing=all --source-map=false --output-path=dist/omniverse

FROM nginxinc/nginx-unprivileged:alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist/darkarchive /usr/share/nginx/html/darkarchive
COPY --from=builder /app/dist/otakuai     /usr/share/nginx/html/otakuai
COPY --from=builder /app/dist/omniverse   /usr/share/nginx/html/omniverse

EXPOSE 8100 8101 8102

HEALTHCHECK --interval=15s --timeout=5s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8100/ >/dev/null 2>&1 \
   && wget -qO- http://127.0.0.1:8101/ >/dev/null 2>&1 \
   && wget -qO- http://127.0.0.1:8102/ >/dev/null 2>&1 || exit 1
