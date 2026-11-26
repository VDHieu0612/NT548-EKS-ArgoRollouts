# -------- Stage 1: Build React SPA --------
FROM node:20-alpine AS builder
WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY . .

# Mặc định để trống để gọi đường dẫn tương đối (/api/...) qua Nginx Ingress trên EKS
ARG VITE_API_PATH=""
ENV VITE_API_PATH=$VITE_API_PATH

RUN npm run build

# -------- Stage 2: Production Nginx --------
FROM nginx:alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
