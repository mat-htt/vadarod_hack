# Фронт: сборка Vite и раздача статики через nginx. /api проксируется в агента.
FROM node:20-alpine AS build
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
# Фронт импортирует примеры событий из ../contracts/fixtures (режим заглушек).
COPY contracts /src/contracts
RUN npm run build

FROM nginx:1.27-alpine
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/web/dist /usr/share/nginx/html
EXPOSE 80
