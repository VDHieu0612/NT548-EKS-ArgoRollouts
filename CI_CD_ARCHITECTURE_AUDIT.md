# CI/CD Architecture and Security Audit — NT548-EKS-ArgoRollouts

Ngày audit: **03/12/2026, Asia/Saigon**. Chế độ: **READ-ONLY**, ngoại lệ duy nhất là file báo cáo này. Đối tượng: working tree tại commit `18003bd4c5a043f578550a12e5fbaaa737188bd1`.

## 0. Executive Summary

Kiến trúc thực tế là **GitHub Actions push-based CD**: hai workflow theo service thực hiện checks → Docker build/ECR publish → commit image vào Git → `kubectl` reconcile ứng dụng → chờ revision Ready hoặc pause → public smoke. Terraform quản lý AWS và controllers; Argo Rollouts quản lý progressive delivery bên trong Kubernetes. Không có controller đồng bộ Git. Không có Argo CD/Flux; đây không phải lỗi kiến trúc mặc định.

Điểm tốt có implementation: `paths` filter theo service; PR chỉ checks; chỉ manifest job có `contents: write`; actions pin full SHA; source image dùng full Git SHA và OCI revision label; publisher/writer kiểm tra cùng repository fingerprint; writer chống stale source, non-fast-forward và không force push; feature có ECR prefix/cluster/tags riêng; app RBAC không cấp API đọc Secrets; preflight, server dry-run và smoke đã được lập trình. Bằng chứng: hai workflow; `scripts/cloud.py:22`, `common.py:70`, `git_writer.py:28`, `tests/update_image.py:37`, `scripts/branch_policy.py:4` trong `k8s-manifests/`.

**Chưa nên bật tiếp toàn bộ CD trước khi chốt các mục P0:**

1. Writer trực tiếp push `main`, mâu thuẫn tiêu chí PR-only; protection có thể làm writer fail sau khi image đã publish (F01).
2. Deploy lấy latest HEAD/cả hai service, không phải snapshot gắn với CI đã pass; không đợi checks của workflow service còn lại (F02).
3. HTTP Ingress công khai đưa các API ghi/xóa posts không có authentication ra ngoài; chỉ phù hợp dữ liệu demo có kiểm soát (F09).
4. Nếu dùng root `dev` cho đường `main`, ECR mặc định mutable/giữ tối đa 10 images và Grafana có password default hardcoded; không được suy rộng tính an toàn của feature sang dev (F06, F19).
5. Xác minh thực tế Environments, quyền issuer/CI, reviewers, branch rules và mạng runner trước khi bật flags. Tên Environment không chứng minh protection tồn tại (F07, F08).

Yêu cầu giảng viên được đáp ứng **một phần**: đã có trigger path filtering thực sự, nhưng thiếu phân loại manifest/infrastructure và required check ổn định; CI/CD tách jobs chứ chưa có một CI orchestrator/một CD orchestrator; chưa có reusable workflow/composite action; PR-only trên main chưa tương thích writer. Không có AnalysisTemplate/ServiceMonitor ứng dụng, nên automatic metrics-based rollback **chưa implement** (F11).

**Kết quả kiểm tra trong audit này:** validator contracts PASS (11 objects và hai workflows); 10 Python render/cloud guard tests PASS, AWS/Kubernetes dùng mock; 4 Node seed negative tests PASS, không kết nối DB. Không chạy backend Jest/integration, frontend build, Docker, actionlint, kubeconform hoặc Terraform. Không có chứng cứ runtime CI/CD/EKS do audit này tạo ra. Thành công Terraform Core/Add-ons/destroy trước đây và trạng thái AWS đã destroy là thông tin người dùng cung cấp, không phải kết quả được tái xác minh.

Giữ kiến trúc Terraform + ECR + EKS + Argo Rollouts, hosted runner cho lab khi mạng phù hợp, manual promotion, SHA tags và script reuse hiện có. Không cần chuyển sang Argo CD, Flux, Cilium hoặc OPA để hoàn thành đồ án này. Ingress NGINX đã retirement: ghi nhận giới hạn lab, không tự thay controller.

**Tổng số findings: 20 — Critical 0, High 5, Medium 12, Low 2, Informational 1.** Severity phản ánh ảnh hưởng/kịch bản có điều kiện, không khẳng định đã có khai thác hoặc sự cố trên cloud.

## 1. Repository Snapshot

| Hạng mục | Kết quả local |
|---|---|
| Working directory | `C:\Users\capta\Downloads\DevOps\NT548-EKS-ArgoRollouts` |
| Branch | `feat/eks-argo-rollouts-cicd` |
| HEAD | `18003bd4c5a043f578550a12e5fbaaa737188bd1` |
| Working tree trước audit | `git status --short`: không output; tracked/staged diff rỗng |
| Main local / origin/main | `10b5fe3` |
| Feature local / origin/feature | `18003bd`; ahead/behind theo metadata local: đồng bộ |
| So với main | `git rev-list --left-right --count main...HEAD`: `0 3` |
| Remote | Có remote tên `origin`, remote HEAD local trỏ main; không fetch, không xác minh default branch trên server; không đọc URL có thể chứa token |
| Branch khác trong refs local | `origin/app_v2` cùng `10b5fe3`; không thấy release branch |
| Tags / history | Không có tags local; log `--all` có 8 commits, không có merge commit trong history hiện có |
| Main tree | `git ls-tree --name-only main .github k8s-manifests iam-personal` không output: các phần CI/CD audit này chưa nằm trên main local |
| Workflows | `.github/workflows/ci-backend.yml`, `.github/workflows/ci-frontend.yml` |
| Reusable workflows / callers | Không có `workflow_call`; không có job `uses: ./.github/workflows/...` |
| Composite actions | Không có `.github/actions/` hoặc `runs.using: composite` |
| PR / Issue templates, CODEOWNERS | Không có trong `.github/` hiện tại; directory này chỉ có hai workflows |
| Root config / monitoring | Không có `config/` ở root hay `monitoring/`; config thực ở `k8s-manifests/config/` |

Các scripts đã khảo sát: toàn bộ 11 files `k8s-manifests/scripts/*.py`; `tests/{validate,schema_check,yaml_utils,update_image}.py`; sáu `tests/test_*.py`; năm CJS test/helpers; `iam-personal/{build_policies,prepare_personal,validate_policies}.py`. `prepare_*`, `request_run`, installer, writer và cloud entrypoint đều có side effects khi gọi CLI; audit không chạy chúng.

Tài liệu đối chiếu: `README.md`; các mục liên quan CI/CD, ownership, security trong `AGENT_IMPLEMENTATION_GUIDE.md`; `k8s-manifests/docs/{IMPLEMENTATION,RUNBOOK,TEST_REPORT,PROGRESS_AND_NEXT_STEPS,TERRAFORM_PROPOSAL}.md`; `iam-personal/{HUONG_DAN,ROLLBACK}.txt`. Tài liệu là nguồn mô tả/claim, không thay thế implementation. Chi tiết phạm vi và ngoại lệ đọc tại mục 12.

Provider metadata trong lockfiles: AWS `5.100.0`, Helm `2.17.0`, Kubernetes `2.38.0`; chỉ kiểm tra dòng provider/version, không kiểm chứng lại binaries/checksums. Không đọc state, plan, tfvars, kubeconfig, `.env`, credentials hoặc outputs runtime.

## 2. Architecture As-Is

### 2.1. Tổng thể và ownership

```mermaid
flowchart LR
    Dev[Developer / PR] --> GH[GitHub Actions: 2 service workflows]
    GH --> ECR[ECR: SHA-tagged images]
    GH --> Git[Manifest writer: same source branch]
    Git --> CD[Actions deploy: latest desired state]
    CD --> API[EKS API]
    TF[Terraform core] --> VPC[VPC / NAT / private nodes]
    TF --> ECR
    TF --> API
    Addons[Terraform add-ons] --> Ctrl[Argo Rollouts / ingress-nginx]
    Addons --> Mon[Prometheus / Grafana]
    Addons --> RBAC[Namespace app / deployer RBAC]
    API --> App[MongoDB + Backend Rollout + Frontend Rollout]
    Ctrl --> App
    Users[Browser] --> LB[Service LoadBalancer]
    LB --> Ctrl
    Mon -. chưa có app ServiceMonitor .-> App
```

Feature core: VPC `10.48.0.0/16`, 2 AZs, 2 public/2 private subnets, một NAT; EKS `nt548-rollouts-lab-cluster` 1.34, AL2023 AMD64, 2 desired nodes; ECR `nt548-rollouts-lab/{backend,frontend}` immutable, giữ tagged images. Hai local state roots core/addons tách biệt dev (`feature/core/main.tf:13`, `:26`, `:36`; `providers.tf:3`; `feature/addons/providers.tf:16`, dưới `terraform/environments/`).

Dev là root cũ, names mặc định `nt548-dev-*`; không có bằng chứng là production. Dev tạo core và Helm trong cùng root, không khai báo CI access principals, giữ CONFIG_MAP/creator-admin mặc định (`terraform/environments/dev/main.tf:35`; `modules/eks/variables.tf:59`). Feature add-ons quản lý namespace/RBAC, không để CI tự cấp quyền. Pod DNS dùng `mongodb:27017` trong namespace app; không pin Pod IP. VPC bật DNS support/hostnames (`modules/vpc/main.tf:4`), nhưng không có resource cấu hình/kiểm tra sức khỏe CoreDNS trong repo.

### 2.2. CI/CD entrypoints và modes

```mermaid
flowchart TD
    Event[Push / PR path match / manual dispatch] --> Req[request: read_request.py]
    Event --> Check[backend test hoặc frontend build]
    Req --> Mode{operation}
    Mode -->|checks / PR| End[Chỉ checks]
    Mode -->|bootstrap / release + publish flag| Pub[Docker build từ git archive SHA / ECR push]
    Check --> Pub
    Pub --> Write[Writer commit image trên fresh branch]
    Write -->|release + CD flag| Deploy[Reconcile latest manifests của cả hai service]
    Mode -->|deploy-existing + CD flag| Deploy
    Check --> Deploy
    Deploy --> Pre[Preflight / ECR existence / server dry-run]
    Pre --> Apply[Apply DB / Services / Ingress / Rollouts]
    Apply --> Smoke[Ready hoặc pause + public HTML/API smoke]
    Smoke --> Human[Operator tiếp tục promote / abort / rollback]
```

`read_request.operation()` trả `checks` cho PR trước khi validate branch; push đọc file control; dispatch dùng input. File control hiện tại main=`release` cho cả hai, feature=`checks` cho cả hai (`scripts/read_request.py:11`; `config/ci-request.json:2`). Không có detect-changes job/script tạo outputs backend/frontend. Chọn component trong helper là chọn **mode**, không phải diff detection. Test/build jobs vẫn chạy cả khi mode=`checks` hoặc `deploy-existing`.

`bootstrap` không deploy. `release` chỉ tự deploy nếu test/build, publish, manifest thành công và CD flag bật; Environment có thể yêu cầu approval nếu được cấu hình. `deploy-existing` bỏ publish/manifest, vẫn chạy quality job, và deploy **cả app** từ Git hiện tại. CD không build lại image; Docker build chỉ ở publish. Không có artifact download/upload, `workflow_run`, reusable workflow hay CD workflow riêng.

### 2.3. Job dependencies

```mermaid
flowchart LR
    BR[Backend request] --> BP[publish]
    BT[Backend test] --> BP
    BP --> BM[manifest]
    BR --> BD[deploy]
    BT --> BD
    BM --> BD
    FR[Frontend request] --> FP[publish]
    FB[Frontend build] --> FP
    FP --> FM[manifest]
    FR --> FD[deploy]
    FB --> FD
    FM --> FD
    BD -. cùng concurrency group theo branch .- FD
```

`deploy` dùng `always()` để vẫn xét nhánh deploy-existing khi manifest bị skip; có điều kiện test/build success rõ ràng. Không có dependency giữa backend test và frontend deploy hoặc frontend build và backend deploy. Publish concurrency theo service/branch/SHA; deploy concurrency chung `eks-app-${{ github.ref_name }}`. Không có workflow-wide concurrency; manifest retry tối đa ba lần giải quyết tranh chấp Git. Các cơ chế này giảm lost update nhưng không ràng buộc deployment snapshot với checked SHA (F02).

### 2.4. Credentials và ba tầng quyền

```mermaid
flowchart LR
    Issuer[Operator / credential issuer] -->|STS AssumeRole: helper chỉ khi apply| Session[Temporary CI session 1 giờ]
    Session --> EP[feature-aws-publish Secrets]
    Session --> ED[feature-eks-app Secrets]
    EP --> PJ[Publish job: GitHub contents read]
    ED --> DJ[Deploy job: GitHub contents read]
    PJ -->|IAM ECR upload| ECR[ECR]
    DJ -->|IAM DescribeCluster| EKS[EKS authentication]
    EKS --> Entry[Access entry: nt548-deployer group]
    Entry --> K[Kubernetes Role / RoleBinding]
    K --> App[App mutate + exec / preflight read]
    Token[GITHUB_TOKEN per job] --> W[Manifest job: contents write]
    W --> Repo[Git push branch]
    Review[Environment protection nếu cấu hình] -. kiểm soát job .-> PJ
    Review -.-> DJ
    Review -.-> W
```

Sơ đồ mô tả intended helper flow, không chứng minh role/session/secrets đang tồn tại. Terraform mặc định trust provisioner, còn trust example personal hướng đến issuer riêng; phải chọn route phù hợp, không giả định chúng tự đồng bộ (mục 6.2).

### 2.5. Progressive delivery

```mermaid
flowchart LR
    LB[HTTP LoadBalancer] --> N[ingress-nginx]
    N -->|/api: stable Ingress| S[backend-stable:80]
    N -->|canary Ingress do Rollouts tạo: 10/30/60/100| C[backend-canary:80]
    S --> BS[Backend stable Pods:5000]
    C --> BC[Backend new Pods:5000]
    BS --> DB[mongodb DNS:27017 / emptyDir]
    BC --> DB
    N -->|/| A[frontend-active:80]
    A --> V1[Frontend active Pods:80]
    P[frontend-preview:80] --> V2[Frontend new Pods:80]
    Operator[Manual operator] -->|promote đổi active hash| A
    Operator -->|promote từng pause| C
    Proxy[Local preview bridge] --> P
    Proxy -->|/api| LB
```

Backend là **traffic-based Canary** qua NGINX integration, không phải suy tỷ lệ traffic từ 2 replicas. Stable/canary Services có base selector `app`; controller thêm/quản lý `rollouts-pod-template-hash`. Backend steps pause vô thời hạn tại 10/30/60/100%; frontend Blue-Green `autoPromotionEnabled: false`, giữ old ReplicaSet 300 giây, history 3 (`rollouts/backend-canary.yaml:57`; `frontend-bluegreen.yaml:48`; `services/services.yaml:1`). Lần deploy đầu chưa có stable revision có thể không biểu diễn các bước V1→V2; phải demo lần update sau bootstrap.

NGINX longest path đưa `/api` tới backend, không rewrite; `/health` công khai tới frontend, `/api/health` không phải backend health. Backend `/health`, `/metrics`, `/error` nằm ngoài `/api`, không được public backend Ingress hiện tại route tới. Không dùng Pod IP tĩnh; URL API frontend mặc định same-origin; build arg có thể đổi sang absolute origin nên là cấu hình gắn với artifact. Cơ chế NGINX có mô tả chính thức tại [Argo Rollouts NGINX integration](https://argo-rollouts.readthedocs.io/en/stable/features/traffic-management/nginx/).

Không có AnalysisTemplate/AnalysisRun desired resources, `analysis` reference hoặc app scrape object. Không có pipeline promote/undo/abort tự động. `promote --full` bỏ qua các bước còn lại, không phải rollback. Abort của controller không sửa Git; undo/đổi image cần phối hợp desired state và pause/abort guard. Không có evidence traffic sampling hay rollback runtime.

## 3. Teacher Requirements Compliance Matrix

PASS dưới đây chỉ áp dụng logic/cấu hình đã đọc; runtime là UNVERIFIED trừ các checks local nêu rõ. PARTIAL = có một phần; FAIL = có logic trái yêu cầu; NOT IMPLEMENTED = không tìm thấy; NOT APPLICABLE phải có lý do.

| ID | Yêu cầu | Implementation thực tế | Bằng chứng file:line | Trạng thái | Mức độ ưu tiên |
|---|---|---|---|---|---|
| A1 | Main ổn định, PR/CI/approval | PR trigger có; writer vẫn direct push main | `.github/workflows/ci-backend.yml:12`; `k8s-manifests/scripts/git_writer.py:48` | FAIL | P0 |
| A2 | Feature/release/sync convention | Main + feature cố định; không release/tags/template/sync automation | `k8s-manifests/scripts/branch_policy.py:2`; refs/log local mục 1 | PARTIAL | P1 |
| A3 | Branch protection/rulesets thực tế | Chỉ có hướng dẫn, không settings export | `k8s-manifests/docs/RUNBOOK.md:165` | UNVERIFIED | P0 |
| A4 | Không force push/bypass | Writer normal push, fail khi denied | `k8s-manifests/scripts/git_writer.py:48` | PASS | P0 |
| B1 | Token least privilege | Read toàn cục, chỉ manifest write | Backend YAML `:23`, `:159`; frontend `:143` | PASS | P0 |
| B2 | PR không có cloud secrets | PR mode checks; publish/deploy loại PR; không pull_request_target | Backend YAML `:97`, `:188`; `read_request.py:12` | PASS | P0 |
| B3 | Pin actions / chống shell context injection | Full SHA; dynamic context qua env và quoted shell args | Backend YAML `:37`, `:127`, `:171` | PASS | P1 |
| C1 | Backend-only / frontend-only | Thực sự có service-specific workflow paths | Backend YAML `:6`; frontend `:6` | PASS | P0 |
| C2 | Shared tooling/config thay đổi | Cả hai workflow được kích hoạt | Hai YAML `:9` | PASS | P1 |
| C3 | Manifest / Terraform có validation path phù hợp | Không match; không infra workflow | Hai YAML `:6`; `tests/validate.py:86` | FAIL | P0 |
| C4 | Required status không treo do filter | Chưa có always-run aggregate gate | Hai YAML `:4`; mục 5 | PARTIAL | P1 |
| C5 | Dedicated detect-changes job | Không có; GitHub native paths là cơ chế hiện tại | Hai YAML `:30`; `read_request.py:11` | NOT IMPLEMENTED | P1 |
| D1 | Tách CI/CD rõ trách nhiệm | Tách jobs trong hai workflow, không CI/CD orchestrators riêng | Backend YAML `:46`, `:94`, `:184` | PARTIAL | P1 |
| D2 | CI fail chặn publish/deploy cùng run | needs + success condition, không continue-on-error | Backend YAML `:95`, `:185`; frontend `:79`, `:169` | PASS | P0 |
| D3 | Deploy đúng snapshot đã kiểm chứng | Latest tree/cả hai service không receipt checks trên snapshot | `cloud.py:208` | FAIL | P0 |
| D4 | Deploy image tồn tại không rebuild | deploy-existing; describe-images cả hai trước apply | `read_request.py:16`; `cloud.py:218` | PASS | P1 |
| E1 | Reusable workflow workflow_call/caller | Không có | Hai YAML `:3`, `:30` | NOT IMPLEMENTED | P1 |
| E2 | Composite action | Không có `.github/actions` | inventory `.github` mục 1 | NOT IMPLEMENTED | P1 |
| E3 | Reuse implementation logic | common/render/cloud/writer/shared tests có dùng thật | `cloud.py:16`; `git_writer.py:9` | PASS | P1 |
| F1 | Main/feature gates và Environments tách | Sáu tên environments, flags tách branch | Backend YAML `:98`, `:103`, `:156`, `:195` | PASS | P0 |
| F2 | Required reviewers/branch isolation enforced | Workflow không tự chứng minh setting | `RUNBOOK.md:132` | UNVERIFIED | P0 |
| F3 | IAM isolation theo chức năng | Hai AWS environments có thể dùng cùng CI session union role | `refresh_feature_secrets.py:25`; `feature/core/iam.tf:23` | PARTIAL | P1 |
| G1 | Full SHA source/image/manifest | Build archive, label, receipt, scalar edit | `cloud.py:41`, `:59`; `update_image.py:43` | PASS | P0 |
| G2 | Immutability/retention đồng nhất | Feature immutable/retain, dev mutable/count expiry | `feature/core/main.tf:31`; `modules/ecr/variables.tf:19`, `:43` | PARTIAL | P0 |
| G3 | Writer race/no overwrite | Fresh tree, ancestry, targeted edit/retry; kiểm tra tests tĩnh | `git_writer.py:31`; `update_image.py:48` | PASS | P1 |
| H1 | Hosted runner / architecture | Ubuntu 24.04; AMD64 Docker; preflight public endpoint | Backend YAML `:32`; `cloud.py:95`, `:114` | PASS | P1 |
| H2 | API CIDR reachability thực tế | Feature bắt buộc input; dev /0 mặc định; chưa runtime | `feature/core/variables.tf:34`; `modules/eks/variables.tf:82` | UNVERIFIED | P0 |
| I1 | CI không AWS admin | Policy templates giới hạn ECR/DescribeCluster, không provisioning | `access/iam-publisher.example.json:11`; `iam-deployer.example.json:6` | PASS | P0 |
| I2 | EKS access/RBAC, không Secrets API | CI group app mutate + preflight reads; không grant Secret | `feature/core/main.tf:57`; `access/eks-deployer-rbac.yaml:8` | PASS | P0 |
| I3 | IAM trust/boundary attach thực tế | Templates và hai đường bootstrap khác nhau; TF role không boundary | `feature/core/iam.tf:8`; `iam-personal/trust/ci-role-trust.example.json:8` | PARTIAL | P0 |
| I4 | OIDC | Không implement; không bắt buộc để Argo Rollouts hoạt động | Backend YAML `:127`; `feature/core/iam.tf:15` | NOT IMPLEMENTED | P3 |
| J1 | Traffic-based Canary | NGINX router + stable/canary + manual steps | `rollouts/backend-canary.yaml:57` | PASS | P1 |
| J2 | Blue-Green manual | Active/preview + autoPromotion false | `rollouts/frontend-bluegreen.yaml:48` | PASS | P1 |
| J3 | DNS/ports/probes/resources | Có cross-reference validation; không Pod IP tĩnh | `services/services.yaml:14`; `render.py:28`; Rollouts `:25`/`:34` | PASS | P1 |
| J4 | Metrics analysis / automatic rollback | Chỉ backend metrics endpoint và monitoring chart; không app integration | `app/backend/server.js:19`, `:60`; `validate.py:72` | NOT IMPLEMENTED | P1 |
| J5 | Bắt buộc Argo CD/Cilium | Không phải yêu cầu; nhóm giữ kiến trúc gốc | `cloud.py:236`; đề bài | NOT APPLICABLE | — |
| K1 | Backend tests / failure guard | Full npm test + local Mongo fixture + independent Jest summary | Backend YAML `:89`; `run-backend-tests.cjs:19` | PASS | P1 |
| K2 | Frontend tests quality gate | Build có; Jest/lint không được gọi | Frontend YAML `:73`; `app/frontend/package.json:6` | PARTIAL | P1 |
| K3 | Workflow/schema/TF/security checks | Workflow/schema có CI; TF/security enforcement thiếu | Backend YAML `:73`; `modules/ecr/main.tf:9` | PARTIAL | P1 |
| K4 | Smoke và failure handling | Có Ready/public smoke, không candidate semantic check/auto undo | `cloud.py:166`, `:185`, `:240` | PARTIAL | P1 |
| K5 | Tích hợp thực tế | Không thu runtime evidence trong audit; historical doc không đủ | `docs/TEST_REPORT.md:44`; mục 11 | UNVERIFIED | P1 |

Đường dẫn rút gọn trong bảng: YAML là `.github/workflows/ci-{backend,frontend}.yml`; scripts/tests/access/docs/rollouts/services nằm trong `k8s-manifests/`; `feature/...` nằm dưới `terraform/environments/`; `modules/...` dưới `terraform/`.

## 4. Detailed Workflow Inventory

### 4.1. `.github/workflows/ci-backend.yml` — Backend CI/CD

| Thuộc tính | Implementation |
|---|---|
| Triggers/branches | Push vào main hoặc exact feature; PR **base** main/feature; manual dispatch, nhưng workflow phải có ở default branch để dispatch khả dụng |
| Paths | `app/backend/**`, chính backend workflow, `k8s-manifests/{tests,scripts,config}/**` (`:6`) |
| Input | `operation`: bootstrap (default), release, deploy-existing; không có checks choice trên dispatch (`:17`) |
| Runner/timeouts | Tất cả `ubuntu-24.04`; request 5m, test 20m, publish 35m, manifest 10m, deploy 25m |
| request | Không needs; stdlib read_request; output `operation`; không secrets, không Environment (`:31`) |
| test | Không needs; Mongo `7.0.16` service port localhost 27017; Node 22; validator + Python full suite + installer + schemas + actionlint; npm ci, seed guards, fixture seed, full npm test wrapper (`:46`) |
| publish | needs request/test; non-PR, exact branch publish gate=true, bootstrap/release. Environment aws-publish hoặc feature-aws-publish. Checkout source github.sha, no persisted Git credential. Check đủ AWS session secrets và manifest gate; AWS auth; cloud publish (`:94`) |
| manifest | needs publish success; Environment manifest-write/feature-manifest-write; override `contents: write`; checkout source SHA + persisted credential; git_writer cập nhật backend image trên latest branch (`:151`) |
| deploy | needs request/test/manifest; always + test success + non-PR + CD branch gate; release cần manifest success, deploy-existing được phép khi manifest skip. Environment eks-app/feature-eks-app; latest branch checkout; cloud deploy (`:184`) |
| Outputs | request.operation; publish.source_sha, publish.repository_fingerprint. Writer ghi step output manifest_sha qua common.output nhưng step không id/job output, deploy không tiêu thụ manifest_sha |
| Artifacts | Không upload/download artifacts; npm cache không phải release artifact. Image ở ECR và commit image trong Git là outputs bền vững |
| Side effects khi workflow thật chạy | npm/pip/tool downloads, Mongo seed trong runner; Docker push; Git fetch/worktree/commit/push; AWS describe/auth; temporary kubeconfig/render; server dry-run, apply DB/Services/Ingress/Rollouts, seed DB qua exec và HTTP GET smoke |
| Failure handling | Steps mặc định fail; không continue-on-error. Publish fail → manifest skip → release deploy skip. Deploy fail không hoàn tác các resource đã apply. Pause Ready được coi là đạt điều kiện job, không phải hoàn thành promotion |
| Chưa xác minh | AWS session/quyền/settings/account runtime; success toàn bộ npm test; reviewer và runner EKS reachability; Actions run trên server |

### 4.2. `.github/workflows/ci-frontend.yml` — Frontend CI/CD

| Thuộc tính | Implementation |
|---|---|
| Triggers/branches/inputs | Như backend (`:3`), path riêng `app/frontend/**`, chính frontend YAML; shared tests/scripts/config match cả hai |
| Runner/timeouts | Ubuntu 24.04; request 5m, build 20m, publish 35m, manifest 10m, deploy 25m |
| request | Giống backend, `--component frontend`, output operation (`:31`) |
| build | Không needs; Node22/npm ci; duplicate validate/unittest/schema/actionlint; `npm run build`; không Mongo service, không npm test/lint (`:46`) |
| publish | needs request/build; gates/modes giống backend; Environment aws-publish/feature-aws-publish; source SHA checkout; `cloud.py publish --component frontend`; Docker build với VITE_API_PATH (`:78`) |
| manifest | needs publish; Environment manifest-write/feature-manifest-write; contents write; git_writer frontend (`:135`) |
| deploy | needs request/build/manifest; conditions tương đương backend với needs.build; cùng deploy group theo branch, vẫn reconcile cả hai service (`:168`) |
| Outputs/artifacts | operation/source_sha/repository_fingerprint; không exported manifest job SHA; không artifact handoff |
| Side effects/failure handling | Như backend cloud stages; build fail chặn publish và deploy của frontend run. Không chặn backend run bằng needs |
| Chưa xác minh | Production build trên Actions/Docker, frontend Jest, image frontend thực tế, preview/promotion runtime và settings |

Dispatch được suy từ local origin/HEAD=main và main tree thiếu workflows là **chưa đủ điều kiện theo metadata local**; server default branch chưa kiểm tra. Theo [GitHub manual workflow docs](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow), `--ref feature` không thay yêu cầu workflow tồn tại trên default branch. Helper push control-file là workaround đã implement, không được audit chạy.

### 4.3. Variables/Secrets thực sự được đọc

| Tên | Đọc ở đâu / scope cần thiết | Phân loại và lưu ý |
|---|---|---|
| `AWS_PUBLISH_ENABLED`, `FEATURE_AWS_PUBLISH_ENABLED` | job-level publish.if hai workflows | Nonsecret; đặt repo/org vars vì điều kiện xét trước khi vào Environment |
| `CD_ENABLED`, `FEATURE_CD_ENABLED` | job-level deploy.if | Nonsecret repo/org gate; không phải approval |
| `MANIFEST_PUSH_ENABLED`, `FEATURE_MANIFEST_PUSH_ENABLED` | publish precheck step env (`backend:123`, `frontend:107`) | Nonsecret; tài liệu yêu cầu repo vars. Không có check này lần nữa trong manifest job |
| `AWS_ACCOUNT_ID` | step env publish/manifest/deploy | Nonsecret; bắt buộc 12 chữ số; account được so với STS trong cloud, fingerprint ở writer |
| `ECR_PREFIX` | các cloud/writer step env | Nonsecret; thiếu thì suy từ branch profile; nếu khác profile bị từ chối |
| `ECR_BACKEND_URI`, `ECR_FRONTEND_URI` | các cloud/writer step env | Nonsecret optional; nếu rỗng dựng từ account/prefix/service; nếu có phải khớp chính xác |
| `EKS_CLUSTER_NAME` | step env cả ba cloud/writer jobs | Nonsecret; deploy thực sự dùng; publish/writer nhận nhưng không cần để push/edit image |
| `VITE_API_PATH` | step env cả ba; frontend publish sử dụng | Nonsecret, embedded trong frontend image; empty=same-origin; backend publisher không dùng |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | publish/deploy precheck và configure-aws-credentials | Ba tên Secrets session; không đọc giá trị trong audit; Environment hay repo đều có thể cung cấp theo context resolution |
| `GITHUB_TOKEN` | implicit cho checkout; manifest có contents write | Token job tự cấp, không cần tạo custom Secret; không truyền qua outputs |
| `AWS_REGION`, `IMAGE_PLATFORM`, `DEPLOY_BRANCH` | Workflow env cố định/ref | Không đọc từ `vars.AWS_REGION`, `vars.IMAGE_PLATFORM`, `vars.DEPLOY_BRANCH`; tạo chúng trong Settings không đổi behavior |
| `BACKEND_IMAGE`, `FRONTEND_IMAGE`, `MONGODB_URI` | Renderer hỗ trợ config/env khi gọi trực tiếp | **Không** được YAML đọc từ GitHub vars/secrets; source placeholders chưa bootstrap không tự lấy các Repository Variables cùng tên |

Không thấy Secret/token đi qua GITHUB_OUTPUT hoặc artifacts. Output chứa SHA/fingerprint/operation/manifest SHA, không credentials. AWS account ID được mask; ECR login password được truyền stdin; common.run không echo stderr có thể nhạy cảm (`common.py:20`, `:93`; `cloud.py:70`). Đây là static inspection, không phải quét logs thật. App DB/Redis logging URI sẽ cần review khi thêm auth (`app/backend/config/db.js:14`, `services/redis.js:13`); renderer hiện từ chối authenticated DB URI.

## 5. Changed Paths Test Matrix

**Cơ chế:** native `on.push.paths` và `on.pull_request.paths`, không phải dorny/paths-filter hay script git diff chọn service. `read_request` chỉ chọn mode sau khi workflow đã được trigger. Bảng dưới suy từ YAML; chưa trigger Actions, không gọi GitHub diff API. Tests contracts kiểm tra tập paths và từ chối broad manifest path (`tests/validate.py:84`, `test_contracts.py:51`), chưa chứng minh event dispatch thực.

Ký hiệu B = backend `request + test`; F = frontend `request + build`; RUN/SKIP chỉ xét trigger/checks, không hàm ý publish/deploy. Với push, cloud jobs tiếp tục theo modes/flags/approvals mục 4; PR luôn checks. Giả sử branch/base thuộc allowlist, không có commit skip directive và diff trong giới hạn GitHub.

| # | Tình huống | B | F | Publish/deploy theo implementation / loại bằng chứng |
|---|---|---|---|---|
| C01 | Chỉ `app/backend/server.js` | RUN | SKIP | Mode backend quyết định; feature hiện checks; suy YAML |
| C02 | Chỉ `app/frontend/src/pages/home-page.tsx` | SKIP | RUN | Mode frontend quyết định; suy YAML |
| C03 | Cả hai service | RUN | RUN | Độc lập publish; deploy serialize/cả hai, không đợi checks chéo |
| C04 | Backend package.json/package-lock | RUN | SKIP | Dependency cục bộ build lại backend |
| C05 | Frontend package.json/package-lock | SKIP | RUN | Dependency cục bộ build lại frontend |
| C06 | Shared `k8s-manifests/scripts/common.py` hoặc tests requirements | RUN | RUN | Bảo thủ chạy cả hai; mode release có thể rebuild cả hai |
| C07 | Shared `k8s-manifests/config/environment*.json` | RUN | RUN | Dù example không được publish command đọc, vẫn trigger |
| C08 | Shared config/dependency đặt ngoài ba thư mục trên, ví dụ root package config tương lai | SKIP | SKIP | Không có catch-all; phải định nghĩa dependency contract khi thêm file |
| C09 | Backend Dockerfile (kể cả optimized không dùng) | RUN | SKIP | Mọi file trong backend match; build dùng đúng file tên Dockerfile |
| C10 | Frontend Dockerfile/nginx.conf | SKIP | RUN | Có thể rebuild frontend |
| C11 | `app/docker-compose.yml` | SKIP | SKIP | Không được workflows sử dụng |
| C12 | `k8s-manifests/rollouts/backend-canary.yaml` | SKIP | SKIP | Manifest-only không validation/deploy tự động |
| C13 | Frontend rollout/Services/Ingress/Mongo/RBAC | SKIP | SKIP | Thay đổi config triển khai không được CI kiểm tra qua event này |
| C14 | Bất kỳ `terraform/**` | SKIP | SKIP | Không Terraform validation workflow |
| C15 | `iam-personal/**` | SKIP | SKIP | Policy/monitoring RBAC changes không có CI gate |
| C16 | Chỉ backend workflow YAML | RUN | SKIP | Backend checks có lint cả hai YAML |
| C17 | Chỉ frontend workflow YAML | SKIP | RUN | Frontend checks có lint cả hai YAML |
| C18 | `.github/actions/...` mới | SKIP | SKIP | Composite action hiện chưa tồn tại; thêm sau phải mở rộng paths |
| C19 | Root README/AGENT guide hoặc k8s docs Markdown | SKIP | SKIP | Không filter riêng theo extension |
| C20 | Markdown nằm trong `app/backend/` | RUN | SKIP | Over-build có thể xảy ra nếu mode release; extension .md không bị loại |
| C21 | Bot chỉ đổi rollout image | SKIP | SKIP | Ngoài paths; push bằng GITHUB_TOKEN còn không phát push workflow mới |
| C22 | `request_run --component backend` sửa ci-request + nonce | RUN | RUN | F vẫn build; helper đặt F=checks, B=mode đã chọn; không phải chỉ B CI |
| C23 | Manual dispatch B hoặc F | workflow chọn RUN | workflow còn lại không tự chạy | Không áp paths; input operation; default bootstrap; yêu cầu default branch workflow |
| C24 | Push nhiều commits, backend chỉ đổi ở commit đầu | RUN | SKIP nếu không F diff | GitHub push dùng before→after toàn range, không chỉ last commit |
| C25 | Push nhiều commits, đổi backend rồi revert hết trước after | SKIP nếu không path khác | SKIP nếu không path khác | Net diff có thể rỗng; không phải mọi commit đều được build |
| C26 | PR nhiều commits B+F | RUN | RUN | Theo diff PR merge-base→head; PR mode checks |
| C27 | Merge commit vào main chứa B hoặc F changes | Theo net diff merge push | Theo net diff merge push | Push path semantics, không suy theo tên merge commit; main config release nếu files đã được merge |
| C28 | Push arbitrary feature branch không đúng tên cố định | SKIP | SKIP | PR vào main/authorized feature vẫn có thể RUN theo base+paths |
| C29 | Tag push | SKIP | SKIP | Chỉ branch filters, không tag trigger; local chưa tags |
| C30 | PR chỉ docs/manifest/TF, nếu bắt buộc B và F checks | SKIP | SKIP | Có nguy cơ Pending required status; settings thực tế UNVERIFIED |
| C31 | Diff rất lớn / push hơn 1.000 commits / diff timeout | Có ngoại lệ GitHub | Có ngoại lệ GitHub | Không bảo đảm only-changed tối ưu tuyệt đối; xem nguồn bên dưới |

GitHub hiện mô tả push two-dot, PR three-dot; push >1.000 commits hoặc diff timeout có thể chạy workflow bất kể path; diff filter giới hạn 3.000 files. Workflow bị skip bởi paths có thể để required checks Pending. Không áp dụng máy móc giới hạn 300 files từ tài liệu cũ. Nguồn kiểm tra ngày audit: [GitHub workflow syntax — diff comparisons và path filters](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#git-diff-comparisons).

**Đánh giá:** đáp ứng yêu cầu chọn service cho source/Dockerfile riêng; không đáp ứng đầy đủ một pipeline monorepo có validation đúng với manifest/IaC và một required gate ổn định. Không cần build app khi chỉ Terraform đổi: nên có job infra phù hợp; manifest-only nên validate/deploy đúng policy, không rebuild image. Chỉ tách hai file YAML không đủ chứng minh filtering; ở đây bằng chứng chính là danh sách paths đã đọc. Nếu nâng cấp sang detector, cần test range push/PR/merge và aggregate gate `always()` kiểm tra kết quả các jobs cần chạy.

## 6. Security and Permission Matrix

### 6.1. GitHub GITHUB_TOKEN — từng job thực tế

Quyền khai báo tường minh ở workflow là `contents: read`; các scopes không khai báo là none theo semantics permissions, trừ quyền metadata nền tảng. PR fork có thể bị policy GitHub hạn chế thêm; bảng là quyền YAML yêu cầu, không xác nhận organization policy.

| Workflow/job | contents | pull-requests | id-token | Environment | Cần quyền / nhận xét |
|---|---|---|---|---|---|
| Backend/request | read | none | none | — | Checkout/read request; không cần write |
| Backend/test | read | none | none | — | Test/build/install dependencies; không AWS Secrets |
| Backend/publish | read | none | none | aws-publish / feature-aws-publish | Checkout/archive; AWS write do IAM, không do token này |
| Backend/manifest | write | none | none | manifest-write / feature-manifest-write | Commit/push; checkout persist credentials true |
| Backend/deploy | read | none | none | eks-app / feature-eks-app | Git fetch latest; Kubernetes write do RBAC; Git credential persisted để fetch |
| Frontend/request | read | none | none | — | Như backend request |
| Frontend/build | read | none | none | — | Build; không npm test; không cần repo write |
| Frontend/publish | read | none | none | aws-publish / feature-aws-publish | Như backend publish |
| Frontend/manifest | write | none | none | manifest-write / feature-manifest-write | Như backend manifest |
| Frontend/deploy | read | none | none | eks-app / feature-eks-app | Như backend deploy |

Bằng chứng đầy đủ: backend `:23`, `:159`; frontend `:23`, `:143`. Không có `pull_request_target`; fork PR không vào cloud jobs theo điều kiện hiện tại. Dynamic values đi qua env, quoted arguments và Python subprocess list; không thấy PR title/body/head-ref nội suy trực tiếp thành shell code. Dependency scripts của PR vẫn là untrusted code trên disposable hosted runner; không được tái dùng kết quả PR như bằng chứng để cấp secret cho cùng code không review. Actions SHA pinned; pip top-level requirements pinned nhưng transitives/base image tags chưa khóa toàn bộ supply chain (F13, F14).

### 6.2. AWS IAM — không đồng nhất với token GitHub

| Principal / policy | Quyền theo source | Giới hạn / chưa xác minh |
|---|---|---|
| Feature Terraform provisioner | Tạo/đọc/vận hành VPC/EKS/ECR; EKS access entry admin explicit (`feature/core/main.tf:51`) | Bộ personal guardrails cố ý cấm IAM/access administration; không thể dùng provisioner hạn chế chạy full core apply/destroy |
| Bootstrap admin | `bootstrap-iam-ADMIN-ONLY.json`: roles/trust, approved policy attachments/versions, service-linked-role create; `bootstrap-eks-access-ADMIN-ONLY.json`: approved access entries/association | Là đặc quyền thật, không cấp cho CI; actual attachment UNVERIFIED; UpdateAccessEntry/admin policy-version quyền rộng trong trusted scope, không coi filename ADMIN-ONLY là enforcement |
| Credential issuer | `ci-credential-issuer.json:5`: sts:AssumeRole đúng CI role; trust example `trust/ci-role-trust.example.json:8` | Issuer cần được trust thực tế; policy Allow của caller không đủ nếu trust không khớp |
| Terraform-created CI role | `feature/core/iam.tf:8`: trust provisioner; gắn **cả publisher và deployer** (`:23`, `:42`) | Không role-per-job, không permissions_boundary trong resource; helper personal trust không tự áp vào Terraform role |
| CI publisher | ECR GetAuthorizationToken `*`; DescribeRepositories/Images + layer upload/PutImage hai repos (`access/iam-publisher.example.json:4`) | GetAuthorizationToken wildcard phù hợp API, không tự cấp push mọi repo; template personal thêm region condition; TF dùng access templates, không dùng personal rendered policies |
| CI deployer | DescribeCluster đúng cluster; DescribeImages hai repos (`access/iam-deployer.example.json:4`) | Không IAM mutation, không AWS resource provisioning; quyền Kubernetes phải qua access entry/RBAC riêng |
| CI boundary personal | Union publisher+deployer (`iam-personal/policies/ci-role-boundary.json:3`) | File tồn tại không có nghĩa đã attach; boundary là trần quyền, không tự grant và cũng không tách publish/deploy |
| EKS control plane / node roles | Trust eks.amazonaws.com / ec2.amazonaws.com; AWS managed policies (`modules/eks/main.tf:4`, `:64`) | Node registry read-only theo managed policy cấp, không giới hạn chỉ lab repos trong source; không phải CI role |
| Monitoring operator | Group nt548-monitoring từ manifest personal | Không có access-entry cho group này trong core source; cần admin mapping riêng; RBAC file không tự map IAM principal |

Personal policies cố định account placeholder/region/resource names; EC2 mutations có resource/request tags, IAM PassRole cố định cluster/node role + PassedToService, guardrails Explicit Deny ngoài inventory (`policies/provisioner-{network,eks-ecr,guardrails}.json`). `Resource: "*"` trong Deny không cấp quyền. Discovery APIs không lọc riêng resources theo tags; CreateCluster wildcard/request tags không khóa tuyệt đối tên cluster/quota. Không kết luận mọi condition/action tương thích AWS bằng local evaluator; `validate_policies.py:75`, `:203` có network/API/write-report nên không chạy trong audit.

Hai đường cấp quyền phải phân biệt: default Terraform role trust provisioner; personal hướng dẫn external CI role trust issuer riêng và truyền existing principal. Nếu provisioner đang chịu `DenyActionsOutsideProvisioningInventory`, `sts:AssumeRole` bị chặn, nên không thể mặc định dùng nó để chạy refresh helper (`provisioner-guardrails.json:5`; `validate_policies.py:163`). Không tự sửa trust/boundary hoặc mở rộng provisioner. Theo [AWS permissions boundaries](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html), boundary phải được gắn vào entity và chỉ giới hạn identity-based permissions; actual effective rights còn phụ thuộc các policy liên quan.

Destroy: full core cần detach/delete roles/policies/versions và delete/disassociate access entries bằng owner/admin; provisioner hạn chế bị deny là behavior có chủ ý. ECR không `force_delete`; repo có images cần cleanup admin được duyệt. Gỡ add-ons/LB trước core; giữ API/authorization đủ lâu để Kubernetes/Helm cleanup; kiểm tra resource dependencies/finalizers. Source có nhiều action cần cleanup nhưng không chứng minh lần destroy trước từng lỗi cụ thể nào; không đọc logs/state để suy đoán (`iam-personal/HUONG_DAN.txt:280`; `cleanup-ecr-images-ADMIN-ONLY.json:24`).

### 6.3. Kubernetes RBAC

| Scope/resource | Verbs theo manifest | Đánh giá |
|---|---|---|
| app/services | get,list,watch,create,patch,update | CI có thể thay mọi Services trong app, không giới hạn resourceNames |
| app/deployments, ingresses, rollouts | get,list,watch,create,patch,update | Đủ reconcile; không delete, không RBAC/namespace mutation |
| app/pods, events, replicasets | get,list,watch | Read operational metadata |
| app/pods/log | get | Logs có thể chứa dữ liệu app; không đồng nghĩa chỉ metadata |
| app/pods/exec | get,create | Cần seed Mongo; thực thi được trong bất kỳ Pod app, không chỉ Mongo |
| app/analysisruns | get,list,watch | Chỉ read; không tạo analysis và không có template |
| Cluster nodes | get,list | Preflight AMD64/Ready; nhìn metadata toàn cluster |
| Namespace app / IngressClass nginx / CRD rollouts | get đúng resourceNames | Preflight reader, không cài CRD/controller |
| argo-rollouts deployments | get,list | Controller availability |
| ingress-nginx deployments/services | get,list | Controller/LB inspection |
| Secrets / rolebindings / clusterroles | **Không grant** cho nt548-deployer | Không được kết luận CI không thể tiếp cận secret gián tiếp: workload create/patch + exec có thể đọc secret đã mount hoặc dùng service account trong app |
| monitoring operator | monitoring read/log/portforward, app read services/pods/rollouts/analysis | `iam-personal/monitoring-rbac.yaml:1`; không write dashboards/templates; không được Terraform add-ons tự apply file này |

Bằng chứng: `k8s-manifests/access/eks-deployer-rbac.yaml:8`, `:55`, `:85`, `:109`. Không thấy NetworkPolicy, Pod Security namespace labels, workload securityContext/SA riêng trong manifests đã đọc. CI bị giới hạn app theo RBAC trực tiếp, nhưng app mutation vẫn là quyền mạnh; không phải app-resource whitelist hay ranh giới chống mọi privilege escalation. Provisioner có EKS cluster-admin explicit, tách khỏi CI.

### 6.4. Environments, branch protection và credential flow

| Job | Main Environment | Feature Environment | Secrets / protection cần xác minh |
|---|---|---|---|
| Publish | aws-publish | feature-aws-publish | Ba AWS session Secrets; exact branch rule; reviewer cho cloud publish |
| Manifest | manifest-write | feature-manifest-write | Không cần AWS Secrets; contents write do YAML; branch protection quyết định push có được nhận; reviewer độc lập nếu giữ chức năng này |
| Deploy | eks-app | feature-eks-app | Ba AWS session Secrets; đúng cluster/account; reviewer cho thay đổi cluster |

Sáu tên Environment chỉ là references. Theo [GitHub quản lý Environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments), Environment chưa tồn tại có thể được tạo không có protection/secrets; thiếu Secrets thường fail precheck, nhưng repo Secrets cùng tên có thể vẫn cấp giá trị. Không được coi missing Environment là fail-closed approval. Branch protection cũng không có export/config local để xác nhận. Review branch rules exact `main`/feature tương ứng, hạn chế bypass và self-review.

Repo-only Secrets/Variables **có thể** cấp dữ liệu mà workflow đọc, nếu GitHub account/repository hỗ trợ các Environment references đang dùng; YAML vẫn tham chiếu Environments và không tự có approval. Không nên coi đó là phương án chạy được trên mọi Free/private plan. Required reviewers trên Free/Pro/Team được tài liệu hiện tại giới hạn ở public repositories; private/internal cần kiểm tra plan/feature cụ thể. Nguồn: [GitHub deployments and environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments). Nếu không có reviewer feature, repo flag hay dispatch không thay được độc lập approval; phải chọn quy trình PR + người deploy được phân quyền, hoặc plan hỗ trợ.

Không có fallback feature flag sang main flag trong expressions. Tuy nhiên `vars.AWS_ACCOUNT_ID`/ECR/cluster và `secrets.AWS_*` là cùng tên ở mọi jobs; nếu Environment không định nghĩa, scope repository/organization có thể cung cấp giá trị. Feature guards chặn prefix/cluster/tags sai, STS chặn account khác biến account; **không có dedicated feature account ID hardcoded độc lập** để chặn cùng một account nhưng lab resources hợp lệ. Việc cùng account được tài liệu cho phép; tách account là quyết định quản trị. Precedence/timing của variables cần kiểm tra tại [GitHub variables reference](https://docs.github.com/en/actions/reference/workflows-and-actions/variables), không đặt gate dùng trong job.if chỉ ở Environment.

Helper `refresh_feature_secrets.py:25` dùng một session 3.600 giây cho hai feature AWS Environments: 3 Secrets × 2 = **6 cập nhật** mỗi refresh; không ghi vào manifest Environment. Main nếu vận hành tương tự cần quản lý hai AWS scopes khác. Approval/queue có thể làm session hết hạn trước deploy; không thấy TTL preflight hay refresh tự động. Thiết kế chia Environment chỉ cách ly scope GitHub/approval; khi cùng IAM role/session, không cách ly IAM privileges.

## 7. Findings

Các finding dưới đây là kết luận static hoặc rủi ro có điều kiện đã nêu, không phải xác nhận sự cố live. Scope file là phạm vi **đề xuất** cho một nhiệm vụ sửa sau này; không file nào trong đó được sửa trong audit.

### F01 — High — Manifest writer không tương thích PR-only trên main

- **Tiêu chí / loại:** A, G; mâu thuẫn implementation với yêu cầu giảng viên.
- **Bằng chứng:** `k8s-manifests/scripts/git_writer.py:46` (`write_manifest`), `.github/workflows/ci-backend.yml:156`, `:159`; frontend tương ứng `:140`, `:143`.
- **Trích code:** `subprocess.run(["git", "push", "origin", f"HEAD:refs/heads/{branch}"], ...)` (`git_writer.py:48`). `branch_policy.py:5` cho phép main.
- **Vấn đề / nguyên nhân:** writer dùng cùng đường direct commit/push cho main và feature, không có bot PR flow. Review Environment job không phải PR review của commit mới.
- **Kịch bản / ảnh hưởng:** bật main release → image publish → protected main từ chối push → manifest job fail và release deploy không chạy. Nếu cho bot bypass PR, mất nguyên tắc mọi main changes qua PR; source logic có khả năng push nhưng chưa chứng minh main hiện đang cho phép.
- **Đề xuất:** main writer tạo PR cập nhật image hoặc dùng release artifact được review/approval và không ghi generated manifest vào main. Feature có thể giữ direct writer theo policy lab nếu được chấp thuận; main không được hưởng ngoại lệ ngầm.
- **Trade-offs:** bot PR thêm vòng CI/merge và phải giải quyết no-loop + token event; artifact-driven CD giảm Git write nhưng cần receipt/audit trail riêng. Không tắt branch protection để chữa lỗi.
- **Kiểm thử sau sửa:** bật PR-only trên sandbox repo, main push bằng writer phải bị từ chối; image PR đi qua required checks/approval; merge mới deploy đúng image. Kiểm tra feature không ghi main.
- **Scope:** hai workflow, `git_writer.py`, control/config, writer tests, runbook; GitHub settings do admin xác minh/thay đổi trong nhiệm vụ riêng.

### F02 — High — Deployment snapshot không bị ràng buộc với CI đã pass

- **Tiêu chí / loại:** D, G, K; lỗi đảm bảo chất lượng/traceability.
- **Bằng chứng:** backend YAML `:185`, `:205`; frontend YAML `:169`, `:189`; `k8s-manifests/scripts/cloud.py:208` (`deploy`), `:211`, `:218`, `:233`.
- **Trích code:** `with latest_tree(branch=branch) as tree:`; `changed_tools = run(["git", "diff", ... "k8s-manifests/scripts", "k8s-manifests/tests"])`.
- **Vấn đề / nguyên nhân:** needs chỉ kiểm tra quality job của run/service này; deploy render latest branch/cả hai images. Guard tooling chỉ so scripts/tests, không kiểm chứng workflow/config/manifests/source của latest snapshot đã có checks hay approval tương ứng. ECR tồn tại không chứng minh image đó đã qua pipeline tin cậy.
- **Kịch bản / ảnh hưởng:** run S pass, chờ approval; commit T chỉ sửa manifest/Service hoặc thay image tag thành image cũ có trong ECR và CI không trigger; deploy checkout T, dry-run schema hợp lệ, ls-remote vẫn T → apply T. Hoặc frontend workflow fail nhưng backend workflow đã thỏa own needs vẫn có thể reconcile latest frontend manifest. Source mới chưa được build không tự thành image mới; rủi ro chính là desired config/image receipt chưa được xác minh.
- **Đề xuất:** CD nhận deployment revision và receipt gồm image digest/source SHA/check results; kiểm tra snapshot tổng hợp trước approval/apply. Nếu tiếp tục latest reconciliation để chống coalescing, phải có aggregate validation gate trên chính latest tree và kiểm chứng từng image.
- **Trade-offs:** pin snapshot dễ audit nhưng cần xử lý queue stale/coalescing; latest mode tăng khả năng hội tụ nhưng cần gate tổng hợp, không chỉ needs một workflow.
- **Kiểm thử sau sửa:** đưa manifest T chưa pass vào giữa approval, CD phải fail hoặc xin approval đúng T; giả lập service kia fail, image receipt giả, queue đảo thứ tự; không apply unchecked config.
- **Scope:** hai workflows, `cloud.py`, receipt/config model, contract/cloud tests, writer output handoff, runbook.

### F03 — Medium — Paths filter bỏ qua manifest, Terraform và IAM changes

- **Tiêu chí / loại:** C ưu tiên cao nhất, K; thiếu coverage thực tế.
- **Bằng chứng:** hai YAML `:6`; `k8s-manifests/tests/validate.py:86`.
- **Trích code:** `"k8s-manifests/tests/**", "k8s-manifests/scripts/**", "k8s-manifests/config/**"` trong expected path set; không có rollouts/services/base/access/terraform/iam-personal.
- **Vấn đề / nguyên nhân:** tập paths tối ưu cho image publication/no-loop, đang dùng thay cho toàn bộ validation routing. Các file quan trọng thay đổi không có event quality gate; validators tồn tại nhưng không chạy khi chỉ chúng đổi.
- **Kịch bản / ảnh hưởng:** sai targetPort hoặc Rollout strategy ở manifest-only PR không chạy checks; Terraform/IAM lỗi chỉ được thấy khi deploy hoặc làm tay. Thêm composite action tương lai cũng không match.
- **Đề xuất:** phân loại app build, manifest validation, infra/policy checks; không cần build app khi chỉ IaC đổi. Cập nhật cả validator đang cố định path set; không broad trigger publish cho mọi manifest bot commit.
- **Trade-offs:** thêm routing/gates làm YAML phức tạp hơn; giảm build không cần thiết và giữ no-loop bằng job conditions/event design.
- **Kiểm thử sau sửa:** matrix C01–C31; manifest-only phải validate, TF-only chỉ infra check, image bot update không rebuild app; shared dependency phải chạy service cần thiết.
- **Scope:** workflows, `validate.py`, `test_contracts.py`, shared path policy/test fixtures.

### F04 — Medium — Native paths ở workflow level có thể làm required checks Pending

- **Tiêu chí / loại:** A, C; rủi ro phụ thuộc Branch Protection chưa xác minh.
- **Bằng chứng:** hai YAML `:4`, `:12`; không có always-run required aggregate workflow/job. Semantics chính thức đã dẫn ở mục 5.
- **Trích code:** `pull_request: ... paths: *paths`.
- **Vấn đề / nguyên nhân:** nếu admin require cả backend và frontend checks cho mọi PR, workflow không match không được tạo để kết thúc status. Đây không phải kết luận repo hiện đang bị kẹt merge.
- **Kịch bản / ảnh hưởng:** backend-only PR có backend green, frontend required Pending; docs-only PR có thể treo cả hai. Bỏ required checks tùy tiện lại làm yếu PR policy.
- **Đề xuất:** entrypoint PR luôn chạy, filter ở job level, một aggregate gate có status ổn định xác nhận đúng jobs RUN/SKIP và fail khi job cần chạy bị fail/cancel.
- **Trade-offs:** tốn một job nhỏ cho docs-only nhưng đơn giản hóa branch rules; skipped job không được coi success nếu đáng ra phải chạy.
- **Kiểm thử sau sửa:** PR backend-only, docs-only, TF-only có một gate kết thúc đúng; inject fail/cancel vào required child gate phải fail. Chụp Settings + checks thay vì chỉ actionlint.
- **Scope:** workflows/aggregate gate, path tests, branch protection guidance.

### F05 — Medium — Thiếu reusable workflow/composite action và có duplication đáng kể

- **Tiêu chí / loại:** E, D; thiếu theo rubric và cơ hội bảo trì, không phải lỗ hổng tự thân.
- **Bằng chứng:** backend YAML `:73`, `:118`, `:167`, `:222`; frontend `:63`, `:102`, `:151`, `:206`; inventory `.github` chỉ hai YAML.
- **Trích code:** cả hai có `python3 -m venv "$RUNNER_TEMP/validation"` và bộ validate/unittest/install/schema/actionlint giống nhau.
- **Vấn đề / nguyên nhân:** mỗi service copy orchestrator publish/manifest/deploy và setup; không `workflow_call`, không `runs.using: composite`. Python scripts đã reuse business logic nhưng không loại YAML drift hoặc chạy shared tests hai lần.
- **Kịch bản / ảnh hưởng:** sửa security gate một workflow quên workflow kia; shared-only change chạy lặp full validators/tool downloads. Node setup gần giống nhưng backend test và frontend build thực sự khác, không nên ép giống hoàn toàn.
- **Đề xuất:** reusable workflow publish theo component với explicit inputs/permissions; một CD orchestrator; composite cho setup/validation steps thật sự dùng chung. Giữ Python common/cloud/render/writer làm logic core, không bọc mỗi lệnh thành action vô ích.
- **Trade-offs:** reuse giảm drift nhưng thêm interface/version management; Environment/secrets phải explicit, không `secrets: inherit` rộng không cần thiết.
- **Kiểm thử sau sửa:** lint caller/callee; permission propagation, branch guards, fork PR không secrets; assert hai service đều dùng gate đúng và không lặp shared suite khi cùng event.
- **Scope:** workflows, `.github/actions/` nếu được duyệt, contracts, docs; không thay công nghệ deployment.

### F06 — High — ECR dev mutable và count-expiry làm yếu rollback/traceability

- **Tiêu chí / loại:** G; lỗi cấu hình cho đường dùng root dev, feature đã tốt hơn.
- **Bằng chứng:** `terraform/environments/dev/main.tf:20`; `terraform/modules/ecr/variables.tf:19`, `:43`; `modules/ecr/main.tf:30`; `cloud.py:33`.
- **Trích code:** `default = "MUTABLE"`; `default = true` cho expire_tagged_images; `tagStatus = var.expire_tagged_images ? "any" : "untagged"`.
- **Vấn đề / nguyên nhân:** dev không override defaults; app SHA tags không bị registry cưỡng chế immutable và lịch sử image có thể hết hạn sau 10 images. Publisher chủ động refuse existing tag chỉ bảo vệ đúng code path này, không chặn principal khác ghi đè/tag race ngoài nó. Deploy dùng tag, không pin digest.
- **Kịch bản / ảnh hưởng:** image của source SHA bị đổi nội dung, hoặc stable/rollback tag bị lifecycle xóa sau nhiều releases; Git còn SHA nhưng không khôi phục đúng bytes. Feature `IMMUTABLE`, expire_tagged=false không có lỗi count-expiry này.
- **Đề xuất:** thống nhất policy cho root thật sự dùng CI/CD, immutable hoặc digest receipt, retention bảo vệ active/preview/rollback revisions. Đo storage thay vì tự xóa tagged images đang cần.
- **Trade-offs:** giữ image tăng chi phí; digest tăng độ dài cấu hình nhưng bảo đảm định danh nội dung. Đổi dev policy cần review riêng, không suy main=production.
- **Kiểm thử sau sửa:** xác minh runtime registry setting, overwrite test trong lab phải bị từ chối; nhiều releases không xóa image được rollback; deploy digest/receipt khớp.
- **Scope:** dev/module ECR configuration, cloud receipt/render, retention docs/tests.

### F07 — Medium — Function Environments không tách IAM privileges; boundary không được Terraform gắn

- **Tiêu chí / loại:** B, F, I; giới hạn least privilege theo source.
- **Bằng chứng:** `terraform/environments/feature/core/iam.tf:8`, `:23`, `:42`; `refresh_feature_secrets.py:25`, `:30`; `iam-personal/policies/ci-role-boundary.json:3`.
- **Trích code:** `for_each = { publisher = "iam-publisher.example.json", deployer = "iam-deployer.example.json" }`; helper cập nhật cùng `credentials` vào cả hai AWS Environments.
- **Vấn đề / nguyên nhân:** default CI principal có union push+describe-cluster và EKS group; publish session có thể được dùng với cùng EKS access nếu mạng cho phép, deploy session có thể ECR push. Terraform-created role không có permissions_boundary; file boundary personal chỉ là template dành đường bootstrap ngoài.
- **Kịch bản / ảnh hưởng:** compromise một cloud job/session mở rộng sang chức năng kia, dù GITHUB_TOKEN chỉ contents read. Không chứng minh AWS role thực tế đang có boundary hay các policies bổ sung nào.
- **Đề xuất:** tách publisher/deployer role khi cần isolation thực sự; gắn boundary rõ ownership nếu dùng, kiểm tra trust/session issuer. Với lab dùng chung role phải giải thích trung thực union scope và hạn chế người sửa privileged workflow.
- **Trade-offs:** riêng role tăng số sessions/refresh/trust và access mapping; shared role đơn giản cho demo nhưng không phải least privilege per-job.
- **Kiểm thử sau sửa:** publish principal không có EKS group/deploy rights, deploy principal không PutImage; kiểm tra actual attached policies/boundary và negative authorization bằng admin trong nhiệm vụ được duyệt.
- **Scope:** core IAM/access entries, personal templates/helper, workflow secrets mapping, docs; RBAC mapping nếu tách role.

### F08 — Medium — Approval phụ thuộc cấu hình ngoài repo; repo fallback có thể làm mất ý nghĩa Environment isolation

- **Tiêu chí / loại:** A, F; rủi ro cấu hình có điều kiện, **không** kết luận Settings đang thiếu.
- **Bằng chứng:** backend YAML `:103`, `:120`, `:195`; frontend tương đương; `RUNBOOK.md:132`, `:165`. Nguồn GitHub về Environment creation/plan tại mục 6.4.
- **Trích code:** `environment: ${{ github.ref_name == 'main' && 'aws-publish' || 'feature-aws-publish' }}` và generic `secrets.AWS_ACCESS_KEY_ID`.
- **Vấn đề / nguyên nhân:** tên Environment/flag không tự tạo reviewer, branch rules hoặc yêu cầu Secrets chỉ đến từ Environment. Missing Secrets fail precheck nhưng repo-level cùng tên có thể làm job chạy dù Environment mới chưa được bảo vệ.
- **Kịch bản / ảnh hưởng:** gõ sai/tạo Environment mới, gates bật và repo credentials/config dùng chung → mất intended approval/credential scope; feature guards vẫn chặn một số target nhầm nhưng không thay policy settings.
- **Đề xuất:** kiểm chứng sáu Environments/protection trước enable; hạn chế broad repository credentials cho cloud jobs; documented unsupported-plan route; PR-only và quyền workflow editors rõ ràng.
- **Trade-offs:** Environment-specific credentials giảm fallback rủi ro nhưng tăng refresh; repository-only đơn giản, không có per-function secret/approval isolation tương đương.
- **Kiểm thử sau sửa:** missing Environment/secret, wrong branch, self-review, wrong account và plan không reviewer phải có kết quả dự kiến; chỉ kiểm tra sandbox khi được phép, không đọc secret values.
- **Scope:** Settings do admin quản lý; YAML preconditions nếu cần, setup/runbook, secret helper policy; audit không đổi Settings.

### F09 — High — HTTP Ingress công khai expose API ghi/xóa posts không có authentication

- **Tiêu chí / loại:** J, K, security trước deploy; phát hiện source có ảnh hưởng khi public endpoint được mở.
- **Bằng chứng:** `k8s-manifests/base/ingress.yaml:28`; `app/backend/routes/posts.js:17`, `:34`, `:37`; controllers tương ứng `posts-controller.js:8`, `:125`, `:142`.
- **Trích code:** `router.patch('/:id', updatePostHandler);` và `router.delete('/:id', deletePostByIdHandler);` không auth middleware.
- **Vấn đề / nguyên nhân:** hostless HTTP `/api` tới Express router; routes CRUD chỉ validation dữ liệu, không kiểm tra người dùng/quyền sở hữu. Có auth router riêng không bảo vệ routes posts.
- **Kịch bản / ảnh hưởng:** người truy cập LB có thể sửa/xóa dữ liệu demo; có thể làm smoke fail/data sai trong lúc bảo vệ. Không xác minh live exposure; không thực hiện request khai thác.
- **Đề xuất:** trước public demo chốt chính sách read-only/authorized writes hoặc hạn chế nguồn truy cập ở lớp phù hợp; nếu dùng auth cần TLS và identity/ownership phù hợp. Không đưa dữ liệu thật vào demo hiện tại.
- **Trade-offs:** auth thay đổi app và test scope, không phải việc buộc phải làm trong audit; mạng hạn chế đơn giản hơn cho lab nhưng không thay authorization nếu mở rộng người dùng.
- **Kiểm thử sau sửa:** unauthenticated POST/PATCH/DELETE bị từ chối; authorized caller chỉ sửa dữ liệu cho phép; public read/smoke vẫn hoạt động; không dùng dữ liệu thật.
- **Scope:** app routes/controllers/middleware, ingress/access policy, backend tests và docs theo nhiệm vụ riêng.

### F10 — Medium — MongoDB ephemeral/không auth và không có network isolation manifest

- **Tiêu chí / loại:** J, I; giới hạn demo có chủ ý, cần kiểm soát.
- **Bằng chứng:** `k8s-manifests/base/mongodb.yaml:1`, `:49`; `scripts/render.py:28`; inventory không có NetworkPolicy.
- **Trích code:** `volumes: [{name: data, emptyDir: {}}]` (biểu diễn tương đương YAML `:49`); renderer chỉ cho internal unauthenticated URI.
- **Vấn đề / nguyên nhân:** data mất khi Pod bị thay, ClusterIP không phải auth boundary; không có repo NetworkPolicy giới hạn các Pods khác. Không pin Pod IP là đúng, nhưng DNS service không bảo vệ dữ liệu.
- **Kịch bản / ảnh hưởng:** recreate Mongo → mất dữ liệu người dùng → seed lại fixture; Pod có network reachability có thể truy cập Mongo không auth. Chưa xác minh chính sách ngoài repo hoặc network controls runtime.
- **Đề xuất:** với lab, ghi rõ disposable data, hạn chế quyền/truy cập và reset expectations; nếu cần persistence/auth thì thiết kế PVC/Secret/network isolation riêng và kiểm tra retention/backups.
- **Trade-offs:** ephemeral dễ cleanup/rẻ, persistence tăng state/backup/cleanup ownership; không ép đồ án phải thành production database.
- **Kiểm thử sau sửa:** Pod replacement, data retention/reset đúng tài liệu; allowed/denied network clients; không render mật khẩu plain env.
- **Scope:** Mongo manifest, render/validation tests, app connection design, runbook; không thay trong audit.

### F11 — Medium — Chưa có app scrape/analysis, README mô tả vượt implementation

- **Tiêu chí / loại:** J, K; chức năng thiếu và sai lệch tài liệu, không phải yêu cầu phải cài Argo CD.
- **Bằng chứng:** `app/backend/server.js:19`, `:60`; `k8s-manifests/tests/validate.py:72`; `rollouts/backend-canary.yaml:66`; `terraform/environments/feature/addons/main.tf:25`; `README.md:15`, `:87`, `:177`.
- **Trích code:** `require("analysis" not in canary ... , "No fake AnalysisTemplate")`; backend có `app.get('/metrics', ...)` nhưng không ServiceMonitor/AnalysisTemplate.
- **Vấn đề / nguyên nhân:** chart monitoring được cài nhưng không có app target/query/threshold/AnalysisTemplate liên kết Rollout. Validator hiện còn cố ý giữ manual-only. README nói tự rollback/GitOps trigger, trong khi Rollouts không watch Git và CD thật dùng Actions apply.
- **Kịch bản / ảnh hưởng:** gọi `/error` hoặc phát sinh 5xx không có metric analysis để tự abort; metrics endpoint tồn tại không chứng minh Prometheus đã scrape. Giảng viên có thể bác claim auto-rollback.
- **Đề xuất:** trước báo cáo, mô tả đúng manual-only; nếu yêu cầu automated analysis thì thống nhất scrape, labels stable/canary, PromQL, no-data policy, thresholds và gắn template thật. Không tạo template placeholder cho đủ tên.
- **Trade-offs:** manual-only đủ demo cơ bản, chưa đáp ứng automated analysis; analysis thật đòi traffic/reliability test. Theo [Argo Rollouts analysis docs](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/), AnalysisRun thực thi metric checks từ template, kết quả mới có thể chi phối rollout.
- **Kiểm thử sau sửa:** target UP/query có dữ liệu đúng revision; controlled failing candidate tạo failed AnalysisRun và controller abort; restore traffic và Git desired state; no-data/failure threshold có negative tests.
- **Scope:** monitoring integration chưa tồn tại, rollout, validator/contracts, README/runbook; nhóm giữ nguyên controllers đã chọn.

### F12 — Medium — Smoke gate không xác minh chức năng của candidate/preview

- **Tiêu chí / loại:** J, K; thiếu quality gate khi progressive rollout.
- **Bằng chứng:** `k8s-manifests/scripts/cloud.py:166` (`wait_revision`), `:176`, `:185` (`public_smoke`); Rollout probes `/health`.
- **Trích code:** `if observed and revision and (status.get("pauseConditions") or status.get("phase") == "Healthy"):`; public GET chỉ `/api/posts` và `/`.
- **Vấn đề / nguyên nhân:** Ready + intentional pause được coi thành công. Frontend public ingress vẫn active V1, preview V2 chỉ có health probe. Backend lấy một response hợp lệ có thể hoàn toàn từ stable, không xác minh image/version served/canary behavior.
- **Kịch bản / ảnh hưởng:** V2 frontend có HTML hợp lệ nhưng JS/API hỏng; `/health` vẫn 200, V1 public smoke green. Backend canary lỗi chức năng nhưng phần lớn requests tới stable. Job xanh không phải release completed hoặc mọi candidate đã được kiểm chứng.
- **Đề xuất:** smoke candidate có version/digest correlation và functional checks qua preview/target revision, rồi mới manual promote; giữ public smoke để bảo vệ active path. Report tách deployed/paused/promoted/healthy.
- **Trade-offs:** candidate routing/test phức tạp hơn; tránh suy traffic percentages từ vài requests. Không dùng promote --full để làm job xanh.
- **Kiểm thử sau sửa:** stable tốt + candidate chức năng hỏng nhưng health tốt phải bị candidate gate phát hiện; preview marker đúng; verify public path sau promote.
- **Scope:** cloud smoke/wait logic, preview bridge/operator runbook, app version markers/test interfaces.

### F13 — Medium — CI Node 22 khác Docker Node 20; image build chỉ được kiểm tra khi có AWS publish

- **Tiêu chí / loại:** H, K, G; artifact validation và reproducibility thiếu.
- **Bằng chứng:** backend YAML `:70`; frontend `:60`; `app/backend/Dockerfile:1`, `frontend/Dockerfile:2`, `:17`; `cloud.py:59`, `:69`.
- **Trích code:** workflow `node-version: '22'`, Docker `FROM node:20-alpine`; frontend runtime `FROM nginx:alpine`.
- **Vấn đề / nguyên nhân:** npm tests/build trên runner không cùng runtime/build baseline với image; không Docker build check trong PR/checks mode, nên chỉ phát hiện container build lỗi ở publish privileged job. Floating base tags cũng khiến source SHA không tự đủ để tái tạo bytes.
- **Kịch bản / ảnh hưởng:** Node22 pass nhưng Node20 dependency/native/build behavior khác; Docker build fail sau approval; cùng source trong môi trường khác tạo artifact khác nếu base tag thay đổi. Không kết luận đã có CVE hoặc runtime incompatibility hiện tại.
- **Đề xuất:** thống nhất supported Node baseline có chủ đích, thêm container build/no-push PR check; pin base digest hoặc lưu digest/build metadata trong receipt; test image thực tế theo nhu cầu.
- **Trade-offs:** PR build tăng thời gian/cache; pin digest cần cập nhật định kỳ; không cần đưa AWS credentials vào Docker check.
- **Kiểm thử sau sửa:** Docker build và runtime smoke trên image exact digest, PR không secrets, dependency lock hoạt động; test/build baseline matrix nếu giữ nhiều Node versions.
- **Scope:** workflows, Dockerfiles được dùng, artifact metadata/security update process, tests.

### F14 — Medium — Thiếu Terraform/security enforcement trong CI

- **Tiêu chí / loại:** K, I; quality gate thiếu, không chứng minh có vulnerability cụ thể.
- **Bằng chứng:** backend YAML `:73`, frontend `:63`; `terraform/modules/ecr/main.tf:9`; `cloud.py:22` chỉ describe/build/push.
- **Trích code:** `scan_on_push = var.scan_on_push`; không có bước đợi/đánh giá ECR scan result, dependency/container/IaC security policy hoặc Terraform validate job.
- **Vấn đề / nguyên nhân:** validate.py kiểm tra contract/schema, actionlint kiểm YAML workflow, không phải security scan toàn diện. ECR scan-on-push chạy bên registry nếu cấu hình có hiệu lực nhưng không gate publish/deploy. IAM evaluator không nằm trong CI và không thay AWS evaluation.
- **Kịch bản / ảnh hưởng:** Terraform syntax/contract lỗi lọt qua change; image có scan findings vẫn được manifest/deploy; dependency/repo secrets risk không được gate tự động. Không chạy scanner mới hay network tests trong audit.
- **Đề xuất:** chọn tập checks nhỏ đúng threat model: Terraform checks offline/scratch không state, dependency/image findings policy có ngoại lệ rõ, secret scanning theo metadata/approved tooling; lưu kết quả có thể truy vết theo digest.
- **Trade-offs:** scanner có false positives, tải rule/network/time; cần policy severity/waiver thay vì chỉ thêm công cụ đếm số lượng.
- **Kiểm thử sau sửa:** fixture IaC sai và image/dependency finding vượt ngưỡng làm gate fail; ngoại lệ có owner/expiry; PR không cloud secrets và không tạo tài nguyên.
- **Scope:** workflows/infra gate/security policy, validators, ECR result integration và docs.

### F15 — Medium — Recovery sau publish thành công nhưng writer fail chưa có entrypoint phù hợp

- **Tiêu chí / loại:** D, G, K; thiếu khả năng retry/resume.
- **Bằng chứng:** `cloud.py:33`, `:35`; `git_writer.py:55`; hai workflow input options `:21`; manifest needs publish.
- **Trích code:** `raise ValueError("SHA tag already exists; refusing overwrite. Use deploy-existing ...")`.
- **Vấn đề / nguyên nhân:** rerun publish cùng SHA fail an toàn khi image đã tồn tại; không có writer-only mode/receipt validation recovery. Deploy-existing dùng image **đã commit**, không tự lấy image vừa push nhưng writer fail.
- **Kịch bản / ảnh hưởng:** ECR push thành công → branch protection/network/config khiến writer fail; rerun toàn workflow không tới writer; deploy-existing deploy old Git image hoặc fail unresolved bootstrap token. Re-run failed job riêng có thể giúp tùy điểm fail/GitHub UI nhưng không phải recovery contract đã kiểm thử.
- **Đề xuất:** có đường resume manifest từ verified publish receipt/digest, xác minh provenance thay vì rebuild/overwrite; runbook mô tả failed-jobs retry và PR-only conflict.
- **Trade-offs:** chấp nhận existing tag mà chỉ kiểm tồn tại là không đủ; receipt/provenance thêm dữ liệu cần lưu, đổi source nonce để build lại đơn giản nhưng lãng phí và không giải quyết policy denial.
- **Kiểm thử sau sửa:** simulate fail sau push, retry không overwrite/rebuild, manifest chỉ nhận đúng image receipt; stale SHA/foreign repository bị từ chối.
- **Scope:** workflow modes/outputs, cloud publish recovery, writer, tests/runbook.

### F16 — Medium — Backend readiness không phản ánh MongoDB availability

- **Tiêu chí / loại:** J, K; health contract thiếu.
- **Bằng chứng:** `app/backend/server.js:53`, `:56`, `:78`; `config/db.js:5`; `k8s-manifests/rollouts/backend-canary.yaml:47`.
- **Trích code:** `/health` trả `res.status(200).json({ status: 'ok', ... })` vô điều kiện; `mongoose.connect(MONGODB_URI);` không await.
- **Vấn đề / nguyên nhân:** server có thể listen và Ready khi DB chưa kết nối hoặc mất kết nối; try/catch synchronous không xử lý promise rejection đầy đủ. Liveness/process health và readiness/dependency health đang dùng cùng endpoint.
- **Kịch bản / ảnh hưởng:** Pod Ready nhưng API posts fail/hang; Rollout Ready gate không phát hiện đúng dependency. Public smoke hỗ trợ phát hiện tại deploy nhưng không bảo vệ liên tục sau đó.
- **Đề xuất:** health/liveness nhẹ cho process; readiness phản ánh DB cần thiết và handling async connection/retry có chủ đích; không restart loop chỉ vì DB outage tạm thời.
- **Trade-offs:** readiness dependency có thể rút tất cả replicas khi DB lỗi; cần timeouts và phân biệt dependency failure với process deadlock.
- **Kiểm thử sau sửa:** DB unavailable/disconnect/reconnect, readiness chuyển trạng thái đúng, liveness không làm hệ thống tự khuếch đại sự cố; CI fixture/rollout gate dùng endpoints đúng.
- **Scope:** server/db initialization, rollout probes, backend tests và cloud wait contract.

### F17 — Low — Dockerfile variants không dùng có runtime lỗi hoặc không khớp ports

- **Tiêu chí / loại:** H, K; lỗi latent ngoài publish path hiện tại.
- **Bằng chứng:** `app/backend/Dockerfile_optimized:42`, `:47`, `:61`; `app/frontend/Dockerfile_optimized:32`, `:51`; `app/frontend/Dockerfile_multi-stage:28`; `cloud.py:60`.
- **Trích code:** backend optimized `RUN rm -rf node_modules` rồi `CMD ["npm", "start"]`; frontend optimized `npm ci --omit=dev` nhưng chạy `npm run preview` cần Vite devDependency.
- **Vấn đề / nguyên nhân:** nhiều variants chưa được workflow chọn/test; backend optimized xóa runtime dependencies; frontend optimized không có Vite sau production-only install, fallback npm install không chắc giữ runtime đúng. Frontend multi-stage là dev server 5173, không runtime NGINX 80.
- **Kịch bản / ảnh hưởng:** thành viên đổi `docker build -f ...` theo tên optimized/multi-stage sẽ lỗi start/Service port. Không quy lỗi này cho pipeline hiện đang dùng file `Dockerfile` đúng.
- **Đề xuất:** ghi rõ supported Dockerfile, loại bỏ hoặc sửa variants trong nhiệm vụ riêng nếu còn dùng; không tự chuyển publish sang variant.
- **Trade-offs:** nhiều variants hữu ích học tập nhưng cần mục đích/validation; một path chuẩn giảm nhầm lẫn.
- **Kiểm thử sau sửa:** build/run từng variant được tuyên bố supported, kiểm HTTP health/port và dependency runtime.
- **Scope:** Docker variants, README, optional container checks.

### F18 — Low — Branching/review/release conventions thiếu bằng chứng thực thi và templates

- **Tiêu chí / loại:** A; thiếu governance/documentation local.
- **Bằng chứng:** `.github` chỉ hai workflows; `branch_policy.py:2`; refs/log/tag snapshot mục 1.
- **Trích code:** `MAIN = "main"`, `FEATURE = "feat/eks-argo-rollouts-cicd"`; không generic feature/release branch policy.
- **Vấn đề / nguyên nhân:** chưa có Issue/PR templates, CODEOWNERS, tags/milestones trong refs local; không có quy trình sync main→feature được kiểm chứng hay settings export. Log không có merge commit **không chứng minh** không dùng PR vì có thể squash/rebase merge.
- **Kịch bản / ảnh hưởng:** thiếu checklist CI/security/rollback/evidence khi review, khó giải thích release boundary và ownership trước giảng viên. Không khẳng định collaborators thiếu review thực tế.
- **Đề xuất:** thống nhất feature/PR/main/release convention đủ nhẹ; PR checklist/owners và milestone tags có ý nghĩa; bảo vệ branch ở server, giữ evidence review. Sync main vào feature bằng quy trình được nhóm chọn, không tự thao tác Git trong audit.
- **Trade-offs:** tránh áp Gitflow/release branches phức tạp khi đồ án chỉ một lab; template không thay branch enforcement.
- **Kiểm thử sau sửa:** sample PR có reviewer/checks, required gate; tag trỏ đúng source/release receipt; test bypass policy bằng account đúng quyền trong sandbox được phép.
- **Scope:** `.github` templates/CODEOWNERS, contributing/release docs, settings quy trình; không tạo branch/tag lúc audit.

### F19 — High — Root dev có Grafana admin password default hardcoded

- **Tiêu chí / loại:** F, I; cấu hình bí mật không an toàn trong source cũ.
- **Bằng chứng:** `terraform/environments/dev/variables.tf:19` variable `grafana_admin_password`, default literal tại `:22`; `dev/main.tf:85` truyền vào Helm. Không trích giá trị.
- **Trích code an toàn:** `variable "grafana_admin_password"` và `sensitive = true` (`:19`, `:23`). Dòng default chứa password được cố ý không đưa vào báo cáo.
- **Vấn đề / nguyên nhân:** sensitive flag che display một số outputs, không biến default hardcoded thành secret an toàn hoặc ngăn password nằm trong Terraform state. Feature add-ons đã khác: không default, yêu cầu input dài tối thiểu 12 (`feature/addons/main.tf:1`).
- **Kịch bản / ảnh hưởng:** deploy dev không override → password có thể đoán từ source; ảnh hưởng dashboard nếu attacker có network access/port-forward hoặc quyền liên quan. Không có bằng chứng Grafana hiện public hay password đó đang được dùng; hạ tầng được người dùng báo đã destroy.
- **Đề xuất:** loại default trong nhiệm vụ riêng, cấp secret ngoài source, bảo vệ state/plan; đổi password nếu từng deploy bằng default. Giữ Grafana không public nếu không cần.
- **Trade-offs:** thêm manual secret injection/bootstrap, tránh làm Terraform state thành nơi chia sẻ không kiểm soát; feature input validation chỉ là độ dài, không chứng minh secret lifecycle tốt.
- **Kiểm thử sau sửa:** thiếu input phải fail; source/plan/log hiển thị không lộ giá trị; xác minh secret/version rotation với admin, không gửi giá trị vào chat.
- **Scope:** dev variables/Helm secret integration, runbook/state policy. Ngoại lệ audit: literal xuất hiện ngoài dự kiến khi đọc batch source `.tf`; đã không đọc lại hoặc sao chép giá trị (mục 12).

### F20 — Informational — Chưa đủ evidence runtime CI/CD/progressive delivery

- **Tiêu chí / loại:** K, integrity; giới hạn bằng chứng, không phải kết luận deployment thất bại.
- **Bằng chứng:** `k8s-manifests/docs/TEST_REPORT.md:44`, `:56`; `PROGRESS_AND_NEXT_STEPS.md:33`; audit commands tại mục 12.
- **Trích code/tài liệu:** `Cloud guard tests là mock` (`TEST_REPORT.md:41`); không có checked-in run logs/traffic datasets/chụp E01–E15 được xác minh.
- **Vấn đề / nguyên nhân:** tests local chỉ chứng minh contracts/guards; historical báo cáo 55 tests và Terraform validate có claim nhưng không kèm raw immutable outputs được đọc trong audit. Thông tin người dùng mới hơn xác nhận Terraform đã chạy/destroy không chứng minh app ECR/EKS rollout/analysis đã E2E pass.
- **Kịch bản / ảnh hưởng:** trình bày static PASS thành runtime success khiến kết luận bảo vệ không đứng vững; thiếu thông tin để xác minh settings/quyền/connectivity/traffic/rollback.
- **Đề xuất:** thu run ID/source SHA/digest/snapshot, approved settings metadata, workload revisions/traffic và failure evidence theo checklist mục 11 khi có môi trường và quyền; không dựng dữ liệu minh chứng giả.
- **Trade-offs:** integration test tốn thời gian/chi phí, cần kế hoạch demo/cleanup; static audit vẫn có giá trị phát hiện logic trước khi tốn cloud resources.
- **Kiểm thử sau sửa:** mỗi claim runtime liên kết artifact có thời gian/source/identity đã che thông tin nhạy cảm; negative test cho thấy gate dừng đúng và rollback behavior thật.
- **Scope:** báo cáo/evidence/runbook, các test tích hợp được duyệt riêng; audit hiện tại không chạy cloud.

### 7.1. Failure handling theo implementation hiện tại

| Tình huống | Dừng/tiếp tục/rollback thực tế | Bằng chứng và giới hạn |
|---|---|---|
| Backend unit/integration test fail | Wrapper fail cả khi teardown exit 0; chặn publish và deploy **cùng backend run** | `run-backend-tests.cjs:19`, `:37`; backend YAML `:95`, `:187`; không có gate chéo frontend |
| Frontend TypeScript/Vite build fail | build job fail, frontend publish/deploy bị chặn | frontend YAML `:75`, `:79`, `:171`; không chạy Jest/lint |
| Docker build fail | subprocess check=True → publish fail; chưa ECR push; manifest/release deploy skip | `cloud.py:69`; PR/checks mode không build image |
| ECR push fail | publish fail; có thể upload layers/tag side effect đã xảy ra một phần, không cleanup tự động | `cloud.py:72`, `:73`; resume F15 |
| Credentials thiếu / hết hạn / IAM AccessDenied | Thiếu secret fail precheck; auth/STS/ECR/EKS error dừng; không tự refresh hoặc tăng quyền | backend YAML `:125`, `:213`; `common.py:23`; mock AccessDenied test đã chạy |
| Wrong account/prefix/cluster/tags | Guard fail trước apply | `common.py:55`, `:86`; `cloud.py:88`, `:91` |
| Manifest YAML/CRD schema invalid | Nếu workflow được trigger, validator/schema fail; deploy render hoặc server dry-run fail trước writes nếu API schema phát hiện | `validate.py:17`; `schema_check.py:43`; `cloud.py:230`; manifest-only không trigger checks, schema không bắt mọi semantic lỗi |
| EKS API không reachable / RBAC thiếu | Describe/public endpoint guard, kube calls timeout/error; không tự mở mạng/cài controller | `cloud.py:95`, `:105`; `common.py:22` |
| Rollout đang pause/abort, desired containers đổi | `guard_pending` từ chối trước apply; không clear pause/undo | `cloud.py:148`; chỉ so containers, không toàn bộ pod template/strategy nên guard không bao phủ mọi revision-changing config |
| Same revision pause + Pods Ready | Job có thể thành công sau public smoke, vẫn chờ operator promote | `cloud.py:176`, `:179` |
| Canary analysis fail | Không có configured analysis nên pipeline không chủ động tạo failure này; nếu external controller khiến phase Degraded/abort thì wait fail | `validate.py:72`; `cloud.py:172`; không tự undo |
| New revision health/readiness fail | Wait tới timeout hoặc degraded; deploy fail; những resource đã apply không được transaction rollback | `cloud.py:166`, `:236` |
| Public HTML/API smoke fail | Retry khoảng 90s rồi fail; không automatic promotion/rollback | `cloud.py:185`, `:205` |
| Writer bị protection deny | Fail sau publish; không force; hướng dẫn reviewed PR nhưng chưa implement PR automation | `git_writer.py:48`, `:55`; F01/F15 |
| Branch advance trước apply | Guard ls-remote khác target_head → fail, yêu cầu rerun | `cloud.py:233`; không loại bỏ race sau lần check hoặc bảo đảm checks của HEAD |
| Apply thành công DB/Services nhưng Rollout sau đó fail | Cluster có trạng thái apply một phần; không all-or-nothing/undo | `cloud.py:236` đến `:244`; cần runbook reconcile/rollback |

### 7.2. Mức độ kiểm thử và evidence

| Hạng mục | Có code? | Kiểm chứng trong lượt audit | Kết luận được phép |
|---|---|---|---|
| Contract validator | Có cross-reference/permissions/triggers/actions checks | `python -B .../validate.py`: exit 0 | Có kiểm thử local, PASS 11 objects/contracts; không API runtime |
| Render/cloud guards | Có mocked ECR/architecture/pause guards, render/no-token/account tests | 10 tests `test_cloud.py`: OK, 0.225s | Có kiểm thử local; AWS/Kube đã mock, không tích hợp cloud |
| Seed boundary | Có reject remote host/app DB/credentials/options trước require/connect | 4 Node tests: pass=4, fail=0 | Có kiểm thử local; không kết nối DB |
| Full Python suite | Có 6 test modules, writer dùng temp Git repositories, preview test mở loopback servers | Chỉ static inspection ngoài test_cloud | Không báo 55 PASS mới; historical TEST_REPORT claim chưa tái xác minh |
| Backend Jest tests | Unit model mocks + integration HTTP/Mongo CRUD; wrapper chống false pass | Đọc code, không chạy | Đã implement, chưa kiểm thử trong audit; historical partial unit claims không thay full integration |
| Frontend Jest | App render + home integration có assumption backend localhost:3001/fixture counts | Đọc code, không chạy; workflow chỉ build | Có tests nhưng không CI test gate; không báo test PASS |
| Frontend production build | tsc prod exclude tests + vite; workflow có npm run build | Static inspection | Đã implement gate, chưa kiểm thử audit |
| Container build/runtime | Publish dùng Dockerfile, không PR container checks | Đọc tất cả 6 Dockerfiles; không Docker command | Không kết luận image build/run pass |
| actionlint / schema | CI có installer checksums/actionlint/kubeconform/pinned Rollout schema | Static inspection; không tải binaries/schema | Đã implement, không có kết quả thực thi mới |
| Terraform | Roots/modules/locks và historical validate claims | Đọc source/version metadata, không chạy Terraform | Đã implement IaC; người dùng báo từng deploy/destroy; audit không xác minh runtime |
| Security policy evaluator | Có evaluator riêng + service reference download + optional AWS simulation | Đọc code; không chạy vì network/report writes | Không chứng minh actual attached policy/Access Analyzer PASS |
| Smoke/traffic/promote/rollback | Có deploy smoke, manual runbook; analysis chưa có | Không runtime | E2E/traffic distribution/automatic rollback UNVERIFIED hoặc NOT IMPLEMENTED tương ứng |

## 8. Architecture Decision Review

Các lý do chỉ được gọi là quyết định đã ghi nhận khi có tài liệu; các lợi ích/lựa chọn dưới đây là đánh giá của audit, không gán động cơ chưa được ghi nhận cho nhóm.

### 8.1. Repository Secrets vs Environment Secrets; một vs nhiều Environments

Bài toán: cấp session/config đúng branch, approval cloud/write Git, giảm công quản lý credentials. Tài liệu `IMPLEMENTATION.md:30` và `RUNBOOK.md:130` ghi nhận branch/function isolation, step-scoped config, reviewers; vì vậy đây là rationale có bằng chứng. Không có bằng chứng main là production.

| Tiêu chí | 1. Chỉ Repository Secrets/Variables | 2. Một Environment mỗi target triển khai | 3. Branch/target × chức năng như hiện tại |
|---|---|---|---|
| Security | Mọi privileged workflow được sửa có thể tham chiếu cùng secrets; thiếu per-target approval scope | Secrets/branch/reviewer theo target, dễ nhìn target | Manifest Environment không cần AWS Secrets; publish/deploy scopes rõ |
| Least privilege | Không per-function/per-target credential isolation tự nhiên | Có target isolation, nhưng cùng Environment có thể đưa AWS Secrets vào writer context nếu gán cho writer | Tách GitHub secret availability; IAM vẫn union nếu cùng role (F07) |
| Approval | Repo flags/manual dispatch không tương đương required reviewer | Reviewer một target; có thể vẫn phải approve từng job tham chiếu | Tách publish/write/deploy approvals, có thể nhiều lần approve hai workflow |
| Branch isolation | Dựa conditions + IAM/scripts và Branch Protection | Deployment branch rules đúng target | Exact branch cho từng Environment, cấu hình lặp |
| Maintainability | Ít scope nhưng dễ cấp nhầm account/session | Đơn giản nhất khi chỉ một lab | Sáu names hiện tại; vars phải nhất quán, fingerprint phát hiện publisher/writer khác account |
| Refresh session/target | 3 Secret writes nếu dùng một session repo, nhưng dễ chia sẻ nhầm target | 3 writes cho một AWS session/Environment | 6 writes cho publish+deploy/target; manifest không AWS session |
| Complexity | Thấp về setup, cao khi phải tự thay approval/isolation | Vừa | Cao hơn, helper giảm copy thủ công nhưng không giảm TTL risk |
| Bảo vệ đồ án | Dễ cài, khó chứng minh phân quyền theo job | Dễ giải thích target isolation | Giải thích được ba đặc quyền Git/ECR/EKS, nhưng phải nói rõ không tự tách IAM |

**Kết luận cho repository hiện tại:** giữ phương án 3 trong đợt triển khai đồ án sắp tới, vì đã có code/helper/guards phù hợp và việc writer không nhận AWS Secrets có giá trị; phải xác minh protection thật và không gọi đó là IAM per-function isolation. Không cần migrate chỉ để giảm số names trước demo. Nếu xây lại pipeline nhỏ từ đầu với chỉ một lab/ít người, phương án 2 hợp lý hơn về vận hành, nhưng cần tách quyền writer/secrets có chủ đích. Phương án 1 chỉ phù hợp kiểm thử không cloud hoặc lab chấp nhận giảm isolation và có quy trình review/deploy thay thế đã được xác nhận.

Điều kiện phù hợp: plan hỗ trợ features cần dùng, reviewers có người độc lập, gates đặt đúng scope, không dựa repo fallback để cloud jobs vượt approval. Khi nên đổi: approval/refresh nhiều đến mức gây lỗi lặp, thêm nhiều targets/accounts hoặc cần tách roles. Chưa đủ thông tin: plan/visibility/actual credentials scope, ai approve và TTL thường chờ bao lâu; không thể định lượng chi phí approval hiện tại từ repo.

### 8.2. GitHub-hosted vs self-hosted runner

Bài toán là chạy Node/Docker và tiếp cận ECR/EKS. Source chọn `ubuntu-24.04`, Docker linux/amd64, Mongo service cho backend; scripts tải pinned actionlint/kubeconform/kubectl vào RUNNER_TEMP. Publish cần internet tới npm/pip/upstream tools/ECR/STS; deploy cần EKS API và HTTP LB. Không cần runner vào MongoDB private trực tiếp: seed qua `kubectl exec`. Nodes private cần outbound NAT để pull images; control plane có cả public/private endpoint.

Không tìm thấy ADR nêu vì sao chọn hosted; suy luận hợp lý là giảm quản trị máy và chi phí thường trực cho đồ án. Hosted disposable thuận lợi cho untrusted PR; IP nguồn động làm CIDR allowlist khó. Feature bắt buộc user chọn CIDRs, nhưng validation chỉ kiểm CIDR hợp lệ/không rỗng, vẫn chấp nhận /0. Dev default /0 là exposure bề mặt API, không tự cho anonymous authentication.

Self-hosted trong VPC phù hợp private endpoint, network cố định và build cache, nhưng phải patch/isolate/clean runner, tránh chạy fork PR trên runner có đường vào VPC/instance credentials. Một runner lâu sống dùng cho cả untrusted CI và privileged CD tăng rủi ro. Có thêm chi phí EC2 và vận hành.

**Khuyến nghị:** hosted cho lab hiện tại nếu có approved connectivity và controls; không tự mở /0 để chữa timeout. Chuyển sang runner/network trong VPC khi bắt buộc private-only hoặc CIDR cố định; không coi self-hosted là mặc định an toàn hơn. Chưa xác minh CIDRs/input actual, SGs, node capacity, LB/DNS, runner connectivity. Bằng chứng: `cloud.py:95`, `:114`; `modules/eks/main.tf:44`; `feature/core/variables.tf:34`.

### 8.3. Push-based CD vs Argo CD

Bài toán: đưa desired manifests vào cluster và xử lý drift. Nhóm đã chọn giữ kiến trúc gốc; code `cloud.py:208`–`:245` thực hiện apply, còn docs `IMPLEMENTATION.md:57` nói rõ không dựa bot push kích hoạt workflow khác.

Push-based CD có ít controller, job graph/approval rõ, thuận lợi demo nhỏ. Hạn chế là Actions giữ cloud session, network public API, snapshot gate F02 và không continuous drift reconciliation sau job. Argo CD có thể watch Git và reconcile drift, tách apply khỏi Actions; thêm controller/RBAC/credentials/ownership, phải xử lý hash selectors và PR artifact flow. Nó không tự làm tests/provenance/analysis đúng.

**Khuyến nghị:** giữ Actions CD và sửa contract snapshot; không coi thiếu Argo CD là defect. Chỉ cân nhắc GitOps controller khi thực sự cần drift management/multi-cluster và có người vận hành. Chưa có evidence nhu cầu đó. README “Kubernetes phát hiện phiên bản Git mới” cần được sửa bằng mô tả push-based thật, không tự cài công nghệ để khớp README.

### 8.4. Temporary credentials vs OIDC

Bài toán: AWS authentication từ Actions. YAML yêu cầu đủ access key/secret key/session token; helper assume role 1 giờ và gửi stdin; IAM trust dùng `sts:AssumeRole`, không GitHub OIDC provider hay `AssumeRoleWithWebIdentity`.

Guide `AGENT_IMPLEMENTATION_GUIDE.md:283` ghi OIDC nếu môi trường IAM cho phép, temporary credentials nếu lab cấp theo session; đây là rationale tương thích lab, **không phải bằng chứng account hiện tại cấm OIDC**. Personal account có thể hỗ trợ, cần quyền admin thiết lập.

Temporary session ngắn hạn dễ dùng với cơ chế cấp hiện có nhưng phải cập nhật 6 secret entries/feature refresh, có rủi ro expiry qua queue/review và chia sẻ session union. OIDC cấp credentials just-in-time, bỏ copy session secrets; cần provider/role trust giới hạn audience/sub theo repo/branch hoặc Environment, permissions `id-token: write` chỉ job cần. Không phải chỉ thêm permission là xong. [GitHub OIDC in AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) mô tả trust và subject constraints.

**Khuyến nghị:** OIDC là cải tiến hợp lý khi có IAM ownership, không phải prerequisite để Argo Rollouts hoạt động hay tiêu chí auto-fail đồ án. Trước demo với temporary sessions, refresh theo kế hoạch và không dùng provisioner/admin session trong CI. Chưa biết issuer/trust thực tế, expiry/rotation evidence; không đọc chúng trong audit.

### 8.5. Shared CI IAM role vs separate roles

Bài toán: least privilege theo cloud job. Code default gắn hai policies cho một principal; helper dùng cùng session. Không có ADR giải thích lựa chọn role chung ngoài cấu hình lab đơn giản; nhận định giảm vận hành là suy luận.

Shared role ít trust/mapping/refresh, vẫn giới hạn hai repos/cluster và không AWS provisioner. Tuy nhiên publish/deploy Environment tách không thu hẹp IAM union; boundary union cũng không tách chức năng. Separate roles giúp publisher không có EKS group và deployer không PutImage, dễ chứng minh authorization tests; tốn role/trust/session/update paths.

**Khuyến nghị:** lab có thể giữ shared role với giới hạn được trình bày trung thực, không gán admin; tách khi có nhiều contributors/targets hoặc tiêu chí least privilege per-job rõ. Chưa biết actual role/boundary attachments, SCP/resource policies. Evidence F07 và mục 6.2.

### 8.6. Direct manifest commit vs Pull Request

Bài toán: lưu desired image trong Git, tránh race và bảo vệ main. `git_writer.py:28` dùng targeted edit/latest tree/retry; rationale chống race có code/test rõ. Docs `RUNBOOK.md:169` đã thừa nhận PR-only có thể block, chưa implement thay thế.

Direct commit đơn giản cho feature lab, không extra branch/PR/event loop; vi phạm rubric khi áp main. PR review giữ main stable, có diff/evidence kiểm tra, nhưng thêm latency, bot merge coordination, conflict và token-trigger semantics. Phương án không commit generated manifest, deploy receipt sau approval tránh bot main push nhưng đổi source-of-truth artifact contract.

**Khuyến nghị:** main dùng PR hoặc reviewed artifact flow được nhóm thống nhất; feature direct writer chỉ trong scope lab được phép. Không bypass main protection. Chưa rõ actual branch rules. Push bằng GITHUB_TOKEN không tự tạo push run; deploy hiện nối trực tiếp nên không mắc giả định đó. Nguồn semantics: [GitHub triggering workflows](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow).

### 8.7. Separate workflows vs reusable workflows / một CI và một CD orchestrator

Bài toán: service independence và dependency graph đáng tin. Hiện hai YAML gần giống, mỗi YAML chứa cả CI/CD; không có ADR giải thích vì sao tách service (suy luận: paths riêng và trách nhiệm rõ). Ưu điểm là nhìn từng service dễ, publish độc lập. Nhược là shared checks lặp, CD luôn cả hai nhưng không gate chung, config/security edits dễ drift.

Một CI orchestrator với detect-changes + jobs riêng có aggregate required check ổn định; một CD orchestrator nhận receipt/snapshot rõ, phù hợp đề xuất giảng viên. Reusable workflows làm publish/test interfaces chung, nhưng cần explicit outputs/permissions/secrets, không biến dependency graph thành chuỗi workflow_run tin cậy mù quáng.

**Khuyến nghị:** tiến tới hai orchestrators nếu sửa F02/F03/F04 cùng lúc; có thể đạt yêu cầu chức năng bằng jobs tốt trong file hiện tại, nên số lượng file không phải thước đo chất lượng. Reuse ít nhất nhóm steps thực sự lặp để đáp ứng rubric E có cơ sở. Chưa có measurements runtime để khẳng định tiết kiệm bao nhiêu phút.

### 8.8. Composite action vs shared scripts

Bài toán: tái sử dụng setup steps và business logic. Python common/render/cloud/writer được gọi thật từ cả hai workflows; đây là reuse tốt. Chưa có composite action; guides không ghi rationale cho việc không dùng, không suy rằng nhóm cố ý từ chối.

Composite hợp nhóm setup Python+dependencies+tools/validation trong cùng job để giảm YAML duplication, nhưng không tạo boundary job/permissions/Environment. Reusable workflow hợp khi cần cả job graph/runner/permissions. Script phù hợp parsing/validation/CLI có unit tests, chạy local và CI; không nên chuyển thành shell YAML khó test.

**Khuyến nghị:** giữ scripts; bọc nhóm steps chung có interface nhỏ bằng composite nếu thực sự giảm duplication; test/build service-specific giữ riêng. Khi action được thêm phải mở paths cho `.github/actions/**` và review inputs/shell quoting. Chưa có local action package để đánh giá trust/version behavior.

### 8.9. Ingress NGINX vs công nghệ thay thế

Bài toán: HTTP routing và traffic weighting tương thích Argo Rollouts. Source chọn stableIngress `backend-ingress`, Helm chart `4.15.1`; docs `TERRAFORM_PROPOSAL.md:8` ghi rationale compatibility Kubernetes 1.34. Audit xác nhận **pin trong code**, không tải chart hoặc xác minh installed controller version; preflight regex phiên bản không phải security attestation.

NGINX integration cho demo Canary trực tiếp, không cần mesh. Hạn chế quan trọng: community ingress-nginx đã retirement trong tháng 3/2026, không còn bảo trì/security fixes theo [Kubernetes retirement announcement](https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/). Không nhầm với NGINX frontend container hoặc mọi sản phẩm NGINX.

**Khuyến nghị:** giữ theo scope đồ án đã chốt, demo có thời hạn và ghi nhận rủi ro; không dùng pin chart để tuyên bố được bảo trì. Khi cần vận hành lâu dài, đánh giá controller/Gateway API còn được hỗ trợ và khả năng Rollouts traffic integration; không mặc định Cilium là lựa chọn bắt buộc. Chưa có migration requirements/security review/capacity measurements để chọn thay thế cụ thể.

## 9. Defense Questions

Mỗi hàng gồm câu hỏi, kiến thức, trả lời dựa trên code và điểm phản biện; không trình bày các chức năng thiếu thành đã hoàn tất. Đường dẫn scripts/tests/manifests rút gọn như mục 3.

| # | Câu hỏi giảng viên | Kiến thức cần hiểu | Trả lời theo implementation / bằng chứng | Điểm yếu hoặc phản biện tiếp |
|---|---|---|---|---|
| 1 | Làm sao biết chỉ service đổi mới chạy CI? | Event path filters vs file splitting | Paths riêng app/backend hoặc app/frontend trong YAML `:6`; bảng C01/C02 | Shared/config/control changes vẫn chạy cả hai; chưa có event-run evidence |
| 2 | request component backend có nghĩa chỉ backend build không? | Mode selection vs diff detection | Không: helper sửa ci-request shared, cả hai workflow trigger; F mode checks vẫn build (`request_run.py:21`) | Cần detector nếu muốn skip quality job của service kia |
| 3 | Push nhiều commits có chỉ xét commit cuối? | Two-dot push diff | Native paths áp before→after; không có script git diff HEAD^ (`workflow YAML:4`) | Đổi rồi revert hết có thể không trigger; diff limits bên GitHub |
| 4 | PR nhiều commits và merge commit xử lý thế nào? | PR three-dot vs push two-dot | PR theo base+paths, read_request trả checks; merge vào main chạy push theo net diff (`read_request.py:12`) | Chưa test Actions event thực, main local chưa có workflows |
| 5 | Manifest-only PR có được validate không? | Validation coverage | Hiện không trigger cả hai YAML paths; F03 | Validator có không nghĩa sẽ chạy trên mọi change |
| 6 | Required check nào đảm bảo docs-only merge được? | Status context/Pending | Chưa có aggregate check; nếu require hai service có thể Pending (F04) | Phải xem actual Branch Protection trước khi tuyên bố pipeline ổn |
| 7 | CI và CD entrypoint ở đâu? | Job graph, publish vs deploy | Cùng hai workflows; test/build là CI, publish/manifest chuyển giao, deploy Actions apply (`backend:46`, `:94`, `:184`) | Chưa một CI/một CD orchestrator như đề xuất |
| 8 | Test fail có deploy không? | needs/success/always semantics | Own run không; deploy always vẫn yêu cầu own quality success (`backend:187`, `frontend:171`) | Không gate service kia/latest snapshot, F02 |
| 9 | Có deploy lại image không build không? | Artifact reuse | Có deploy-existing, ECR describe-images cả hai (`cloud.py:218`) | Image phải đã commit; không dùng nó để chữa writer chưa update, F15 |
| 10 | Vì sao SHA tag khác bot commit SHA? | Source vs desired state commit | Image từ github.sha/git archive và OCI revision label; writer tạo commit chỉ chứa image (`cloud.py:41`, `:59`; `git_writer.py:47`) | Deploy không consume manifest_sha output, thiếu receipt snapshot |
| 11 | SHA tag có bảo đảm nội dung bất biến không? | Tag vs digest | Feature ECR IMMUTABLE, dev mặc định MUTABLE; image refs là tag (`feature/core/main.tf:31`) | Cần kiểm runtime/digest; tag string không tự là content hash |
| 12 | Hai workflow cùng ghi Git có mất update? | Optimistic concurrency, ancestry | Fresh worktree, single-scalar edit, retry non-fast-forward 3 lần (`git_writer.py:31`; `update_image.py:88`) | Tests writer chỉ đọc trong audit; branch protection denial vẫn fail |
| 13 | Có force push để pipeline pass không? | Branch protection | Không; normal push, denied không branch advance thì fail (`git_writer.py:48`, `:55`) | Main direct push vẫn trái PR-only nếu được cho phép |
| 14 | Làm sao bảo đảm main chỉ nhận reviewed code? | PR approval vs Environment approval | Repo hiện chưa chứng minh được: writer direct main và Settings chưa xác minh (F01) | Reviewer job không thay review commit qua PR |
| 15 | Bot image commit có tạo loop không? | Paths và GITHUB_TOKEN event behavior | Image file ngoài paths; CD nối cùng DAG, không chờ bot push (`IMPLEMENTATION.md:57`; YAML deploy needs) | Đổi sang App token/PR cần xem lại event semantics và paths |
| 16 | Sao cần ba feature Environments? | Secret scope / privilege domains | Publish AWS, writer Git, deploy AWS/EKS tách protection và availability; YAML `:103`, `:156`, `:195` | Cùng AWS session thì IAM vẫn union, F07 |
| 17 | Chỉ dùng Repository Secrets có chạy được không? | Secret resolution, plan support | Có thể cung cấp các refs cùng tên nếu Environment capability hợp lệ; references vẫn còn, không có approval tự sinh (mục 6.4) | Có nguy cơ fallback chung; không bảo đảm Free/private hỗ trợ |
| 18 | Nếu Environment chưa được tạo hoặc plan không có reviewer? | Platform behavior | Có thể auto-create không protection; secret thiếu fail, repo secret tồn tại thì chưa chắc fail; required reviewer tùy plan | Cần kiểm Settings/visibility, không suy theo tên feature-* |
| 19 | GITHUB_TOKEN read sao vẫn deploy Kubernetes được? | Ba tầng authorization | GitHub token cho Git; AWS session cho DescribeCluster/EKS auth; access entry/RBAC cho Kube mutation (mục 6) | Không được nhầm contents read là toàn bộ job read-only |
| 20 | CI có đọc Kubernetes Secrets không? | Direct RBAC vs indirect workload privileges | Không direct Secret grant; có patch workload và exec app (`access/eks-deployer-rbac.yaml:15`, `:21`) | Có thể đọc secret mounted qua exec/workload; cần nói đúng giới hạn |
| 21 | Publisher/deployer có cùng IAM role không? | Union policy/credential issuer | Default TF gắn hai policies vào một role; helper cấp cùng session hai env (`feature/core/iam.tf:23`; `refresh_feature_secrets.py:25`) | Actual existing role có thể khác, cần admin evidence |
| 22 | Vì sao chưa OIDC? | STS session vs web identity | Source tương thích temporary session lab; guide khuyến nghị OIDC nếu quyền IAM cho phép (`GUIDE:283`) | Không đủ evidence account cấm OIDC; đây là cải tiến, không prerequisite |
| 23 | Session hết hạn giữa pipeline thì sao? | TTL/queue/approval | AWS auth/calls fail, không auto-refresh/undo; helper cấp 3600s (`refresh_feature_secrets.py:31`) | Hai Environment approvals có thể kéo dài; phải có kế hoạch refresh/resume |
| 24 | Sao chọn hosted runner? Khi nào cần self-hosted? | Network reachability/runner trust | Ubuntu24.04/AMD64 giảm vận hành (suy luận); code đòi EKS public API (`cloud.py:95`) | CIDR máy cá nhân không bao phủ hosted; self-hosted cần tách untrusted PR |
| 25 | Canary 10% có nghĩa 10% số Pods không? | Traffic vs replica canary | NGINX trafficRouting + setWeight phân traffic; 2 replicas không biểu diễn 10% replica (`backend-canary.yaml:63`) | Phải đo thực tế request/upstream, annotations chưa chứng minh phân phối |
| 26 | Stable/canary Service cùng app label sao không lẫn phiên bản? | Controller-owned hash selectors | Base selector app; Rollouts thêm hash để chọn revision (`services.yaml:1`; Rollout service refs) | Phải kiểm live selectors/EndpointSlices; không hardcode hash vào Git |
| 27 | Pod recreate có làm backend mất địa chỉ Mongo không? | Service DNS/CoreDNS | URI mongodb:27017 resolve Service, không Pod IP (`render.py:28`; `mongodb.yaml:54`) | CoreDNS runtime chưa kiểm; Mongo emptyDir vẫn mất data khi Pod thay |
| 28 | Blue-Green mới có public ngay không? | Active/preview/promotion | Không trong update V2: active cũ, preview mới, manual promote; scaleDownDelay 300s (`frontend-bluegreen.yaml:49`) | Public smoke V1 không chứng minh preview V2; F12 |
| 29 | Job green có nghĩa rollout hoàn tất chưa? | Paused vs healthy/promoted | wait_revision chấp nhận pause có Pods Ready (`cloud.py:176`) | Phải ghi trạng thái paused, operator promote riêng |
| 30 | Promote --full có phải rollback? | Progressive delivery commands | Không; bỏ qua bước/pause còn lại; pipeline không gọi lệnh này | Abort/undo không tự revert Git, cần reconcile desired state đúng |
| 31 | Automatic rollback hoạt động ở đâu? | AnalysisTemplate/AnalysisRun/metrics | Hiện chưa: không template/reference, validator giữ manual-only (`validate.py:72`) | Endpoint /error và metrics không đủ; không được claim auto-rollback |
| 32 | Có Prometheus rồi sao vẫn thiếu monitoring app? | Scrape discovery và metric labels | Chart có, backend /metrics có, chưa ServiceMonitor/target/query/revision analysis | Cần UP/query đúng canary/stable và test threshold/no-data |
| 33 | Làm sao chứng minh rollback đúng bytes image trước? | Digest/retention/desired state | Full SHA tag + Git history, feature retain tagged; history Rollout 3 (`common.py:70`; Rollout `:9`) | Dev có count expiry/mutable; không có digest receipt/runtime evidence |
| 34 | Backend npm test có thể false pass không? | Exit code vs result reporting | Teardown exit0 có thật, wrapper đọc independent summary và reject failed/skipped/empty (`run-backend-tests.cjs:19`) | Guard code tốt, audit chưa chạy full Jest/Mongo suite |
| 35 | Có frontend tests không và CI chạy gì? | Build vs behavior tests | Có Jest tests nhưng workflow chỉ tsc+Vite build (`frontend YAML:75`; package.json:8, :12) | Build exclude tests, local backend fixture assumptions chưa xử lý |
| 36 | Destroy vì sao cần admin dù provisioner tạo được network? | IAM ownership/access entry lifecycle | Core vẫn quản lý IAM/access admin; personal guardrail cố ý deny; ECR images cleanup admin (`HUONG_DAN:280`) | Thành công lần trước không chứng minh mọi principal có quyền full destroy |
| 37 | Tại sao không dùng Argo CD/Cilium? | Rollouts vs Git sync vs networking | Nhóm giữ push-based CD, Rollouts hoạt động qua API; chưa có nhu cầu buộc đổi (`cloud.py:236`) | Cần ghi nhận NGINX retirement và giới hạn drift, không thêm công nghệ vì tên |
| 38 | Bằng chứng nào thật sự PASS hôm nay? | Static vs mocked/local vs integrated | Validator 11 objects, 10 mock/render tests, 4 seed guards; mục 12 commands | Không AWS/EKS/GitHub runtime, không 55-tests/auto-rollback claim mới |

Trong bảng: `GUIDE` = `AGENT_IMPLEMENTATION_GUIDE.md`; `HUONG_DAN` = `iam-personal/HUONG_DAN.txt`; `services.yaml` = `k8s-manifests/services/services.yaml`.

## 10. Proposed Action Plan

**Chỉ là đề xuất. Không hành động nào dưới đây được thực hiện trong audit.** P0 là điều kiện cho luồng bị ảnh hưởng; lỗi dev không tự động block demo feature nếu chứng minh feature không dùng dev.

| Ưu tiên / mục tiêu | Lý do / findings | Phạm vi dự kiến | Dependency | Rủi ro | Độ phức tạp | Acceptance criteria |
|---|---|---|---|---|---|---|
| P0-A: Chốt PR-only và main artifact flow | F01/F15; tránh publish rồi không có manifest được review | Writer, workflows, branch rules/runbook | Nhóm chọn bot PR hoặc reviewed receipt; admin settings | Đổi trigger có loop/merge latency | Vừa | Không bot direct push main; PR/checks/approval bắt buộc; failed publish→writer có resume an toàn |
| P0-B: Ràng buộc deployment với snapshot đã validate | F02; own CI success chưa đủ | CD graph/receipt/digest/latest-tree guards | P0-A, định nghĩa source-of-truth | Deploy stale hoặc hội tụ sai nếu queue thay đổi | Cao | Commit config+image snapshot được kiểm chứng/approve; T sau S không lách checks; fail service kia không bị deploy mù |
| P0-C: Kiểm chứng environments/credentials/network | F07/F08, shared IAM union và runtime thiếu evidence | Settings evidence, actual policies/trust/access entries/CIDRs; không lấy secret values | Chủ repo/admin AWS, plan/budget, hạ tầng được duyệt | Sai account/session hoặc expiry/timeout | Vừa | Exact branch rules/reviewer được chứng minh; CI không admin; issuer thực assume được role đúng; hosted runner tới API đúng; không silent fallback chung |
| P0-D: Hạn chế API ghi công khai trước demo | F09; public demo data có thể bị sửa/xóa | App auth/read-only hoặc approved network restriction | Chốt threat model/demo audience với app owner | Auth/restriction làm hỏng demo | Vừa–cao | Anonymous public write bị chặn theo policy; read/smoke vẫn pass; chỉ disposable data |
| P0-E: Harden dev nếu chọn luồng main/dev | F06/F19 | ECR mutability/retention, Grafana secret input/state handling | Owner dev phê duyệt; không suy feature thay thế dev | Mất rollback images/đổi dashboard access | Vừa | Dev không dùng password default; immutable/digest policy đúng; giữ active/rollback images; chứng minh target separation |
| P1-A: Hoàn thiện paths và required gate | F03/F04, ưu tiên giảng viên | CI orchestrator/detector, infra/manifest checks, contracts | P0-B; định nghĩa path dependency | Skip sai service / loop bot | Vừa | C01–C31 có expected/run evidence; docs-only gate kết thúc; manifest/TF chỉ chạy validation phù hợp |
| P1-B: Reuse workflow/composite hợp lý | F05 | Reusable jobs + shared validation/setup composite; giữ Python logic | P1-A, permission/environment interfaces | Secret/permission inheritance sai | Vừa | Có workflow_call caller và composite thực dùng nếu rubric yêu cầu; shared steps không drift; PR không cloud/write token |
| P1-C: Test candidate và health contract | F12/F16 | Candidate smoke/version markers, backend readiness, failure tests | App owner, preview/DB interfaces | Readiness rút hết Pods, test nhắm nhầm revision | Vừa | Stable healthy/candidate broken bị phát hiện; DB disconnect readiness đúng; job paused không báo completed |
| P1-D: Xác định phạm vi analysis và sửa claim tài liệu | F11/F20 | README/runbook/evidence; template/scrape nếu nhóm yêu cầu | Monitoring owner/PromQL/revision labels | No-data gây false abort hoặc false green | Vừa–cao | Manual-only được ghi đúng; nếu claim auto rollback phải có failed AnalysisRun/traffic recovery evidence thật |
| P1-E: Chạy quality gates còn thiếu theo quyền được duyệt | F13/F14/F20 | Frontend Jest fixtures, image build/checks, TF/security policy | Không dùng state/credentials trong untrusted CI; tooling review | Dependency/network/scan false positive | Vừa | Container build no-push có trên PR; tests thực chạy; TF/security negative fixtures fail đúng; receipts theo digest |
| P1-F: Thu evidence tích hợp và failure scenarios | F20; yêu cầu bảo vệ | Actions runs/sanitized screenshots/revision/traffic/results | P0 hoàn tất, infra+budget/approval | Chi phí, request ghi dữ liệu, cleanup | Vừa | Source/image/manifest/deployment truy vết; B/F failure blocking, pause/promote/rollback có evidence; không secret values |
| P2-A: Giảm nhầm Docker variants | F17 | Supported container docs/variants | App owner chọn path chuẩn | Thay nhầm production Dockerfile | Thấp | Chỉ variants được chứng minh start/ports đúng được giới thiệu supported |
| P2-B: Governance nhẹ | F18 | PR/issue templates/ownership/release convention/tags | Nhóm thống nhất, admin branch policy | Quy trình quá nặng cho đồ án | Thấp | Sample PR có reviewer/checklist, milestone tag có nghĩa, sync convention rõ |
| P2-C: Rà scope app RBAC/network/data lifecycle | F07/F10 | Exec need, SA policies, NetworkPolicy nếu cần, Mongo retention | Threat model và DB ownership | Chặn seed/monitoring, mất dữ liệu | Vừa | Không tuyên bố no-Secret-access tuyệt đối; allowed/denied clients đúng; recreate data behavior được ghi/test |
| P3-A: OIDC và per-function IAM roles | F07/F08, giảm refresh session | OIDC provider/trust, separate roles/workflow auth | IAM admin/plan, protected environments | Trust sub sai cho phép branch lạ hoặc block deployment | Vừa | Just-in-time sessions; publisher không EKS/deployer không push; wrong subject bị từ chối |
| P3-B: Migration controller còn được bảo trì | Retirement NGINX | ADR routing/Gateway compatibility/thử nghiệm riêng | Nhóm đổi scope, Rollouts support và network review | Migration làm traffic split khác demo | Cao | Candidate controller supported, traffic/promotion tests pass; không triển khai trong audit |
| P3-C: GitOps/multi-cluster hoặc durable DB khi có nhu cầu | Drift/multi-target/data retention | Argo CD/alternative ADR hoặc DB persistence/backup | Nhu cầu vận hành thật, ownership/budget | Nhiều controller/state/conflicts | Cao | Có requirement và ownership rõ, backup/drift tests và migration plan; không buộc dùng cho đồ án hiện tại |

## 11. Required Manual Verification

Audit **không thực hiện** những kiểm tra external/runtime dưới đây. Người có quyền có thể kiểm tra qua UI/metadata read-only khi môi trường tồn tại và được cho phép; không đọc giá trị secret, state, kubeconfig hoặc password. Các controlled failure/promotion/rollback tests cần nhiệm vụ triển khai/lab riêng có phê duyệt, không chạy trên hạ tầng đã destroy.

| Cần xác minh | Cách kiểm tra an toàn / bằng chứng cần giữ | Không được suy từ local |
|---|---|---|
| GitHub plan, visibility, default branch | Chủ repo xem Settings/plan/General; chụp metadata, không billing secrets | origin/HEAD chỉ cache; reviewer/private feature tùy plan |
| Collaborators/teams/quyền workflow editors | Admin xem Manage access, roles, bypass actors; redacted screenshot | Commit author không chứng minh quyền hiện tại |
| Main Branch Protection/Rulesets | Settings Rulesets/Branches: require PR, approvals, dismissal, status contexts, bypass/force push policy | YAML không enforce server-side PR review |
| Feature branch rules | Exact branch deployment rule và policy bot write cho feature | Profile allowlist không tạo GitHub protection |
| Sáu Environments và required reviewers | Settings Environments: names, branch/tag rules, prevent self-review/bypass, reviewers được plan hỗ trợ | Environment name không xác nhận được tạo/bảo vệ |
| Variables/Secrets scopes | Xem **tên**, scope, updated-at; kiểm absent repo fallback; owner đối chiếu nonsecret account/cluster/ECR vars | Không mở/copy secret values; không chứng minh session còn hạn bằng tên |
| Credentials issuer/trust/boundary | Admin IAM Console xem role trust JSON/policy attachments/boundary metadata; xác minh approved principal, không xem access-key secret | Terraform template không phải actual effective policy; boundary file chưa attach |
| EKS access entries và groups | EKS Console Access: CI mapping group nt548-deployer; provisioner admin riêng; monitoring operator mapping | IAM DescribeCluster không cấp Kubernetes write |
| Provisioner/admin cleanup ownership | Admin đối chiếu full core IAM/access resources với caller rights; reviewed cleanup plan ở nhiệm vụ riêng | User báo từng destroy thành công không chứng minh mọi IAM profile đều đủ quyền |
| ECR immutability/retention/artifact identity | ECR Console metadata tags/digests/scan policy, compare approved source SHA/digest; chỉ metadata | Commit SHA tag không tự chứng minh immutable/scan sạch |
| Workflow actual results | Actions UI: run ID, event, ref/source SHA, selected mode, job graph, checks, environment approval actor/timestamps; logs đã che secrets | TEST_REPORT claim không phải run evidence |
| Default branch dispatch availability | Actions UI/branch metadata; đối chiếu workflow hiện trên default branch | Không trigger run chỉ để kiểm tra trong audit này |
| EKS endpoint/CIDRs/runner access | EKS Console endpoint configuration; approved runner read-only namespace/controller query từ run được cho phép | publicAccess=true chưa chứng minh runner IP được allow hoặc RBAC đúng |
| Kubernetes RBAC thực tế | Admin/CI dùng read-only `kubectl auth can-i` đúng identity/context, chỉ câu hỏi get/create/patch/resources, không đọc Secret content | No Secrets rule local không loại actual extra RoleBindings/EKS policies |
| Controllers/nodes/CoreDNS | Read-only status của nodes, deployments/controllers, CoreDNS; xem versions/events metadata đã sanitize | Helm version pin không chứng minh controller deployed/healthy |
| Selector/DNS/ports/runtime routing | Read-only Rollout/Service/EndpointSlice/Pod spec/status, compare app/hash/ports/images, namespace DNS; không in env secrets | Base Service selectors không thể hiện live controller-added hash |
| Active/preview/canary images | Read-only Pod image/imageID, Rollout revision/status; correlate Git SHA, ECR digest/OCI build receipt | Public frontend HTML không marker chưa chứng minh version |
| Traffic distribution | Khi lab đã duyệt, thu lượng GET có giới hạn vào endpoint đọc, NGINX upstream/revision metrics đã sanitize; thống kê sample size/time window | Replica ratio/canary weight annotation không đủ chứng minh measured traffic |
| Prometheus app targets/queries | Prometheus UI read-only: target UP, metric labels/revision/sample coverage; Grafana panels/query data, không lấy admin secret | Monitoring chart không tự tạo app ServiceMonitor |
| Automatic rollback | Trước tiên phải có template/reference thật; sau đó lab test riêng controlled bad revision, AnalysisRun status và traffic phục hồi; lưu evidence | Repo hiện NOT IMPLEMENTED; không fabricate hoặc claim từ /error |
| Manual promotion/abort/rollback | Read existing status/history evidence; nếu chưa có, lập kịch bản test lab riêng với approval; kiểm Git desired state trước/sau | Abort/undo không sửa Git; promote --full không rollback |
| Failed publish→writer recovery | Xem run cũ tương ứng nếu có; hoặc approved sandbox fault injection rồi receipt-based resume | Rerun cùng SHA bị existing tag guard, không assume idempotent |
| Security scan findings / frontend behavior tests | Xem run artifacts/metadata theo digest, thresholds và results; kiểm fixtures không gọi hệ thống ngoài | npm ci/build/actionlint không phải comprehensive security pass |

Để bảo vệ đồ án, mỗi ảnh/log cần kèm thời gian, run/commit/revision/digest tương ứng và điều kiện test; che credentials, tokens, session data, passwords và định danh không cần thiết. Không chụp nội dung Kubernetes Secret hoặc terraform show/state output để chứng minh quyền.

## 12. Audit Integrity

### 12.1. Lệnh đã thực hiện

Chỉ có các nhóm lệnh dưới đây; PowerShell đọc UTF-8 và thêm số dòng. Một số batch output bị giới hạn nên các file quyết định đã được đọc lại theo đoạn; không coi phần output bị cắt là evidence đầy đủ.

```text
Get-Content -LiteralPath <Pasted text.txt> -Raw
Get-Content -LiteralPath <Pasted text.txt> -Encoding UTF8 -Raw
Get-ChildItem -Force
Test-Path -LiteralPath <AGENTS.md ở các thư mục cha>
rg --files ... (inventory, loại .git/node_modules/.terraform/state/plan/.env/credentials/kubeconfig)
rg --files --hidden .github
Get-Content -LiteralPath <source/doc allowlist> -Encoding UTF8 | ... đánh số dòng
rg -n <workflow_call/composite/force-push/analysis/ServiceMonitor/...> <source/doc paths>
rg -n <provider/version> terraform/environments -g .terraform.lock.hcl
rg -n <VITE_API_PATH/axios/URL> app/frontend/src -g *.tsx -g *.ts
git status --short
git status --porcelain=v1 --untracked-files=all
git branch -avv
git rev-parse HEAD
git log -12 --oneline --decorate
git log --all --format='%h %s'
git tag --list
git remote
git diff --stat
git diff --cached --stat
git rev-list --left-right --count main...HEAD
git ls-tree --name-only main .github k8s-manifests iam-personal
git ls-files '*.tf' '*.py' '*.cjs' '.github/*'
python -B -c <importlib.util.find_spec cho yaml/jsonschema>
python -B k8s-manifests/tests/validate.py
python -B -m unittest discover -s k8s-manifests/tests -p test_cloud.py -v
node --test k8s-manifests/tests/test-seed-guard.cjs
apply_patch: tạo/cập nhật duy nhất CI_CD_ARCHITECTURE_AUDIT.md
```

Kiểm tra code trước khi chạy: validate.py chỉ đọc các manifests/workflows; test_cloud.py dùng mocked subprocess/AWS identity/kube callable và render trong bộ nhớ, không gọi cluster(); seed guards dùng invalid URI nên reject trước khi load mongoose/connect. Python `-B` ngăn ghi `.pyc`. Không chạy full unittest suite vì writer fixtures thực hiện Git mutations trong temp repositories, preview tests mở sockets; không cần để hoàn thành audit read-only này. Không chạy install_tools/schema_check CLI/validate_policies vì có network hoặc file writes. Không cài công cụ/dependency mới; PyYAML/jsonschema và Node đã có sẵn.

Ngoài local commands, dùng web read-only tra **tài liệu public chính thức** GitHub Actions, Kubernetes ingress-nginx retirement, Argo Rollouts và AWS IAM boundaries để xác minh platform semantics hiện hành. Không truy cập repo remote private/settings, không dùng credentials và không gọi AWS APIs; tải trang docs.aws.amazon.com là đọc tài liệu, không phải API cloud. Không trigger Actions hoặc gửi thông điệp cho người khác.

### 12.2. File đã đọc và mức coverage

| Phạm vi | Files / mức đã đọc |
|---|---|
| Đề bài | Attachment `Pasted text.txt`; lần đầu PowerShell decode sai dấu, đọc lại UTF-8 để xác nhận đầy đủ |
| GitHub | Hai workflows đầy đủ, frontend tail đọc lại; inventory `.github` không có action/template |
| Kubernetes | Sáu files base/services/rollouts; ba access templates, ba config example/control files đầy đủ |
| Scripts | `branch_policy.py`, `cloud.py`, `common.py`, `git_writer.py`, `install_tools.py`, `prepare_lab.py`, `preview_proxy.py`, `read_request.py`, `refresh_feature_secrets.py`, `render.py`, `request_run.py` đầy đủ trong các batches/đọc lại |
| Python tests/helpers | `validate.py`, `schema_check.py`, `yaml_utils.py`, `update_image.py`, `test_cloud.py`, `test_branch_policy.py`, `test_contracts.py`, `test_git_writer.py`, `test_update_image.py`, `test_preview_proxy.py`, requirements.txt |
| CJS helpers/tests | `run-backend-tests.cjs`, `jest-summary-reporter.cjs`, `seed-backend.cjs`, `test-jest-guard.cjs`, `test-seed-guard.cjs` |
| Terraform | 22 files `.tf` trong dev/feature/core/feature/addons và modules vpc/ecr/eks; các vùng EKS/ECR đã đọc lại vì batch dài; lockfiles chỉ provider/version metadata |
| Personal IAM | 11 policy JSON templates, trust example, monitoring-rbac.yaml; build_policies/prepare_personal/validate_policies source; output bị cắt một số đoạn đã đọc bổ sung vùng generator/cleanup/guard logic; không chạy generator/evaluator |
| App/container | Hai package.json; cả sáu Dockerfiles; docker-compose.yml; frontend nginx.conf/.dockerignore; backend server/config db/config utils/redis/posts router/auth router/posts controller/cache middleware; unit posts tests và integration posts tests (đọc lại đầy đủ integration); teardown |
| Frontend tests/config | App.test.tsx, home integration tests, jest.config.ts, tsconfig.prod.json, vite.config.ts; searches API URL/VITE_API_PATH trong source pages/components. Không đọc toàn bộ UI/assets/auth business logic |
| Tài liệu | README; IMPLEMENTATION, TEST_REPORT, PROGRESS_AND_NEXT_STEPS, TERRAFORM_PROPOSAL; RUNBOOK phần 1–10/rollout/approval/cleanup và đoạn còn lại trong batch dài; HUONG_DAN các phần ownership/trust/bootstrap/cleanup/limitations, ROLLBACK; AGENT guide headings và các đoạn CI/CD/security/rollout liên quan. Không khẳng định đọc nguyên vẹn mọi dòng của docs dài bị cắt output |
| Ignore config | Root .gitignore, terraform/.gitignore, k8s-manifests/.gitignore, iam-personal/.gitignore |
| Test fixture gián tiếp | `app/backend/data/sample_posts.json` được test_cloud.seed_demo đọc vào memory trong test; không có DB write vì kube là lambda ghi nhận arguments |

Không có AGENTS.md được tìm thấy trong repository qua inventory hoặc các đường dẫn cha đã kiểm: `C:\`, `C:\Users`, `C:\Users\capta`, `Downloads`, `DevOps`. AGENT_IMPLEMENTATION_GUIDE là tài liệu thiết kế đối chiếu; các hướng dẫn implementation cũ không mở rộng quyền read-only của nhiệm vụ này.

### 12.3. Không đọc / giới hạn / ngoại lệ

Không mở nội dung `.env*`, AWS/GitHub credentials/tokens, Kubernetes Secrets data, kubeconfig, Terraform state/backup/plan/tfvars, thư mục `.terraform`, runtime DB files hoặc thư mục bên ngoài repo chứa outputs triển khai. Không enumerate runtime credential/state directories. Không đọc `iam-personal/rendered`, `validation-raw`, validation-report/snapshot local hoặc external personal deployment copies; vì vậy claim IAM Simulator/Access Analyzer trong tài liệu chỉ được ghi nhận ở mức tài liệu, không verified result.

**Ngoại lệ cần ghi trung thực:** khi đọc source Terraform batch, `terraform/environments/dev/variables.tf` chứa password default hardcoded ngoài dự kiến; dòng literal đã xuất hiện trong output đọc source trước khi được nhận biết. Không truy cập file credentials/runtime nào, không đọc lại dòng đó, không đưa giá trị vào báo cáo, không sửa hay rotation. Đây là giới hạn thực tế của audit, nên không tuyên bố tuyệt đối “không nhìn thấy bất kỳ password literal nào”. Finding F19 chỉ nêu vị trí/identifier, đề xuất người có quyền xử lý ở nhiệm vụ riêng. Các lần đọc docs sau đó đã che dòng có từ khóa password/session/access-key trước khi hiển thị; không có secret thực nào được yêu cầu từ người dùng.

Các files không được đọc nguyên vẹn ngoài phạm vi trọng tâm: package-lock contents, toàn bộ UI/assets, auth-controller/models, phần metadata checksum lockfiles, application format/config files không tác động pipeline; đã inventory nhưng không thực hiện comprehensive application penetration test/dependency CVE audit. `k8s-manifests/scripts/prepare_personal.py` từng có trong batch allowlist kiểm Test-Path nhưng không tồn tại; helper thực là `iam-personal/prepare_personal.py`, đã đọc. Không có lỗi permission cản đọc source cần thiết.

Giả định rõ: file source phản ánh intended deployment; Settings/cloud hiện tại không suy từ README; không assume main=production; Git remote refs chỉ metadata local có thể stale. Severity F09/F19 phụ thuộc network exposure/use of default thực tế; không tuyên bố khai thác/live credential compromise. User report Terraform success/destroy được giữ nguyên là thông tin user, chưa tái xác minh. Không thể đo runtime traffic, IAM effective policies, GitHub approvals hoặc ECR contents từ static audit.

### 12.4. Git status trước/sau và xác nhận scope

Trước audit: branch `feat/eks-argo-rollouts-cicd`, HEAD `18003bd4c5a043f578550a12e5fbaaa737188bd1`; `git status --short`, `git diff --stat`, `git diff --cached --stat` đều không có changes.

Sau audit, đã kiểm tra `git status --porcelain=v1 --untracked-files=all`: **chỉ có `?? CI_CD_ARCHITECTURE_AUDIT.md`**. `git diff --exit-code` và `git diff --cached --exit-code` không output, exit 0; HEAD vẫn `18003bd4c5a043f578550a12e5fbaaa737188bd1`, branch vẫn `feat/eks-argo-rollouts-cicd`. Không stage, commit, checkout/switch, branch/tag creation, fetch/pull/push/merge/rebase/reset. Không AWS CLI/API, Terraform init/plan/apply/destroy, kubectl, Docker hoặc GitHub write/trigger command nào được thực thi. Source/scripts được mô tả có các lệnh đó là **đối tượng đọc**, không phải lệnh audit chạy.

Các kiểm tra kết thúc chỉ đọc report/source metadata: count sections/findings/severity/diagrams/questions, kiểm evidence paths, Git status/diff/HEAD, kiểm tracked diff không phát sinh. Ngoại lệ write duy nhất là report này; không sửa lỗi được phát hiện hoặc cài thêm công nghệ.

Kết quả QA báo cáo: đủ mục 0–12; 20 finding IDs duy nhất F01–F20, severity 5 High/12 Medium/2 Low/1 Informational và 0 Critical; cả 20 có scope/trade-offs; 5 Mermaid diagrams; 38 defense questions; code fences cân bằng. Những path không tồn tại được nêu trong report (`.github/actions/`, helper path sai) là các **absence findings/giới hạn đã giải thích**, không phải links tới file giả. Lần đếm findings đầu dùng ký tự dash Unicode trong script PowerShell gặp encoding nên không match; đã sửa **script kiểm đếm trong memory**, kiểm lại bằng regex không phụ thuộc dash, không thay source. Chỉ kiểm pattern access-key trên chính report, không quét/đọc secret files. Các lệnh QA Python `-B` đọc report và in thống kê/assertions, không ghi file phụ.
