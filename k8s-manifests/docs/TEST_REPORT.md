# TEST_REPORT — feature isolation và Terraform

29/11/2026 (Asia/Saigon). Branch feat/eks-argo-rollouts-cicd; HEAD đầu lượt 07e1528.
Không push/merge/AWS plan/apply/destroy/ECR publish/EKS deploy. Không đọc credentials,
kubeconfig hoặc Terraform state của người dùng trong static checks.

## Kết quả thật

| Kiểm tra | Phương pháp | Kết quả |
|---|---|---|
| Terraform format | fmt -recursive terraform; fmt -check -recursive terraform | PASS |
| Core feature | Init backend=false; validate -no-color trong scratch | PASS |
| Add-ons feature | Tương tự, validate lại sau password YAML encoding | PASS |
| Dev | Init backend=false và validate trong scratch | PASS |
| Workflow syntax | Actionlint 1.7.12 cho hai workflows | PASS, exit 0 |
| Cross-references/contracts | tests/validate.py | PASS, 11 app objects và hai branch-aware workflows |
| Python regression | unittest discover -s k8s-manifests/tests -p test_*.py -v | PASS, 55 tests, 55.587 giây (full suite cuối sau mandatory branch/receipt guards) |
| Kiểm tra sau chỉnh scope Environment | Discover riêng test_contracts.py, validate.py và actionlint sau chuyển vars xuống step env | PASS 6/6 contracts, lint/validator pass; không cần lặp full suite |
| Feature rendered schemas | Fixture lab prefix + schema_check.py | PASS, 9 standard + 2 Rollouts, 0 invalid/error/skipped |

Terraform scratch: C:\Users\capta\AppData\Local\Temp\nt548-feature-validate-ahdmmmj1.
Chỉ copy .tf và YAML/JSON templates; không state/tfvars/credentials, không migration.
Provider binaries có chữ ký HashiCorp, cache trong scratch, không cài toàn hệ thống.
Lockfiles về repo chỉ chứa versions/checksums: AWS 5.100.0, Helm 2.17.0, Kubernetes
2.38.0. CLI Terraform 1.17.1 Windows AMD64. Validate không chứng minh IAM/quota/runtime.

Render fixture account 123456789012, SHA 40 ký tự b là dữ liệu test, không image thật.
Kubeconform 0.8.0/Kubernetes schema 1.34.0. Rollout CRD v1.7.2 SHA256:
11dadf348af80aa67b0a139f440427974c02a6ec76d473841ebdc21af66d6cee.
RBAC 8 objects đã pass schema ở lượt trước, không đổi lượt này; không lặp Docker tests.

## Regression trọng tâm

Local bare remotes chứng minh writer feature update đúng feature ref/prefix, main SHA
không đổi; main images bị từ chối trên feature. Race/non-fast-forward retry/stale
source/protection denial/no-force/no-diff/dirty-file/bootstrap preservation vẫn pass.
Chỉ commit/push trong temporary repositories fixture, không repository dự án/GitHub.

Branch policy kiểm tra ref/target, unknown branch, ECR/cluster separation hai chiều,
push deploy-existing trước khi có default workflow, PR chỉ checks, publisher/writer account mismatch hoặc receipt rỗng bị từ chối, single-component
request không vô tình publish component kia. Cloud guard tests là mock, không xác
minh AWS/EKS authorization hoặc network thật. Không dùng synthetic tests làm evidence cloud.

## Chưa thực hiện

| Hạng mục | Trạng thái |
|---|---|
| Terraform plan/apply core/add-ons trên account thật | NOT RUN: cần account/ARN/CIDRs/budget và duyệt |
| STS/gh Secret updates, GitHub settings | NOT RUN: helpers chỉ được chuẩn bị |
| Branch push/GitHub checks/build/publish/writer thật | NOT RUN: chưa được phép |
| EKS preflight/server dry-run/apply/public smoke | NOT RUN: chờ infra/quyền/approval |
| Canary traffic/Blue-Green promote/abort/rollback | NOT RUN: cần V1/V2 thật, manual approvals |
| Analysis/auto-abort | BLOCKED: Minh chưa cung cấp interface/template thật |
| Cleanup lab | NOT RUN: phê duyệt riêng |

Kết quả frontend build, backend 23 unit tests và 10 Jest/seed guards cũ không được
báo là chạy lại lượt này. RUNBOOK E01–E15 nêu ảnh cần chụp thật; chưa có cloud evidence,
không tuyên bố toàn hệ thống E2E VERIFIED.
