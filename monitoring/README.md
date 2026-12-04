# Monitoring, Analysis & Load Testing — phần của Hoàng Lê Nhật Minh

Cập nhật tích hợp 04/12/2026. Trạng thái: **IMPLEMENTATION READY** — đủ 3 hạng mục được giao, kiểm thử
local đã chạy. **Chưa E2E VERIFIED**: chưa apply lên EKS, chưa có AnalysisRun thật, chưa
bắn tải vào Load Balancer thật trong phiên tích hợp này.

```text
monitoring/
├── prometheus/servicemonitor.yaml                 # (1) ServiceMonitor backend
├── analysis-templates/success-rate-analysis.yaml  # (2) AnalysisTemplate success-rate
├── dashboards/backend-rollout.json                # (3) Grafana dashboard (JSON thuần, KHÔNG kubectl apply)
├── load-testing/k6-load-test.js                   # (3) Script k6: /api/posts (tốt) và /error (lỗi 500)
├── load-testing/traffic_split.py                  # Đọc % traffic/lỗi/p95 theo revision từ Prometheus (E08)
├── docs/rollout-analysis-integration.patch        # Artifact lịch sử; analysis đã tích hợp, không áp lại
└── tests/                                         # Validator, promtool, k6 smoke test, unit tests
```

## 1. Đối chiếu với yêu cầu được giao

| Yêu cầu | Đã làm |
|---|---|
| `ServiceMonitor` ở `app`, scrape `/metrics`, port `http`, mỗi `15s`, Service label `app: backend` (`backend-stable`, `backend-canary`) | [servicemonitor.yaml](prometheus/servicemonitor.yaml) |
| `AnalysisTemplate` `success-rate` ở `app`, tham số `service-name` | [success-rate-analysis.yaml](analysis-templates/success-rate-analysis.yaml) |
| Address `http://prometheus-kube-prometheus-prometheus.monitoring.svc.cluster.local:9090` | Đúng như yêu cầu. Đã kiểm tra helper `fullname` của chart 61.3.2 với release `prometheus`: tên Service này đúng |
| PromQL `http_requests_total`, tỷ lệ `status!~"5.."` `>= 0.95`, `or vector(1)` khi chưa có traffic | Có, thêm 3 điểm sửa an toàn ở mục 2 |
| Dashboard: Request Rate, Success Rate (%), Latency P95 (`http_request_duration_seconds_bucket`) | [backend-rollout.json](dashboards/backend-rollout.json), 12 panel |
| Script k6/hey bắn `/api/posts` và `/error` | [k6-load-test.js](load-testing/k6-load-test.js), chạy bằng Docker, không cần cài k6 |

## 2. AnalysisTemplate `success-rate` hoạt động thế nào

Rollout truyền `service-name: backend-canary`. Trong lúc canary chạy, Argo Rollouts gắn hash
revision vào selector của `backend-canary`, nên Service này chỉ chứa Pod canary. ServiceMonitor
gắn label `service="backend-canary"` lên series. Query đo Service canary nhưng range 2m
có thể còn dữ liệu stable cũ sau đổi selector, làm loãng measurement đầu; xem mục 4.

```promql
(
  (sum(rate(http_requests_total{namespace="app", service="<service-name>", route!="/health", status!~"5.."}[2m]))
   or on() vector(0))
  /
  sum(rate(http_requests_total{namespace="app", service="<service-name>", route!="/health"}[2m]))
) >= 0
or on() vector(1)
```

`successCondition: result[0] >= 0.95`, đo mỗi `1m`, `failureLimit: 1` → 2 lần dưới 95% thì
AnalysisRun Failed → Rollout **tự abort** về stable (khoảng 2–3 phút).

So với công thức gốc trong đề, có 3 chỗ sửa. Mỗi chỗ đều có test chứng minh:

| Trường hợp | Chỉ dùng `or vector(1)` | Bản này |
|---|---|---|
| Chưa có traffic (chia cho 0, vector rỗng) | 1 → không rollback nhầm | 1 |
| **Canary trả 100% lỗi 5xx** (chưa có series non-5xx nào) | Tử số rỗng → cả phép chia rỗng → **1 = PASS sai** | Tử số `or on() vector(0)` → **0 → Failed** |
| Traffic dừng giữa chừng (0/0 = NaN) | NaN ≥ 0.95 là false → **Failed, rollback nhầm** | `>= 0` loại NaN → 1 |
| Probe `/health` của kubelet (mỗi 5–15s, luôn 200) | Làm loãng tỷ lệ lỗi | `route!="/health"` |

4xx là lỗi phía client nên không tính. Đánh đổi của `vector(1)`: canary **không có traffic** sẽ
được tính là đạt, nên khi demo **phải chạy tải liên tục** (mục 5).

## 3. Ownership và bootstrap lên EKS

Provisioner của Hiếu quản lý Add-ons/CRDs/RBAC rồi triển khai ServiceMonitor ở app,
AnalysisTemplate ở app và dashboard ConfigMap ở monitoring. CI role
`nt548-dev-deployer` chỉ có quyền đọc các prerequisites này và Prometheus Service proxy;
không tạo/sửa Monitoring hoặc Secrets. Application renderer/cloud.py vẫn apply 6 file app.

Dùng [RUNBOOK mục 4.1](../k8s-manifests/docs/RUNBOOK.md#41-bootstrap-monitoring-trước-app)
với `k8s-manifests/scripts/bootstrap_monitoring.py`: mặc định chỉ render local; operator
có thể chọn `--server-dry-run`, rồi `--apply`. Helper dry-run toàn bộ trước lần apply đầu.
Thứ tự Core → Add-ons/CRDs/RBAC → SM/AT/dashboard → app. Không apply trực tiếp dashboard
JSON, toàn thư mục monitoring hoặc patch lịch sử.

Chart kube-prometheus-stack 61.3.2, release prometheus, có Service
`prometheus-kube-prometheus-prometheus` port 9090; selectors chọn ServiceMonitor ở app.
Dashboard ConfigMap label `grafana_dashboard=1`, Grafana sidecar import từ namespace
monitoring. Helm render local đã xác minh các giá trị này; target UP/import thực cần EKS.

Provisioner có thể port-forward Prometheus/Grafana trên máy được duyệt để kiểm tra:

```powershell
kubectl port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090 -n monitoring
# Terminal khác, nếu cần Grafana:
kubectl port-forward svc/prometheus-grafana 3000:80 -n monitoring
```

Prometheus targets: `serviceMonitor/app/backend/0`, cả backend-stable và backend-canary UP.
Ngoài rollout, một Pod có thể được scrape qua cả hai Services; dashboard/traffic_split
khử trùng theo Pod. Grafana dashboard **NT548 / Backend Canary Rollout** có 12 panels.
Password do operator quản lý, không đưa vào repo/chat. Cleanup app rồi SM/AT/dashboard
trước Add-ons/CRDs, không xóa namespace/RBAC do Terraform sở hữu.

## 4. Analysis đã tích hợp và giới hạn bằng chứng

Rollout backend đã có `success-rate`, `startingStep: 1` (pause sau 10%), arg
`service-name: backend-canary`. validate.py giữ đồng thời contract analysis và Dev/OIDC.
[Patch](docs/rollout-analysis-integration.patch) chỉ lưu đề xuất lịch sử, **không chạy lại**.

Template/query/ngưỡng giữ nguyên của Minh: successCondition >= 0.95, interval 1m,
failureLimit 1, window 2m. Không có metrics, target mất, chỉ probes, counter đứng yên
hoặc NaN đều có thể fallback 1. Vì vậy no-data pass không chứng minh sức khỏe Canary.
Ngoài rollout canary Service có thể chọn stable Pods; old series còn trong range 2m sau
đổi selector, nên traffic stable cũ có thể pha loãng measurement đầu của template.

Preflight CI kiểm đúng SM/AT source/live spec và query API trước app apply. Sau Ready/
public smoke, CI yêu cầu targets UP và request series ngoài /health. Với Canary chưa
Healthy, CI kiểm RPS theo current revision label `rollouts_pod_template_hash`, rồi chờ
measurement Successful sau một window 2m từ khi thấy traffic. Mất scrape/series/traffic
hoặc đổi revision/AnalysisRun sẽ reset window. Timeout 5m fail job và yêu cầu tải được
duyệt/retry deploy-existing; không tự promote/undo. V1 Healthy chỉ xác nhận scrape và
request metrics, không tuyên bố có pending analysis.

CI evidence là một kiểm tra tại thời điểm chạy, không đổi fallback của controller.
Background analysis tiếp tục sau khi CI pass và có thể fail về sau. Duy trì tải và xem
measurement/AnalysisRun trước mỗi manual promote. Muốn controller fail-closed khi mất
dữ liệu cần Minh/owner quyết định policy bằng baseline, chưa tự đổi trong tích hợp này.

## 5. Load test và kịch bản demo

k6 chạy trong Docker, không cần cài. Script giới hạn cứng **50 req/s** và **1h**, tốc độ đều
(`constant-arrival-rate`), timeout 5s/request. Biến môi trường: `BASE_URL` (bắt buộc), `PATHS`
(phân cách bằng dấu phẩy, mặc định `/api/posts`), `RATE` (mặc định 5), `DURATION` (mặc định `5m`),
`MAX_ERROR_RATE` (tùy chọn; vượt ngưỡng thì k6 exit 99).

```powershell
$lb = kubectl get svc -n ingress-nginx -o jsonpath="{.items[?(@.spec.type=='LoadBalancer')].status.loadBalancer.ingress[0].hostname}"
```

### 5.1. Baseline V1 (chốt ngưỡng)
```powershell
Get-Content monitoring/load-testing/k6-load-test.js | docker run --rm -i -e BASE_URL="http://$lb" -e RATE=5 -e DURATION=10m grafana/k6:0.54.0 run -
```
Success rate baseline phải ≈ 100% và cao hơn 95% một khoảng rõ ràng. Nếu không đạt, tìm
nguyên nhân (DB, seed, node) trước, không hạ ngưỡng.

### 5.2. Canary đạt — E08, E09
```powershell
# T1: tải tốt liên tục suốt quá trình rollout
Get-Content monitoring/load-testing/k6-load-test.js | docker run --rm -i -e BASE_URL="http://$lb" -e PATHS="/api/posts,/api/posts/featured,/api/posts/latest" -e RATE=5 -e DURATION=60m grafana/k6:0.54.0 run -
# T2
kubectl port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090 -n monitoring
# T3: % traffic theo revision mỗi 30s
python -B monitoring/load-testing/traffic_split.py --watch 30
# T4
kubectl argo rollouts get rollout backend -n app --watch
```
Ở mỗi bước 10/30/60/100, chụp `traffic_split`, panel *Traffic share* và *Success rate*, và
`kubectl get analysisruns -n app`. Khi hoàn tất, AnalysisRun phải ở trạng thái `Successful`.

### 5.3. Canary lỗi → tự động rollback — E10 (chỉ trên lab, cần duyệt)
`/error` (trả 500) **không đi qua Ingress** vì Ingress chỉ route `/api`. Gọi thẳng Pod canary qua
Service `backend-canary` (lúc đang canary, Service này chỉ chứa Pod canary):

```powershell
# Giữ tải tốt ở T1. Khi rollout đang pause ở 10% và AnalysisRun Running:
kubectl port-forward --address 0.0.0.0 svc/backend-canary 5001:80 -n app
Get-Content monitoring/load-testing/k6-load-test.js | docker run --rm -i -e BASE_URL=http://host.docker.internal:5001 -e PATHS=/error -e RATE=2 -e DURATION=5m grafana/k6:0.54.0 run -
```
Kỳ vọng sau khoảng 2–3 phút: success rate của `backend-canary` dưới 95% → AnalysisRun `Failed` → Rollout
aborted, 100% traffic về stable. Chụp `kubectl argo rollouts get rollout backend -n app`,
`kubectl describe analysisrun <tên> -n app` và panel *Canary success rate*.

Khi báo cáo cần ghi rõ: đây là **lỗi giả lập** bắn vào Pod canary, không phải một bản V2 lỗi
thật. Lưu ý thêm: **abort không revert Git** — làm theo RUNBOOK mục 9 của Mạnh để đưa image
trong Git về bản ổn định, hoặc dùng `kubectl argo rollouts retry rollout backend -n app` nếu
nhóm muốn thử lại V2.

## 6. Kiểm thử local đã chạy lại khi tích hợp (04/12/2026)

Deps trong venv tạm: `pip install -r k8s-manifests/tests/requirements.txt`. Image: `quay.io/prometheus/prometheus:v2.53.1`, `grafana/k6:0.54.0`.

| Kiểm tra | Lệnh | Kết quả |
|---|---|---|
| Đối chiếu chéo app ↔ Services ↔ Rollout ↔ ServiceMonitor ↔ template ↔ dashboard ↔ k6 | `python -B monitoring/tests/validate_monitoring.py` | PASS |
| Schema CRD có pin SHA256 (Argo v1.7.2, prometheus-operator v0.75.1), không cho field lạ | `... --schemas` | PASS |
| Cú pháp PromQL: analysis + 12 panel + 3 query của traffic_split + current-revision RPS | `python -B monitoring/tests/promql_test.py` (promtool v2.53.1, `--network none`) | PASS 17/17 |
| 17 kịch bản (thêm missing metrics/targets, counter đứng yên và old revision): healthy, 50%/4%/10% lỗi, canary 100% 5xx, chỉ stable lỗi, 4xx, chưa có traffic, chỉ /health, traffic dừng (NaN), khử trùng lặp share và rps | như trên | PASS 17/17 |
| Kiểm tra lại test: bỏ `or on() vector(0)` thì kịch bản "100% 5xx" phải FAIL (được 1 thay vì 0) | promtool trên file đã cố ý sửa sai | FAIL đúng như mong đợi |
| k6 với backend giả: tải tốt exit 0; 50% `/error` vượt ngưỡng exit 99; chặn RATE>50, DURATION>1h, path tương đối (exit 107) | `python -B monitoring/tests/k6_smoke_test.py` | PASS 5/5 |
| Unit tests: traffic_split + validator mutation/regression tests để kiểm tra validator | `python -B -m unittest discover -s monitoring/tests -p "test_*.py" -v` | PASS 27/27 |
| Tích hợp Dev/OIDC + Monitoring, bootstrap/preflight/evidence/deploy guards | Python app regression | PASS 97/97 |
| validate.py của nhóm trên repo hiện tại | `python -B k8s-manifests/tests/validate.py` | PASS |

Dữ liệu promtool và backend giả là **dữ liệu tổng hợp**: chứng minh logic, không phải bằng chứng E09/E10.

### Chưa thực hiện

| Hạng mục | Trạng thái |
|---|---|
| Apply ServiceMonitor/AnalysisTemplate/dashboard lên EKS, target UP | NOT RUN: cần phiên operator trên EKS |
| Baseline, E08, E09, E10 | NOT RUN: cần V1/V2 trên EKS, source đã tích hợp |
| Mạnh tích hợp source | DONE local; patch không áp lại |

## 7. Giới hạn và đề xuất cho thành viên khác

- **Thanh:** label `route` = `req.path` nên `/api/posts/<id>` sinh 1 series cho mỗi id. Đề xuất dùng
  pattern route (`req.route?.path`). Analysis không bị ảnh hưởng vì luôn `sum`.
- **Thanh:** muốn demo "V2 lỗi thật" qua Ingress thì cần cách bật lỗi trong `/api`, ví dụ bằng biến môi trường.
- **Hiếu:** Prometheus chưa bật persistence, mất metrics khi Pod restart (giới hạn demo). Dev/Add-ons mới đã bỏ Grafana default password; nếu từng dùng default cũ trong lịch sử public, operator cần rotation an toàn.
- **Leader:** review quyết định fallback no-data cùng Minh và các bằng chứng cloud còn thiếu ở TEST_REPORT/RUNBOOK.
- Frontend Blue-Green không có analysis (nginx frontend không xuất metrics); promote thủ công.
- Tỷ lệ lỗi phía k6 có cả lỗi mạng phía client; đối chiếu với số liệu Prometheus trước khi kết luận.
