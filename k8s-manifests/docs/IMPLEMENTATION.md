# Implementation — tích hợp Monitoring với Terraform dev và CI/CD OIDC

Cập nhật 04/12/2026 (Asia/Saigon). Đã merge local `origin/main` vào
`feat/eks-argo-rollouts-cicd`, không merge vào main hoặc push. Các sửa bổ sung bên dưới
đang ở working tree để review; chưa tạo commit bổ sung, chưa thao tác AWS/GitHub Settings.

## 1. Baseline và kết quả merge

- Trước merge: HEAD `05f6d412d502f6c1d346c4f099990647751b7618`, tracked tree sạch.
- `origin/main`: `8675abe677ab5bb259f4d5304779d9af5d4a7f9a`, đã đối chiếu bằng
  `git ls-remote`, không pull/rebase/stash.
- Merge commit: `ef4249631f3a675d84c32c3f5d11bbca86436f73`, hai parents là các SHA trên.
  Git tự ghép `validate.py`, không có conflict cần resolve thủ công. Regression kiểm tra
  cả analysis contract và các rules Dev/OIDC; không lấy nguyên validator từ một phía.
- `CI_CD_ARCHITECTURE_AUDIT.md` giữ untracked và nguyên nội dung. SHA256:
  `6133ac1034c116a816a450a2612dc480cb4f1255323f6e326c55a854bdf72ded`.

## 2. Kiến trúc giữ nguyên

Core/Add-ons ở `terraform/environments/dev`, một cluster `nt548-dev-cluster`, VPC
`10.0.0.0/16`, ECR `nt548/backend`/`nt548/frontend`. Không đổi version, CIDR, IAM trust,
OIDC roles/boundaries, EKS Access Entries hoặc AWS policies. Publisher/Deployer vẫn tách;
chỉ hai Environments `dev-publish`/`dev-deploy`, cloud main-only. PR/feature chỉ checks.
Ba gates, concurrency `nt548-dev-app`, cancellation guard, immutable SHA, manifest writer
không Environment và fallback publish → reviewed PR → deploy-existing đều được giữ.

Backend giữ Canary 10/30/60/100 và manual pauses; frontend giữ manual Blue-Green/preview.
Analysis backend chạy background từ `startingStep: 1`, template `success-rate`, arg
`service-name: backend-canary`. Argo controller có thể abort; CI không tự promote/undo.
Abort không revert desired image trong Git.

## 3. Phần tích hợp bổ sung

| File/nhóm | Thay đổi và mục đích |
|---|---|
| `bootstrap_monitoring.py` | Provisioner render ServiceMonitor + AnalysisTemplate + dashboard ConfigMap; mặc định chỉ xuất YAML local. Explicit server dry-run toàn bộ trước apply |
| `monitoring_runtime.py`, `cloud.py` | Preflight đọc source/live spec và Prometheus; sau app Ready/public smoke kiểm scrape, metrics và bằng chứng analysis có traffic |
| `access/eks-deployer-rbac.yaml` | GET đúng tên SM/AT ở app; Role/Binding ở monitoring chỉ GET proxy một Prometheus Service. Không cấp tạo Monitoring, đọc Secrets hoặc admin |
| `terraform/environments/dev/addons/access.tf` | RBAC chờ Helm Prometheus tạo namespace monitoring. Custom Monitoring resources không đưa vào Terraform plan ban đầu |
| `ci-infrastructure.yml` | Thêm monitoring/app manifests/access/backend instrumentation vào path filters; chạy toàn bộ Python regression, Monitoring schemas/unit tests/promtool/k6. Workflow vẫn contents:read, không Environment/OIDC |
| `schema_check.py` | Strict schemas cho RBAC và dashboard ConfigMap, giữ hai Rollouts/CRD pin |
| Monitoring validators/tests | Bắt duplicate YAML keys, bắt buộc analysis đã tích hợp, sửa fixture từng chèn analysis trùng; thêm missing-data/current-revision scenarios |
| `test_monitoring_integration.py` | Bootstrap ordering, no-write khi preflight fail, scoped RBAC, no-traffic/NaN/old measurement/gap/revision change, analysis failure và deploy sequence |
| README/runbook/report/progress | Ownership, thứ tự bootstrap/cleanup, giới hạn background analysis và acceptance cần operator |

15 file từ main gồm Monitoring source/tests/docs và ba thay đổi ở rollout/services/
validate.py. Canonical `success-rate-analysis.yaml`, `servicemonitor.yaml`, dashboard
JSON và k6 script được giữ nguyên so với main. Patch tích hợp là artifact lịch sử, không áp lại.

## 4. Kết luận review PromQL

Query gốc trả 1 khi thiếu toàn bộ request metrics, scrape mất, chưa có traffic, chỉ có
health probes hoặc rate 0/0. Đây là fallback đã có của Minh, không chứng minh canary khỏe.
Guard tử số `or on() vector(0)` vẫn cần để 100% 5xx trả 0. Giữ nguyên ngưỡng 0.95,
interval 1m, failureLimit 1, window 2m và logic gốc; chưa có căn cứ baseline để đổi chúng.

Ngoài rollout, backend-canary có thể scrape cùng stable Pods. Dữ liệu stable cũ còn trong
range 2m sau đổi selector, vì template lọc Service, không lọc revision. CI bổ sung kiểm
RPS theo `rollouts_pod_template_hash` hiện tại và chờ measurement Successful sau ít nhất
một window 2m kể từ khi thấy traffic revision đó. Mất target/series/traffic hoặc đổi
revision/AnalysisRun sẽ reset window. Không coi `vector(1)` là evidence. Timeout 5m fail
job, hướng dẫn tạo tải được duyệt và chạy lại deploy-existing, không tự đổi state rollout.

V1/rollout đã Healthy chỉ xác nhận targets UP và có request metrics; không tuyên bố có
pending canary analysis. Với Canary đang pause, một measurement hợp lệ chưa chứng minh
AnalysisRun hoàn tất: background tiếp tục chạy và có thể fail sau khi job xanh. Người
vận hành phải duy trì tải và kiểm tra từng bước trước promote.

## 5. Ownership và giới hạn

Hiếu/admin quản lý Core; provisioner quản lý Add-ons/RBAC rồi chạy Monitoring bootstrap.
Minh sở hữu query/ngưỡng/dashboard/load tools; CI/CD dùng source đã review, không sửa
chính sách Monitoring. Deployer chỉ reconcile 6 file app và đọc Monitoring. Grafana
sidecar import ConfigMap cùng namespace; dashboard JSON không được kubectl apply trực tiếp.
Prometheus được đọc qua Kubernetes Service proxy, cần API-server-to-Pod connectivity;
không public endpoint, không thêm tunnel hay sửa SG/CIDR.

Các tests local và hạn chế được ghi trong [TEST_REPORT](TEST_REPORT.md). Cloud acceptance,
account/state/network/Settings, chi phí EKS và credential rotation lịch sử vẫn cần
operator theo [RUNBOOK](RUNBOOK.md). Source integration không đồng nghĩa E2E VERIFIED.
