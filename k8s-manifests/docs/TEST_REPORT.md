# TEST_REPORT — dev chung và OIDC

04/12/2026 (Asia/Saigon). Kiểm thử trong working tree local. Không AWS account API,
Terraform apply/destroy/state mv/state rm/import, GitHub write/trigger hoặc push remote.
Các commit/push của writer tests chỉ diễn ra trong temporary bare repositories fixtures.

## Kết quả thực tế

| Kiểm tra | Cách thực hiện | Kết quả |
|---|---|---|
| Terraform format | `terraform fmt -recursive terraform`, `fmt -check -recursive terraform` | PASS |
| Terraform Core | Init backend=false/lockfile=readonly và validate trong source-only scratch | PASS |
| Terraform Add-ons | Cùng phương pháp, không copy state/tfvars/.terraform | PASS |
| Terraform tests | `terraform test` trong scratch, mock_provider AWS, command=plan | PASS, 10 runs |
| Workflow syntax | Actionlint 1.7.12 trên cả backend/frontend/infrastructure workflows | PASS |
| App manifests/contracts | `python -B k8s-manifests/tests/validate.py` | PASS, 11 objects và hai app workflow contracts |
| Python regression | unittest discover `test_*.py` | PASS, 76 tests |
| IAM policies | validate_policies.py với fixture account 123456789012, không --aws-profile | PASS, 55 authorization cases + action/resource/condition reference + quotas |
| Kubernetes schemas | Kubeconform 0.8.0, strict Kubernetes 1.34.0 | PASS, 9 standard source objects, 0 invalid/error/skipped |
| RBAC schemas | EKS deployer và monitoring RBAC | PASS, 12 objects, 0 invalid/error/skipped |
| Rendered schemas | Render main fixture rồi cùng schema checks | PASS, 9 standard objects + 2 Rollouts |
| Rollout schemas | Pinned Argo Rollouts v1.7.2 CRD, jsonschema unknown fields rejected | PASS, cả source và rendered |
| Jest/seed regression guards | Node --test, Jest trong dependency install tạm đã có | PASS, 10 tests |
| Helpers và Python syntax | AST parse; smoke dev input/snapshot trong fixture tạm, wrong account/overwrite guards | PASS |
| Tài liệu bàn giao | Kiểm tra links và inventory so với working tree | PASS, 76 paths; audit có sẵn được loại trừ |
| Diff whitespace | `git diff --check` | PASS sau chuẩn hóa EOF của guide |

Terraform CLI 1.17.1 Windows AMD64. Provider locks AWS 5.100.0, Helm 2.17.0,
Kubernetes 2.38.0 được giữ lại. Helper `tests/check_terraform.py` chỉ copy .tf,
.tftest.hcl/lockfiles và access templates, init backend=false, validate và test mock;
loại AWS_/TF_VAR_/TF_DATA_DIR/TF_WORKSPACE overrides trong subprocess. Provider cache
đã có ở thư mục tạm được tái sử dụng, không cài công cụ toàn hệ thống.

Schema CRD SHA256:
`11dadf348af80aa67b0a139f440427974c02a6ec76d473841ebdc21af66d6cee`.
Render fixture account 123456789012 và SHA 40 ký tự a chỉ là dữ liệu test, không image
thật. Schema checks tải public schemas; IAM validator tải AWS Service Authorization
Reference public. Không phải gọi AWS APIs của account hay kiểm tra credentials thật.

## Phạm vi regression

Terraform tests kiểm tra shared VPC/cluster identity, reused OIDC provider không bị
quản lý lại, exact repo/Environment/audience, hai roles/attachments riêng, ECR ARNs,
EKS entries chỉ provisioner/deployer và chỉ provisioner cluster-admin. Negative plans
kiểm tra wrong provisioner/OIDC account, CIDR sai, wildcard repository. Module runs
kiểm tra ECR names/immutable/scan/untagged-only retention và subnet single/multi/no-NAT.

Python tests kiểm main-only cloud/writer, PR/feature/unknown event chỉ checks, tag/ref
mismatch bị từ chối, fingerprint account mismatch, branch protection denial không force
push, race retry/stale source/no-diff/dirty-file/ancestry/bootstrap/image scalar editing.
Mutation tests chặn mất main/PR gate, sai Environment, cấp OIDC cho untrusted CI, manifest
trigger loop và Git write toàn workflow. IAM tests tách Publisher push khỏi Deployer
read/deploy, deny provisioning/escalation/delete images, wrong region/account/repo/cluster,
kiểm regenerated templates/boundaries/trust example. Existing render/preflight/pause,
seed-no-delete và preview proxy tests vẫn được giữ.

Jest guard tests chạy cả các failure/skipped/empty/abrupt-exit fixtures để chứng minh
teardown process.exit(0) không tạo pass giả. Seed tests từ chối host ngoài/credentials/
application database/options trước khi load mongoose hoặc kết nối DB.

Lần chạy mock test đầu gặp assertion dùng role ARN computed chưa known ở plan; đổi
assertion sang tên role distinct đã known, giữ command=plan/mock, chạy lại pass. Không
chuyển sang apply hoặc bỏ qua lỗi. Các kết quả cuối ở bảng là sau chỉnh sửa liên quan.

## Chưa chạy / không suy diễn từ local tests

- AWS Terraform plan với state thật, apply/destroy; IAM Simulator/Access Analyzer với
  AWS profile; effective IAM/SCP/resource policies và EKS access thật: NOT RUN.
- GitHub Settings, Environment approvals/main restrictions, OIDC token assume-role,
  workflows trên GitHub, ECR Docker build/push và manifest writer thật: NOT RUN.
- EKS preflight/server dry-run/apply, node/controller/LB/runtime smoke, measured Canary
  traffic, Blue-Green promote/abort/rollback và cleanup: NOT RUN.
- Full backend npm test với MongoDB, frontend production build và Docker image smoke
  không chạy lại: app/Dockerfiles không thay đổi; đây vẫn là quality gates trên Actions,
  không dùng 10 guard fixtures để thay kết quả integration app.
- Automatic AnalysisRun/auto-abort: chờ tích hợp Monitoring đã có trên origin/main vào nhánh hiện tại.

Không đọc state/credentials/kubeconfig hoặc .env thật. Chỉ kiểm tra tồn tại ở các tên
state chuẩn cũ/mới trong checkout, đều absent; không kết luận state ngoài repo hay AWS
trống. Audit có sẵn CI_CD_ARCHITECTURE_AUDIT.md giữ nguyên, không phải report test mới.

## Final review bổ sung: networking, secrets và khả năng commit

Phạm vi cuối vẫn là dev thống nhất/OIDC trên feat/eks-argo-rollouts-cicd; không tích hợp
origin/main và không sửa Monitoring. Có 3 lỗi thuộc phạm vi hiện tại đã sửa:

- Root .gitignore dùng inline comments trên patterns *.tfvars và example exception:
  Git coi comment là một phần pattern nên private.tfvars không bị ignore. Đã tách comment,
  ignore tfvars/tfvars.json/plan files trên toàn repo và .env variants, giữ sample/examples
  cùng provider locks để review. Hai regression tests dùng git check-ignore -z, không
  tạo secret files hoặc sửa index; null-delimited input tránh lỗi CRLF trên Windows.
- cloud.py trước đây đi thẳng từ DescribeCluster tới kubectl nên timeout 443 khó phân
  biệt với auth. Thêm endpoint_probe DNS/TCP/TLS verified bằng cluster CA, không tự đổi
  endpoint/CIDRs/SG hoặc tắt TLS. Sáu mocked tests kiểm DNS, timeout, CA/TLS, HTTPS và retry.
  Test probe PASS là mock, không xác minh reachability thực của runner hoặc root cause cũ.
- Hai deploy jobs dùng always(), có thể tiếp tục sau khi user cancel workflow. Đổi sang
  !cancelled(), vẫn cho deploy-existing chạy khi manifest bị skip nhưng không cố deploy
  run đã hủy. Contract validator và negative test chặn việc đưa always() trở lại.

Final checks đã chạy lại sau sửa: 76/76 Python regression (45.295s), cả hai Terraform
roots validate trong source-only scratch, 10/10 mocked Terraform runs, fmt-check,
Actionlint cả ba workflows, 55 IAM authorization/reference/quota cases và diff-check.
Infra workflow đã thêm path .gitignore và chạy regression ignore rules, vẫn read-only,
không Environment/AWS/OIDC permissions. GitHub Settings cuối giữ nguyên bảng RUNBOOK mục 5.
Không có thay đổi IAM/OIDC policy hoặc CIDRs trong lượt final này.

### Rà soát secrets đã thực hiện

Gitleaks 8.30.1 Windows AMD64 tải từ official release, xác minh checksum upstream, chỉ
đặt executable/config ở TEMP. Dùng default rules, ignore-gitleaks-allow, empty ignore list,
redact=100 và capture report vào memory. Chỉ metadata RuleID/path/line/commit được giữ;
không in Match/Secret, không ghi raw secret report vào repo. Kiểm tra bổ sung sensitive
Terraform variable defaults vì password yếu có thể không đạt ngưỡng entropy của scanner.

| Phạm vi | Coverage | Kết quả |
|---|---|---|
| Git lịch sử all refs + reflog | 14 commits; git log all/reflog/full-history | Không có detector finding |
| Nội dung đối tượng Git local, kể cả unreachable blobs | 375 blobs: 374 text và 1 binary; text chạy qua stdin trong memory | 3 findings generic-api-key, đều là checksum snapshot |
| Commit/tag object metadata | 14 objects | Không có detector finding |
| Working tree, gồm local ignored config/report | 331 text files lúc scan | 3 findings generic-api-key, đều ở ignored protected-source-sha256.json |
| Sensitive Terraform defaults | Working tree và mọi text blob local | Working tree không còn; lịch sử còn default grafana_admin_password |
| Đối chiếu remote refs | Read-only ls-remote: 4 branch/tag refs được advertised | Tất cả đã có cùng SHA ở local; không fetch/pull |

Ba findings trên snapshot và ba trên blob Git cùng chỉ tới các bản ghi SHA256 64 ký tự
cho source files; đã kiểm tra cấu trúc mà không hiển thị giá trị. Đây là false positives,
không thêm allowlist chung để che chúng. Không phát hiện AWS/GitHub credential theo
scanner/rules trong phạm vi này. Các file .env.sample trong lịch sử được inventory;
không có real .env, tfstate, tfvars, PEM/key hoặc kubeconfig theo tên trong reachable
history được inventory. Tên file không đủ chứng minh nội dung an toàn; detector content
scan và kiểm tra supplemental được dùng song song.

Giới hạn: không chứng minh mọi secret tùy biến/encoded/encrypted đều được nhận diện,
không decode nội dung binary asset; dependency/cache/runtime DB directories (.git,
node_modules, .terraform, __pycache__, .venv/venv, dist/coverage, local Mongo DB dirs) không
được quét như source working tree. .git object content được quét riêng như trên. Không
truy cập credential stores ngoài repo, hidden GitHub PR refs/forks/caches, Actions logs,
cloud state hoặc thử hiệu lực credentials. Rà soát không phải penetration test hay
chứng nhận toàn repository không có secrets.

Finding lịch sử cần operator xử lý: default Grafana yếu vẫn có trong blob lịch sử
của terraform/environments/dev/variables.tf và các public branch heads đã inventory,
bao gồm origin/main. Source dev mới đã bỏ default. Nếu từng dùng giá trị đó trên Grafana,
phải rotation bằng phiên quản trị trước tiếp tục công khai/triển khai; không coi xóa dòng
ở commit mới là xóa exposure cũ. Không in giá trị, không tự reset password hoặc rewrite
history/force push. Cần owner quyết định xử lý lịch sử riêng nếu giá trị từng là credential.

### Kết luận nguồn local

Các checks cần thiết cho thay đổi dev/OIDC hiện tại pass; source đủ điều kiện cho user
review/stage/commit có chọn lọc, không có blocker code local đã biết từ Monitoring.
Không đồng nghĩa đủ điều kiện deploy thật. RUNBOOK mục 11–12 ghi networking đề xuất,
EKS 1.34 extended-support cost, state/provider/Settings/credential rotation prerequisites;
PROGRESS_AND_NEXT_STEPS.md ghi checklist Monitoring cho giai đoạn tích hợp sau.
Agent không stage/commit/push/merge/rebase/stash/pull hoặc thay AWS/GitHub Settings.

Đã đối chiếu source actions/checkout tại SHA đang pin: persist-credentials hỗ trợ
includeIf cho Git worktrees, phù hợp latest_tree của writer. Đây là kiểm tra source,
không thay cho kiểm thử token/Branch Protection trên GitHub thật.
[Pinned checkout auth helper](https://github.com/actions/checkout/blob/d23441a48e516b6c34aea4fa41551a30e30af803/src/git-auth-helper.ts#L346),
[GitHub cancellation semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-cancellation).
