# TEST_REPORT — tích hợp Monitoring với Dev/OIDC

04/12/2026 (Asia/Saigon). Baseline Dev/OIDC `05f6d41`, main Monitoring `8675abe`, merge
local `ef42496` trên feature. Kết quả bên dưới chạy trên source sau các sửa tích hợp.
Không gọi AWS account APIs, Terraform apply/destroy, EKS thật hoặc GitHub write/trigger.
Writer regression chỉ commit/push trong temporary bare repositories fixtures.

## Kết quả thực tế

| Kiểm tra | Cách thực hiện | Kết quả |
|---|---|---|
| Dev/OIDC + analysis contracts | `python -B k8s-manifests/tests/validate.py` | PASS, 11 objects và workflow contracts |
| Python app/tooling regression | unittest discover k8s-manifests/tests `test_*.py` | PASS 97/97, lần cuối 75.350s |
| Monitoring unit regression | unittest discover monitoring/tests `test_*.py` | PASS 27/27 |
| Terraform | check_terraform.py, source-only scratch, backend=false/readonly locks, validate hai roots và mock_provider plan | PASS hai roots; 10/10 mock runs |
| Terraform fmt | `terraform fmt -check -recursive terraform` | PASS |
| IAM | validate_policies.py --account-id 123456789012, không --aws-profile | PASS 55 local authorization cases + reference/quota checks |
| Workflow syntax | Actionlint 1.7.12, cả ba workflows | PASS |
| App/RBAC/dashboard schemas | Kubeconform 0.8.0 strict Kubernetes 1.34.0 | PASS 23 standard objects + 1 generated dashboard ConfigMap; 0 invalid/error/skipped |
| Rollout schema | Pinned Argo Rollouts v1.7.2 CRD, reject unknown fields | PASS cả source và rendered |
| Monitoring contracts/schema | validate_monitoring.py --schemas, pin Argo v1.7.2 và prometheus-operator v0.75.1 CRDs | PASS SM/AT, analysis reference, 12 panels và k6 |
| Rendered integration | Main fixture account/SHA, overlay renderer output trong scratch, chạy Monitoring validator và app/RBAC/dashboard schemas | PASS; analysis không bị renderer loại bỏ |
| Helm compatibility | Helm template kube-prometheus-stack 61.3.2, release prometheus, đúng Terraform selector setting, password fixture | PASS Service name/9090, SM selector {} và namespace selector {}, sidecar label grafana_dashboard=1, NAMESPACE=ALL |
| PromQL syntax/semantics | promtool v2.53.1 trong Docker --network none | PASS 17 expressions, 17 synthetic scenarios |
| PromQL negative control | Chỉ trong generated fixture bỏ numerator `or on() vector(0)` | Phát hiện FAIL mong đợi: 100% 5xx trả 1 thay vì 0; source không đổi |
| k6 bounded smoke | k6 0.54.0 với HTTP backend giả local | PASS 5/5: good exit 0, 50% 500 exit 99, rate/duration/path guards exit 107 |
| Jest/seed guards | Node --test, Jest thật từ dependency cache disposable | PASS 10/10 khi chạy lại riêng |
| Backend app | Seed disposable local MongoDB 7.0.16, guarded full npm test qua run-backend-tests.cjs | PASS 37/37, 2/2 suites, independent reporter xác nhận không skipped/incomplete; 33.605s |
| Frontend production | npm run build trong scratch, Node 22, dependency locks khớp | PASS TypeScript + Vite |
| Frontend Jest toàn bộ | npm test -- --runInBand --ci, backend local:3001 + seed sample | FAIL 1/7; 6 pass, 1 suite pass/1 fail. Chi tiết bên dưới |
| Helpers/Python syntax | AST parse; chạy bootstrap_monitoring.py mặc định, parse output | PASS, chỉ render đúng SM/AT/ConfigMap, không cloud |
| Source security bổ sung | Gitleaks 8.30.1, redact 100%, chỉ 18 files sửa/thêm của lần tích hợp, loại audit có sẵn | PASS, 0 detector findings; không phải full-history rescan |
| Whitespace/audit | git diff --check; SHA256 audit so với trước merge | PASS; audit giữ untracked, nội dung không đổi |

Terraform CLI 1.17.1; locks AWS 5.100.0, Helm 2.17.0, Kubernetes 2.38.0 giữ nguyên.
Provider cache chỉ tái sử dụng ở TEMP. check_terraform loại state/tfvars/.terraform và
AWS_/TF_VAR_/workspace overrides khỏi scratch; không plan state thật. Schema checks và
IAM reference tải tài liệu public, không phải account API. Các tools/images local được
chuẩn bị để test, không cài controller lên cluster. Dependency cache backend/frontend có
package-lock khớp source; app sources/tests chạy trong scratch, không đọc .env/DB thật.

## Phạm vi regression và kết luận Monitoring

97 Python tests gồm 76 tests Dev/OIDC đã có và 21 tests tích hợp mới. Các guards cũ về
main/ref/event, hai Environments, OIDC job permissions, immutable image/writer fingerprint,
branch protection, race/stale/dirty/ancestry, manifest editing, pause/abort, seed và preview
được giữ. Test deploy sequence xác nhận thiếu Monitoring preflight chặn mọi app apply;
evidence fail truyền lỗi sau public smoke và không promote/undo hoặc tạo Monitoring.

Bootstrap tests kiểm dry-run cả ba objects trước apply và fail không ghi nếu dry-run
bị từ chối. Preflight tests kiểm thiếu resource, live spec drift/threshold/dryRun, API
proxy denied/error. Evidence tests kiểm V1 Healthy, missing/down target, probes-only,
missing series, zero/NaN current-revision RPS, old measurement, scrape gap, đổi revision/
AnalysisRun, fresh measurement và analysis fail/abort. RBAC tests chặn Monitoring create,
kiểm named GET proxy và CI path filters/read-only permissions.

27 Monitoring tests giữ load-tool regression và thêm duplicate YAML keys/missing
analysis/wrong startingStep; fixtures không chèn analysis trùng vào rollout đã tích hợp.
PromQL tests chứng minh 100% 5xx = 0 nhờ numerator guard; 4xx không tính lỗi, stable và
probe isolation, NaN fallback và dedup theo Pod. Bốn no-data scenarios đều trả 1 như
query gốc; CI current-revision query không đếm traffic stable cũ dưới canary Service.

Không đổi canonical AnalysisTemplate/ServiceMonitor/dashboard JSON/k6 script so với main.
Không đổi threshold 0.95, failureLimit 1, interval 1m, window 2m hoặc fallback policy.
Template fail-open khi không metrics/traffic là giới hạn đã biết. Evidence CI là kiểm
chứng thêm tại thời điểm deploy; background analysis còn chạy sau CI pass, cần operator
xem từng measurement và giữ traffic trước promote. Chưa có bằng chứng auto-abort thật.

## Lỗi và giới hạn phát hiện khi chạy

- Frontend `app/frontend/src/__tests__/integration/home.test.tsx:83`: sau click Nature,
  assertion mong 5 featuredPostCard nhưng nhận 3. Đây là suite phụ thuộc dữ liệu/API local;
  nó đã có comment về phản hồi 3 nhưng vẫn assert 5. Source test, home-page và sample
  posts giữ nguyên so với commit Dev/OIDC trước merge; app không đổi trong main merge.
  Không sửa expected count hoặc dữ liệu app để làm xanh. Thanh/owner cần thống nhất
  contract UI/fixture/test. Frontend workflow hiện dùng production build, không chạy
  npm test; lỗi này không thuộc path integration mới nhưng ngăn tuyên bố tất cả app
  regressions đều xanh. Có warning JSDOM window.scrollTo ở App test (test đó pass).
- Lần Jest/seed guard đầu: 9 pass, 1 timeout 30s và EBUSY lúc cleanup fixture trên Windows
  khi chạy song song các suite/image download. Chạy lại riêng với concurrency=1 được
  10/10 pass; không nới timeout, skip test hoặc sửa guard để che lỗi.
- Fixture rendered đầu thiếu app/backend/server.js cho cross-validator; sửa fixture tạm
  đủ source rồi rendered contracts/schemas pass. Không bỏ kiểm tra instrumentation.

## Chưa chạy — cần operator/Minh/Hiếu

- AWS plan/state ownership, effective IAM/SCP/boundaries, live OIDC assume-role và EKS
  access: NOT RUN. Mock/local policy evaluation không thay cho effective cloud quyền.
- GitHub Settings/rulesets/approvals/main restrictions, Actions jobs, ECR build/push và
  writer token thật: NOT RUN. Không thêm Environment/Variable/secret Monitoring mới.
- Add-ons/RBAC thật, Monitoring server dry-run/apply, Service proxy authorization và
  API-server-to-Pod connectivity, scrape targets/Grafana dashboard import: NOT RUN.
- V1/V2 trên EKS, full bootstrap → release → deploy-existing, measured Canary weights,
  AnalysisRun/auto-abort, frontend promote/rollback và cleanup: NOT RUN.
- Giải quyết TCP443 thật, đổi API CIDRs/SG hoặc nâng version: NOT RUN. Giữ đề xuất/decision
  của owner ở RUNBOOK, bao gồm phí EKS 1.34 extended support và ingress retirement.

## Rà soát bảo mật trước merge — bằng chứng lịch sử

Final review Dev/OIDC trước lần tích hợp này đã dùng Gitleaks 8.30.1 (official checksum,
redact 100%) trên all refs/reflog, local Git objects kể cả unreachable và source working
tree. Phạm vi lúc đó: 14 commits/metadata objects, 375 blobs (374 text/1 binary), 331 text
files. Không thấy AWS/GitHub credential theo detector trong phạm vi đã quét; generic-key
findings đều là SHA256 snapshot, không in secrets và không thêm broad allowlist.
Đây là số liệu của review trước merge, không tuyên bố đã quét lại toàn bộ history sau merge.

Sensitive-default review phát hiện default Grafana yếu còn trong lịch sử public. Source
dev mới đã bỏ default; README Monitoring đã cập nhật, không lặp giá trị. Nếu từng dùng
trên hệ thống thật, operator cần rotation; không tự reset hoặc rewrite history. Scan
không chứng minh mọi encoded/custom secret đều được nhận diện, không xem credential
stores/GitHub logs/forks hoặc thử credentials thật. Audit gốc được bảo toàn.

## Kết luận

Các kiểm tra Terraform/CI/CD/Monitoring hiện tại pass, source integration đủ để review
và commit có chọn lọc với known frontend Jest failure được ghi rõ. Không kết luận toàn
bộ regression đều pass hoặc E2E VERIFIED. Các sửa bổ sung còn uncommitted, merge commit
chỉ ở feature local. RUNBOOK/PROGRESS liệt kê đầy đủ operational blockers trước deploy.
