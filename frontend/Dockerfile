# 阶段 1：Node 20 构建静态产物（仅构建期使用，不进入运行镜像）
FROM node:20-alpine AS build
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY tsconfig.json vite.config.ts index.html ./
COPY src ./src
RUN npm run build

# 阶段 2：Nginx 1.27 托管静态文件并反代 /api/ 到 backend:8000
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
