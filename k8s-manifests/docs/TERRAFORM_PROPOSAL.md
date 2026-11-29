# Terraform review map — đã sửa local, chưa plan/apply AWS

Cập nhật 29/11/2026. Người dùng cho phép sửa terraform/ để chuẩn bị feature lab.
Đây là code để Hiếu review, không phải báo cáo hạ tầng đã tạo.

## A. Compatibility và VPC

- dev/main.tf: ingress-nginx 4.11.3 → 4.15.1; không apply shared dev state.
- feature/addons dùng chart 4.15.1/controller 1.15.1, Service LoadBalancer.
  [Compatibility table](https://github.com/kubernetes/ingress-nginx/blob/helm-chart-4.15.1/README.md#supported-versions-table)
  liệt kê Kubernetes 1.34. Upgrade không khôi phục bảo trì sau retirement, chỉ là
  sửa compatibility cho lab theo hướng đã duyệt.
- modules/vpc: subnet NAT và routes/associations đúng single/multi/no NAT; single-NAT
  default giữ hành vi, không thêm network technology.

## B. EKS authorization, giữ defaults dev

modules/eks/access.tf và variables/main thêm auth mode, bootstrap creator admin,
access principal map, public CIDRs và AMI opt-in. Defaults CONFIG_MAP/true/empty/null
AMI giữ baseline dev. Feature cung cấp API_AND_CONFIG_MAP, bootstrap creator admin=false,
provisioner admin access entry/policy và CI entry group nt548-deployer.

Không dùng STS session ARN. IAM principals cùng account test và khác nhau. Core tạo
CI role riêng hoặc nhận existing principal; attach policies vào existing cần opt-in.
CI policies giới hạn ECR lab/DescribeCluster/DescribeImages, RBAC app/preflight reads;
không cluster-admin hoặc đọc Secrets. [Provider access entry](https://github.com/hashicorp/terraform-provider-aws/blob/v5.100.0/website/docs/r/eks_access_entry.html.markdown).

## C. ECR rollback retention

Module thêm expire_tagged_images/untagged_retention_days, giữ legacy defaults dev.
Feature IMMUTABLE, giữ SHA tags, chỉ expire untagged sau 7 ngày; không count-expire
image stable/preview/rollback. Theo dõi storage và cleanup tagged images theo duyệt riêng.

## D. Hai roots/states mới

| Root | State riêng | Ownership |
|---|---|---|
| feature/core | feature-core.tfstate | VPC/ECR/EKS/IAM/access entries, account allowlist |
| feature/addons | feature-addons.tfstate | Helm controllers/monitoring, namespace app/RBAC |

Cluster nt548-rollouts-lab-cluster, ECR nt548-rollouts-lab/*, tags branch/scope riêng.
Không dùng, import hoặc migrate dev/shared state. Add-ons chỉ đọc core state riêng,
có cluster name guard. [Kubernetes manifest provider](https://github.com/hashicorp/terraform-provider-kubernetes/blob/v2.38.0/templates/resources/manifest.md.tmpl)
cần API khi plan, nên core apply phải xong trước plan add-ons; không dùng -target.

Grafana sensitive variable không default, YAML encoded; bảo vệ state/plan vì secret
vẫn có thể nằm trong đó. Provider lockfiles theo root, input JSON/state/plan ignored.

## E. Review/checks

Fmt/check và validate core/add-ons/dev pass ở scratch, init backend=false, chỉ copy
.tf/templates, không state. Không plan/apply AWS hoặc đọc shared state. Hiếu cần review
account/principals/trust/attachments/CIDRs/node quota/capacity/budget và plan từng root
trước khi apply. Xem [RUNBOOK.md](RUNBOOK.md) cho thứ tự và manual approvals.
