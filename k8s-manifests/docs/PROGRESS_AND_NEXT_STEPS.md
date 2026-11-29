# Tiến độ — feature branch, chưa cần merge main

Cập nhật 29/11/2026. Đã làm trên feat/eks-argo-rollouts-cicd hiện tại, không tạo thêm
nhánh dự án. **Cấu hình local sẵn sàng review; ứng dụng cloud chưa E2E VERIFIED.**

## Đã hoàn thành

| Phần | Kết quả |
|---|---|
| Terraform compatibility | ingress-nginx 4.15.1 cho 1.34, dev change tách review |
| Feature isolation | Hai roots/states, VPC/EKS/ECR prefix/tags riêng |
| IAM/EKS auth | Dedicated CI role hoặc existing opt-in; explicit provisioner admin, CI scoped group |
| Namespace/RBAC | Terraform add-ons quản lý, CI không tự cấp quyền |
| ECR rollback | Feature immutable, giữ SHA tags, chỉ untagged 7 ngày |
| Branch CI/CD | Main + feature; ref xuyên suốt; feature writer không ghi main |
| Cloud safety | Feature Environments/flags riêng; account/cluster/prefix/tag guards |
| Dispatch workaround | Push control file/helper, không đổi default hoặc merge main |
| Handoff | Từ account trống → core → add-ons → GitHub settings → V1 → kiểm thử/evidence |

Quality gates/manual promotion giữ nguyên. App/Dockerfile/monitoring không đổi, không
Argo CD/controller trùng hoặc AnalysisTemplate giả. [IMPLEMENTATION.md](IMPLEMENTATION.md)
chi tiết thiết kế, [TERRAFORM_PROPOSAL.md](TERRAFORM_PROPOSAL.md) chia nhóm Terraform,
[RUNBOOK.md](RUNBOOK.md) hướng dẫn thao tác và danh sách Secrets/Variables/Environments.

## Kiểm tra

- Terraform fmt/check, validate ba roots core/add-ons/dev: PASS, scratch/backend disabled.
- Không copy/read state hoặc dùng shared backend; providers có signatures/lockfiles.
- Workflow lint, 11 objects/cross-references và branch-aware contracts: PASS.
- Full regression 55 tests: PASS. Sau chỉnh Environment vars về step scope, 6 contract
  tests và lint/validator pass; không lặp Docker hoặc integration tests ngoài scope.
- Feature render fixture: 9 Kubernetes objects + 2 Rollouts CRD v1.7.2 pass schema.
- AWS plan/apply, Actions execution, ECR/EKS/traffic/rollback thật: NOT RUN.

## Tiếp theo

1. Chọn account test/provisioner IAM ARN, quyền tạo IAM/EKS/VPC, CIDRs runner/budget.
2. Dùng prepare_lab.py tạo input; review core plan rồi phê duyệt apply.
3. Provisioner plan/apply add-ons; xác minh controllers/LB/namespace/RBAC.
4. Admin tạo ba feature Environments/reviewers/exact branch, variables từ outputs,
   Secrets tạm của CI role. Helper refresh_feature_secrets có preview, --apply cần duyệt.
5. Duyệt commit/push code trên branch hiện tại, không Markdown theo yêu cầu trước;
   initial checks không gọi AWS. Không tạo branch khác/merge main.
6. Bật feature publish/manifest flags, request bootstrap hai components, duyệt hai
   Environments; kiểm tra lab ECR/Git feature images, main không đổi.
7. Bật feature CD, request deploy-existing một component, duyệt feature-eks-app;
   pipeline reconcile cả app, xác minh V1 qua LB/API/Mongo.
8. Request V2 release, manual Canary/Blue-Green/promote/abort/rollback sau duyệt;
   thu E01–E15, đợi Minh cho monitoring analysis thật.
9. Review cleanup lab riêng, không destroy dev/shared state.

Manual tasks: AWS/gh login và cấp quyền; xác nhận account/ARN/CIDRs/budget; Grafana
secret; GitHub protection settings; phê duyệt apply/push/publish/deploy/manual rollout;
chụp evidence thật. Agent đã viết cấu hình/scripts, không yêu cầu tự viết YAML/JSON.
Mục tiêu ứng dụng đã chạy EKS chưa được tuyên bố đạt vì cloud còn chờ phê duyệt.
