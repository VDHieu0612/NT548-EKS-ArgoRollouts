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

Hệ thống triển khai Progressive Delivery (Canary + Blue-Green) cho ứng dụng Microservices trên AWS EKS, dùng Argo Rollouts và Prometheus. Backend đã tích hợp background analysis `success-rate`; promotion vẫn thủ công. Source/tests local đã tích hợp, auto-abort và traffic thực cần kiểm chứng EKS.

---

## Kiến trúc dev thống nhất

Nhóm sử dụng một EKS cluster trên AWS Personal. Terraform feature đã được tích hợp
vào dev, giữ VPC `10.0.0.0/16` và ECR `nt548/backend`, `nt548/frontend`.

```text
main → CI tests/build → dev-publish (OIDC Publisher) → ECR SHA image
                    → manifest writer hoặc PR được review
                    → dev-deploy (OIDC Deployer) → EKS app
                    → Argo Rollouts: backend Canary / frontend Blue-Green
```

Push trên feature branches và pull requests chạy CI, không truy cập AWS hay deploy.
Không có Argo CD: GitHub Actions chủ động apply; thay đổi file trong Git tự nó không
cập nhật cluster. MongoDB demo dùng emptyDir, không lưu dữ liệu lâu dài.

## Cấu trúc chính

| Đường dẫn | Chức năng |
|---|---|
| `app/backend`, `app/frontend` | Express API, React SPA và Dockerfiles hiện có |
| `terraform/modules` | VPC, ECR, EKS dùng chung |
| `terraform/environments/dev/core` | AWS resources, IAM/OIDC và EKS Access Entries |
| `terraform/environments/dev/addons` | Helm controllers/monitoring, namespace app và RBAC |
| `.github/workflows/ci-backend.yml`, `ci-frontend.yml` | Checks → publish → writer → deploy |
| `.github/workflows/ci-infrastructure.yml` | Terraform/IAM, schemas, Monitoring/PromQL/k6 regression; không AWS |
| `k8s-manifests` | Manifests, render/preflight/writer scripts, tests và runbook |
| `monitoring` | ServiceMonitor, success-rate analysis, dashboard và load tools của Minh |
| `iam-personal` | Bộ policies tham khảo cho admin/provisioner và kiểm tra local |

## Bắt đầu triển khai

Đọc [RUNBOOK](k8s-manifests/docs/RUNBOOK.md) theo đúng thứ tự:

1. Kiểm tra account, state và tài nguyên cũ; chốt CIDRs/mạng runner và quyền quản trị.
2. Tạo input bằng `scripts/prepare_dev.py`, review plan/apply **Core**.
3. Review plan/apply **Add-ons**, kiểm tra nodes/controllers/RBAC/LoadBalancer. Provisioner bootstrap SM/AT/dashboard theo RUNBOOK mục 4.1 trước app.
4. Hiếu cấu hình đúng hai Environments `dev-publish`, `dev-deploy`, branch restriction
   `main`, role ARNs và [bảng GitHub Settings](k8s-manifests/docs/RUNBOOK.md#5-danh-sách-github-settings-gửi-hiếu).
5. Bootstrap hai SHA images/manifests, rồi `deploy-existing`; release V2 và demo rollout.
6. Dọn ứng dụng rồi SM/AT/dashboard, destroy Add-ons, chờ LoadBalancer cleanup, rồi destroy Core theo review.

GitHub Actions dùng OIDC, không cần AWS Access Key/Secret/Session Token. Ba repository
switches `AWS_PUBLISH_ENABLED`, `MANIFEST_PUSH_ENABLED`, `CD_ENABLED` khởi đầu là `false`.
Writer không có Environment riêng. Nếu main bắt buộc PR, giữ writer tắt, publish image,
review PR cập nhật manifest rồi deploy-existing; không nới Branch Protection.

Trust OIDC dùng immutable owner ID `181483534` và repository ID `1460299634`,
vẫn ràng buộc riêng `dev-publish`/`dev-deploy`. Nếu hạ tầng đã chạy và publish bị
`AssumeRoleWithWebIdentity: AccessDenied`, làm theo [cập nhật trust hiện tại](k8s-manifests/docs/RUNBOOK.md#40-sửa-immutable-oidc-subject-trên-hạ-tầng-đang-chạy)
để review đúng hai IAM updates; không triển khai lại Core/Add-ons từ đầu.

Core state `dev-core.tfstate` và Add-ons state `dev-addons.tfstate` là local, workspace
`default`, có người quản lý/backup chung. Không chạy root dev cũ hoặc dùng state trống để
nhận tài nguyên đang tồn tại. Giữ tên ECR không đồng nghĩa giữ images sau destroy/recreate.

## Kiểm tra local

```powershell
python -m pip install -r k8s-manifests/tests/requirements.txt
python -B k8s-manifests/tests/validate.py
python -B -m unittest discover -s k8s-manifests/tests -p 'test_*.py' -v
python -B k8s-manifests/tests/check_terraform.py
python -B monitoring/tests/validate_monitoring.py --schemas
python -B -m unittest discover -s monitoring/tests -p 'test_*.py' -v
# Docker images theo monitoring/README.md:
python -B monitoring/tests/promql_test.py
python -B monitoring/tests/k6_smoke_test.py
```

Terraform helper chỉ init backend=false/validate và mocked plan tests trong bản sao
source ở thư mục tạm, không đọc state/tfvars thật. Schema/Actionlint dùng pinned tools
qua `scripts/install_tools.py`; chi tiết và kết quả thực tế ở [TEST_REPORT](k8s-manifests/docs/TEST_REPORT.md).

## Tài liệu bàn giao

- [RUNBOOK](k8s-manifests/docs/RUNBOOK.md): triển khai, GitHub Settings chính xác, demo, destroy và manual tasks.
- [IMPLEMENTATION](k8s-manifests/docs/IMPLEMENTATION.md): nhóm thay đổi, cải tiến giữ lại và danh sách file.
- [TERRAFORM_PROPOSAL](k8s-manifests/docs/TERRAFORM_PROPOSAL.md): so sánh dev/feature và rủi ro state/IAM.
- [TEST_REPORT](k8s-manifests/docs/TEST_REPORT.md): bằng chứng local và phần chưa chạy AWS.
- [PROGRESS_AND_NEXT_STEPS](k8s-manifests/docs/PROGRESS_AND_NEXT_STEPS.md): các việc còn lại cho chủ repo/operator.

Cấu hình local không phải bằng chứng triển khai AWS thành công. Ingress controller giữ
pin demo đã có; giới hạn retirement, no-data fallback của analysis, cloud acceptance
chưa chạy và dữ liệu MongoDB tạm được ghi rõ trong runbook.
