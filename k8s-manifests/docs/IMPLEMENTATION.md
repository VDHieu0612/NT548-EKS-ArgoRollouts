# Implementation — feature branch và hạ tầng lab riêng

Cập nhật 29/11/2026. Tiếp tục trên feat/eks-argo-rollouts-cicd, không tạo nhánh dự án
khác, không push/merge/apply/destroy/ECR publish/EKS deploy trong lượt này. Cấu hình
chuẩn bị triển khai/kiểm thử feature không cần merge main; cloud vẫn NOT RUN.

## 1. Terraform theo ownership

- feature/core: VPC 10.48.0.0/16, NAT, ECR nt548-rollouts-lab/* immutable, EKS
  nt548-rollouts-lab-cluster/Kubernetes 1.34/AL2023 AMD64/hai nodes, access entries và
  IAM policies lab. Tạo CI role trust provisioner mặc định; existing principal chỉ
  gắn policies khi opt-in. Hai principals phải khác nhau, cùng account trong provider allowlist.
- feature/addons: đọc chính local state core; quản lý một release mỗi controller/
  monitoring, namespace app và RBAC. Plan sau core apply vì Kubernetes provider cần API.
  Grafana sensitive variable, YAML encoding tránh lỗi Helm comma escaping.
- Hai states feature-core.tfstate/feature-addons.tfstate tách dev. Không copy/migrate/
  import shared state. Init/validate của agent chỉ ở scratch, backend disabled.
- Modules EKS thêm auth/access/AMI/CIDR opt-in; defaults giữ CONFIG_MAP/creator admin/
  empty principals cho dev. Feature dùng API_AND_CONFIG_MAP, explicit provisioner admin
  entry, CI group nt548-deployer; CI không cluster-admin/quyền đọc Secret.
- ECR thêm tagged-retention switch; feature giữ SHA tags, chỉ expire untagged 7 ngày.
  Dev giữ legacy lifecycle nếu chưa có phê duyệt thay đổi riêng.
- VPC sửa mapping multi-NAT và disable-NAT; single-NAT default không đổi hành vi.
- Dev nhận compatibility chart ingress-nginx 4.15.1 và provider lock; không apply dev.
  Review thay đổi theo TERRAFORM_PROPOSAL.md.

Provider locks: AWS 5.100.0, Helm 2.17.0, Kubernetes 2.38.0. Không thêm Argo CD,
service mesh, PVC hoặc controller trùng. Retirement ingress-nginx vẫn là giới hạn lab.

## 2. Branch/environment isolation

Allowlist main và feat/eks-argo-rollouts-cicd. Ref nguồn đi xuyên request/check/publish/
writer/deploy; PR chỉ checks, không secrets. Writer fetch refs/heads/BRANCH vào remote
tracking tương ứng và push HEAD:refs/heads/BRANCH, retry có hạn, không force. Feature
không dùng ECR nt548 hoặc cluster dev; main không dùng cluster feature. Feature cluster
cần IsolationScope/DeploymentBranch tags đúng.

| Branch | ECR prefix | Protected Environments | Repo gates |
|---|---|---|---|
| main | nt548 | aws-publish, manifest-write, eks-app | AWS_PUBLISH_ENABLED, MANIFEST_PUSH_ENABLED, CD_ENABLED |
| feature | nt548-rollouts-lab | feature-aws-publish, feature-manifest-write, feature-eks-app | FEATURE_AWS_PUBLISH_ENABLED, FEATURE_MANIFEST_PUSH_ENABLED, FEATURE_CD_ENABLED |

Account/cluster/ECR vars lấy ở step env của lệnh cloud sau gán Environment, không global/job env
scope hoặc fallback feature flag sang main. Publish concurrency component/branch/SHA;
deploy concurrency theo branch, reconcile cả hai components từ latest source HEAD.
Pending jobs coalesce không mất component; không cancel run đang chạy hoặc vượt pause.

## 3. Trigger trước khi có workflow trên default

workflow_dispatch cần workflow trên default; --ref không vượt giới hạn này. Push
trigger đọc branch-local config/ci-request.json. read_request job dùng stdlib, không
pip/YAML/secrets. request_run đổi mode + nonce trên branch đang checkout, không commit/
push/đổi branch; component còn lại về checks. Feature default checks, main release;
cloud luôn cần đúng flags/reviewers. Modes: checks, bootstrap, release, deploy-existing.

Không đổi default branch, repository_dispatch/PAT hoặc merge main chỉ để trigger.
Bot push GITHUB_TOKEN không được giả định sẽ chạy CD khác; deploy nối trực tiếp trong
job graph. Image tag vẫn source SHA đã build, không bot commit SHA. Publisher truyền thêm hash
ECR repository; writer kiểm tra account/prefix của Environment mình khớp publisher
trước khi ghi Git. Không truyền URI chứa masked account qua job output; thiếu receipt phải fail.

## 4. App và quality gates

Sáu app manifests giữ namespace app, Mongo một replica/emptyDir/ClusterIP, /api không
rewrite, backend Canary 10/30/60/100 manual pause, frontend manual Blue-Green. Renderer
kiểm tra account/ECR prefix/SHA, APP_VERSION theo image, từ chối missing tokens/auth
URI plain text. Không apply source placeholders hoặc tự cài controller/analysis giả.

Checks giữ full backend npm test với Mongo fixture/Jest summary guard, frontend build,
schema/cross-references/lint. Publisher build từ committed archive, loại env/local DB/
node_modules, refuse existing SHA tags. Deploy preflight account/EKS/network/RBAC/
controller/LB, server dry-run, seed khi rỗng, wait revision và public smoke. Không tự
promote, clear pause hoặc rollback.

Helpers mới: prepare_lab.py (nonsecret local inputs), refresh_feature_secrets.py
(preview mặc định, --apply mới STS/gh Secret stdin), request_run/read_request.py và
branch_policy.py. Không helper nào được chạy để tạo cloud resources/Secrets trong
lượt này. Source app/Dockerfile/monitoring không đổi; auth UI theo giới hạn source cũ.
Hướng dẫn từ account trống và evidence nằm ở [RUNBOOK.md](RUNBOOK.md).
