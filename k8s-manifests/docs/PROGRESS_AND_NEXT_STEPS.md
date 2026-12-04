# Tiến độ và công việc còn lại

Cập nhật 04/12/2026. Cấu hình local đã chuyển sang dev chung, main-only AWS và OIDC.
Không push/merge/trigger Actions hoặc thay đổi AWS/GitHub Settings trong phiên này.

## Đã hoàn thành local

- Tích hợp Core/Add-ons từ feature vào dev, giữ CIDR/ECR names, locks và các guards.
- Tách publisher/deployer OIDC roles, policies và boundaries; chỉ deployer có EKS RBAC.
- Chỉ hai Environments dev-publish/dev-deploy, không AWS secrets/FEATURE_* gates.
- Feature/PR chạy CI; guards main/ref/event/account/cluster và writer concurrency giữ lại.
- Giữ bootstrap/release/deploy-existing, tách manifest gate để hỗ trợ required-PR main.
- Cập nhật IAM helpers/policies, regression tests, Terraform mock tests và infra CI.
- Cập nhật README/runbook/settings/state risks; giữ nguyên source app và audit có sẵn.

Kết quả thực tế: [TEST_REPORT](TEST_REPORT.md). Danh sách file/nhóm thay đổi:
[IMPLEMENTATION](IMPLEMENTATION.md). Không tuyên bố ứng dụng đã E2E VERIFIED trên AWS.

## Chủ repo/operator cần thực hiện

1. Review/merge thay đổi vào main theo chính sách repo; phiên này không commit/push.
2. Chốt account, provisioner/admin, state có thẩm quyền và mạng/CIDRs runner. Nếu state
   hoặc resources cũ còn tồn tại, quyết định migration/retention/cleanup riêng trước apply.
3. Xác nhận OIDC provider account-wide đã tồn tại hay cần tạo; dùng input existing ARN
   nếu có. Review IAM trust, role boundaries, budget/quota/capacity và Core plan.
4. Admin apply Core; provisioner quản trị Kubernetes plan/apply Add-ons với password
   Grafana do operator cung cấp an toàn. Kiểm tra controllers/nodes/LB/namespace/RBAC.
5. Hiếu tạo đúng hai Environments, exact main branch rules/reviewers và Variables theo
   bảng trong [RUNBOOK mục 5](RUNBOOK.md#5-danh-sách-github-settings-gửi-hiếu). Không AWS keys.
6. Review Branch Protection/rulesets và quyền GITHUB_TOKEN. Nếu required PR ngăn bot push,
   giữ MANIFEST_PUSH_ENABLED=false, publish → PR review manifests → deploy-existing.
7. Bật publish/bootstrap hai images rồi CD/deploy-existing khi đủ prerequisites. Kiểm
   chứng OIDC tách quyền, PR/feature denied và preflight/server dry-run/apply/smoke thật.
8. Demo V2, đo Canary traffic và Blue-Green active/preview/promote/abort/rollback. Tích
   hợp Monitoring đã có trên origin/main trước khi tuyên bố automatic analysis/abort.
9. Tắt gates, duyệt cleanup app → Add-ons/LB → Core, xử lý ECR images theo retention đã
   thống nhất. Đối chiếu lại outputs/Settings và bootstrap sau mỗi lần recreate.

Những việc trên cần quyền hoặc quyết định vận hành thật; không chặn các thay đổi local
đã hoàn tất và không được thay bằng kết quả mock/simulation.

## Checklist tích hợp Monitoring sau khi hoàn tất dev/OIDC

Đã review read-only origin/main tại 8675abe; chưa merge/rebase/pull/stash hoặc đưa các
file Monitoring vào working tree. Các mục dưới đây là công việc giai đoạn tích hợp,
không phải blocker cho commit source dev/OIDC độc lập.

- [x] Đối chiếu Core/Add-ons, IAM/OIDC, Environments/Variables, renderer, scripts và tests.
- [x] Mô phỏng trong bộ nhớ: ghép rule analysis từ main với rule OIDC hiện tại PASS;
  renderer giữ analysis; ServiceMonitor/AnalysisTemplate/Rollout pass pinned CRD schemas.
- [ ] Ghép đúng các rules của validate.py: main yêu cầu success-rate/startingStep=1/
  backend-canary; giữ main-only/OIDC/permissions/concurrency/gates từ working tree.
  Không overwrite toàn bộ validator từ một phía; hiện chưa áp các thay đổi đó.
- [ ] Chốt admin/provisioner sở hữu ServiceMonitor + AnalysisTemplate và dashboard.
  Triển khai sau Add-ons/CRDs, trước khi controller cần AnalysisRun của Canary mới.
  Pipeline hiện chỉ apply 6 app manifests; không giả định thư mục monitoring tự được apply.
- [ ] Bổ sung preflight đọc đúng template/ServiceMonitor; nếu cần quyền đọc, chỉ thêm
  RBAC tối thiểu sau review. Không cấp quyền tạo Monitoring/cluster-admin cho Deployer.
  Nếu đưa custom resources vào Terraform, phải xử lý việc CRDs cần có khi plan; không
  cho rằng depends_on Helm đủ giải quyết first-plan schema discovery.
- [ ] Kiểm tra Prometheus endpoint, Service selectors/port http, target UP và traffic
  thật. Fallback vector(1) có thể đạt khi không có dữ liệu; không dùng CI xanh thay bằng
  chứng scrape/analysis. Không tự sửa query/ngưỡng/phần việc của Minh.
- [ ] Thêm monitoring/** vào CI kiểm tra phù hợp và chạy validator, schema và PromQL
  tests của Monitoring; giữ path filters chống vòng lặp bot manifest/publish không cần thiết.
- [ ] Làm rõ deploy Ready/pause khác AnalysisRun Successful: background analysis còn
  chạy sau khi job kết thúc; backend degraded có thể ảnh hưởng cả frontend deploy vì
  job reconcile hai components. Không chờ vô hạn Successful ngay ở manual pause.
- [ ] Kiểm thử bootstrap → V1 → release V2 và deploy-existing; lỗi missing template,
  metrics unavailable/no traffic, analysis fail, Canary weights, Blue-Green và rollback.
  Abort không revert Git; giữ guard paused/aborted, xử lý Git desired state có review.
- [ ] Đối chiếu README/patch Monitoring: main đã gắn analysis, mô tả patch chưa áp dụng
  là thông tin cũ. Không chạy patch lại. Phối hợp Minh sửa tài liệu/tests của phần đó sau.
- [ ] Chốt thứ tự cleanup custom Monitoring resources trước Add-ons/CRDs, giữ namespace/
  RBAC Terraform ownership và không xóa nhầm tài nguyên dùng chung.

## Kết luận final review dev/OIDC

Không còn blocker code local đã biết cho một commit source dev/OIDC độc lập sau các
checks ở TEST_REPORT.md. Các lỗi thực sự sửa ở lượt final review: ignore patterns cho
Terraform inputs/env variants/plan files, và diagnostic DNS/TCP443/TLS trước kubectl;
infra CI kiểm tra ignore rules; deploy jobs tôn trọng workflow cancellation. Không sửa VPC/subnet/API CIDRs, version, Monitoring,
IAM thực tế hoặc GitHub Settings.

Blockers trước deploy thật: quyết định CIDRs/network runner; phí EKS 1.34 extended
support từ 02/12/2026; account/state/provider/IAM ownership; GitHub Environment/ruleset
settings; và cloud acceptance. Nếu password Grafana default cũ từng được dùng, operator
phải rotation trước công khai/triển khai tiếp. Source mới không xóa lịch sử public cũ.
Chi tiết networking và bảng Settings cuối: RUNBOOK.md mục 5, 11–12.
