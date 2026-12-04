# Implementation — Terraform dev thống nhất và CI/CD OIDC

Cập nhật 04/12/2026. Thực hiện thay đổi local theo yêu cầu nhóm, không thao tác AWS,
GitHub Settings, state migration hoặc push/merge. Audit có sẵn giữ nguyên.

## 1. Thay đổi và lý do

| Nhóm | Thay đổi cuối | Lý do |
|---|---|---|
| Terraform | Từ dev gộp + feature riêng thành dev/core + dev/addons | Một cluster/state set chung, tái dùng cấu hình đã cải tiến |
| Network/ECR | Giữ 10.0.0.0/16, subnet .1/.2/.10/.20 /24 và nt548/backend/frontend | Giữ interface nhóm đã chốt; giữ frontend/backend index cũ |
| IAM/OIDC | Hai roles, policies và boundaries riêng; exact repo/Environment/audience | Không dùng role kết hợp hoặc phát hành AWS credentials thủ công |
| EKS/RBAC | Provisioner admin; chỉ Deployer group nt548-deployer, Publisher không entry | Tách build/publish khỏi quyền cluster |
| CI/CD | Feature/PR checks-only; main publish/deploy, đúng hai dev Environments | Public repo chỉ được cấp cloud quyền trong luồng được bảo vệ |
| Writer | Không Environment; MANIFEST_PUSH_ENABLED độc lập publish | Hỗ trợ main required PR mà không nới protection |
| Concurrency | Cùng group nt548-dev-app ở hai deploy jobs | Không apply chung resources đồng thời; reconcile latest cả hai apps |
| IAM cá nhân | Retarget policies/helper sang dev, bỏ issuer/boundary chung | Không để tooling đi kèm còn triển khai kiến trúc feature cũ |
| Kiểm tra | Terraform mock tests, IAM negative cases, workflow mutation tests, infra CI | Xác minh kiến trúc mới và giữ regression guards |
| Tài liệu | Cập nhật các tài liệu hiện có; runbook chứa Settings/triển khai/destroy | Một nguồn hướng dẫn vận hành nhất quán |

## 2. Cải tiến giữ lại

- Core/Add-ons tách; locks/provider/chart pins, timeout/wait, Grafana sensitive input
  tối thiểu 12 ký tự/YAML encoding; bỏ default password từ dev cũ.
- Account allowlist, IAM principal validation, API CIDRs explicit, AL2023 AMD64 private
  nodes, bootstrap creator admin tắt và Access Entries có quyền rõ ràng.
- VPC fixes cho single/multi/no-NAT; ECR immutable, scan, SHA retention và không force_delete.
- Namespace/RBAC do Add-ons quản lý, CI không tạo quyền/đọc Secrets; mỗi role có boundary.
- Source SHA archive build loại env/runtime data, immutable-tag refusal, repository receipt.
- Writer edit một scalar, giữ comments/CRLF, ancestry/stale/dirty checks, race retry,
  no-diff và branch protection fail rõ; không force push.
- Render/preflight/network/controller/RBAC/LB checks, server dry-run, paused/aborted
  revision guard, seed khi rỗng, wait revision/public smoke, promotion/rollback thủ công.
- Backend Canary 10/30/60/100, frontend manual Blue-Green, history và preview bridge;
  Jest false-green/seed boundaries và schema validation không skip custom resources.

Không đổi app/Dockerfiles hoặc tự tạo AnalysisTemplate/Argo CD. Manifests giữ tokens
bootstrap; renderer/writer dựng image đúng nt548/* nên không cần hardcode account/SHA.

## 3. State và quyền cần người vận hành xác nhận

Không thấy state tại các đường dẫn chuẩn cũ/mới trong checkout, nhưng AWS và state ngoài
repo chưa được xác minh. Không có migration/import/state commands hoặc cleanup. Hiếu
cần xác nhận ownership trước plan mới; giữ tên ECR không giữ images sau recreate. Core
cần admin IAM/OIDC/access; Add-ons cần provisioner quản trị Kubernetes và mạng runner
phải nằm trong CIDRs được duyệt. Existing account-wide OIDC provider dùng input ARN,
không nhận ownership tự động. Nếu từng dùng default Grafana password cũ, operator cần
đổi password trong môi trường thực bằng quy trình bảo mật của nhóm.

[RUNBOOK](RUNBOOK.md) chứa đầy đủ bảng GitHub Settings (name/location/output/purpose/
recreate), branch restrictions, workflow permissions, required-PR writer fallback,
thứ tự Core → Add-ons → bootstrap → deploy-existing → release/demo và app → Add-ons/LB
→ Core destroy. [TEST_REPORT](TEST_REPORT.md) ghi kết quả local và AWS NOT RUN.

## Final review bổ sung

- .gitignore: sửa pattern tfvars có inline comment, bảo vệ env variants/plan files và
  giữ examples/locks; regression tests không tạo secret files hoặc thay Git index.
- cloud.py: thêm diagnostic DNS/TCP443/TLS verified trước kubectl; không đổi networking.
- Hai deploy jobs đổi always() sang !cancelled(), chặn tiếp tục deploy run đã hủy nhưng
  vẫn giữ deploy-existing khi manifest skip; có negative contract regression.
- Infra CI thêm path .gitignore và test ignore rules. Toàn bộ Python regression hiện
  76 tests; Terraform validate và 10 mock tests, IAM 55 cases/lint pass lại sau review.
- RUNBOOK bổ sung so sánh networking, phương án demo public+private API với CIDR do
  owner phê duyệt, Settings cuối, timeout troubleshooting và EKS extended-support cost.
- TEST_REPORT ghi secret scan đã che giá trị và lịch sử default Grafana; PROGRESS ghi
  checklist Monitoring. Không tích hợp hoặc sửa file Monitoring của Minh.
- Source có thể commit độc lập sau review; deploy thật còn các prerequisites account/
  state/network/Settings/budget/credential rotation trong runbook.

## 4. Danh sách file của lần bàn giao

Danh sách bên dưới lấy từ working tree so với HEAD, phân biệt thêm/sửa/xóa; các cặp
source Terraform cũ/mới là chuyển vị trí có chỉnh nội dung, chưa stage nên Git hiển thị
D/A. Không liệt kê audit untracked đã có trước phiên này. Không bao gồm ignored
state/inputs/runtime reports; những file đó không được coi là source bàn giao.

| Trạng thái | File |
|---|---|
| Sửa | `.github/workflows/ci-backend.yml` |
| Sửa | `.github/workflows/ci-frontend.yml` |
| Sửa | `.gitignore` |
| Sửa | `AGENT_IMPLEMENTATION_GUIDE.md` |
| Sửa | `README.md` |
| Sửa | `iam-personal/HUONG_DAN.txt` |
| Sửa | `iam-personal/build_policies.py` |
| Sửa | `iam-personal/policies/bootstrap-eks-access-ADMIN-ONLY.json` |
| Sửa | `iam-personal/policies/bootstrap-iam-ADMIN-ONLY.json` |
| Xóa | `iam-personal/policies/ci-credential-issuer.json` |
| Sửa | `iam-personal/policies/ci-deployer.json` |
| Sửa | `iam-personal/policies/ci-publisher.json` |
| Xóa | `iam-personal/policies/ci-role-boundary.json` |
| Sửa | `iam-personal/policies/cleanup-ecr-images-ADMIN-ONLY.json` |
| Sửa | `iam-personal/policies/provisioner-eks-ecr.json` |
| Sửa | `iam-personal/policies/provisioner-guardrails.json` |
| Sửa | `iam-personal/policies/provisioner-network.json` |
| Sửa | `iam-personal/policies/provisioner-read.json` |
| Sửa | `iam-personal/prepare_personal.py` |
| Sửa | `iam-personal/trust/ci-role-trust.example.json` |
| Sửa | `iam-personal/validate_policies.py` |
| Sửa | `k8s-manifests/access/iam-deployer.example.json` |
| Sửa | `k8s-manifests/access/iam-publisher.example.json` |
| Sửa | `k8s-manifests/config/ci-request.json` |
| Xóa | `k8s-manifests/config/environment.feature.example.json` |
| Sửa | `k8s-manifests/docs/IMPLEMENTATION.md` |
| Sửa | `k8s-manifests/docs/PROGRESS_AND_NEXT_STEPS.md` |
| Sửa | `k8s-manifests/docs/RUNBOOK.md` |
| Sửa | `k8s-manifests/docs/TERRAFORM_PROPOSAL.md` |
| Sửa | `k8s-manifests/docs/TEST_REPORT.md` |
| Sửa | `k8s-manifests/scripts/branch_policy.py` |
| Sửa | `k8s-manifests/scripts/cloud.py` |
| Sửa | `k8s-manifests/scripts/common.py` |
| Xóa | `k8s-manifests/scripts/prepare_lab.py` |
| Sửa | `k8s-manifests/scripts/read_request.py` |
| Xóa | `k8s-manifests/scripts/refresh_feature_secrets.py` |
| Sửa | `k8s-manifests/tests/test_branch_policy.py` |
| Sửa | `k8s-manifests/tests/test_contracts.py` |
| Sửa | `k8s-manifests/tests/test_git_writer.py` |
| Sửa | `k8s-manifests/tests/update_image.py` |
| Sửa | `k8s-manifests/tests/validate.py` |
| Xóa | `terraform/environments/dev/.terraform.lock.hcl` |
| Xóa | `terraform/environments/dev/main.tf` |
| Xóa | `terraform/environments/dev/outputs.tf` |
| Xóa | `terraform/environments/dev/providers.tf` |
| Xóa | `terraform/environments/dev/variables.tf` |
| Xóa | `terraform/environments/feature/addons/.terraform.lock.hcl` |
| Xóa | `terraform/environments/feature/addons/access.tf` |
| Xóa | `terraform/environments/feature/addons/main.tf` |
| Xóa | `terraform/environments/feature/addons/providers.tf` |
| Xóa | `terraform/environments/feature/core/.terraform.lock.hcl` |
| Xóa | `terraform/environments/feature/core/iam.tf` |
| Xóa | `terraform/environments/feature/core/main.tf` |
| Xóa | `terraform/environments/feature/core/outputs.tf` |
| Xóa | `terraform/environments/feature/core/providers.tf` |
| Xóa | `terraform/environments/feature/core/variables.tf` |
| Sửa | `terraform/modules/eks/outputs.tf` |
| Thêm | `.github/workflows/ci-infrastructure.yml` |
| Thêm | `iam-personal/policies/ci-deployer-boundary.json` |
| Thêm | `iam-personal/policies/ci-publisher-boundary.json` |
| Thêm | `k8s-manifests/scripts/prepare_dev.py` |
| Thêm | `k8s-manifests/tests/check_terraform.py` |
| Thêm | `k8s-manifests/tests/test_endpoint_probe.py` |
| Thêm | `k8s-manifests/tests/test_iam.py` |
| Thêm | `k8s-manifests/tests/test_secret_ignores.py` |
| Thêm | `terraform/environments/dev/addons/.terraform.lock.hcl` |
| Thêm | `terraform/environments/dev/addons/access.tf` |
| Thêm | `terraform/environments/dev/addons/main.tf` |
| Thêm | `terraform/environments/dev/addons/providers.tf` |
| Thêm | `terraform/environments/dev/core/.terraform.lock.hcl` |
| Thêm | `terraform/environments/dev/core/iam.tf` |
| Thêm | `terraform/environments/dev/core/main.tf` |
| Thêm | `terraform/environments/dev/core/outputs.tf` |
| Thêm | `terraform/environments/dev/core/providers.tf` |
| Thêm | `terraform/environments/dev/core/tests/architecture.tftest.hcl` |
| Thêm | `terraform/environments/dev/core/variables.tf` |
