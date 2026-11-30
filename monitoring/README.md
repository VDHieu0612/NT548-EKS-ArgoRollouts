# Monitoring, Analysis & Load Testing — phần của Hoàng Lê Nhật Minh

Cập nhật 30/11/2026. Trạng thái: **IMPLEMENTATION READY** — đủ 3 hạng mục được giao, kiểm thử
local đã chạy. **Chưa E2E VERIFIED**: chưa apply lên EKS, chưa có AnalysisRun thật, chưa
bắn tải vào Load Balancer thật (chưa có cluster lab).

```text
monitoring/
├── prometheus/servicemonitor.yaml                 # (1) ServiceMonitor backend
├── analysis-templates/success-rate-analysis.yaml  # (2) AnalysisTemplate success-rate
├── dashboards/backend-rollout.json                # (3) Grafana dashboard (JSON thuần, KHÔNG kubectl apply)
├── load-testing/k6-load-test.js                   # (3) Script k6: /api/posts (tốt) và /error (lỗi 500)
├── load-testing/traffic_split.py                  # Đọc % traffic/lỗi/p95 theo revision từ Prometheus (E08)
├── docs/rollout-analysis-integration.patch        # Đề xuất cho Mạnh gắn analysis vào Rollout (chưa áp dụng)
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
gắn label `service="backend-canary"` lên series, nên query chỉ đo canary và traffic stable
không che được lỗi của canary.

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

## 3. Cài đặt lên EKS (người có quyền admin/provisioner)

CI role `nt548-deployer` không có quyền tạo ServiceMonitor/AnalysisTemplate/ConfigMap
([eks-deployer-rbac.yaml](../k8s-manifests/access/eks-deployer-rbac.yaml)), và `cloud.py` chỉ
apply 6 file app, nên phần monitoring được apply thủ công **trước** khi Rollout tham chiếu
template. Tiền đề: Hiếu đã apply add-ons (kube-prometheus-stack, Argo Rollouts) và namespace `app` đã có.

```powershell
kubectl config current-context
kubectl get crd servicemonitors.monitoring.coreos.com analysistemplates.argoproj.io
kubectl get svc prometheus-kube-prometheus-prometheus -n monitoring

kubectl apply --dry-run=server -f monitoring/prometheus/ -f monitoring/analysis-templates/
kubectl apply -f monitoring/prometheus/
kubectl apply -f monitoring/analysis-templates/

# Dashboard: JSON là nguồn duy nhất, đóng gói thành ConfigMap cho Grafana sidecar
kubectl create configmap nt548-backend-rollout-dashboard -n monitoring `
  --from-file=backend-rollout.json=monitoring/dashboards/backend-rollout.json `
  --dry-run=client -o yaml |
  kubectl label --local -f - grafana_dashboard=1 -o yaml |
  kubectl apply -f -
```

Không `kubectl apply -f monitoring/` hay `-f monitoring/dashboards/` (JSON không phải manifest).
Dashboard cũng có thể import tay trong Grafana (Dashboards → Import → upload file JSON).

**Xác minh scrape:** `kubectl port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090 -n monitoring`
→ http://127.0.0.1:9090/targets → `serviceMonitor/app/backend/0` UP. Ngoài rollout, mỗi Pod
xuất hiện **2 lần** (một lần qua `backend-stable`, một lần qua `backend-canary`) là đúng; panel
theo revision/Pod của dashboard và `traffic_split.py` đã khử trùng lặp theo `pod`.

**Grafana:** `kubectl port-forward svc/prometheus-grafana 3000:80 -n monitoring` → dashboard
**NT548 / Backend Canary Rollout**. Mật khẩu admin do Hiếu quản lý, không ghi vào repo hay chat.

## 4. Tích hợp vào Rollout — việc của Mạnh

[docs/rollout-analysis-integration.patch](docs/rollout-analysis-integration.patch) (chưa áp dụng):

```yaml
      analysis:
        templates:
          - templateName: success-rate
        startingStep: 1            # bắt đầu ở pause sau setWeight 10
        args:
          - name: service-name
            value: backend-canary
```

Patch cũng đổi check `"No fake AnalysisTemplate"` trong `validate.py` và comment port `http`
trong `services.yaml`. Đã thử trên bản copy: `git apply --check` sạch, validate.py PASS, Rollout
đã sửa PASS schema CRD v1.7.2 (strict). **Phải apply AnalysisTemplate lên cluster trước** khi
deploy Rollout có tham chiếu, nếu không rollout sẽ lỗi do không tìm thấy template.

```powershell
git apply --check monitoring/docs/rollout-analysis-integration.patch
git apply monitoring/docs/rollout-analysis-integration.patch
```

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

## 6. Kiểm thử local đã chạy (30/11/2026, Windows 11, Python 3.12.0, Docker 29.5.2)

Deps trong venv tạm: `pip install -r k8s-manifests/tests/requirements.txt`. Image: `quay.io/prometheus/prometheus:v2.53.1`, `grafana/k6:0.54.0`.

| Kiểm tra | Lệnh | Kết quả |
|---|---|---|
| Đối chiếu chéo app ↔ Services ↔ Rollout ↔ ServiceMonitor ↔ template ↔ dashboard ↔ k6 | `python -B monitoring/tests/validate_monitoring.py` | PASS |
| Schema CRD có pin SHA256 (Argo v1.7.2, prometheus-operator v0.75.1), không cho field lạ | `... --schemas` | PASS |
| Cú pháp PromQL: analysis + 12 panel + 3 query của traffic_split | `python -B monitoring/tests/promql_test.py` (promtool v2.53.1, `--network none`) | PASS 16/16 |
| 12 kịch bản: healthy, 50%/4%/10% lỗi, canary 100% 5xx, chỉ stable lỗi, 4xx, chưa có traffic, chỉ /health, traffic dừng (NaN), khử trùng lặp share và rps | như trên | PASS 12/12 |
| Kiểm tra lại test: bỏ `or on() vector(0)` thì kịch bản "100% 5xx" phải FAIL (được 1 thay vì 0) | promtool trên file đã cố ý sửa sai | FAIL đúng như mong đợi |
| k6 với backend giả: tải tốt exit 0; 50% `/error` vượt ngưỡng exit 99; chặn RATE>50, DURATION>1h, path tương đối (exit 107) | `python -B monitoring/tests/k6_smoke_test.py` | PASS 5/5 |
| Unit tests: traffic_split + 20 test cố ý sửa sai để kiểm tra validator | `python -B -m unittest discover -s monitoring/tests -p "test_*.py" -v` | PASS 24/24 |
| Patch tích hợp: validate.py, validator monitoring, Rollout CRD v1.7.2 trên cây đã áp patch | bản copy tạm, không đụng repo | PASS |
| validate.py của nhóm trên repo hiện tại | `python -B k8s-manifests/tests/validate.py` | PASS |

Dữ liệu promtool và backend giả là **dữ liệu tổng hợp**: chứng minh logic, không phải bằng chứng E09/E10.

### Chưa thực hiện

| Hạng mục | Trạng thái |
|---|---|
| Apply ServiceMonitor/AnalysisTemplate/dashboard lên EKS, target UP | NOT RUN: chưa có cluster lab |
| Baseline, E08, E09, E10 | NOT RUN: cần V1/V2 trên EKS và patch của Mạnh |
| Mạnh áp dụng patch | CHỜ Mạnh review |

## 7. Giới hạn và đề xuất cho thành viên khác

- **Thanh:** label `route` = `req.path` nên `/api/posts/<id>` sinh 1 series cho mỗi id. Đề xuất dùng
  pattern route (`req.route?.path`). Analysis không bị ảnh hưởng vì luôn `sum`.
- **Thanh:** muốn demo "V2 lỗi thật" qua Ingress thì cần cách bật lỗi trong `/api`, ví dụ bằng biến môi trường.
- **Hiếu:** Prometheus không bật persistence (mất metrics khi Pod restart, chấp nhận được cho demo);
  `grafana_admin_password` ở `environments/dev` có default `admin123`, nên bỏ default.
- **Leader:** README gốc nên ghi `servicemonitor.yaml` và `success-rate` cho khớp.
- Frontend Blue-Green không có analysis (nginx frontend không xuất metrics); promote thủ công.
- Tỷ lệ lỗi phía k6 có cả lỗi mạng phía client; đối chiếu với số liệu Prometheus trước khi kết luận.
