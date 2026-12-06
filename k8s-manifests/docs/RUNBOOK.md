# RUNBOOK — dev chung, AWS Personal và GitHub OIDC

Cập nhật Writer/recovery 06/12/2026 (Asia/Saigon). Đây là hướng dẫn cho người vận hành;
phiên chỉnh sửa chỉ chạy kiểm tra local, không apply/destroy/push hay thay GitHub Settings.

**Trạng thái 06/12/2026:** operator xác nhận AWS đã destroy sau phiên kiểm chứng V1.
V1 từng Healthy và OIDC từng pass là bằng chứng lịch sử, không chứng minh hạ tầng/images
còn tồn tại. Tái dựng theo mục **4.2**, xác nhận V1 mới Healthy trước khi merge Backend V2.
Mục 4.0 chỉ dành cho cập nhật trust trên hạ tầng còn chạy; không dùng plan 0/2/0 cho rebuild.

## 1. Kiến trúc và quyền sở hữu

| Thành phần | Cấu hình duy nhất |
|---|---|
| Core | `terraform/environments/dev/core` |
| Add-ons | `terraform/environments/dev/addons` |
| Backend local Core | `core/dev-core.tfstate` |
| Backend local Add-ons | `addons/dev-addons.tfstate` |
| Add-ons đọc Core | `../core/dev-core.tfstate`, workspace `default` |
| Region, cluster | `us-east-1`, `nt548-dev-cluster`, Kubernetes 1.34 |
| VPC | `10.0.0.0/16`; public `10.0.1.0/24`, `10.0.2.0/24`; private `10.0.10.0/24`, `10.0.20.0/24` |
| ECR | `nt548/backend`, `nt548/frontend`; immutable SHA tags |
| GitHub repository | `VDHieu0612/NT548-EKS-ArgoRollouts` |
| Environments | `dev-publish`, `dev-deploy`; deployment branch chính xác `main` |
| Kubernetes | namespace `app`; group `nt548-deployer` |

Core quản lý VPC/NAT, ECR, EKS/nodes, IAM/OIDC và EKS Access Entries. Add-ons quản lý
Helm controllers/monitoring, namespace và RBAC. Application jobs chỉ quản lý ứng dụng.
Không có Argo CD: Actions chủ động apply, Argo Rollouts quản lý các revision sau đó.
Provisioner sở hữu ServiceMonitor `app/backend`, AnalysisTemplate `app/success-rate`
và dashboard ConfigMap `monitoring/nt548-backend-rollout-dashboard`. Minh quản lý
source query/ngưỡng/dashboard; application Deployer chỉ đọc Monitoring và apply app.

Hai role `nt548-dev-publisher`/`nt548-dev-deployer` chỉ trust web identity của đúng
immutable repository (owner ID `181483534`, repository ID `1460299634`) và Environment
tương ứng, audience `sts.amazonaws.com`, session một giờ.
Mỗi role dùng chính policy hẹp của mình làm permissions boundary. Publisher không có
EKS Access Entry; Deployer chỉ group `nt548-deployer`, không cluster-admin/đọc Secrets.
Provisioner có Access Entry quản trị Kubernetes, dùng để apply cả hai roots.
IAM admin/bootstrap và CI phải là các principal khác nhau.

## 2. Kiểm tra state và tài nguyên trước lần đầu

Việc giữ tên ECR không giữ lại repository hoặc images một cách tự động. Đổi source root
không chuyển ownership/state. Các backend mới chưa chứa mapping của root dev gộp hoặc
root feature cũ. Không chạy apply vào backend trống khi tài nguyên cùng tên đã tồn tại.

Trong lần rà soát 04/12/2026, local kiểm tra các đường dẫn chuẩn cũ/mới: không thấy state/backup tại
root dev cũ, state core/add-ons feature, hoặc hai state dev mới. Không đọc nội dung state,
không kiểm tra state ngoài repo, không gọi AWS để xác minh tài nguyên. Đây không phải
kết luận account trống. Hiếu đã xác nhận không cần duy trì dev cũ; vẫn cần operator
kiểm tra nguồn state có thẩm quyền và AWS trước khi lập plan thật. Đến 05/12/2026,
operator đã xác nhận Core/Add-ons/Bootstrap Monitoring hoàn thành; sửa OIDC trên
hạ tầng hiện tại theo mục 4.0, dùng đúng state đã apply và giữ nguyên tài nguyên.

Nếu còn state/tài nguyên: dừng apply, kiểm kê bằng phiên có quyền và quyết định riêng
một trong các phương án: tiếp tục dùng ownership cũ; lập kế hoạch migration/import có
backup; hoặc cleanup được duyệt rồi tạo lại. Không thực hiện state mv/rm/import, migration,
xóa tài nguyên hoặc images trong phiên này. Không copy state giữa account. ECR index
vẫn giữ thứ tự frontend rồi backend như dev cũ; điều này không thay thế state migration.

Backend hiện là local, không có S3 key/bucket/DynamoDB. Core/Add-ons phải nằm cạnh nhau,
workspace `default`; không dùng TF_WORKSPACE để tạo môi trường khác. Cả nhóm chỉ dùng
một bộ state có người quản lý và backup bảo mật; không apply từ nhiều checkout/snapshot
trống vào cùng account. Thiết kế remote backend dùng chung là công việc riêng nếu nhóm cần.

## 3. Chuẩn bị công cụ, account và input

Cần AWS CLI v2, Terraform >=1.9,<2, Python >=3.10, Git; Node 22 cho kiểm tra app.
Mocked regression tests cần Terraform >=1.11 để override ARN tại plan; CI/local dùng 1.17.1.
Đăng nhập AWS theo SSO/profile của nhóm, không gửi credentials
vào chat hoặc repository. Core apply/destroy có IAM/OIDC/access-entry mutations nên cần
phiên quản trị đáng tin cậy, xem `iam-personal/HUONG_DAN.txt`.

Các lệnh sau do operator chạy sau review, từ repo root trên PowerShell:

```powershell
aws sts get-caller-identity --query '{Account:Account,Arn:Arn}' --output json
$accountId = Read-Host 'AWS Personal account ID (12 digits)'
$provisionerArn = Read-Host 'Provisioner IAM role/user ARN (not STS session ARN)'
$apiCidr = Read-Host 'Approved public EKS API CIDR including the runner network'
python -B k8s-manifests/scripts/prepare_dev.py --account-id $accountId --provisioner-arn $provisionerArn --api-cidr $apiCidr
```

Helper tạo ignored `dev.auto.tfvars.json` trong cả Core/Add-ons, chỉ chứa input không
phải secret; không gọi AWS/Terraform. Lặp `--api-cidr` nếu cần. `--replace` chỉ dùng sau
review file cũ. Mật khẩu Grafana không có default và không nằm trong helper này.
Hai helpers `prepare_dev.py`/`iam-personal/prepare_personal.py` xuất cả
`github_repository=VDHieu0612/NT548-EKS-ArgoRollouts`,
`github_repository_owner_id=181483534`, `github_repository_id=1460299634` (IDs dạng string).
Các flags tương ứng là `--github-repository`, `--github-repository-owner-id`,
`--github-repository-id`. Tên repo không chứa `@ID`; IDs phải là số nguyên dương,
không rỗng/wildcard. Khi rename/transfer/recreate phải xác minh lại tên và cả hai ID.

Admin kiểm tra GitHub OIDC provider account-wide trước. Nếu đã có provider với URL
`https://token.actions.githubusercontent.com`, audience phải chứa `sts.amazonaws.com`:
truyền thêm `--existing-github-oidc-provider-arn arn:aws:iam::ACCOUNT:oidc-provider/token.actions.githubusercontent.com`.
Terraform chỉ tham chiếu provider đó, không quản lý/xóa nó. Nếu chưa có, Core tạo provider;
không tạo bản trùng, không tự import provider cũ.

Chọn CIDR runner được duyệt: IP máy cá nhân không bao phủ GitHub-hosted runner động.
Không mặc định mở `0.0.0.0/0`; nếu demo chọn /0 thì chủ account phải duyệt rõ trước plan.
Có thể cần runner/network có IP cố định. Source hiện dùng `ubuntu-24.04` trên GitHub;
đổi runner/network phải review trước. Không tự mở endpoint/SG để vượt lỗi kết nối.

## 4. Triển khai Core rồi Add-ons

```powershell
terraform -chdir=terraform/environments/dev/core init -input=false -lockfile=readonly
terraform -chdir=terraform/environments/dev/core workspace show
terraform -chdir=terraform/environments/dev/core plan -out=dev-core.tfplan
# Review account, state ownership, CIDRs, IAM/OIDC, capacity/quota và chi phí trước apply.
terraform -chdir=terraform/environments/dev/core apply dev-core.tfplan
terraform -chdir=terraform/environments/dev/core output -json deployment_config
terraform -chdir=terraform/environments/dev/core output -raw publisher_role_arn
terraform -chdir=terraform/environments/dev/core output -raw deployer_role_arn
```

Core dùng AL2023 AMD64, hai nodes, private subnets/single NAT, auth API_AND_CONFIG_MAP,
bootstrap creator admin tắt. Provisioner ARN phải là IAM principal cùng account, khác CI.
Nếu đổi source/input sau plan, lập plan mới. Không dùng `-target` để bỏ dependency.

Add-ons chỉ plan được sau Core tồn tại vì Kubernetes provider cần API. Dùng session có
Access Entry provisioner, đúng account, đường dẫn Core state và workspace `default`:

```powershell
$grafanaPassword = Read-Host 'Grafana password (at least 12 characters)' -AsSecureString
$env:TF_VAR_grafana_admin_password = [System.Net.NetworkCredential]::new('', $grafanaPassword).Password
terraform -chdir=terraform/environments/dev/addons init -input=false -lockfile=readonly
terraform -chdir=terraform/environments/dev/addons plan -out=dev-addons.tfplan
# Review rồi mới apply.
terraform -chdir=terraform/environments/dev/addons apply dev-addons.tfplan
Remove-Item Env:TF_VAR_grafana_admin_password
aws eks update-kubeconfig --name nt548-dev-cluster --region us-east-1 --alias nt548-dev
kubectl config current-context
kubectl get nodes
kubectl get deploy -n argo-rollouts
kubectl get deploy,svc -n ingress-nginx
kubectl get pods -n monitoring
kubectl get namespace app
kubectl get ingressclass nginx
```

Add-ons dùng Argo Rollouts chart 2.37.7, ingress-nginx 4.15.1/LoadBalancer và
kube-prometheus-stack 61.3.2. Namespace/RBAC do Terraform quản lý; không apply lại
chúng từ application pipeline. State/plan có thể chứa Grafana password dù marked sensitive.
Không commit/chụp/chia sẻ state, plan, kubeconfig hay secret values.

### 4.0. Sửa Immutable OIDC Subject trên hạ tầng đang chạy

Ngày 05/12/2026, Backend CI/CD #11 đã qua request validation/test/Environment approval
nhưng fail ở `aws-actions/configure-aws-credentials`. Theo CloudTrail do operator cung cấp:
`AssumeRoleWithWebIdentity`, `AccessDenied`, `2026-12-05T05:51:12Z`
(12:51:12 Asia/Saigon), role `nt548-dev-publisher`. Trust cũ thiếu `@owner_id`/`@repo_id`,
nên `StringEquals` không khớp subject thực tế. Repo tạo ngày 16/11/2026 nằm trong nhóm
dùng [immutable subjects của GitHub](https://docs.github.com/en/actions/reference/security/oidc#immutable-subject-claims).

Trust sau sửa phải dùng đúng một subject cho từng role:

| Role | `token.actions.githubusercontent.com:sub` |
|---|---|
| `nt548-dev-publisher` | `repo:VDHieu0612@181483534/NT548-EKS-ArgoRollouts@1460299634:environment:dev-publish` |
| `nt548-dev-deployer` | `repo:VDHieu0612@181483534/NT548-EKS-ArgoRollouts@1460299634:environment:dev-deploy` |

Giữ `StringEquals`, audience `sts.amazonaws.com`, GitHub federated provider,
`sts:AssumeRoleWithWebIdentity`, session 3600s, mỗi role một policy/boundary riêng.
Workflows nhận subject từ GitHub nên không cần sửa YAML, AWS_ROLE_ARN hoặc approvals.
Branch restriction `main` trên cả hai Environments vẫn bắt buộc.

Chỉ dùng checkout/backend/state đã apply Core thành công và workspace `default`.
Giữ nguyên account, provisioner ARN, CIDRs, provider ownership và các inputs đã apply.
Defaults mới đủ cho input cũ chưa có hai ID; nếu có override từ tfvars/TF_VAR/CLI,
review để tên repo và hai ID khớp bảng trên. Không chạy `prepare_dev.py --replace`
cho bản sửa này vì helper còn ghi input Add-ons. Không đổi
`existing_github_oidc_provider_arn` nếu Core đang sở hữu provider; đổi null sang ARN
sẽ thay lifecycle ngoài phạm vi sửa trust. Không dùng snapshot trống hoặc plan cũ.

Operator dùng phiên IAM admin/bootstrap hiện có quyền đọc để plan và
`iam:UpdateAssumeRolePolicy` trên đúng hai CI roles để apply; provisioner guardrails
vẫn chặn IAM mutations. Không nới guardrails/boundaries để vượt AccessDenied.
Từ repo root trên PowerShell, chạy từng lệnh và dừng nếu có lỗi:

```powershell
aws sts get-caller-identity --query '{Account:Account,Arn:Arn}' --output json
# Đối chiếu account/identity với state và phiên admin đã được cấp quyền.
terraform -chdir=terraform/environments/dev/core init -input=false -lockfile=readonly
terraform -chdir=terraform/environments/dev/core workspace show
terraform -chdir=terraform/environments/dev/core validate
terraform -chdir=terraform/environments/dev/core plan -input=false -out=oidc-subject-fix.tfplan
terraform -chdir=terraform/environments/dev/core show -no-color oidc-subject-fix.tfplan
```

Điều kiện chấp nhận: **Plan: 0 to add, 2 to change, 0 to destroy**. Chỉ có
`aws_iam_role.ci["publisher"]` và `aws_iam_role.ci["deployer"]` hiện
`~ update in-place`; trong mỗi role chỉ `assume_role_policy` đổi giá trị `sub` từ
tên repo cũ sang subject immutable ở bảng trên. Không có create/replace/delete,
đổi permissions boundary, policy/attachment, OIDC provider, outputs hoặc tài nguyên khác.
VPC/EKS/ECR/Add-ons/Monitoring/manifests không cần cập nhật. Tên/address/ARN role
không đổi; sửa trust được cập nhật tại chỗ, không tái tạo IAM Role hay cluster.
Provider AWS 5.100.0 đang khóa trong repo dùng `UpdateAssumeRolePolicy` cho thuộc tính
này; xem [mã provider](https://github.com/hashicorp/terraform-provider-aws/blob/v5.100.0/internal/service/iam/role.go#L328-L357).

Nếu plan khác kỳ vọng, **không apply**. Kiểm tra sai backend/workspace/state trống
(thường đề xuất tạo stack), input/provider ownership khác, drift hoặc thay source
ngoài bản sửa; báo rõ từng thay đổi trước khi quyết định bước tiếp theo.
Không dùng `-target`, `-replace`, `-refresh=false` hoặc import/state rm để che khác biệt.

Chỉ sau khi operator đã review đúng saved plan, operator tự chạy:

```powershell
terraform -chdir=terraform/environments/dev/core apply oidc-subject-fix.tfplan
aws iam get-role --role-name nt548-dev-publisher --query 'Role.AssumeRolePolicyDocument' --output json
aws iam get-role --role-name nt548-dev-deployer --query 'Role.AssumeRolePolicyDocument' --output json
```

Đối chiếu hai trust policies, boundary/role ARN và Environment restrictions, rồi
rerun job thất bại của #11 theo gates đã duyệt. Xác nhận publish assume role thành công;
Deployer kiểm chứng khi operation thực sự gọi deploy. Không in JWT/credentials ra log.
Không cần apply Add-ons hoặc bootstrap lại Monitoring. Phiên sửa source không chạy apply.

### 4.1. Bootstrap Monitoring trước app

Sau Add-ons, provisioner kiểm CRDs `servicemonitors.monitoring.coreos.com` và
`analysistemplates.argoproj.io`, namespace app/monitoring, Prometheus và RBAC mới. RBAC
do Terraform quản lý, chờ Helm Prometheus tạo namespace monitoring. Không đưa SM/AT
vào first Terraform plan: depends_on Helm không tự giải quyết discovery CRD khi plan.

Các lệnh dưới đây là hướng dẫn cho operator có quyền, chưa chạy lên AWS trong phiên này:

```powershell
$monitorConfig = Join-Path $env:TEMP 'nt548-dev-monitoring.json'
terraform -chdir=terraform/environments/dev/core output -json deployment_config |
  Set-Content -Encoding utf8 $monitorConfig
# Mặc định chỉ render YAML local, không AWS/kubectl.
python -B k8s-manifests/scripts/bootstrap_monitoring.py
# Sau review, dùng session provisioner đúng account/cluster:
python -B k8s-manifests/scripts/bootstrap_monitoring.py --config $monitorConfig --server-dry-run
python -B k8s-manifests/scripts/bootstrap_monitoring.py --config $monitorConfig --apply
```

Helper kiểm account/cluster/tags/version/network qua cloud.cluster, dùng kubeconfig tạm;
server dry-run cả ba objects trước bất kỳ apply nào. Thứ tự SM → AT → dashboard ConfigMap,
đều sau CRDs và trước deployment app. Không tạo namespace/CRDs/IAM. Dashboard JSON là
source duy nhất, được bọc ConfigMap `grafana_dashboard=1`, không apply JSON trực tiếp.
Provisioner kiểm Grafana sidecar đã import đủ 12 panels; CI không cần credential Grafana.

Deployer chỉ thêm GET `app/backend` ServiceMonitor, `app/success-rate` AnalysisTemplate,
và GET `services/proxy` với resourceName
`http:prometheus-kube-prometheus-prometheus:9090` ở monitoring. Không cấp quyền tạo/sửa
SM/AT/dashboard, Secrets hoặc cluster-admin. Quyền proxy cho phép GET HTTP API trên
Service đó, gồm metrics của cluster; owner cần review quyền đọc dữ liệu này. Nó không
public Prometheus, không thêm IAM role/Environment/Variable/secret. API server phải tới
được Prometheus Pod port 9090; kiểm connectivity/NetworkPolicy thực tế, không tự mở SG.

Preflight trước app so sánh SM/AT live với source, chặn drift/dry-run/count-limited
analysis và kiểm Prometheus query API. Chưa yêu cầu app scrape ở bước này để V1 bootstrap
không deadlock. Targets UP và request/analysis evidence kiểm sau app Ready/public smoke.

### 4.2. Tái triển khai V1 sau destroy, trước Backend V2

Các bước dưới đây dành cho operator trong phiên triển khai được duyệt; phiên sửa code
không thực hiện chúng. Giữ kiến trúc, IAM/OIDC/boundaries, RBAC và Monitoring hiện tại.

1. **Khóa gates và chốt source V1.** Hiếu giữ cả `AWS_PUBLISH_ENABLED`,
   `MANIFEST_PUSH_ENABLED`, `CD_ENABLED` ở `false`; xử lý các run cũ trước khi mở lại.
   Merge bản sửa tooling/Writer qua quy trình repo, nhưng **chưa merge thay đổi Backend
   hoặc Frontend V2**. Chọn main có source ứng dụng V1 và các fixes OIDC/RBAC/Writer mới;
   không dispatch từ commit V1 cũ thiếu các fixes đó. Có thể đối chiếu nội dung app:

   ```powershell
   $v1Source = Read-Host 'Full source commit đã kiểm chứng V1'
   git diff --exit-code $v1Source main -- app/backend app/frontend
   ```

   Nếu có khác biệt, owner phải xác nhận vẫn là V1 trước khi publish. Không tự revert
   phần việc của thành viên khác để tạo lại V1. Source SHA dùng làm tag mới là SHA của
   run main hiện tại, không nhất thiết bằng tag V1 của phiên trước.

2. **Core.** Kiểm account, state có thẩm quyền sau destroy, inputs/CIDRs và ownership
   của GitHub OIDC provider theo mục 2–3; không tự xóa state, đổi workspace, import hoặc
   tạo trùng provider. Dùng root `terraform/environments/dev/core`, workspace default,
   init/plan/review/apply theo mục 4 bằng phiên admin/bootstrap hiện có. Rebuild sẽ có
   resource creates theo state thực tế; không áp tiêu chí 0 add / 2 change / 0 destroy
   của bản sửa trust cũ, không dùng target để che drift hoặc bỏ dependency.

3. **Add-ons và outputs mới.** Chỉ sau Core thành công, plan/review/apply Add-ons theo
   mục 4 với đúng Core state và input Grafana được bảo vệ. Kiểm nodes/controllers,
   namespaces/RBAC, ingress class và LoadBalancer. Xuất lại `deployment_config`,
   `publisher_role_arn`, `deployer_role_arn`; Hiếu đối chiếu repo/Environment variables
   theo mục 5. Cùng tên/ARN/URI sau recreate không chứng minh cluster hoặc images cũ còn.
   Không thay policy, trust, access groups hoặc mở thêm endpoint để vượt lỗi.

4. **Bootstrap Monitoring.** Provisioner chạy render → server dry-run → apply theo
   mục 4.1 sau khi CRDs/namespace từ Add-ons sẵn sàng. Kiểm ServiceMonitor `app/backend`,
   AnalysisTemplate `app/success-rate`, Prometheus query API và dashboard. Không dùng
   operation bootstrap của Actions để cài Monitoring; Deployer chỉ đọc prerequisites.
   Chưa đòi app scrape trước app tồn tại; scrape/request evidence cần kiểm sau deploy.

5. **Publish lại cả hai V1.** Khi infra và config mới đã sẵn sàng, chỉ bật
   `AWS_PUBLISH_ENABLED=true`; giữ Writer/CD `false`. Chạy **Backend CI/CD** và
   **Frontend CI/CD**, chọn **main**, operation **bootstrap**. Giữ main ổn định trong
   cửa sổ này; ghi full `source_sha`, repository và digest của từng run. Nếu hai run
   dùng SHA khác nhau, lưu đúng SHA theo component. Kiểm ECR read-only cho từng tag;
   nếu tag đã tồn tại thì xử lý mục 7.1, không overwrite/delete để publish lại.
   Chỉ source app chưa có V2 được phép dùng cho baseline này. Sau cả hai publish thành
   công, tắt `AWS_PUBLISH_ENABLED`; Writer/CD vẫn `false`.

6. **Manifest PR V1 mới.** Manifests trong Git có thể vẫn chứa URI/tag của hạ tầng đã
   destroy; không reset về placeholders. Lấy URI từ Core outputs mới, SHA từ publish
   tương ứng và xác minh account/region/repository/source/digest trước khi sửa. Từ main
   mới nhất, tạo nhánh PR theo policy repo, working tree sạch rồi chạy từng lệnh:

   ```powershell
   $backendRepoUri = Read-Host 'ECR_BACKEND_URI từ Core outputs mới'
   $frontendRepoUri = Read-Host 'ECR_FRONTEND_URI từ Core outputs mới'
   $backendSha = Read-Host 'Full source_sha của Backend bootstrap thành công'
   $frontendSha = Read-Host 'Full source_sha của Frontend bootstrap thành công'
   python -B k8s-manifests/tests/update_image.py --component backend --source-sha $backendSha --image "${backendRepoUri}:$backendSha" --branch main --write
   python -B k8s-manifests/tests/update_image.py --component frontend --source-sha $frontendSha --image "${frontendRepoUri}:$frontendSha" --branch main --write
   git diff -- k8s-manifests/rollouts
   ```

   Helper hỗ trợ cập nhật URI/SHA đã có; `--allow-bootstrap` chỉ cần khi source thật sự
   còn đúng initial image token. Nó không cho bỏ qua ancestry/stale-source guards.
   Nếu tooling/source đổi sau publish và helper từ chối, publish từ main mới với tag
   mới hoặc review provenance riêng; không nới guard. Operator review đúng hai image
   scalars, chạy CI rồi merge PR theo policy; không tự động commit/push trong helper.

7. **Deploy và nghiệm thu V1.** Giữ Publish/Writer `false`, bật `CD_ENABLED=true` và
   chạy một workflow **main → deploy-existing**; nó reconcile cả hai components từ
   latest main. Duyệt `dev-deploy`, xác nhận RBAC/Monitoring preflight, ECR existence,
   toàn bộ server dry-runs, app readiness, public smoke và Monitoring evidence.
   Kiểm hai Rollouts **Healthy**, Pods Ready và image references đúng manifests mới;
   targets UP/request series ngoài health phải có. Không dùng kết quả Healthy của
   cluster đã destroy làm acceptance. Tắt CD sau khi job hoàn tất.

8. **Chỉ sau V1 mới Healthy mới chuẩn bị V2/Writer acceptance.** Hiếu phải xác nhận
   Settings mục 5, gồm token write theo ruleset main và hai Environment protections,
   trước khi bật `MANIFEST_PUSH_ENABLED`. Nếu ruleset yêu cầu manifest PR và không cho
   bot push, giữ Writer tắt; không thêm bypass/PAT hoặc giảm protection. Sau đó mới
   merge Backend V2; có thể nghiệm thu lần đầu với Publish/Writer `true`, CD `false`,
   xác minh bot commit chỉ đổi image Backend rồi dùng deploy-existing để triển khai.
   Đối chiếu source V2/runtime và Monitoring với owner; không sửa source của họ ở đây.

## 5. Danh sách GitHub Settings gửi Hiếu

Chỉ tạo hai Environments. Các giá trị chung đặt ở Repository Variables vì job writer
không có Environment; không nhân bản các biến chung ở Environment để tránh override lệch.
Lấy giá trị sau Core apply bằng output ở mục 4.

| Tên chính xác | Vị trí | Giá trị/nguồn | Mục đích | Sau destroy/recreate |
|---|---|---|---|---|
| `AWS_ACCOUNT_ID` | Repository variable | `deployment_config.AWS_ACCOUNT_ID` / output `account_id` | Kiểm tra account, dựng URI, giới hạn assume role | Lấy lại output; đổi nếu account đổi |
| `EKS_CLUSTER_NAME` | Repository variable | `deployment_config.EKS_CLUSTER_NAME` / output `cluster_name` | Đích deploy, mặc định `nt548-dev-cluster` | Đối chiếu lại output |
| `ECR_BACKEND_URI` | Repository variable | `deployment_config.ECR_BACKEND_URI` | Kiểm tra image/repository backend | Đối chiếu lại, kể cả khi chuỗi không đổi |
| `ECR_FRONTEND_URI` | Repository variable | `deployment_config.ECR_FRONTEND_URI` | Kiểm tra image/repository frontend | Đối chiếu lại |
| `AWS_PUBLISH_ENABLED` | Repository variable | Ban đầu `false`; `true` sau khi cho phép publish | Bật publish trên main | Đặt false trước destroy, bật lại có kiểm soát |
| `MANIFEST_PUSH_ENABLED` | Repository variable | Ban đầu `false`; `true` chỉ nếu rules cho writer push hợp lệ | Bật bot commit manifest; độc lập publish | Rà soát rules/token trước bật lại |
| `CD_ENABLED` | Repository variable | Ban đầu `false`; `true` sau khi V1 images/manifests và infra sẵn sàng | Bật deploy | Đặt false trước destroy; chỉ bật sau bootstrap |
| `VITE_API_PATH` | Repository variable, tùy chọn | Bỏ trống để same-origin; nếu khác dùng API origin http(s), không `/api` | Frontend build arg | Không đổi nếu same-origin; origin riêng phải kiểm tra lại |
| `AWS_ROLE_ARN` | `dev-publish` Environment variable | output `publisher_role_arn` | OIDC Publisher; `arn:aws:iam::ACCOUNT:role/nt548-dev-publisher` | Lấy/đối chiếu output sau recreate |
| `AWS_ROLE_ARN` | `dev-deploy` Environment variable | output `deployer_role_arn` | OIDC Deployer; `arn:aws:iam::ACCOUNT:role/nt548-dev-deployer` | Lấy/đối chiếu output sau recreate |

`AWS_REGION=us-east-1`, `IMAGE_PLATFORM=linux/amd64`, `DEPLOY_BRANCH=main` được workflow
đặt, không cần GitHub Variables. Không còn `FEATURE_*`; `ECR_PREFIX` không cần cấu hình
GitHub. URI rỗng có thể được suy ra đúng account/nt548, nhưng nên cấu hình từ output
để chủ repo kiểm tra cấu hình rõ ràng.

Secrets cần thêm cho Actions: **không có**. `GITHUB_TOKEN` được GitHub cấp tự động.
Tích hợp Monitoring không thêm Environment, Variable hoặc secret GitHub.
Không dùng `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, PAT hay CI
credential issuer. Grafana password chỉ là input bảo mật của operator, không phải
Actions secret. Chủ repo dọn secrets/Environments cũ sau khi xác nhận không workflow khác
còn dùng; phiên này không sửa Settings.

Cấu hình bảo vệ bắt buộc trước bật gates:

1. Trong từng Environment, Deployment branches and tags chọn Selected branches/tags,
   chỉ thêm rule **Branch `main`**; không thêm tag rule hoặc wildcard. Required reviewers,
   prevent self-review và hạn chế bypass theo chính sách nhóm; xác minh chúng được bật
   thực sự trên public repo. OIDC `sub` dùng Environment không chứa branch, nên restriction
   này là phần bắt buộc của ranh giới quyền. Không chỉ dựa vào biểu thức `if` trong YAML.
2. Settings → Actions → General → Workflow permissions: giữ mặc định read repository
   contents. Workflow khai báo quyền theo job: request/test/build/infra chỉ contents:read;
   publish/deploy thêm id-token:write; writer chỉ contents:write. Không cần bật quyền
   tạo/approve PR cho Actions vì writer không mở PR. Giữ fork PR token read-only và yêu
   cầu review các workflow PR từ contributor bên ngoài; không cấp secrets/token ghi cho fork.
3. Bảo vệ main/ruleset với review thay đổi workflows, Terraform/IAM và scripts. Kiểm tra
   yêu cầu PR, required status checks, signed commits, push restrictions, rulesets cấp org
   và quyền thực tế của `github-actions[bot]`. `contents:write` không vượt Branch Protection.
   Không tắt protection hoặc cấp PAT rộng để bot push. Nếu chọn required checks, các app
   workflows có path filters có thể không chạy ở PR chỉ sửa docs/infra; chọn checks phù hợp
   hoặc workflow tổng hợp luôn chạy theo chính sách repo, không yêu cầu một check bị skip.
4. Nếu main không cho bot push, giữ `MANIFEST_PUSH_ENABLED=false`, dùng quy trình PR ở
   mục 7. Nếu nhóm đã có policy cho automation push hợp lệ thì có thể bật writer; phiên
   này không tạo bypass mới. Writer bị từ chối sẽ fail rõ, không force push/nới rules.

Tài liệu nền tảng: [GitHub OIDC AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws),
[GITHUB_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token),
[Concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency).

## 6. Bootstrap, release và deploy-existing

Sau review/merge code vào main, push trên mọi branch và PR tiếp tục chạy CI theo path
filters; feature branch/PR luôn chọn checks và không có AWS jobs/Environment/OIDC.
`workflow_dispatch` dùng file trên default branch; chọn **main** và operation cần chạy.
Có thể chuẩn bị push request từ checkout main (helper chỉ sửa local):

```powershell
python -B k8s-manifests/scripts/request_run.py --branch main --operation bootstrap --component both
```

Operator tự review/commit/push theo chính sách repo; không chạy helper trên feature để
truy cập AWS. Single-component request đặt component còn lại về checks. `ci-request.json`
mặc định main release; các gates vẫn false cho đến khi chủ repo cấu hình.

| Operation | Publish | Writer | Deploy |
|---|---|---|---|
| checks / feature / PR | Không | Không | Không |
| bootstrap | Khi AWS_PUBLISH_ENABLED=true | Khi publish thành công và MANIFEST_PUSH_ENABLED=true | Không |
| release | Như bootstrap | Như bootstrap | Khi CD_ENABLED=true và writer thành công |
| deploy-existing | Không | Không | Khi CD_ENABLED=true, reconcile cả hai images đã commit |

Bootstrap V1: bật publish, CD=false. Hai workflows build từ đúng source SHA archive,
không lấy `.env`/node_modules/local DB. Tag đầy đủ Git SHA, từ chối tag đã tồn tại.
Sau khi hai images thật và manifests đã được commit/merge, bật CD rồi chạy
`deploy-existing` một component; job đó đồng bộ cả backend và frontend từ latest main.
Không trông chờ bot push bằng GITHUB_TOKEN sẽ kích hoạt workflow push khác.

Deployment của hai workflows dùng cùng group `nt548-dev-app`, cancel-in-progress=false.
Deploy jobs dùng !cancelled() để không tiếp tục một run user đã hủy; điều này vẫn cho
deploy-existing chạy khi publish/manifest bị skip. Nếu hủy lúc apply đã bắt đầu, operator
cần kiểm tra tài nguyên có thể đã thay đổi trước khi chạy lại; cancellation không tự undo.
Pending jobs có thể bị thay bởi job mới; mỗi job đọc latest main và reconcile cả hai
components để không mất desired state của component còn lại. Nếu main đổi trong
preflight, job dừng và yêu cầu chạy lại deploy-existing. Concurrency không tự hoàn tất
một Canary/Blue-Green đang pause; guard chặn thay revision đang pause/abort.

Deploy: kiểm tra account/ref/cluster/tags/network/RBAC/controller/LB → render → kiểm tra
hai SHA tồn tại trên ECR → server dry-run toàn bộ → Mongo/Services/Ingress → DB Ready,
seed khi collection rỗng → Rollouts Ready/Healthy hoặc pause chủ ý → public HTML/API smoke
→ Monitoring evidence. Monitoring bootstrap mục 4.1 là bước riêng của provisioner;
operation bootstrap trên Actions chỉ publish/writer images, không cài Monitoring.
Không tự cài controller, promote, clear pause hoặc undo.

Preflight yêu cầu Monitoring có trước, kể cả release chỉ frontend, vì deploy job reconcile
cả hai components. Thiếu template/ServiceMonitor/API quyền đọc sẽ fail trước app apply.
Sau apply, evidence có timeout 5 phút. Cả backend-stable/backend-canary phải có targets
UP và request series ngoài /health. V1/rollout Healthy không có pending analysis thì
chỉ xác nhận scrape/request metrics, không tuyên bố canary đã được kiểm thử.

Với Canary đang pause, cần RPS > 0 trên revision hiện tại (label
`rollouts_pod_template_hash`), duy trì qua một window 2 phút và có measurement success-rate
Successful sau window đó. Mất target/series/traffic, đổi revision/AnalysisRun sẽ reset
window. Phải khởi động tải demo được duyệt ngay khi app/LB sẵn sàng, giữ liên tục khi
release V2; xem monitoring/README.md mục 5. Không có traffic hoặc quá hạn thì job fail,
operator kiểm rollout rồi retry deploy-existing cùng desired state; không tự promote/undo.
Một request public smoke không thay cho tải canary liên tục.

Template vẫn giữ fallback vector(1) khi không có dữ liệu, interval 1m, window 2m,
threshold 0.95 và failureLimit 1. CI evidence ngăn lấy fallback làm chứng cứ, không biến
controller thành fail-closed. Query Service-scoped có thể còn dữ liệu stable cũ trong
window 2m sau đổi selector; vì vậy CI kiểm current revision và chờ full window. Không
claim tỷ lệ weight từ replica count, hoặc AnalysisRun hoàn tất từ một measurement pass.

### 6.1. Tiếp tục V1 sau sửa RBAC subresource preflight

Sửa ngày 05/12/2026 trên nhánh `fix/rbac-subresource-preflight`. Theo kiểm chứng EKS
của operator, Deployer đã có `create pods/exec`, nhưng preflight dùng
`kubectl auth can-i create pods/exec -n app` nên hỏi quyền trên Pod tên `exec`.
Cú pháp subresource đúng là:

```text
kubectl auth can-i create pods --subresource=exec -n app
```

Theo [kubectl auth can-i](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_auth/kubectl_auth_can-i/),
`TYPE/NAME` là tài nguyên có tên, còn subresource dùng flag riêng. Helper trong cloud.py
giữ ba trường `resource`, `subresource`, `resource_name` tách biệt, giữ nguyên API group
và namespace. Chỉ output `yes` mới cho qua; `no`, output bất thường hoặc command failure
vẫn chặn trước deployment, không thử quyền khác để bỏ qua lỗi.

Rà soát liên quan:

| Trường hợp | Arguments sau `kubectl auth can-i` |
|---|---|
| Resource thường | `patch deployments.apps -n app` |
| Exec subresource | `create pods --subresource=exec -n app` |
| Pod logs (nếu kiểm bằng can-i) | `get pods --subresource=log -n app` |
| Named resource | `get servicemonitors.monitoring.coreos.com/backend -n app` |
| Named Service proxy (nếu kiểm bằng can-i) | `get services/http:prometheus-kube-prometheus-prometheus:9090 --subresource=proxy -n monitoring` |

Không thêm can-i gates hoặc quyền mới cho pods/log/Monitoring: Monitoring preflight
vẫn GET đúng `app/backend` ServiceMonitor, `app/success-rate` AnalysisTemplate và
URL `/api/v1/namespaces/monitoring/services/http:prometheus-kube-prometheus-prometheus:9090/proxy/...`.
Các GET thật này tiếp tục kiểm quyền đọc có resourceNames và readiness. Không thay RBAC,
IAM/OIDC, Terraform, image references hoặc Monitoring source.

Regression test với preflight thật đã fail trước sửa tại đúng argv cũ `create pods/exec`.
Mocks deployment cũ bỏ qua toàn bộ preflight, còn test node architecture dừng trước
RBAC; vì vậy chúng không phát hiện lỗi cú pháp này. Tests mới chỉ chấp nhận đúng argv
của đủ 15 permission checks, kiểm denial ở từng check và chặn mọi dry-run/apply khi
exec bị từ chối. Mocks Monitoring nay kiểm chính xác API group, resource name,
namespace và Service proxy path thay vì chỉ khớp prefix lệnh.

Kiểm thử local của bản sửa:

| Bước Infrastructure CI | Kết quả |
|---|---|
| Python application/CI regression | 130/130 PASS, gồm 13 tests RBAC mới và 1 test named Monitoring mới |
| Python Monitoring regression | 30/30 PASS |
| Runner-context matrix | 5/5 PASS: local, feature_push, main_push, pull_request, workflow_dispatch; mỗi context 130 + 30 tests, không failure/error/skip; command files giữ nguyên |
| Terraform source-only validate và mocked plan tests | Core/Add-ons validate PASS; 20/20 tests PASS; fmt PASS |
| Actionlint 1.7.12, manifests/contracts, kubeconform 0.8.0 và pinned CRD schemas | PASS |
| Monitoring contracts và schemas | PASS |
| Prometheus v2.53.1 | 17 expressions và 17 scenarios PASS |
| k6 0.54.0 | 5/5 local smoke cases PASS |

Logs matrix: `%TEMP%/nt548-context-logs-vxdnkzez/` (`results.json` và năm context logs).
Terraform helper chỉ dùng source-only scratch copy và mocked plans; PromQL/k6 dùng
Docker local. Các kết quả này không thay thế kiểm chứng deployment thật sau merge.

Sau khi operator review và merge bản sửa vào main:

1. Xác nhận Infrastructure CI và checks của main pass. Không cần apply Terraform,
   cài lại Add-ons/Monitoring hoặc sửa Role/RoleBinding để xử lý lỗi cú pháp này.
2. Giữ hai images đã publish và manifests đã merge. Kiểm tra `CD_ENABLED=true` và
   Environment `dev-deploy` giữ đúng role ARN/approval/branch main.
3. Mở **Backend CI/CD → Run workflow**, chọn **main**, operation **deploy-existing**.
   Chỉ cần chạy một workflow: deploy job reconcile cả backend/frontend từ latest main;
   operation này không publish lại hoặc ghi image manifest bằng writer.
4. Duyệt `dev-deploy` theo quy trình hiện có. Dùng run mới từ main sau merge để checks
   chạy trên source đã sửa, không dựa vào kết quả checks của SHA cũ. Không chạy deploy
   từ nhánh fix.
5. Xác nhận preflight qua RBAC/Monitoring, hai ECR SHA tồn tại, toàn bộ server dry-runs
   thành công rồi mới đến app apply/smoke/evidence. Nếu quyền thực sự thiếu hoặc bước
   khác fail, giữ nguyên fail-closed và kiểm tra đúng lỗi; không mở rộng quyền tự động.

Canary pauses và Blue-Green promotion vẫn thủ công; không tự promote/undo. Bản sửa
chỉ được kiểm thử local với Kubernetes/AWS mocks, không gọi cluster thật trong phiên sửa.

## 7. Khi main bắt buộc PR hoặc writer thất bại

Giữ `MANIFEST_PUSH_ENABLED=false`, bật publish, CD=false và chạy bootstrap trên main.
Operator lấy source SHA từ run thành công, xác minh image trên ECR, cập nhật manifest
trong working tree sạch với helper `tests/update_image.py --component backend|frontend
--source-sha SHA --image ACCOUNT.dkr.ecr.us-east-1.amazonaws.com/nt548/COMPONENT:SHA
--branch main --write`. Chỉ thêm `--allow-bootstrap` nếu source còn đúng initial image token.

Helper chỉ sửa local; nó kiểm tra ancestry/stale tooling và giữ comments/bytes. Chạy khi
source/tooling không dirty; sau đó mở PR theo quy trình repo, review đúng hai image scalars,
merge vào main và chạy deploy-existing. Không force push hoặc dùng credential khác để
vượt protection. Nếu code/tooling thay đổi khiến receipt/SHA cũ không còn hợp lệ, tạo
commit source mới, publish SHA mới và review lại. Không sửa tag immutable đã tồn tại.

Nếu writer đã fail sau publish, image vẫn còn ECR. Có thể dùng PR như trên và deploy-existing;
rerun publish cùng SHA sẽ cố ý bị từ chối. Nếu muốn dùng writer tự động, phải kiểm tra rules
cho phép trước khi bật gate. Không tự tạo Environment thứ ba cho manifest job.

### 7.1. Recovery không publish trùng immutable tag

Đầu tiên ghi lại run/SHA/component, trạng thái publish/manifest/deploy, ECR tag/digest
và desired Git HEAD. Ví dụ kiểm read-only bằng session đúng account:

```powershell
$component = Read-Host 'backend hoặc frontend'
$sourceSha = Read-Host 'Full source_sha của run cần kiểm tra'
aws sts get-caller-identity --query '{Account:Account,Arn:Arn}' --output json
aws ecr describe-images --repository-name "nt548/$component" --image-ids "imageTag=$sourceSha" --region us-east-1 --output json
```

Chỉ `ImageNotFoundException` từ đúng account/repository mới là bằng chứng tag absent;
AccessDenied, lỗi credentials/network hoặc lỗi job không chứng minh chưa push. Publisher
push image trước bước verify ECR và xuất outputs, nên job đỏ vẫn có thể để lại image.

| Tình huống | Tiếp tục bằng quy trình hiện có |
|---|---|
| Publish fail trước push, xác minh tag thật sự chưa tồn tại | Sửa nguyên nhân, retry publish cùng SHA nếu source/context vẫn phù hợp; không bỏ quality/Environment gates |
| Publish fail sau push hoặc tag đã tồn tại nhưng chưa có receipt | Không rerun release/publish cùng SHA. Kiểm source/digest và ancestry, cập nhật manifest qua reviewed PR bằng updater như mục 7, rồi deploy-existing; hoặc publish source commit mới với tag mới |
| Publish success, Writer fail | Nếu source chưa stale và publish outputs còn dùng được, rerun chỉ Writer/failed jobs, giữ outputs publish success. Không Re-run all vì sẽ chạy lại publish |
| Writer bị branch protection/token policy từ chối | Giữ Writer tắt, dùng reviewed manifest PR cho image đã publish; không force push, thêm PAT/bypass hay nới branch rules |
| Main advance trong lúc publish/Writer | Writer tự retry khi chỉ có thay đổi không liên quan, tối đa 3 attempts. Nếu source/tooling liên quan đã đổi, không ép image cũ qua guard; CI/publish từ main mới với tag mới |
| Writer success, deploy fail trước hoặc trong dry-run | Giữ manifest/ECR, sửa prerequisites qua owner rồi chạy deploy-existing mới trên main. Không republish hoặc tự revert Git |
| Writer success, deploy fail sau apply/smoke/evidence | Kiểm rollout/images/Pods/AnalysisRun vì V2 có thể đang chạy/Paused. Giữ Git/ECR, xử lý traffic/prerequisites rồi deploy-existing; không tự promote/undo hoặc coi job đỏ là rollback |

GitHub giữ outputs của jobs không rerun khi rerun failed/specific jobs; rerun dùng
cùng SHA/ref gốc ([GitHub reruns](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs?tool=webui)).
Không suy publish success từ việc image tồn tại; có thể đã lỗi sau push và chưa có
outputs. `deploy-existing` **chỉ** reconcile images đã nằm trong Git, không lấy tag từ
ECR để cập nhật Git. Không cần workflow, credentials hoặc recovery mechanism mới.

Writer hiện kiểm mọi image bằng production `image_sha()` trước `write_manifest`,
kể cả explicit `--image`: account/region/repository/component phải khớp config,
tag phải bằng full `--source-sha`; receipt nếu được truyền cũng phải khớp. Workflow
hiện tại không truyền `--image` và vẫn dùng đường dựng URI mặc định. Không dùng một
URI khác account/repository để xử lý recovery hoặc bỏ qua việc xác minh outputs mới.

## 8. Demo Argo Rollouts và rollback

Operator dùng context dev và kubectl/Argo Rollouts CLI phù hợp. Có thể cài binaries
vào thư mục tạm bằng `scripts/install_tools.py --directory PATH --kubectl --rollouts`;
helper kiểm tra checksum, không cài toàn hệ thống. Workflows tự chuẩn bị kubectl 1.34.3.

Release backend V2 từ main, quan sát pause 10/30/60/100% và promote từng bước:

```powershell
kubectl argo rollouts get rollout backend -n app
kubectl argo rollouts promote backend -n app
```

Không dùng `--full` khi cần minh chứng từng bước. V1 có thể bỏ qua Canary steps. Tỷ lệ
traffic cần đo request và map upstream Pod/revision hoặc metrics thật; annotation/replica
count không chứng minh tỷ lệ. Backend có /health với APP_VERSION, public /api/health
không tồn tại. AnalysisTemplate/ServiceMonitor đã tích hợp source; patch trong
monitoring/docs là artifact lịch sử, không áp lại. Background analysis bắt đầu tại
pause sau 10%, chạy tiếp sau khi CI evidence pass và có thể fail về sau. Duy trì tải,
kiểm measurement/AnalysisRun và targets trước mỗi promote; không promote hết trong khi
job đang thu evidence. Auto-abort chưa được chứng minh trên cluster thật. Không có
traffic/mất metrics có thể khiến template pass mặc định, cần Minh/owner chốt policy
nếu muốn thay fallback. Frontend không có metrics analysis; manual Blue-Green giữ nguyên.

Frontend V2: active giữ V1, preview V2, promote thủ công. Preview gọi API qua bridge:

```powershell
# Terminal 1
kubectl port-forward svc/frontend-preview 8081:80 -n app
# Terminal 2: apiOrigin là http://hostname LoadBalancer thật, không /api
python -B k8s-manifests/scripts/preview_proxy.py --api $apiOrigin
# Mở http://127.0.0.1:8082 rồi kiểm tra image/hash/selector và request.
kubectl argo rollouts promote frontend -n app
```

Scale-down delay 300 giây, history 3, giữ ECR SHA tags cho rollback. Khi sự cố, đặt
CD_ENABLED=false; operator có quyền quyết định abort/undo và xử lý pause, sau đó review
PR khôi phục image trong Git trước reconcile. Abort không revert Git. Writer tự động
chặn downgrade; không bỏ guard để rollback qua writer. Không áp revision mới khi đang
pause/abort mà chưa xử lý trạng thái cũ. UI auth chưa nối backend đầy đủ là giới hạn app cũ.

## 9. Destroy đúng thứ tự

Chỉ owner thực hiện sau duyệt tác động và kiểm tra đúng account/backend/context:

1. Đặt AWS_PUBLISH_ENABLED=false, MANIFEST_PUSH_ENABLED=false, CD_ENABLED=false; chờ
   các jobs đang chạy kết thúc. Backup state an toàn và quyết định giữ hay xóa images/data.
2. Operator quản trị xóa application resources trong namespace app theo manifests đã render;
   việc xóa MongoDB làm mất emptyDir demo data. Không xóa namespace trước Add-ons: Terraform
   đang sở hữu namespace/RBAC. Kiểm tra finalizers và tài nguyên app còn lại.
   Sau khi Rollouts/AnalysisRuns không còn cần template, provisioner xóa đúng SM
   `app/backend`, AT `app/success-rate` và ConfigMap dashboard nêu ở mục 4.1 trước khi
   gỡ Add-ons/CRDs. Không xóa toàn bộ monitoring namespace hoặc objects dùng chung.
3. Plan destroy rồi destroy **Add-ons** bằng đúng input Grafana/account/state. Helm gỡ
   ingress Service; chờ AWS LoadBalancer/ENI/SG liên quan được dọn trước Core.
4. Plan destroy rồi destroy **Core** bằng phiên quản trị IAM/access, đúng input/state.
   ECR không force_delete: repository có images sẽ chặn destroy. Nếu cần giữ images/repo,
   dừng và thống nhất ownership/retention riêng trước; nếu đã duyệt mất images thì admin
   cleanup đúng hai repos rồi plan lại. CI không có BatchDeleteImage/DeleteRepository.
   Chốt việc xử lý ECR trước Core destroy: apply có thể xóa một phần tài nguyên trước
   khi gặp lỗi repository không rỗng.
5. Provider OIDC có sẵn được tham chiếu không bị destroy. Provider do Core tạo sẽ nằm trong
   destroy plan: admin phải kiểm tra không có consumers khác trước khi duyệt. Không xóa
   service-linked roles dùng chung. Kiểm tra tài nguyên còn lại/chi phí và bảo vệ backups.

Không có lệnh destroy nào được chạy trong phiên này. Không dùng state rm để né lỗi xóa
ECR hoặc để bỏ tài nguyên ngoài quản lý. Sau recreate, đối chiếu lại bảng Settings và
bootstrap images: cùng URI/tên role không chứng minh images, quyền hoặc cluster cũ còn tồn tại.

Lệnh mẫu cho operator sau khi hoàn tất các bước review/dọn app và quyết định ECR trên
(cung cấp lại TF_VAR_grafana_admin_password an toàn như mục 4):

```powershell
terraform -chdir=terraform/environments/dev/addons plan -destroy -out=dev-addons-destroy.tfplan
# Review rồi thực thi; sau đó chờ LoadBalancer/ENI/SG cleanup hoàn tất.
terraform -chdir=terraform/environments/dev/addons apply dev-addons-destroy.tfplan
terraform -chdir=terraform/environments/dev/core plan -destroy -out=dev-core-destroy.tfplan
# Kiểm tra đúng account/state/consumers OIDC và ECR trước khi thực thi.
terraform -chdir=terraform/environments/dev/core apply dev-core-destroy.tfplan
Remove-Item Env:TF_VAR_grafana_admin_password
```

## 10. Kiểm thử, giới hạn và minh chứng

Kết quả local nằm trong [TEST_REPORT.md](TEST_REPORT.md). Chưa chạy AWS plan/apply/destroy,
OIDC thật, GitHub workflows, ECR push, EKS dry-run/apply, traffic hay rollback thật.
Operator cần thu minh chứng account/core/addons, negative role/PR/feature cases, ECR SHA,
manifest PR/writer, preflight/dry-run/smoke, Canary traffic, Blue-Green/rollback và cleanup.
Toàn bộ frontend Jest đã chạy thêm trong lần tích hợp: 6/7 pass, một assertion sau lọc
Nature mong 5 cards nhưng nhận 3 với fixture/API local. App/test giữ nguyên; Thanh/owner
cần thống nhất expectation/fixture. Production build pass; xem TEST_REPORT để phân biệt
lỗi app có sẵn với các checks Terraform/CI/CD/Monitoring hiện đang pass.

Giữ các pin đã có để tái sử dụng cấu hình được kiểm thử; ingress-nginx retirement vẫn là
giới hạn của demo, cần quyết định migration controller riêng cho dùng lâu dài. Không
nâng cấp controller/cluster/app trong công việc đồng bộ này. MongoDB internal nhưng
không auth/không persistence; không dùng cho dữ liệu thật.

## 11. Networking đề xuất và xử lý timeout TCP 443

Final review 04/12/2026. Phần này là đề xuất để owner duyệt trước triển khai, không phải
thay đổi đã áp dụng. Không thay VPC CIDR, subnet CIDRs, public_access_cidrs hoặc endpoint
settings trong lượt review. Không có thử nghiệm kết nối EKS thật để xác nhận nguyên nhân
của timeout cũ; không được kết luận chỉ từ source rằng lỗi mạng đã được khắc phục.

VPC CIDR 10.0.0.0/16 khác public_access_cidrs: biến thứ hai là danh sách IP nguồn được
phép tới EKS public API. IP máy operator /32 không bao phủ runner GitHub-hosted động.
OIDC/STS thành công chỉ xác nhận authentication AWS, không tạo route TCP tới Kubernetes.

| Phương án | GitHub-hosted standard | Chi phí mạng tăng thêm | Đánh giá |
|---|---|---|---|
| Public + private API; chỉ allow IP máy operator /32 | Runner thường không vào được | Không cần tài nguyên mới | Dễ lặp timeout 443; không chọn cho runner động |
| Public + private API; owner duyệt public API IPv4 0.0.0.0/0 cho demo | Tương thích trực tiếp | Không thêm bastion/VPN/private endpoint service | Đề xuất demo ngắn; mở phạm vi tiếp cận API nhưng vẫn bắt buộc IAM/RBAC/OIDC/TLS |
| Public + private API; allow toàn bộ GitHub Actions IP ranges | Có thể chạy nhưng ranges thay đổi | Có chi phí vận hành allowlist/quota | GitHub không khuyến nghị; không chọn |
| Larger GitHub-hosted runner có static IP và allow dải IP đó | Có, cần loại runner/gói đủ điều kiện | Runner trả phí và điều kiện tổ chức/plan | Hợp lý cho vận hành dài hạn; chưa xác nhận phù hợp repo cá nhân |
| Private-only API với runner trong VPC hoặc tunnel/bastion được quản lý | Không kết nối trực tiếp từ hosted standard; cần hạ tầng bổ sung | EC2/VPN/tunnel và quản trị | Cách ly mạng tốt hơn, cần triển khai riêng và review quyền; chưa thuộc baseline này |

**Chọn cho demo hiện tại:** giữ public + private EKS API, worker nodes private, single NAT
và GitHub-hosted ubuntu-24.04. Đề xuất owner CHỦ ĐỘNG duyệt input public_access_cidrs chứa
0.0.0.0/0 cho phiên demo. Đây không phải default mới; helper/Terraform vẫn yêu cầu input
explicit và không file input nào được tự sửa. Nếu owner không chấp thuận phạm vi public
này, chưa bật CD: chuyển sang runner static-IP hoặc network/tunnel được duyệt trước.
Không cấp eks:UpdateClusterConfig cho Deployer để tự mở/đóng CIDR từng run.

Các controls bắt buộc trước bật CD: exact main deployment restrictions trên cả hai
Environments, reviewers theo policy nhóm, exact repository/environment/audience trust,
hai roles/boundaries tách, EKS group/RBAC hẹp, TLS verification và ba gates. Public
network access không cấp anonymous Kubernetes quyền và không thay đổi IAM/RBAC.
Không mở SSH vào nodes, không public MongoDB, không đổi app LoadBalancer để xử lý API 443.

NAT hiện phục vụ egress của private nodes; thêm NAT không giải quyết kết nối từ runner
vào EKS public endpoint. App ingress LoadBalancer cũng không phải EKS API. Cluster SG
kiểm soát private API/kubelet; public API dùng public_access_cidrs. Không mở SG bừa để
vượt timeout hoặc vô hiệu TLS.

cloud.py đã bổ sung read-only endpoint_probe trước kubectl: DNS → TCP 443 (timeout hữu
hạn, thử địa chỉ khác) → TLS kiểm chứng hostname bằng cluster CA từ DescribeCluster.
Thông báo phân biệt lỗi DNS/TCP/TLS, gợi ý CIDR/egress/firewall/VPN nhưng không đổi chúng.
Probe pass không chứng minh Kubernetes authorization hoặc workload readiness: preflight,
server dry-run, wait và smoke vẫn chạy sau đó. Các tests probe là mock, không kết nối AWS.

Operator có thể kiểm tra trên đúng máy/runner thực sau khi được phép:

```powershell
$endpoint = aws eks describe-cluster --name nt548-dev-cluster --region us-east-1 --query cluster.endpoint --output text
$apiHost = ([uri]$endpoint).DnsSafeHost
Resolve-DnsName $apiHost
Test-NetConnection $apiHost -Port 443
# So sánh public_access_cidrs với egress thực của runner bằng phiên quản trị.
# Sau OIDC/identity và kubeconfig đúng, phân biệt timeout với Unauthorized/Forbidden.
```

Trên Actions, mỗi job có egress khác nhau; không dùng IP lấy ở một job trước để assume
job deploy có cùng IP. Không tự suy ra root cause timeout cũ khi chưa có config/log/mạng
thật. Nếu TCP/TLS vẫn lỗi dù CIDR được duyệt, kiểm tra DNS split-horizon, VPN/proxy,
outbound firewall và endpoint access; tăng timeout không thay thế kiểm tra reachability.

Về chi phí: phương án đề xuất không thêm hạ tầng mạng so với baseline. Public standard
GitHub-hosted runners được miễn phí theo chính sách GitHub public repo; AWS EKS, nodes,
NAT/EIP, LoadBalancer, EBS và data transfer vẫn tính phí. Không coi toàn bộ demo là miễn phí.

**Blocker ngân sách trước deploy:** theo lịch AWS, EKS 1.34 hết standard support ngày
02/12/2026. Tại ngày review 04/12/2026, phí control plane extended support là 0.60 USD/giờ
(khoảng 438 USD/730 giờ, CHƯA tính các tài nguyên khác), thay vì standard 0.10 USD/giờ.
Owner cần chọn chấp nhận phí cho demo ngắn hoặc review nâng phiên bản/chart/CLI/schema
sang baseline standard-support phù hợp. Không tự nâng phiên bản hoặc bật auto-upgrade
để né phí; cloud.py hiện cố ý kiểm tra 1.34. Retirement ingress-nginx vẫn cần quyết định
riêng cho vận hành dài hạn, không đổi controller trong lượt này.

Nguồn chính thức dùng trong review:
[GitHub-hosted networking](https://docs.github.com/en/actions/reference/runners/github-hosted-runners),
[larger/static runners](https://docs.github.com/en/actions/how-tos/manage-runners/larger-runners/manage-larger-runners),
[EKS endpoint networking](https://docs.aws.amazon.com/eks/latest/userguide/cluster-endpoint.html),
[EKS version calendar](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html),
[EKS pricing](https://aws.amazon.com/eks/pricing/), [VPC pricing](https://aws.amazon.com/vpc/pricing/).

## 12. Điều kiện commit và điều kiện deploy

Final review cho phép kết luận về source local, không thay cho acceptance trên AWS.
Dev/OIDC đã commit `05f6d41`; main Monitoring `8675abe` đã merge local vào feature bằng
`ef42496`. Các sửa tích hợp bổ sung và tài liệu đang ở working tree để review/commit
có chọn lọc; audit untracked có sẵn là artifact riêng, không mặc định stage tất cả.
Không tạo commit bổ sung/push hoặc merge feature vào main trong phiên này.

Trước push/triển khai thực cần operator xử lý:

- Nếu từng dùng default Grafana cũ, đổi password bằng quy trình bảo mật; lịch sử Git
  public vẫn chứa default đó dù source mới đã bỏ. Không tự rewrite history/force push.
- Xác nhận account, state ownership, existing OIDC provider và IAM/bootstrap permissions.
- Duyệt phương án mạng/CIDRs runner; input chưa được tự thay, timeout 443 chưa live-verified.
- Chốt phí EKS 1.34 extended support hoặc kế hoạch nâng cấp được review riêng.
- Hiếu cấu hình/kiểm chứng bảng GitHub Settings mục 5, branch protection và đường writer
  trực tiếp hoặc publish → PR review → deploy-existing; chưa kiểm tra Settings account thật.
- Thực hiện Core/Add-ons/RBAC, provisioner Monitoring bootstrap và cloud acceptance
  có kiểm soát theo checklist PROGRESS_AND_NEXT_STEPS.md; chưa E2E VERIFIED.
