FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --fetch-retries=5 --no-audit --no-fund
COPY . .
# user: trang người dùng, admin: trang quản lý
ARG SITE=user
RUN SITE=$SITE npm run build && if [ "$SITE" = admin ]; then mv dist/admin.html dist/index.html; fi
FROM nginx:alpine
ARG SITE=user
COPY nginx.common.conf /etc/nginx/common.conf
COPY nginx.${SITE}.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --start-interval=2s --retries=3 \
    CMD wget -qO /dev/null http://127.0.0.1/ || exit 1
