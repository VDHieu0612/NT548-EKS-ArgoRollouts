# NT548 — Canary & Blue-Green Deployment trên AWS EKS với Argo Rollouts

> **Môn học:** NT548 - Công nghệ DevOps và Ứng dụng | UIT, lớp NT548.R11  
> **Giảng viên hướng dẫn:** ThS. Lê Anh Tuấn  

### 👥 Thành viên nhóm thực hiện

| STT | Họ và Tên | MSSV | Vai trò chính |
|:---:|:---|:---:|:---|
| 1 | **Võ Duy Hiếu (Leader)** | `23520498` | Quản lý dự án, CI/CD & Progressive Delivery Lead |
| 2 | **Cam Hồng Mạnh** | `23520914` | Hạ tầng AWS EKS & IaC Terraform |
| 3 | **Lê Đoàn Phúc Thanh** | `24520030` | Microservices Development & Containerization |
| 4 | **Hoàng Lê Nhật Minh** | `23520926` | Monitoring (Prometheus & Grafana) & Load Testing |

Hệ thống triển khai Progressive Delivery (Canary + Blue-Green) tự động cho ứng dụng Microservices trên AWS EKS, tích hợp Argo Rollouts để phân phối traffic từng bước và Prometheus để giám sát + tự động rollback.

---

## Kiến trúc tổng thể

```
Developer
   │ git push
   ▼
GitHub Actions (CI/CD)
   ├─ Test (Jest / React)
   ├─ Build Docker image
   ├─ Push → Amazon ECR
   └─ Update k8s-manifests image tag
              │
              ▼ (GitOps trigger)
   ┌──────────────────────────────────────────────┐
   │              Amazon EKS Cluster              │
   │                                              │
   │   ┌──────────────┐   ┌──────────────────┐   │
   │   │  Argo Rollouts│   │   Prometheus +   │   │
   │   │  Controller   │◄──│   Grafana        │   │
   │   └──────┬───────┘   └──────────────────┘   │
   │          │                                   │
   │   ┌──────▼──────────────────────────────┐   │
   │   │          App Namespace              │   │
   │   │                                     │   │
   │   │  Frontend (Blue-Green)              │   │
   │   │  ┌─────────┐    ┌─────────┐        │   │
   │   │  │  Blue   │    │  Green  │        │   │
   │   │  │(active) │    │(preview)│        │   │
   │   │  └─────────┘    └─────────┘        │   │
   │   │                                     │   │
   │   │  Backend (Canary)                   │   │
   │   │  ┌──────────────┬──────────┐        │   │
   │   │  │  Stable 90% │ Canary   │        │   │
   │   │  │             │  10%     │        │   │
   │   │  └──────────────┴──────────┘        │   │
   │   └─────────────────────────────────────┘   │
   │                                              │
   │          AWS ALB (Ingress Controller)         │
   └──────────────────────────────────────────────┘
              │
              ▼
           Users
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

# Cấu hình AWS credentials (Learner Lab: copy từ AWS Details)
aws configure
# hoặc export trực tiếp:
# export AWS_ACCESS_KEY_ID=...
# export AWS_SECRET_ACCESS_KEY=...
# export AWS_SESSION_TOKEN=...
```

### 2. Provision hạ tầng bằng Terraform

```bash
cd terraform/environments/dev

# Tạo file tfvars từ example
cp terraform.tfvars.example terraform.tfvars
# Chỉnh sửa terraform.tfvars với giá trị thực tế

terraform init
terraform plan
terraform apply -auto-approve
```

> **Lưu ý:** `terraform apply` mất ~15–20 phút để tạo EKS cluster.

### 3. Cập nhật kubeconfig

```bash
# Lấy command từ Terraform output
terraform output kubeconfig_command
# Thực thi: aws eks update-kubeconfig --name nt548-dev --region us-east-1

kubectl get nodes  # Kiểm tra nodes đã Ready
```

### 4. Cài Argo Rollouts CLI plugin

```bash
kubectl argo rollouts version
# Nếu chưa có: https://argoproj.github.io/argo-rollouts/installation/#kubectl-plugin-installation
```

### 5. Deploy app và rollouts

```bash
# Tạo namespace
kubectl create namespace app

# Apply services và rollouts
kubectl apply -f k8s-manifests/services/services.yaml
kubectl apply -f monitoring/analysis-templates/success-rate-analysis.yaml
kubectl apply -f k8s-manifests/rollouts/backend-canary.yaml
kubectl apply -f k8s-manifests/rollouts/frontend-bluegreen.yaml
```

### 6. Theo dõi rollout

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
              ├─ npm test (Jest)
              ├─ docker build
              ├─ docker push → ECR
              └─ Update image tag in k8s-manifests/rollouts/*.yaml
                              │
                              ▼ (Kubernetes detects change)
                    Argo Rollouts Controller
                              │
                    ┌─────────▼──────────────┐
                    │   Canary/Blue-Green     │
                    │   Step progression      │
                    │   AnalysisRun (Prometheus)
                    │   Auto rollback if fail │
                    └─────────────────────────┘
```

**GitHub Secrets cần thiết** (Settings → Secrets → Actions):
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`
- `AWS_SESSION_TOKEN` *(Learner Lab)*

---

## Lệnh Argo Rollouts thường dùng

```bash
# Xem trạng thái rollout
kubectl argo rollouts get rollout backend -n app

# Promote thủ công (tiếp tục sang step tiếp theo / 100%)
kubectl argo rollouts promote backend -n app

# Abort rollout (rollback ngay)
kubectl argo rollouts abort backend -n app

# Retry sau khi abort
kubectl argo rollouts retry rollout backend -n app
```

---

## Giám sát

- **Grafana**: `kubectl port-forward svc/prometheus-grafana 3000:80 -n monitoring`
  - URL: http://localhost:3000 | admin / `<grafana_admin_password>`
- **Prometheus**: `kubectl port-forward svc/prometheus-operated 9090 -n monitoring`
  - URL: http://localhost:9090
- **Argo Rollouts Dashboard**: `kubectl argo rollouts dashboard`
  - URL: http://localhost:3100

---

## Dọn dẹp hạ tầng

```bash
# Xóa K8s resources trước
kubectl delete -f k8s-manifests/ -R -n app

# Destroy toàn bộ AWS infrastructure
cd terraform/environments/dev
terraform destroy -auto-approve
```

> ⚠️ **Luôn destroy sau khi demo** — EKS + NAT Gateway tính phí theo giờ.

