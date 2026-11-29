# RUNBOOK — triển khai từ feature branch vào AWS mới

Cập nhật 29/11/2026 (Asia/Saigon). Nhánh duy nhất: `feat/eks-argo-rollouts-cicd`.
Không cần merge main, đổi default branch hoặc tạo nhánh dự án khác. Các lệnh AWS/
GitHub write, push, plan/apply và rollout actions dưới đây CHỈ chạy sau phê duyệt.
Agent chưa thực hiện chúng trong lượt chuẩn bị này. Docker local không bắt buộc.

## 1. Môi trường và state riêng

| Hạng mục | Feature lab |
|---|---|
| Core root | terraform/environments/feature/core |
| Add-ons root | terraform/environments/feature/addons |
| State | core/feature-core.tfstate; addons/feature-addons.tfstate |
| EKS | nt548-rollouts-lab-cluster |
| ECR | nt548-rollouts-lab/backend, nt548-rollouts-lab/frontend |
| Tags | DeploymentBranch=feat/eks-argo-rollouts-cicd; IsolationScope=nt548-rollouts-lab |
| Namespace | app trong cluster lab mới |

Ưu tiên account test riêng. Nếu cùng account nhóm, names/VPC/ECR/state vẫn riêng;
review plan không tham chiếu shared resources. Nếu tên lab đã có owner khác, dừng
review, không import/chiếm tài nguyên đó. Không dùng state dev, init -migrate-state,
đổi workspace dev hoặc apply/destroy root dev trong flow này.

## 2. Account trống: quyền và công cụ

Cần AWS CLI v2, Terraform >=1.9,<2, Python >=3.10, Git; gh dùng cho helper Secrets
hoặc dùng Settings UI thay thế. Provisioner cần quyền tạo VPC/NAT/ELB/EKS/node groups,
IAM role/policy và EKS access entries. Đăng nhập AWS CLI theo quy trình được cấp phép,
không gửi credential vào chat. Kiểm tra thông tin không nhạy cảm:

```powershell
aws sts get-caller-identity --query '{Account:Account,Arn:Arn}' --output json
git branch --show-current
```

Cần account 12 chữ số và IAM role/user ARN provisioner thật, không dùng STS assumed-role
session ARN. Lấy IAM ARN từ admin/IAM console, không suy đoán role path từ session ARN.
Provisioner apply cả core/add-ons; CI dùng principal khác, không cluster-admin.

Chọn CIDRs được duyệt tới public EKS API, bao gồm mạng runner. IP máy cá nhân đơn lẻ
không đủ cho GitHub-hosted runner động. 0.0.0.0/0 chỉ là lựa chọn lab nếu người quản
lý chấp thuận rõ trong plan; API vẫn cần IAM/EKS auth. Không tự mở SG/CIDR để vượt lỗi.
Private-only endpoint cần runner/network khác được duyệt, không phải hosted runner mặc định.

Operator local cần kubectl khớp EKS 1.34 và Argo Rollouts plugin 1.7.2. Nếu chưa có,
helper tải binaries vào thư mục tạm, kiểm tra checksum, chỉ sửa PATH của process:

```powershell
$labTools = Join-Path $env:TEMP 'nt548-feature-tools'
python -B k8s-manifests/scripts/install_tools.py --directory $labTools --kubectl --rollouts
$env:PATH = "$labTools;$env:PATH"
```

Không cài toàn hệ thống. Workflow deploy tự chuẩn bị kubectl 1.34.3, không cần local Docker.

## 3. Sinh input, không tự viết Terraform/JSON

Từ root repository:

```powershell
$accountId = Read-Host 'AWS test account ID'
$provisionerArn = Read-Host 'Provisioner IAM role/user ARN (not STS ARN)'
$apiCidr = Read-Host 'Approved EKS API IPv4 CIDR including runner access'
python -B k8s-manifests/scripts/prepare_lab.py --account-id $accountId --provisioner-arn $provisionerArn --api-cidr $apiCidr
```

Helper chỉ tạo ignored feature/core/lab.auto.tfvars.json, không gọi cloud/commit/push.
Lặp --api-cidr khi có nhiều CIDRs. File đã có cần review trước khi dùng --replace.
Mặc định core tạo role nt548-rollouts-lab-actions trust provisioner và policies lab.
Nếu bắt buộc dùng CI principal có sẵn, thêm --ci-principal-arn; chỉ dùng
--attach-existing-ci-policies sau khi được phép gắn policies vào principal đó.
Hai principals phải khác nhau, cùng account. Lab cấm CreateRole/access entries là
blocker quyền thật; không bỏ security gate hoặc dùng provisioner/admin trong CI.

## 4. Review/apply core AWS

Sau phê duyệt thao tác AWS:

```powershell
terraform -chdir=terraform/environments/feature/core init -input=false
terraform -chdir=terraform/environments/feature/core plan -out=feature-core.tfplan
# Review account/resources/CIDRs/IAM/budget; apply chỉ sau khi được duyệt.
terraform -chdir=terraform/environments/feature/core apply feature-core.tfplan
terraform -chdir=terraform/environments/feature/core output -json deployment_config
terraform -chdir=terraform/environments/feature/core output -raw ci_principal_arn
```

Core tạo VPC riêng/NAT, immutable ECR repos, EKS 1.34/AL2023 AMD64/hai nodes và auth.
API_AND_CONFIG_MAP, creator bootstrap admin tắt; provisioner có explicit admin access
entry/policy, CI chỉ group nt548-deployer. Chờ auth propagation nếu cần. ECR chỉ expire
untagged sau 7 ngày, giữ SHA tags cho rollback; cần theo dõi dung lượng.
Bảo vệ state/plan local, không commit hoặc copy sang shared backend.

## 5. Review/apply add-ons sau core

Kubernetes provider cần API lúc plan, vì vậy core phải tồn tại trước. Không dùng
-target để cố plan cluster và Kubernetes resources cùng lúc. Dùng session provisioner:

```powershell
$grafanaPassword = Read-Host 'Grafana admin password (at least 12 characters)' -AsSecureString
$env:TF_VAR_grafana_admin_password = [System.Net.NetworkCredential]::new('', $grafanaPassword).Password
terraform -chdir=terraform/environments/feature/addons init -input=false
terraform -chdir=terraform/environments/feature/addons plan -out=feature-addons.tfplan
# Review và duyệt trước apply.
terraform -chdir=terraform/environments/feature/addons apply feature-addons.tfplan
Remove-Item Env:TF_VAR_grafana_admin_password
```

Root này đọc chính state feature-core; quản lý một ingress-nginx 4.15.1/LoadBalancer,
Argo Rollouts 2.37.7, kube-prometheus-stack 61.3.2, namespace app và RBAC. Không kubectl
apply namespace/RBAC lại hoặc cài controller thứ hai. Không Argo CD/AnalysisTemplate giả.
Password sensitive vẫn có thể nằm trong state/plan; không commit, chụp hoặc gửi file đó.

```powershell
aws eks update-kubeconfig --name nt548-rollouts-lab-cluster --region us-east-1 --alias nt548-feature
kubectl config current-context
kubectl get nodes
kubectl get deploy -n argo-rollouts
kubectl get deploy,svc -n ingress-nginx
kubectl get pods -n monitoring
kubectl get namespace app
kubectl get ingressclass nginx
```

LB cần hostname/IP. Pending: kiểm tra IAM/events/quota/subnet. Pin mới xử lý compatibility
1.34, không khôi phục bảo trì ingress-nginx đã retirement. Không coi controller cũ
1.11.3 là baseline đã được hỗ trợ.

## 6. GitHub settings chính xác

Ba feature Environments cần required reviewers, exact branch feat/eks-argo-rollouts-cicd
và self-review policy phù hợp. Xác nhận protection thực sự bật và được gói GitHub hỗ trợ.

| Environment | Secrets | Environment Variables |
|---|---|---|
| feature-aws-publish | AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_SESSION_TOKEN | AWS_ACCOUNT_ID, ECR_PREFIX; ECR URIs/VITE_API_PATH tùy chọn |
| feature-manifest-write | Không AWS Secrets; GITHUB_TOKEN contents:write | AWS_ACCOUNT_ID, ECR_PREFIX; ECR URIs tùy chọn |
| feature-eks-app | AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_SESSION_TOKEN | AWS_ACCOUNT_ID, EKS_CLUSTER_NAME, ECR_PREFIX; ECR URIs tùy chọn |

Secrets phải là temporary session CI role, không provisioner/admin. Account/cluster/
ECR values lấy từ deployment_config, là nonsecret:

| Variable | Feature value |
|---|---|
| AWS_ACCOUNT_ID | Account thật 12 chữ số |
| EKS_CLUSTER_NAME | nt548-rollouts-lab-cluster |
| ECR_PREFIX | nt548-rollouts-lab |
| ECR_BACKEND_URI | Tùy chọn: ACCOUNT.dkr.ecr.us-east-1.amazonaws.com/nt548-rollouts-lab/backend |
| ECR_FRONTEND_URI | Tùy chọn: tương tự /frontend |
| VITE_API_PATH | Mặc định rỗng, same-origin; không đặt /api |

AWS_REGION, IMAGE_PLATFORM và DEPLOY_BRANCH do workflow đặt; không cần tạo variables
trùng. Environment vars chỉ được lấy ở step env của lệnh cloud sau khi Environment được gán,
không đưa account/config vào global hoặc job env có thể evaluate quá sớm.

Repository Variables:

| Gate | Ban đầu | Bật khi |
|---|---|---|
| FEATURE_AWS_PUBLISH_ENABLED | false | Cho phép publish lab |
| FEATURE_MANIFEST_PUSH_ENABLED | false | Token/branch policy cho bot ghi đúng feature branch |
| FEATURE_CD_ENABLED | false | Sau bootstrap và infra readiness |

Giữ gates AWS_PUBLISH_ENABLED/MANIFEST_PUSH_ENABLED/CD_ENABLED của main nguyên trạng.
Main dùng aws-publish/manifest-write/eks-app và credentials/config riêng. Feature không
truy cập các Environments đó. GITHUB_TOKEN chỉ manifest job có write, branch policy
phải cho phép writer hợp lệ; không force push/tắt protection/cấp PAT rộng để vượt lỗi.
Nếu policy bắt buộc PR nhưng không cho bot ghi và không được tạo nhánh khác, cần người
phụ trách chọn đường review trước khi bật gate; code không tự bypass.

Có thể dùng helper để không copy Secrets ra terminal/chat. gh đã login và role ARN có thật:

```powershell
$ciRoleArn = terraform -chdir=terraform/environments/feature/core output -raw ci_principal_arn
python -B k8s-manifests/scripts/refresh_feature_secrets.py --role-arn $ciRoleArn --repo OWNER/REPO
# Chỉ sau phê duyệt STS + GitHub Secret updates:
python -B k8s-manifests/scripts/refresh_feature_secrets.py --role-arn $ciRoleArn --repo OWNER/REPO --apply
```

Preview mặc định không gọi AWS/GitHub. --apply AssumeRole 1 giờ và gh secret set qua
stdin cho hai AWS Environments, không ghi credentials ra file/log/argument. Existing CI
principal dùng quy trình credentials tổ chức cấp. Refresh khi hết hạn/approval kéo dài.

## 7. Trigger không cần workflow trên default branch

workflow_dispatch cần file trên default branch; gh workflow run --ref feature không
vượt hạn chế này, repository_dispatch cũng không phải cách né. Không đổi default branch
hoặc merge main để lấy nút Run workflow.

Workflows đã có push trigger cho chính feature. config/ci-request.json có entry mỗi
branch/component. Feature mặc định checks; helper đổi mode + nonce:

```powershell
python -B k8s-manifests/scripts/request_run.py --branch feat/eks-argo-rollouts-cicd --operation bootstrap --component both
```

Helper chỉ sửa file local, không tạo branch/commit/push. Single-component request đặt
component kia về checks. Sau review và phê duyệt push riêng, agent có thể commit/push
trên branch hiện tại; không yêu cầu bạn viết JSON/YAML. Giữ yêu cầu không push Markdown
nếu chưa duyệt. Initial code push mode checks không gọi AWS.

Khi default branch có workflow trong tương lai, workflow_dispatch --ref feature vẫn
được hỗ trợ. Luồng push độc lập với điều đó.
[GitHub requirement](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow).

## 8. Bootstrap V1 rồi deploy-existing

Bật feature publish/manifest gates sau khi được phép, CD=false. Push request bootstrap
được duyệt sẽ chạy backend full tests với MongoDB/Jest guard và frontend build, sau đó
build/publish SHA images vào ECR lab. Writer chỉ update feature manifests, retry khi
hai workflows tranh chấp, không ghi main. Tag tồn tại thì fail thay vì overwrite.

Xác minh hai images thật và Git feature refs. Không apply raw source Rollouts có token;
renderer gán APP_VERSION theo SHA image. Sau bootstrap, bật CD khi được duyệt:

```powershell
python -B k8s-manifests/scripts/request_run.py --branch feat/eks-argo-rollouts-cicd --operation deploy-existing --component backend
```

Review/commit/push request sau khi được phép; duyệt feature-eks-app. Frontend vẫn check,
chỉ backend workflow deploy nhưng reconcile cả hai components từ latest FEATURE HEAD.
Không publish lại V1, không dựa bot push GITHUB_TOKEN để trigger workflow CD khác.

Preflight account/cluster/tags/network/RBAC/controller/LB → server dry-run → DB/Services/
Ingress → DB Ready/seed khi rỗng → Rollouts Ready/Healthy hoặc manual pause → public
HTML/API smoke. Không auto-promote hoặc bỏ manual gate. MongoDB emptyDir có thể mất
data khi thay Pod; seed không xóa collection đã có dữ liệu.

## 9. Canary và Blue-Green V2

Request release riêng component tạo source SHA mới qua nonce, image revision label và
backend APP_VERSION khác; không phải tự sửa app của Thanh. Behavior/UI có thể giống
nhau: xác minh images/hashes/selectors/upstream request, không dùng UI giống nhau làm
bằng chứng version. Demo đổi giao diện/hành vi cần Thanh cung cấp thay đổi hợp lệ.

```powershell
python -B k8s-manifests/scripts/request_run.py --branch feat/eks-argo-rollouts-cicd --operation release --component backend
# Sau push/pipeline được duyệt, operator dùng context lab và plugin Argo Rollouts:
kubectl argo rollouts get rollout backend -n app
kubectl argo rollouts promote backend -n app
```

Backend pause 10%, promote tới 30/60/100%, promote cuối hoàn tất. Không --full khi cần
chứng minh từng bước. V1 có thể bỏ qua Canary steps. Traffic thật cần requests giới
hạn /api/posts và NGINX upstream logs map Pod IP/revision hoặc metrics của Minh. Weight
annotation/replica ratio không thay dữ liệu đo; sampling hữu hạn không cần đúng tuyệt đối.

Frontend release --component frontend: active V1, preview V2, promote thủ công. Preview API:

```powershell
# Terminal 1
kubectl port-forward svc/frontend-preview 8081:80 -n app
# Terminal 2: apiOrigin = http:// + hostname LB lab thật, không /api
python -B k8s-manifests/scripts/preview_proxy.py --api $apiOrigin
# Mở http://127.0.0.1:8082, kiểm tra revision, sau đó:
kubectl argo rollouts promote frontend -n app
```

Pods cũ giữ 300 giây/history 3, ECR giữ tagged images để rollback. /api/health không
có; public /health thuộc frontend. UI login theo source hiện tại chưa nối backend.
Abort/undo/failure tests chỉ sau duyệt lab. Abort không revert Git. Tắt feature CD khi
xử lý sự cố, review khôi phục image trên FEATURE branch rồi reconcile Git/cluster;
không chỉ undo khi Git vẫn trỏ image lỗi. Script chặn thay revision khác đang pause/
abort; không clear gate để ép pass. Analysis/auto-abort đợi template thật của Minh.

## 10. Danh sách minh chứng cần chụp

| ID | Minh chứng thật |
|---|---|
| E01 | Account test, core plan/apply, nodes/controllers Ready (che định danh khi cần) |
| E02 | Add-ons plan/apply, namespace/Pods/Services/endpoints, CI principal can-i |
| E03 | LB hostname, frontend V1 và /api/posts có demo data |
| E04 | Backend feature run: full test, source SHA, Docker/ECR publish |
| E05 | Frontend feature run: build, source SHA, Docker/ECR publish |
| E06 | ECR lab immutable tags; feature Git image diff và main không đổi |
| E07 | Environment approval, preflight/server dry-run/deploy/public smoke |
| E08 | Canary 10/30/60/100 và traffic đo theo revision |
| E09–E10 | Analysis pass/fail: BLOCKED tới khi có template thật |
| E11 | Active/preview khác revision: image/hash/selector và preview request |
| E12 | Promote frontend, active selector/request chuyển revision |
| E13 | Abort/rollback được duyệt, Git/cluster khớp và request phục vụ lại |
| E14 | CI negative: fail test/build thì không publish/update/deploy |
| E15 | Cleanup lab được duyệt, không đụng shared dev state |

Không chụp Secrets/kubeconfig/state/plan JSON hoặc credential output. Cloud evidence
hiện NOT RUN. Cleanup được duyệt riêng: xử lý add-ons/ELB trước core/VPC, không tự destroy.
