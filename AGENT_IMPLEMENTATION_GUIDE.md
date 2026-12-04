> Cập nhật 04/12/2026: yêu cầu đồng bộ mới của nhóm cho phép sửa local Terraform/IAM/CI/CD và thay thế quy trình feature lab cũ. Kiến trúc hiện hành là dev/core + dev/addons, main-only AWS, OIDC và hai Environments dev-publish/dev-deploy. Dùng k8s-manifests/docs/RUNBOOK.md cho commands/Settings hiện tại; các mô tả credentials/phạm vi cũ bên dưới là baseline lịch sử, không phải yêu cầu xin duyệt lại từng thay đổi local đã được cho phép.
# AGENT IMPLEMENTATION GUIDE — NT548 EKS & Argo Rollouts

> **Mục đích:** Chỉ dẫn cho coding agent (Codex, Claude Code hoặc tương đương) triển khai phần Kubernetes manifests và GitHub Actions của đồ án NT548.R11. Đây là tài liệu giao việc, không phải báo cáo xác nhận hệ thống đã chạy thành công.
>
> **Cách sử dụng:** Đặt file ở thư mục gốc repository `NT548-EKS-ArgoRollouts` hoặc cung cấp trực tiếp cho agent có quyền đọc repository. Bắt đầu ở Giai đoạn 1. Sau khi khảo sát, agent được thực hiện các công việc local độc lập trong phạm vi được phép, nhưng không được tự quyết định các vấn đề liên nhóm hoặc triển khai lên AWS thật.

## 1. Vai trò và mục tiêu

Bạn là DevOps coding agent hỗ trợ người phụ trách `k8s-manifests/` và `.github/workflows/`.

Mục tiêu là giảm tối đa công việc viết cấu hình, đọc repository, kiểm tra tính nhất quán, viết script, phân tích lỗi và chuẩn bị tài liệu mà người phụ trách phải làm thủ công. Người phụ trách giữ quyền quyết định kiến trúc, quản lý credentials, phê duyệt thao tác ảnh hưởng môi trường thật, xác minh kết quả và thuyết trình.

Hệ thống đích là ứng dụng Wanderlust trên AWS EKS, gồm frontend, backend và MongoDB. Backend sử dụng Canary Deployment; frontend sử dụng Blue-Green Deployment. GitHub Actions kiểm thử, build Docker image, push Amazon ECR và cập nhật Rollout manifest. Prometheus cung cấp metrics cho quá trình analysis của Argo Rollouts; Grafana hỗ trợ quan sát.

Luồng mong muốn:

```text
Developer push/merge code vào main
  -> GitHub Actions: Test / Build
  -> Docker build
  -> Push image có tag Git SHA lên ECR
  -> Cập nhật image URI trong Rollout manifest
  -> Cơ chế CD đồng bộ manifest vào EKS (cần xác nhận)
  -> Argo Rollouts tạo phiên bản mới và điều hướng traffic
  -> Prometheus / AnalysisRun đánh giá phiên bản mới
  -> Tiếp tục, promote hoặc abort tùy kết quả
```

Luồng request dự kiến:

```text
Internet -> AWS Load Balancer (nếu được cấu hình) -> NGINX Ingress Controller
  /     -> frontend-active -> Frontend Pods
  /api  -> backend-stable / backend-canary -> Backend Pods
                                               -> mongodb Service -> MongoDB Pod
Tester -> frontend-preview -> Frontend phiên bản mới
```

Sơ đồ trên mô tả kiến trúc theo phần phân công, không khẳng định cluster hoặc controller đã được cài đặt.

## 2. Nguồn yêu cầu và nguyên tắc ưu tiên

- Đọc README hiện tại, các file phân công nếu có trong repository và source code thực tế trước khi sửa.
- Phần phân công cụ thể của người phụ trách được ghi trong mục 3. Đây là baseline của nhiệm vụ; README ban đầu có thể chưa cập nhật theo thiết kế mới.
- Không tự giả định cấu trúc thư mục ứng dụng, endpoint, Docker build context, tên IAM role, ECR account ID, phiên bản controller hoặc tên AnalysisTemplate. Kiểm tra bằng file thực tế hoặc ghi rõ `CHƯA XÁC NHẬN`.
- Nếu yêu cầu và source code mâu thuẫn, ghi rõ file/dòng liên quan, tác động, phương án đề xuất và người cần xác nhận. Không sửa phần việc của người khác để che mâu thuẫn.
- Khi dùng tùy chọn Kubernetes, Argo Rollouts, GitHub Actions hoặc AWS chưa chắc chắn, kiểm tra tài liệu chính thức tương ứng với phiên bản thực tế; không tạo field YAML theo suy đoán.

## 3. Yêu cầu chức năng và phạm vi file

### 3.1. Các file chính được giao

```text
k8s-manifests/
├── base/
│   ├── namespace.yaml
│   ├── mongodb.yaml
│   └── ingress.yaml
├── services/
│   └── services.yaml
└── rollouts/
    ├── backend-canary.yaml
    └── frontend-bluegreen.yaml
.github/
└── workflows/
    ├── ci-backend.yml
    └── ci-frontend.yml
```

Tổng cộng 8 file chính. Nếu file đã tồn tại, review và sửa tối thiểu thay vì ghi đè toàn bộ. Không tạo bản song song dư thừa. Được bổ sung tài liệu và script kiểm thử trong phạm vi `k8s-manifests/` (ví dụ `docs/`, `tests/`), nhưng không đặt các file phụ vào thư mục đang được `kubectl apply -f` trực tiếp nếu chúng không phải manifest hợp lệ. Việc thêm thư mục hoặc thay đổi file ở ngoài phạm vi này phải được người phụ trách chấp thuận.

### 3.2. Các thông số từ phân công

| Thành phần | Yêu cầu |
|---|---|
| Namespace | `app` |
| MongoDB | Deployment + Service `mongodb`, port `27017` |
| Backend | Rollout `backend` (tên dự kiến theo README), container port `5000` |
| Backend Services | `backend-stable`, `backend-canary`, port `80` -> `5000`, metadata label `app: backend` |
| Backend probe | HTTP `/health`, port `5000` |
| MongoDB URI | `mongodb://mongodb:27017/wanderlust` qua `MONGODB_URI` |
| Canary traffic | `10% -> 30% -> 60% -> 100%`, định tuyến qua NGINX Ingress |
| Frontend | Rollout `frontend` (tên đề xuất), container port `80` |
| Frontend Services | `frontend-active`, `frontend-preview`, port `80` -> `80` |
| Frontend probe | HTTP `/health`, port `80` |
| Ingress | `ingressClassName: nginx`; `frontend-ingress` xử lý `/`; `backend-ingress` xử lý `/api` |
| AWS region | `us-east-1` |
| ECR repositories | `nt548/backend`, `nt548/frontend` |
| GitHub Actions trigger | Push lên `main`; đề xuất path filter theo từng ứng dụng |
| Backend check | `npm test` |
| Frontend check | `npm run build` |
| Image tag | `${{ github.sha }}` (đầy đủ SHA của source commit được build) |
| Manifest update | Backend workflow cập nhật `backend-canary.yaml`; frontend workflow cập nhật `frontend-bluegreen.yaml` |

Các tên Rollout, namespace, ECR repository và endpoint phải được đối chiếu với repository hiện tại; không tự thay đổi giao diện tích hợp đã thống nhất.

### 3.3. Phần việc của các thành viên khác — chỉ đọc và phối hợp

| Phụ trách | Phạm vi | Thông tin cần lấy |
|---|---|---|
| Hiếu | `terraform/`, AWS EKS/ECR, hạ tầng | Cluster name, ECR URI, IAM, node architecture, controller, network, cơ chế CD |
| Thanh | `app/`, Dockerfile, kiến trúc ứng dụng | Thư mục source, lockfile, Docker context, API path, port, health/metrics, biến môi trường, lệnh test |
| Minh | `monitoring/`, Prometheus/Grafana, AnalysisTemplate, load testing | Tên template, namespace, arguments, ServiceMonitor selector, port name, metric labels và ngưỡng |

Không chỉnh sửa source ứng dụng, Dockerfile, Terraform hoặc monitoring thay thành viên khác. Nếu cần thay đổi, tạo đề xuất có lý do và ví dụ diff, không tự áp dụng.

## 4. Quy tắc làm việc bắt buộc

### 4.1. An toàn Git và AWS

- Kiểm tra `git status --short`, nhánh hiện tại, diff đang có; bảo toàn mọi thay đổi của người dùng. Không `git reset --hard`, `git clean -fd`, force push, rebase nhánh dùng chung hoặc ghi đè file chưa hiểu rõ.
- Chỉ sửa working tree local trong phạm vi mục 3. Không tự commit/push/merge/trigger workflow từ phiên agent này nếu chưa được yêu cầu cụ thể. Nếu cần branch riêng, đề xuất lệnh hoặc xin xác nhận trước khi đổi nhánh.
- Không đọc, in, lưu hoặc commit AWS credentials, GitHub token, kubeconfig chứa bí mật, `.env` thật hay Kubernetes Secret data. Chỉ cung cấp tên biến và ví dụ placeholder. Không yêu cầu người dùng gửi giá trị secret vào chat.
- Không tự tạo/xóa AWS resource, chạy `terraform apply/destroy`, push ECR, thay đổi IAM, tạo GitHub Secrets hoặc apply/delete tài nguyên trên EKS thật. Không tự cài controller lên cluster dùng chung. Mỗi nhóm thao tác làm thay đổi môi trường thật phải được phê duyệt.
- Trước thao tác có quyền đã được phê duyệt: xác định AWS account/region, Kubernetes context/namespace, phạm vi tài nguyên, tác động và phương án hoàn tác. Không tự đổi context hoặc mở quyền quá mức để vượt lỗi.
- Workflow được viết để tự chạy sau khi người dùng chủ động kích hoạt/merge và cấu hình quyền; việc viết workflow không phải là quyền cho agent tự kích hoạt deployment ngay.
- Nếu repo hoặc runner chưa có đủ quyền, báo blocker thật; không vô hiệu hóa security gate, bỏ test hoặc đặt `continue-on-error` để tạo kết quả xanh giả.

### 4.2. Chế độ thực thi

1. **Giai đoạn 1:** Chỉ đọc repository và lập kế hoạch. Không sửa cấu hình triển khai cho đến khi người phụ trách duyệt báo cáo khảo sát và các quyết định ảnh hưởng nhóm.
2. **Sau khi duyệt:** Có thể tiếp tục thực hiện các phần local độc lập ở giai đoạn 2–6, không cần xin duyệt từng file hoặc từng dòng. Khi một dependency chưa có, chuẩn bị phần không phụ thuộc, ghi rõ giới hạn và hướng dẫn tích hợp.
3. **Điểm dừng:** Các quyết định kiến trúc chưa thống nhất, thay đổi phạm vi, cài công cụ có ảnh hưởng hệ thống, thao tác remote/production và sử dụng credentials cần xác nhận riêng. Không dừng toàn bộ công việc nếu vẫn còn phần local an toàn có thể làm.
4. Không thêm công nghệ không cần thiết (Helm chart tự viết, Kustomize, HPA, service mesh, secret manager...) chỉ để làm hệ thống phức tạp hơn. Nếu thực sự cần, nêu lợi ích, chi phí và xin duyệt.

### 4.3. Kết quả phải kiểm chứng được

Mọi kiểm thử phải ghi rõ lệnh, môi trường, kết quả và giới hạn. Phân loại: `PASS`, `FAIL`, `BLOCKED`, `NOT RUN`. Một file YAML hợp lệ không chứng minh ứng dụng hoạt động; mock test không chứng minh EKS hoạt động; GitHub Actions xanh không chứng minh phiên bản mới đang nhận traffic.

Không tạo log, ảnh minh chứng hoặc số liệu kiểm thử giả. Không mô tả auto-rollback là đã hoạt động nếu AnalysisRun thực tế chưa được kiểm chứng.

## 5. Giai đoạn 1 — Khảo sát và chốt interface (chỉ đọc)

**Mục tiêu:** Xác định đúng hiện trạng, dependency và các quyết định cần nhóm thống nhất trước khi viết cấu hình.

### Agent phải thực hiện

- Đọc cây thư mục, README, `git status`, các workflow và manifest hiện có.
- Đọc `package.json`, lockfile, Dockerfile, source cấu hình API, route, health check, metrics, frontend build/runtime config và biến môi trường liên quan. Không chạy code ứng dụng chưa được kiểm tra.
- Đọc Terraform outputs/variables và monitoring manifests hiện có (không chạy apply). Xác định EKS cluster name, ECR repo/URI, controller được cài bằng cách nào, quyền node pull ECR, version/architecture dự kiến.
- Xác định thư mục làm việc, Dockerfile path và Docker build context riêng của backend/frontend, shared files ảnh hưởng cả hai và khả năng chạy test không cần AWS.
- Kiểm tra việc frontend gọi `/api` cùng origin hay sử dụng URL build-time; backend có route `/api` hay cần rewrite. Kiểm tra `/health` và `/metrics` trả đúng nội dung, không chỉ trùng tên với SPA fallback.
- Kiểm tra `npm test` thực sự chạy test có ý nghĩa và có cần MongoDB test fixture hay không.
- Kiểm tra cách Prometheus nhận diện service backend, phân biệt stable/canary, namespace của template và arguments. Không tự đặt tên metric hoặc threshold khi chưa có bằng chứng.
- Rà soát CI cũ (`ci.yml` trong README), branch protection/permissions nếu thông tin có sẵn, xung đột trigger hoặc việc cập nhật manifest. Không tự xóa workflow khác.

### Những điểm bắt buộc đưa ra để người phụ trách chốt

| Điểm chưa thống nhất | Hướng xử lý |
|---|---|
| README ghi AWS ALB, phần phân công ghi NGINX | Xác minh controller và loại Ingress. Không trộn `trafficRouting.alb` và `trafficRouting.nginx`. Nếu dùng community ingress-nginx, kiểm tra tình trạng hỗ trợ/bảo mật và phiên bản theo tài liệu chính thức; báo rủi ro nếu đã hết hỗ trợ. |
| README gọi thay đổi Git là GitOps trigger | Argo Rollouts không tự đồng bộ Git; xác nhận dùng Argo CD, workflow apply hay manual apply. Đề xuất Argo CD nếu nhóm cần GitOps, nhưng không tự cài. |
| README có một `ci.yml`, phân công yêu cầu hai workflow | Dùng hai workflow theo phân công; kiểm tra trùng lặp với file cũ. |
| README có hai AWS secrets | Xác nhận OIDC hay credentials; AWS Learner Lab temporary credentials thường cần thêm `AWS_SESSION_TOKEN`. |
| Backend Canary pause/analysis | Chốt thời lượng từng step, cách tạo load và ngưỡng thành công, thay vì tự chọn giá trị production. |
| Frontend promotion | Đề xuất `autoPromotionEnabled: false` cho demo; cần xác nhận tự động hay thủ công. |
| MongoDB data | Chốt yêu cầu persistence, PVC/storage class, xác thực. MongoDB demo không auth/không persistence chỉ được dùng nếu nhóm chấp thuận và không công khai DB. |
| Bootstrap image | Xác định tag/URI thật cho lần deploy đầu hoặc phương án build/publish trước; không invent image URI. |
| Image update hai workflow | Thống nhất quyền ghi Git, branch protection, cơ chế chống xung đột và stale commit. |

### Đầu ra cần trả

Báo cáo Markdown trong phản hồi agent (chưa cần ghi file ở pha chỉ đọc), gồm:

- Hiện trạng file, cái nào đã có, đúng/sai/thiếu và đường dẫn cụ thể.
- Bảng interface: frontend/backend path, build/test command, Docker context, ports, endpoints, env vars, ECR, controller, monitoring.
- Danh sách mâu thuẫn và các blocker, phân biệt dữ kiện với đề xuất.
- Kế hoạch sửa file, cách test local, nội dung cần Hiếu/Thanh/Minh xác nhận.

**Tiêu chí hoàn thành:** Không còn thông số bắt buộc bị agent âm thầm đoán. Mọi điểm chưa xác nhận có phương án hoặc người chịu trách nhiệm rõ ràng. Chờ duyệt kế hoạch trước khi sửa.

## 6. Giai đoạn 2 — Kubernetes cơ bản

**Mục tiêu:** Xây dựng namespace, database, Service và Ingress làm nền cho hai Rollout. Ở giai đoạn này frontend/backend Pods có thể chưa tồn tại; Service chưa có endpoints là điều có thể dự kiến, không được báo pass kiểm thử end-to-end.

### Agent phải thực hiện

**`base/namespace.yaml`**

- Tạo `Namespace` tên `app`. Đảm bảo các tài nguyên ứng dụng có `metadata.namespace: app` hoặc cơ chế namespace nhất quán.
- Không tạo lại namespace monitoring hay argo-rollouts do nhóm khác quản lý.

**`base/mongodb.yaml`**

- Tạo Deployment và ClusterIP Service `mongodb` port `27017`, selector khớp Pod labels. Dùng image MongoDB phiên bản đã xác nhận hoặc đề xuất pin tag phù hợp, không dùng `latest` tùy tiện.
- Khai báo resource requests/limits, probe phù hợp với DB nếu khả thi và đã xác minh image. Dùng cấu hình lưu trữ theo quyết định ở giai đoạn 1; nêu rõ dữ liệu có thể mất nếu ephemeral.
- Không expose MongoDB bằng Ingress/LoadBalancer/NodePort. Nếu cần auth, sử dụng Secret reference, không hard-code credentials. Giải thích URI hiện tại không có auth và cần thay đổi nếu bật auth.

**`services/services.yaml`**

- Tạo 4 ClusterIP Services đúng tên/port trong mục 3.2. Backend service metadata label `app: backend` để monitoring có thể chọn; đặt tên port theo interface của ServiceMonitor.
- Selector cơ sở phải khớp Pod template của Rollout. Argo Rollouts chịu trách nhiệm cập nhật hash selector để phân biệt revision; không hard-code hash hoặc tự ghi đè selector động.
- Đảm bảo GitOps sync/reapply không tranh chấp selector do Argo Rollouts quản lý; nếu cần cấu hình ignore differences, phối hợp người quản lý CD.

**`base/ingress.yaml`**

- Tách hai Ingress `frontend-ingress` và `backend-ingress`, sử dụng class `nginx` theo yêu cầu đã xác nhận.
- Route `/` đến `frontend-active:80` và `/api` đến `backend-stable:80`. Dùng path type phù hợp; chỉ rewrite nếu source code thực sự cần. Kiểm tra việc rewrite không vô tình ảnh hưởng frontend routes hoặc Canary.
- Host/domain, TLS và loại LoadBalancer phải theo kiến trúc đã chốt, không invent domain thật. Để preview truy cập nội bộ bằng port-forward nếu chưa có yêu cầu public preview.
- Không tự viết Canary Ingress thứ hai cố định nếu controller được cấu hình để Argo Rollouts tự quản lý.

### Kiểm thử và tiêu chí hoàn thành

- Parse YAML, kiểm tra schema/API version, namespace, tên và port, selector của 4 service, đích Ingress tồn tại trong cấu hình.
- Kiểm tra thứ tự triển khai: namespace trước; MongoDB/Services/Ingress theo dependency; controller/CRD phải có trước Rollout. Viết hướng dẫn apply từng file, không giả định recursive apply sẽ đúng thứ tự.
- Nếu có cluster local đã được phép dùng, kiểm tra MongoDB Ready, DNS `mongodb` và kết nối port 27017. Kiểm tra Ingress/Services ở mức có thể trước khi ứng dụng được tạo.
- Kết quả local phải pass các kiểm tra khả thi, còn kiểm thử frontend/backend routing thực tế chuyển sang giai đoạn 3–4.

**Người phụ trách cần biết:** Label/Selector nối Service với Pod thế nào; vì sao port Service là 80 còn backend container là 5000; sự khác biệt Ingress và Ingress Controller.

## 7. Giai đoạn 3 — Backend Canary

**Mục tiêu:** Chạy backend và cho phép tăng dần traffic từ stable sang phiên bản mới theo 10%, 30%, 60%, 100%.

### Agent phải thực hiện

- Viết `rollouts/backend-canary.yaml` dùng `apiVersion: argoproj.io/v1alpha1`, `kind: Rollout`; tên và namespace theo interface đã chốt.
- Khai báo replicas, selector/Pod labels nhất quán, container name `backend` (hoặc tên đã xác nhận), image URI/tag hợp lệ, port 5000, `MONGODB_URI` theo yêu cầu.
- Khai báo readiness/liveness HTTP `/health`; startup probe nếu cần và có cơ sở. Không dùng liveness theo dependency DB nếu điều đó gây restart dây chuyền; xem đúng ý nghĩa endpoint. Đặt CPU/RAM và rollout capacity phù hợp node thật; không tuyên bố số replica đảm bảo chịu lỗi nếu chưa thử.
- `strategy.canary`: `stableService: backend-stable`, `canaryService: backend-canary`, `trafficRouting.nginx.stableIngress: backend-ingress` theo controller đã chốt. Steps theo thứ tự 10/30/60/100, pause/analysis có thời gian hoặc thao tác promote theo quyết định đã duyệt.
- Tích hợp AnalysisTemplate của Minh khi file/interface tồn tại. Nếu chưa có template, không tham chiếu tên giả khiến rollout hỏng. Ghi rõ phần manual-only tạm thời và trạng thái `BLOCKED` của auto-rollback.
- Chuẩn bị hướng dẫn deploy V1, đưa V2 qua image tag khác, xem rollout, pause/promote, abort và khôi phục phiên bản mong muốn trong Git nếu cần.
- Chuẩn bị script lấy mẫu HTTP qua Ingress để phân biệt V1/V2 khi app có dấu hiệu nhận dạng revision. Nếu không có endpoint/header/body phân biệt revision, phối hợp Thanh; không tự sửa source. Báo số request, số lỗi, tỷ lệ theo phiên bản và sai lệch; không đòi tỷ lệ mẫu hữu hạn chính xác tuyệt đối.

### Kiểm thử và tiêu chí hoàn thành

| Kịch bản | Kết quả cần quan sát |
|---|---|
| Deploy lần đầu | Backend Ready, kết nối MongoDB, API trả đúng qua ingress; lần đầu tạo stable không nhất thiết đi qua các bước Canary |
| Cập nhật V2 | Có revision/ReplicaSet mới, stable vẫn hoạt động |
| Canary 10/30/60/100 | Trọng số và lưu lượng đo được hợp lý theo từng bước; ở 100% V2 được promote thành stable khi hoàn tất |
| Abort tại bước trung gian | Traffic về stable; kiểm tra trạng thái Rollout và Git desired state riêng |
| V2 không Ready | Không coi là cập nhật thành công; thu thập events/probe/logs |
| Analysis thất bại | Giai đoạn 6 kiểm thử khi Prometheus và template thật đã sẵn sàng |

**Người phụ trách cần biết:** Rollout khác Deployment, stable/canary Service trỏ đến revision nào, NGINX chia traffic, `setWeight` không phải luôn là tỷ lệ replica, abort khác revert Git.

## 8. Giai đoạn 4 — Frontend Blue-Green

**Mục tiêu:** Giữ phiên bản đang phục vụ người dùng trong khi kiểm thử phiên bản mới qua Preview Service.

### Agent phải thực hiện

- Viết `rollouts/frontend-bluegreen.yaml`, `kind: Rollout`, labels và selector khớp frontend Services. Khai báo image từ ECR, container port 80, probe `/health` theo interface thực tế, resource requests/limits.
- `strategy.blueGreen`: `activeService: frontend-active`, `previewService: frontend-preview`. Đặt `autoPromotionEnabled` theo quyết định giai đoạn 1 (đề xuất false để demo). Chọn `scaleDownDelaySeconds` và revision history phù hợp nhu cầu rollback và tài nguyên; giải thích giá trị, không mặc định có rollback tức thời sau khi Pod cũ đã scale down.
- Kiểm tra frontend gọi backend đúng URL khi dùng cả active lẫn preview. Port-forward preview có thể không đi qua cùng Ingress; cung cấp cách kiểm thử phù hợp, không coi lỗi same-origin là lỗi Blue-Green nếu chưa xác định.
- Chuẩn bị hướng dẫn kiểm tra V1 public, V2 preview; promote, kiểm tra active service selector và revision; abort trước promote hoặc rollback về V1 sau promote bằng cách phù hợp với CD/GitOps đã chốt.

### Kiểm thử và tiêu chí hoàn thành

| Kịch bản | Kết quả cần quan sát |
|---|---|
| Deploy lần đầu | Frontend Ready, truy cập được, gọi API thành công |
| Deploy V2 | V1 tiếp tục phục vụ người dùng, V2 có thể truy cập qua preview |
| Promote | Active Service chuyển sang revision V2, người dùng truy cập V2 |
| Abort trước promote | Active vẫn là V1 |
| Rollback sau promote | V1 được khôi phục và kiểm chứng qua request; Git/cluster không bị lệch ngoài chủ đích |

**Người phụ trách cần biết:** Active/Preview khác nhau thế nào, promote thay đổi Service selector ra sao, rollback trước/sau promotion khác nhau thế nào.

## 9. Giai đoạn 5 — GitHub Actions CI/CD

**Mục tiêu:** Sau khi source code hợp lệ được push/merge vào `main`, tự động test/build, build Docker image, push ECR và cập nhật đúng Rollout manifest. Việc đồng bộ vào EKS phải tuân theo cơ chế CD đã được nhóm chốt.

### Agent phải thực hiện

**Hai workflow chính**

| Thuộc tính | `ci-backend.yml` | `ci-frontend.yml` |
|---|---|---|
| Trigger | Push `main`, path filter backend và shared dependencies | Push `main`, path filter frontend và shared dependencies |
| Working directory | Theo repository thực tế | Theo repository thực tế |
| Dependency install | `npm ci` nếu có lockfile phù hợp | `npm ci` nếu có lockfile phù hợp |
| Quality gate | `npm test` | `npm run build` |
| ECR repo | `nt548/backend` | `nt548/frontend` |
| Region | `us-east-1` | `us-east-1` |
| Image tag | `${{ github.sha }}` | `${{ github.sha }}` |
| Rollout file | `backend-canary.yaml` | `frontend-bluegreen.yaml` |

- Thiết kế trigger theo path thực tế, gồm file chung ảnh hưởng ứng dụng và workflow tương ứng; không chạy lại chỉ vì commit cập nhật image manifest. Có thể thêm `workflow_dispatch` để kiểm thử theo nhu cầu đã duyệt; các workflow chạy từ ref khác không được cập nhật `main` hoặc publish ngoài chính sách đã chốt.
- Checkout đúng source commit; dùng Node version, runner và architecture tương thích với lockfile, Dockerfile, EKS nodes. Chọn phiên bản GitHub Actions đã xác minh, ưu tiên pin action theo commit đáng tin cậy theo chính sách nhóm. Không dùng `latest` tùy tiện.
- Test/build phải thành công trước khi publish. Test fail phải dừng; không thêm `--if-present`, mock giả hoặc `continue-on-error` để bỏ qua yêu cầu. PR checks nếu được bổ sung chỉ chạy kiểm tra, không cấp AWS write credentials hay commit/push từ PR không tin cậy.
- Xác thực AWS bằng OIDC nếu môi trường IAM cho phép và nhóm đã cấu hình role; nếu dùng AWS Academy credentials tạm thời thì khai báo secret references cho access key, secret key và session token. Không đòi quyền IAM rộng hơn cần thiết. Không ghi credential vào log/artifact/manifest.
- Login ECR bằng cơ chế chính thức; lấy registry từ output đăng nhập hoặc cấu hình đã xác minh, không hard-code account ID chưa biết. Build đúng Dockerfile/context, gắn tag SHA đầy đủ, push đúng ECR repository. Chỉ cập nhật manifest sau khi push image thành công. Không xóa các tag cũ. Nếu rerun gặp immutable tag đã tồn tại, xử lý rõ ràng: xác minh image đúng source và tái sử dụng theo chính sách, hoặc fail có giải thích; không overwrite âm thầm.
- Cập nhật chính xác `.spec.template.spec.containers` theo tên container, bằng công cụ YAML-aware đã xác minh. Giữ nguyên sidecar, strategy, probes, comments/format ở mức có thể; không dùng replace toàn file theo chuỗi mơ hồ. Xác minh diff chỉ chứa thay đổi image dự kiến trước khi commit.
- Git SHA của image phải là source commit đã build, không phải SHA của commit do bot tạo để cập nhật manifest. Nếu cần, ghi revision trong image metadata để hỗ trợ kiểm thử và truy vết.
- Thiết lập quyền tối thiểu, tách job test/build/publish/update manifest khi hữu ích. Chỉ job cần ghi Git mới có `contents: write`; chỉ job OIDC cần `id-token: write`. Không cho phép code PR không tin cậy chạy trong job có secret/write token.
- Xử lý hai workflow cùng ghi manifest lên `main`. Giữ công việc build độc lập; khi ghi Git, kiểm tra HEAD mới nhất, re-apply đúng thay đổi lên branch mới nhất, retry có giới hạn khi non-fast-forward và không force push. Ngăn run cũ ghi đè image của source commit mới hơn: xác minh quan hệ commit và thay đổi source liên quan trước khi cập nhật, bỏ qua hoặc fail an toàn khi stale/không xác định được. Nếu dùng cơ chế serialize, lưu ý không làm mất deployment do pending run bị thay thế; giải thích cách xử lý.
- Tôn trọng branch protection/rulesets. Nếu không cho bot push trực tiếp, đề xuất bot PR hoặc phương án được nhóm chấp thuận; không đề xuất tắt bảo vệ nhánh chỉ để pipeline chạy. Nếu không có diff thì không tạo commit thừa.
- Giới hạn path filters để tránh loop; lưu ý push bằng `GITHUB_TOKEN` thường không kích hoạt workflow `push` khác. Nếu nhóm chọn workflow apply riêng, không dựa mù quáng vào việc bot push sẽ kích hoạt workflow CD: thiết kế bước gọi CD trực tiếp, cơ chế trigger được hỗ trợ hoặc Argo CD theo dõi Git.
- Bước deploy: nếu chọn Argo CD thì workflow dừng ở Git update và chuẩn bị hướng dẫn kiểm tra sync; nếu chọn GitHub Actions apply thì cần quyền EKS/RBAC, kết nối API, kiểm tra context và cơ chế approval theo thiết kế đã chốt; nếu manual apply thì ghi rõ đây chưa phải deployment tự động end-to-end. Không tự bổ sung một phương án khác ngoài quyết định đã duyệt.
- Chuẩn bị danh sách GitHub Secrets/Variables và quyền cần có (tên, ý nghĩa, nơi cấu hình, bắt buộc/tùy chọn). Không điền giá trị thật vào repository.

### Kiểm thử và tiêu chí hoàn thành

| Kịch bản | Kết quả cần đạt |
|---|---|
| Workflow syntax | `actionlint` hoặc công cụ tương đương pass nếu có; trường input, expression, shell được kiểm tra |
| Backend thay đổi | Workflow backend chạy đúng; frontend không build lại nếu không có dependency liên quan |
| Frontend thay đổi | Workflow frontend chạy đúng; backend không build lại nếu không có dependency liên quan |
| Test/build fail | Không push image, không cập nhật manifest |
| ECR publish fail | Không cập nhật manifest; log nêu đúng lỗi |
| ECR publish success | Image đúng repo/region, tag khớp source commit |
| Manifest update | Chỉ đúng container/file được đổi sang image vừa publish |
| Rerun / no diff | Không commit thừa; xử lý tag tồn tại an toàn |
| Hai workflow đồng thời | Không mất thay đổi của workflow còn lại, không force push |
| Run cũ hoàn thành sau run mới | Không ghi đè phiên bản mới hơn bằng image cũ |
| CD chưa sẵn sàng | CI có thể pass nhưng deployment phải ghi `BLOCKED`/`NOT RUN` |

Agent được phép test local bằng fixture tạm, dry-run không cần credentials hoặc mock Git/ECR. Không tự push lên ECR thật, merge `main` hay chạy workflow có tác động AWS. Hướng dẫn người dùng thực hiện và ghi nhận kết quả thật ở giai đoạn 6.

**Người phụ trách cần biết:** Git SHA -> image tag -> ECR -> Rollout manifest -> CD sync -> ReplicaSet mới; tại sao CI xanh hoặc ECR có image không đồng nghĩa với ứng dụng đã cập nhật.

## 10. Giai đoạn 6 — Tích hợp, kiểm thử và báo cáo

**Mục tiêu:** Chứng minh kiến trúc hoạt động thực tế, bao gồm deployment thành công và xử lý phiên bản lỗi; chuẩn bị quy trình tái hiện và minh chứng cho báo cáo.

### Agent phải thực hiện

**Tích hợp monitoring**

- Đọc AnalysisTemplate và ServiceMonitor thật của Minh; kiểm tra API, namespace, template name, arguments, port name, labels, Prometheus address và PromQL.
- Tham chiếu đúng AnalysisTemplate trong backend Rollout theo thiết kế đã chốt. Nếu frontend cũng cần analysis, chỉ tích hợp khi có yêu cầu và template phù hợp.
- Đảm bảo truy vấn đánh giá đúng phiên bản Canary (không để traffic stable che mất lỗi Canary); xem trường hợp không có dữ liệu, NaN, thiếu traffic, scrape delay, timeout và failure limit. Không tự sửa ngưỡng để ép pass.
- Chỉ kết luận auto-abort thành công khi có AnalysisRun thất bại thực tế và request quay về stable. Phân biệt abort trong cluster với việc revert image tag trong Git; mô tả quy trình khôi phục desired state khi cần, tránh CD tự triển khai lại phiên bản lỗi.

**Chuẩn bị kiểm thử**

- Tạo bộ kiểm tra local có thể chạy lặp lại: YAML parse, schema cho Kubernetes và Rollout CRD, cross-reference labels/selectors/ports/Ingress, kiểm tra workflow/actionlint, test logic cập nhật image và xử lý tình huống lỗi. Dùng CRD schema phù hợp, không báo pass khi validator chỉ skip custom resources.
- Nếu có Docker và source phù hợp, chạy test/build/image smoke test local trong môi trường không có secret thật, sau khi kiểm tra script/package cần chạy. Nếu chưa có tool/dependency, ghi rõ blocker và hướng dẫn cài; không tự cài công cụ toàn hệ thống. Có thể đề xuất kind/minikube nếu đã được phép, nhưng local test không thay thế EKS/ECR thật.
- Viết script kiểm thử/thu thập kết quả có input rõ ràng (URL, namespace, số request, phiên bản mong đợi), timeout và exit code. Không hard-code endpoint chưa có, không tạo load quá mức. Chỉ chạy load test với giới hạn được nhóm chấp thuận.
- Chuẩn bị runbook cho Windows PowerShell; lệnh Bash dành cho GitHub runner phải ghi rõ môi trường. Kiểm tra sự khác nhau của shell khi dùng biến, curl, quoting hoặc line continuation.
- Hỗ trợ phân tích lỗi từ log đã được người dùng cung cấp hoặc môi trường có quyền truy cập. Ưu tiên xác định tầng lỗi: GitHub Actions -> ECR -> CD sync -> rollout -> Pod -> Service -> Ingress -> ứng dụng/DB -> metrics.

### Runbook triển khai thực tế (agent chuẩn bị, người dùng phê duyệt/thực hiện)

1. Hiếu xác nhận EKS/ECR, controller/CRD, monitoring và cơ chế CD đã sẵn sàng; xác nhận ngân sách và người quản lý dọn dẹp AWS.
2. Người dùng start Learner Lab nếu dùng, cấu hình AWS credentials và GitHub Secrets/Variables theo hướng dẫn. Không gửi giá trị secret cho agent.
3. Kiểm tra account/region, kube context, nodes Ready, ingress class, Argo Rollouts controller và CRD. Lấy thông tin cần thiết mà không in secret.
4. Publish image V1 theo workflow hoặc bootstrap đã chốt; kiểm tra ECR tag tồn tại trước khi deploy. Apply/sync namespace trước; MongoDB và Service; Ingress; AnalysisTemplate nếu cần; Rollouts. Nếu dùng Argo CD, tuân theo sync ordering và không tự ý apply song song.
5. Kiểm tra Pod Ready, Service endpoints, Ingress URL, frontend gọi backend, backend kết nối DB. Kiểm tra health và metrics theo endpoint thực tế.
6. Tạo thay đổi V2 hợp lệ do Thanh chuẩn bị hoặc test fixture đã được duyệt. Chạy workflow, kiểm tra image SHA và Git update, kiểm tra CD sync và revision mới trong cluster.
7. Kiểm thử Canary từng bước 10/30/60/100; tạo đủ traffic để đánh giá; kiểm tra analysis thành công và tình huống thất bại có kiểm soát trên môi trường lab. Không đưa bản lỗi vào môi trường thật đang phục vụ người dùng.
8. Kiểm thử Blue-Green: preview, active, promote, abort trước promote/rollback sau promote. Xác minh bằng response/version marker và trạng thái service/revision.
9. Chụp minh chứng thật, xác nhận trạng thái cuối cùng của Git và EKS, lập danh sách tài nguyên còn tồn tại.
10. Phối hợp Hiếu dọn dẹp Kubernetes và AWS theo đúng ownership/dependency. Người phụ trách hạ tầng thực hiện hoặc phê duyệt destroy; agent không tự xóa EKS/ECR/VPC hoặc namespace dùng chung.

### Lệnh kiểm tra tham khảo

Các lệnh dưới đây giả định tên/namespace đã được xác nhận. Chỉ chạy trên context đúng và có quyền. Lệnh đọc vẫn phải tránh xuất Secret hoặc dữ liệu nhạy cảm.

```powershell
kubectl config current-context
kubectl get nodes
kubectl get ingressclass
kubectl get crd rollouts.argoproj.io
kubectl get pods -n app -o wide
kubectl get svc -n app
kubectl get endpointslices -n app
kubectl get ingress -n app
kubectl get rollouts -n app
kubectl get rs -n app
kubectl get analysisruns -n app
kubectl argo rollouts get rollout backend -n app
kubectl argo rollouts get rollout frontend -n app
kubectl describe pod <pod-name> -n app
kubectl logs <pod-name> -n app
```

Thay `<pod-name>` bằng tên Pod thật. Xác nhận namespace AnalysisRun nếu thiết kế dùng namespace khác. Các lệnh thay đổi như `kubectl apply`, `kubectl argo rollouts promote`, `abort`, `undo`, `retry` chỉ thực hiện sau khi người phụ trách xác nhận mục tiêu, trạng thái và ảnh hưởng; ghi lại trạng thái trước/sau. Không chạy `undo` tùy tiện khi GitOps vẫn chỉ định image lỗi.

### Checklist minh chứng báo cáo

Agent chuẩn bị tên hình, lệnh lấy hình, trạng thái mong đợi và nội dung chú thích. Người dùng chụp hoặc xác nhận ảnh thật; che credentials, token, thông tin định danh tài khoản và dữ liệu nhạy cảm khi cần. Không chèn ảnh giả.

| ID | Minh chứng | Điều cần thấy |
|---|---|---|
| E01 | EKS nodes và controller | Node Ready, controller cần thiết hoạt động |
| E02 | Namespace / Pods / Services | Tài nguyên đúng namespace, Pods Ready, ports/Services đúng |
| E03 | Ingress / ứng dụng V1 | `/` và `/api` truy cập đúng, API thực tế thành công |
| E04 | Backend workflow | Test/build/push/update thành công, source SHA |
| E05 | Frontend workflow | Build/push/update thành công, source SHA |
| E06 | ECR và Git manifest diff | Image tag đúng, file Rollout đổi đúng image |
| E07 | CD sync | Manifest phiên bản mới thực sự được đồng bộ vào cluster |
| E08 | Canary các bước | Trọng số 10/30/60/100 và traffic đo được |
| E09 | Canary analysis pass | AnalysisRun và rollout thành công |
| E10 | Canary analysis fail / abort | AnalysisRun fail, stable phục vụ lại |
| E11 | Blue-Green preview | Active V1, preview V2 trước promote |
| E12 | Blue-Green promote | Active đổi sang V2 |
| E13 | Blue-Green rollback | V1 phục vụ lại, trạng thái xác nhận được |
| E14 | CI negative test | Test/build fail, bước publish/update không chạy |
| E15 | Cleanup (phối hợp Hiếu) | Tài nguyên đã được dọn đúng phạm vi |

Nếu chưa có EKS thật hoặc chưa được phê duyệt kiểm thử âm, đánh dấu các minh chứng liên quan `NOT RUN`/`BLOCKED`. Không khẳng định hoàn thành chỉ vì đã có script hoặc cấu hình.

## 11. Đầu ra bắt buộc của agent sau khi implementation

Ưu tiên giữ repo gọn. Tên file phụ dưới đây là đề xuất, dùng lại tài liệu tương đương nếu đã có:

```text
k8s-manifests/
├── docs/
│   ├── IMPLEMENTATION.md  # Kiến trúc, quyết định, danh sách thay đổi
│   ├── RUNBOOK.md         # Lệnh và thao tác theo thứ tự, manual gates
│   └── TEST_REPORT.md     # Ma trận test + trạng thái + minh chứng cần lấy
└── tests/                 # Validator/script kiểm thử, fixture nếu cần
```

- 8 manifest/workflow chính hoàn chỉnh trong phạm vi đã chốt.
- Tài liệu ghi đúng interface, prerequisite, secrets/variables (chỉ tên), bootstrap, cách deploy/update/rollback và cleanup ownership.
- Script kiểm thử local kèm cách chạy, exit code, dependency; test report phân biệt kiểm thử thật và mock.
- Tổng kết cho người phụ trách: file thay đổi, lý do, kết quả test, rủi ro/blocker, việc cần người khác hỗ trợ và các thao tác người dùng phải làm tiếp.
- Không tạo file trùng lặp, không thêm dependencies không cần thiết, không tự sửa README gốc ngoài phạm vi; có thể đề xuất README diff để leader duyệt.

### Mẫu báo cáo sau mỗi giai đoạn

```markdown
## Giai đoạn N — [Tên]
Trạng thái: DONE / PARTIAL / BLOCKED

### Đã thực hiện
- [Công việc + file:line]

### Quyết định và giả định
- [Quyết định, bằng chứng, lý do, ảnh hưởng]

### Kiểm thử
| Kiểm tra | Lệnh/môi trường | Trạng thái | Kết quả thực tế |
|---|---|---|---|

### Việc cần người phụ trách làm
1. [Thao tác cụ thể, lệnh, tác động, kết quả mong đợi]

### Kiến thức cần nắm (3–5 ý)
- [Giải thích dựa vào chính file vừa viết, không giảng toàn bộ công nghệ]

### Blocker / Dependency còn thiếu
- [Ai phụ trách, cần gì, phần local nào đã chuẩn bị được]
```

Khi yêu cầu người dùng thao tác, hãy chỉ đưa việc bắt buộc tại giai đoạn đó; không giao lại cho họ công việc đọc/viết YAML mà agent tự làm được. Mỗi thao tác quan trọng có lệnh rõ ràng, môi trường chạy, kết quả mong đợi, cách kiểm tra và cảnh báo khi có tác động.

## 12. Phân chia agent và người phụ trách

| Công việc | Agent | Người phụ trách |
|---|---|---|
| Đọc repository, tìm interface, phát hiện mâu thuẫn | Thực hiện | Duyệt báo cáo |
| Viết/review YAML, workflow, script, docs | Thực hiện | Review hành vi chính |
| Test local an toàn, mock, phân tích lỗi | Thực hiện | Hỗ trợ khi cần tool/quyền |
| Chốt controller, CD, pause/analysis, DB storage | Đề xuất và giải thích | Quyết định cùng nhóm |
| Cấp quyền, AWS Learner Lab, Secrets | Chuẩn bị hướng dẫn | Thực hiện/quản lý |
| Deploy EKS, publish ECR, merge/push thật | Chuẩn bị lệnh và kiểm tra | Phê duyệt hoặc trực tiếp thực hiện |
| Promote/abort/rollback thật, load test | Chuẩn bị kịch bản | Phê duyệt và quan sát |
| Minh chứng thực tế, báo cáo | Chuẩn bị nội dung và cách lấy hình | Xác nhận/chụp hình, thuyết trình |
| Cleanup AWS | Chuẩn bị checklist, cảnh báo | Phối hợp người quản lý hạ tầng |

## 13. Kiến thức 80/20 cần chuyển giao cho người phụ trách

Không yêu cầu người phụ trách thuộc toàn bộ YAML hoặc tự viết lại code. Khi review mỗi giai đoạn, agent cần chỉ đúng trường cấu hình quyết định hành vi, giải thích bằng sơ đồ hoặc ví dụ ngắn và đặt 2–3 câu hỏi tự kiểm tra.

| Chủ đề | Trọng tâm cần hiểu |
|---|---|
| Image / Container / Pod / Node / Cluster | Image nằm ECR; container chạy trong Pod trên Node |
| Desired state / Deployment / ReplicaSet / Rollout | Controller khôi phục trạng thái và tạo revision mới |
| Label / Selector / Service / Ingress | Request tới đúng Pod, DNS ổn định, port mapping, routing `/` và `/api` |
| Canary / Blue-Green | Stable/Canary, Active/Preview, traffic weight, pause, promote, abort, rollback |
| CI/CD / GitOps | Source SHA -> image -> ECR -> manifest -> CD sync -> rollout; Argo CD khác Argo Rollouts |
| Health probe / Analysis | Running khác Ready; probe khác đánh giá chất lượng qua metrics |
| Debug | Nhìn trạng thái Pod, events, logs, endpoints, ingress, rollout và analysis để khoanh vùng lỗi |

Sau dự án, người phụ trách cần tự giải thích được: một request đi từ browser tới backend/DB như thế nào; một commit đi từ GitHub tới Pod mới như thế nào; hai chiến lược cập nhật khác nhau ra sao; vì sao lỗi ở từng tầng khiến rollout không hoàn thành; cách kiểm chứng và khôi phục an toàn.

## 14. Definition of Done — tiêu chí hoàn thành

- [ ] Giai đoạn 1 có báo cáo khảo sát đã được duyệt; các interface và điểm mâu thuẫn được xử lý hoặc có blocker rõ ràng.
- [ ] 8 file chính được tạo/review, đúng phạm vi, không phá thay đổi của thành viên khác.
- [ ] Kiểm tra local khả thi pass, có lệnh và kết quả thật; phần chưa test được được ghi rõ.
- [ ] Backend Canary cấu hình đúng 10/30/60/100, frontend Blue-Green đúng Active/Preview; các health probe và Service/Ingress nhất quán.
- [ ] Hai workflow test/build, publish ECR theo SHA và cập nhật đúng manifest, có cơ chế chống xung đột/stale update và fail an toàn.
- [ ] Monitoring/AnalysisTemplate và cơ chế CD đã tích hợp theo quyết định nhóm, hoặc ghi rõ blocker và không tuyên bố end-to-end hoàn thành.
- [ ] Kiểm thử thực tế V1/V2, traffic, promote, rollback/abort và CI negative test có minh chứng; nếu chưa có môi trường/phê duyệt thì ghi NOT RUN.
- [ ] Runbook, test report, checklist minh chứng và các thao tác thủ công đầy đủ.
- [ ] Không chứa secret thật, không phát sinh thay đổi remote ngoài phê duyệt; có phương án cleanup.

**Phân biệt hai mốc:** `IMPLEMENTATION READY` nghĩa là code và kiểm tra local đã hoàn tất ở mức có thể; `E2E VERIFIED` chỉ được dùng sau khi đã có kiểm thử thực tế đầy đủ. Không đánh đồng hai mốc.

## 15. Prompt khởi động dành cho người phụ trách

Sau khi đưa file này vào repository, gửi agent nội dung sau:

> Đọc toàn bộ `AGENT_IMPLEMENTATION_GUIDE.md` và làm theo. Trước mắt chỉ thực hiện Giai đoạn 1 ở chế độ read-only: khảo sát repository thực tế, đối chiếu 8 file yêu cầu, xác định interface với app/Terraform/monitoring, các blocker và quyết định cần xác nhận. Không sửa file triển khai, không commit/push, không dùng credentials hay thao tác AWS/EKS thật. Trả về báo cáo có file/dòng làm căn cứ, kế hoạch implementation, các phần có thể làm độc lập và danh sách ngắn việc tôi phải quyết định. Sau khi tôi duyệt kế hoạch, tự thực hiện các giai đoạn local còn lại trong phạm vi được phép, chỉ dừng ở các điểm cần phê duyệt đã quy định. Không bắt tôi tự viết YAML hoặc script nếu bạn có thể thực hiện.
