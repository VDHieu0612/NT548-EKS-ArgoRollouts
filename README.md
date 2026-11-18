# NT548 — Canary & Blue-Green Deployment trên AWS EKS với Argo Rollouts

> **Môn học:** NT548 - Công nghệ DevOps và Ứng dụng | UIT, lớp NT548.R11  
> **Giảng viên hướng dẫn:** ThS. Lê Anh Tuấn  

### 👥 Thành viên nhóm thực hiện

| STT | Họ và Tên | MSSV | Vai trò chính |
|:---:|:---|:---:|:---|
| 1 | **Võ Duy Hiếu (Leader)** | `23520498` | Quản trị dự án & Hạ tầng AWS EKS (IaC Terraform) |
| 2 | **Cam Hồng Mạnh** | `23520914` | CI/CD Pipeline (GitHub Actions) & Argo Rollouts |
| 3 | **Lê Đoàn Phúc Thanh** | `24520030` | Containerization (Docker, ECR) & K8s Architecture |
| 4 | **Hoàng Lê Nhật Minh** | `23520926` | Monitoring (Prometheus & Grafana) & Load Testing |

Hệ thống triển khai Progressive Delivery (Canary + Blue-Green) tự động cho ứng dụng Microservices trên AWS EKS, tích hợp Argo Rollouts để phân phối traffic từng bước và Prometheus để giám sát + tự động rollback.

---

## Kiến trúc tổng thể

```
Developer
   │ git push
   ▼
GitHub Actions (CI/CD)
   ├─ Test (Jest / Unit Test)
   ├─ Build Docker image
   ├─ Push → Amazon ECR
   └─ Update k8s-manifests image tag
              │
              ▼ (GitOps trigger)
   ┌──────────────────────────────────────────────┐
   │              Amazon EKS Cluster              │
   │                                              │
   │   ┌──────────────┐   ┌──────────────────┐    │
   │   │ Argo Rollouts│   │   Prometheus +   │    │
   │   │ Controller   │◄──│   Grafana        │    │
   │   └──────┬───────┘   └──────────────────┘    │
   │          │                                   │
   │   ┌──────▼──────────────────────────────┐    │
   │   │          App Namespace              │    │
   │   │                                     │    │
   │   │  Frontend (Blue-Green)              │    │
   │   │  ┌─────────┐    ┌─────────┐         │    │
   │   │  │  Blue   │    │  Green  │         │    │
   │   │  │(active) │    │(preview)│         │    │
   │   │  └─────────┘    └─────────┘         │    │
   │   │                                     │    │
   │   │  Backend (Canary)                   │    │
   │   │  ┌──────────────┬──────────┐        │    │
   │   │  │  Stable 90%  │ Canary   │        │    │
   │   │  │              │  10%     │        │    │
   │   │  └──────────────┴──────────┘        │    │
   │   └─────────────────────────────────────┘    │
   │                                              │
   │          AWS ALB (Ingress Controller)        │
   └──────────────────────────────────────────────┘
              │
              ▼
            Users
```

---

## Cấu trúc thư mục dự án

```
NT548-EKS-ArgoRollouts/
├── app/                          # Ứng dụng Node.js (Do Phúc Thanh phụ trách)
│   ├── src/                      # Source code (API Express, /metrics, /health)
│   ├── Dockerfile                # Dockerfile đóng gói ứng dụng (multi-stage build)
│   └── package.json
│
├── terraform/                    # Hạ tầng dưới dạng mã (IaC - Do Duy Hiếu phụ trách)
│   ├── modules/
│   │   ├── vpc/                  # Mạng VPC, Public/Private Subnets, NAT Gateway
│   │   ├── ecr/                  # Amazon ECR Repository lưu trữ Docker image
│   │   └── eks/                  # Cụm Amazon EKS Cluster & Node Group
│   └── environments/
│       └── dev/                  # Cấu hình môi trường dev (main.tf, variables.tf, ...)
│
├── k8s-manifests/                # Cấu hình Kubernetes & Argo Rollouts
│   ├── base/                     # Namespace, Ingress
│   ├── rollouts/                 # Canary & Blue-Green Rollout manifests (Do Hồng Mạnh phụ trách)
│   └── services/                 # K8s Services (Stable, Canary, Active, Preview)
│
├── monitoring/                   # Giám sát & Tự động Rollback (Do Nhật Minh phụ trách)
│   ├── analysis-templates/       # AnalysisTemplate truy vấn Prometheus để auto-rollback
│   ├── dashboards/               # Dashboard Grafana JSON
│   └── prometheus/               # ServiceMonitor cấu hình scrape metrics
│
└── .github/workflows/            # CI/CD Pipeline (GitHub Actions - Do Hồng Mạnh phụ trách)
    └── ci.yml                    # Test -> Build Docker -> Push ECR -> Update Manifest
```

---

## Điều kiện tiên quyết

| Công cụ | Phiên bản | Cài đặt |
|---|---|---|
| AWS CLI | v2 | [docs.aws.amazon.com](https://docs.aws.amazon.com/cli/latest/userguide/install-cliv2.html) |
| Terraform | ≥ 1.9 | [developer.hashicorp.com](https://developer.hashicorp.com/terraform/install) |
| kubectl | ≥ 1.30 | [kubernetes.io](https://kubernetes.io/docs/tasks/tools/) |
| Argo Rollouts CLI | latest | `kubectl argo rollouts` plugin |
| Docker | latest | [docs.docker.com](https://docs.docker.com/get-docker/) |
| Node.js | ≥ 20 | [nodejs.org](https://nodejs.org) |

---

## Hướng dẫn triển khai

### 1. Clone & cấu hình credentials

```bash
git clone https://github.com/VDHieu0612/NT548-EKS-ArgoRollouts.git
cd NT548-EKS-ArgoRollouts

# Cấu hình AWS credentials
aws configure
```

### 2. Khởi tạo hạ tầng bằng Terraform (VPC, ECR, EKS)

```bash
cd terraform/environments/dev

terraform init
terraform plan
terraform apply
```

> **Lưu ý:** Quá trình tạo EKS cluster mất ~15–20 phút.

### 3. Cập nhật kubeconfig

```bash
aws eks update-kubeconfig --name nt548-dev --region us-east-1

kubectl get nodes  # Kiểm tra các nodes đã Ready
```

### 4. Deploy ứng dụng & Argo Rollouts

```bash
# Tạo namespace
kubectl create namespace app

# Apply services và rollouts
kubectl apply -f k8s-manifests/services/
kubectl apply -f monitoring/analysis-templates/
kubectl apply -f k8s-manifests/rollouts/
```

### 5. Theo dõi tiến trình Rollout

```bash
# Xem trạng thái realtime trong terminal
kubectl argo rollouts get rollout backend -n app --watch

# Mở Argo Rollouts Dashboard (web UI)
kubectl argo rollouts dashboard
# Truy cập: http://localhost:3100
```

---

## Quy trình CI/CD

```
git push → GitHub Actions
              ├─ Test (npm test / Jest)
              ├─ Docker Build
              ├─ Docker Push → Amazon ECR
              └─ Update image tag trong k8s-manifests/rollouts/*.yaml
                               │
                               ▼ (Kubernetes phát hiện phiên bản mới)
                     Argo Rollouts Controller
                               │
                     ┌─────────▼──────────────┐
                     │   Canary / Blue-Green  │
                     │   Phân luồng traffic   │
                     │   AnalysisRun (Metrics)│
                     │   Tự động Rollback     │
                     └────────────────────────┘
```

**GitHub Secrets cần thiết** (Settings → Secrets and variables → Actions):
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`

---

## Các lệnh Argo Rollouts thường dùng

```bash
# Xem trạng thái rollout
kubectl argo rollouts get rollout backend -n app

# Thăng cấp thủ công (tiếp tục sang step tiếp theo hoặc lên 100%)
kubectl argo rollouts promote backend -n app

# Hủy rollout và rollback ngay lập tức
kubectl argo rollouts abort backend -n app

# Thử lại rollout sau khi bị abort
kubectl argo rollouts retry rollout backend -n app
```

---

## Giám sát (Monitoring)

- **Grafana**: `kubectl port-forward svc/prometheus-grafana 3000:80 -n monitoring`  
  ➔ URL: `http://localhost:3000`
- **Prometheus**: `kubectl port-forward svc/prometheus-operated 9090 -n monitoring`  
  ➔ URL: `http://localhost:9090`
- **Argo Rollouts Dashboard**: `kubectl argo rollouts dashboard`  
  ➔ URL: `http://localhost:3100`

---

## Dọn dẹp hạ tầng

```bash
# Xóa tài nguyên Kubernetes trước
kubectl delete namespace app

# Hủy toàn bộ hạ tầng AWS để tránh phát sinh chi phí
cd terraform/environments/dev
terraform destroy
```

> ⚠️ **Lưu ý chi phí:** Luôn chạy `terraform destroy` khi kết thúc buổi làm việc/thực nghiệm để giải phóng NAT Gateway và EKS Cluster.
