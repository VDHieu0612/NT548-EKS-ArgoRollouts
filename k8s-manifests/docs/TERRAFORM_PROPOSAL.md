# Terraform review — dev chung Core/Add-ons

Cập nhật 04/12/2026. Theo quyết định nhóm: bỏ cấu hình feature riêng, giữ một EKS trên
AWS Personal, VPC 10.0.0.0/16, ECR nt548/backend và nt548/frontend. Chỉ thay source local;
không thao tác state, AWS hoặc Git remote.

## So sánh cấu hình

| Phần | Dev trước | Feature cải tiến | Dev hiện tại |
|---|---|---|---|
| Root/state | Một root, implicit terraform.tfstate | Core/Add-ons tách, hai local states | dev/core/dev-core.tfstate và dev/addons/dev-addons.tfstate |
| Network | 10.0.0.0/16 | Lab 10.48.0.0/16 | 10.0.0.0/16; public .1/.2, private .10/.20 /24 |
| Names | nt548-dev-cluster, nt548/* | Cluster/ECR prefix riêng | Giữ tên dev/ECR đã thống nhất |
| EKS auth | CONFIG_MAP/creator admin | API_AND_CONFIG_MAP, entries rõ | Giữ cơ chế feature; provisioner admin, chỉ deployer vào group |
| CI IAM | Chưa có trong root dev | Một role/user dùng chung publisher+deployer, STS issuer | Hai roles OIDC/boundaries tách, exact repo/environment/audience |
| ECR | Mutable và count-based expiry | Immutable, chỉ untagged 7 ngày | Giữ immutable/rollback retention; không force delete |
| Helm | Gộp với AWS root | Tách, timeout/wait, password validation/YAML encoding | Giữ tách Add-ons; password không default |
| Guards | Ít kiểm tra input | Account allowlist, IAM ARN, CIDRs, cluster ownership | Giữ và chuyển sang tên dev/main; account/workspace guard Add-ons |

Provider locks giữ AWS 5.100.0, Helm 2.17.0, Kubernetes 2.38.0. Kubernetes 1.34,
AL2023 AMD64, node sizes/count, chart pins, single NAT và VPC fixes single/multi/no-NAT
được tái sử dụng. Không đổi source app, Dockerfiles, thêm Argo CD, PVC hoặc analysis giả.

## IAM/OIDC và quyền quản trị

Publisher chỉ được ECR token/upload/PutImage/describe hai repos. Deployer chỉ
DescribeCluster đúng cluster và DescribeImages đúng hai repos; EKS RBAC giới hạn app,
đọc preflight ở cluster/controller namespaces. Publisher không EKS Access Entry.
Mỗi role gắn đúng một policy, dùng policy đó làm permissions boundary; không hợp
nhất lại quyền hoặc dùng provisioner credentials trong CI.

Core tạo GitHub provider khi input existing_github_oidc_provider_arn=null; nếu provider
account-wide đã có, truyền ARN để tham chiếu mà không quản lý/xóa. Trust StringEquals
`repo:VDHieu0612@181483534/NT548-EKS-ArgoRollouts@1460299634:environment:dev-publish`
hoặc cùng prefix với suffix `dev-deploy`, audience `sts.amazonaws.com`.
`github_repository` giữ tên OWNER/REPOSITORY; hai biến string `github_repository_owner_id`
và `github_repository_id` tạo immutable subject (sửa ngày 05/12/2026 theo CloudTrail).
Environment branch restrictions main là điều kiện vận hành bắt buộc. Cập nhật trust
trên state đang chạy theo RUNBOOK mục 4.0, không tạo lại stack/roles.

Core chứa IAM/OIDC/access-entry mutations, vẫn do admin đáng tin cậy thực hiện; bộ
provisioner guardrails không cho tự cấp IAM/access quyền. iam-personal đã đổi inventory
sang dev, bỏ credential issuer/boundary chung và giữ deny/PassRole/tag/region guards.
Bootstrap policy cho phép quản lý đúng provider và boundaries nhưng không kiểm soát được
nội dung policy/trust JSON; không giao cho principal không đáng tin cậy.

## State và ECR: quyết định phải thực hiện riêng

Đã kiểm tra tồn tại các tên state chuẩn trong repo, không thấy; không đọc state hoặc
xác minh AWS/outside checkout. Không tự migrate/import hoặc kết luận cloud trống.
Dev cũ gộp Helm có thể còn state ở nơi khác; feature đã từng triển khai cũng cần đối
chiếu state có thẩm quyền. New root không tự nhận resources cũ dù giữ tên. Tạo mới vào
account có nt548/* sẵn sẽ conflict; không xóa ECR/images để vượt lỗi.

Khi phát hiện ownership cũ, trình admin bản kiểm kê + backup + phương án migrate/import
được review, hoặc cleanup được duyệt rồi provision lại. Chưa cung cấp moved blocks vì
chúng không tự chuyển resources giữa các backend/root khác nhau; không có state command
nào được chạy. Thứ tự ECR frontend/backend giữ như dev ban đầu để tránh đảo index.

Local backend không có S3 state key. Add-ons đọc ../core/dev-core.tfstate cố định,
workspace default; không dùng workspace/checkout khác để tạo thêm stack cùng names.
Nhóm chỉ vận hành một state set, backup có kiểm soát; state/plan Add-ons có thể chứa
Grafana password. Không nâng cấp backend chung ngoài phạm vi này.

## Thứ tự và kiểm tra

Core plan/review/apply trước Add-ons plan/review/apply. Destroy ứng dụng trước Add-ons,
chờ LoadBalancer cleanup rồi Core; nonempty ECR cần quyết định retention/cleanup riêng.
Provider được tham chiếu không bị destroy; provider do Core tạo phải review consumers
trước destroy. Chi tiết commands/manual tasks: [RUNBOOK](RUNBOOK.md).

Fmt, validate trong scratch/backend=false và mocked Terraform tests được ghi ở
[TEST_REPORT](TEST_REPORT.md). Không dùng kết quả đó để xác nhận IAM thực tế, quota,
network, OIDC token, runtime controllers hoặc triển khai AWS.
