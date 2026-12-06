# TEST_REPORT — tích hợp Monitoring với Dev/OIDC

## Sửa Manifest Writer và bổ sung recovery/rebuild V1 — 06/12/2026

Nhánh local `fix/manifest-writer-image-validation`, baseline `00b8948`. Review nguồn
tham chiếu nằm trong `temp/REVIEW.txt`, `temp/OPERATIONS.txt`, `temp/review_tests.py`.
Hai tài liệu review ngày 05/12 được giữ như bằng chứng lịch sử; code và hướng dẫn mới
ở git_writer.py và RUNBOOK mục 4.2/7.1 mới là trạng thái sau sửa. Operator xác nhận AWS
đã destroy sau V1; phiên này không triển khai lại AWS hoặc xác nhận cluster Healthy mới.

### Nguyên nhân và thay đổi production

CLI kiểm receipt dựng từ config nhưng trước đây dùng trực tiếp explicit `--image`.
Updater chỉ ràng buộc một account ID 12 chữ số bất kỳ, nên URI khác account vẫn có thể
qua CLI với receipt của account trong config. Regression CLI thật trước sửa tái hiện
exit 0; sau sửa URI sai bị từ chối và HEAD của remote tạm giữ nguyên.

git_writer.main(argv=None) nay dùng production `image_sha()` trước write_manifest:
AWS account, region, repository/component phải khớp config; full image SHA phải bằng
`--source-sha`. Explicit image rỗng không còn fallback sang default. Receipt/branch/
event, ancestry, stale-tooling, targeted edit và bounded/non-force push guards giữ nguyên.
Workflow không truyền explicit image vẫn tương thích; không sửa YAML workflows.

### Regression được đưa vào suite chính thức

- `writer_fixture.py` dùng chung cho writer, CLI và publish tests; tận dụng
  `manifest_fixture.manifest_tree()` để lấy cấu trúc đầy đủ của cả sáu manifests, gán
  account/tag giả theo đúng container. Giữ fixtures độc lập với deployed image/tag.
- Git repos/remotes/commit/push chỉ trong TemporaryDirectory. Strip ambient AWS/Git
  config, không kế thừa runner command-file paths; Git chỉ cho file transport.
- `test_writer_validation.py`: valid default/explicit paths cho cả hai components;
  sai account/region/repository/component/SHA, tag ngắn/latest/digest/rỗng/newline,
  config/receipt sai phải dừng trước write_manifest. CLI thật xác minh remote/output
  không thay đổi khi bị từ chối; server pre-receive hook thật kiểm push denied.
- `test_git_writer.py`: các assertions cũ giữ nguyên; concurrent update nay chạy CLI
  Frontend thật trước Backend push, rồi kiểm retry giữ cả hai. Thêm case main advance
  liên tục hết đúng ba attempts, không force push hoặc ghi stale manifest.
- `test_release_publish.py`: git archive/extraction thật nhưng AWS/Docker strict mocks;
  kiểm loại .env/node_modules/coverage/data/db, platform/revision/tag, publisher receipt
  và CLI writer. Main đổi source trong publish -> writer stale reject. Post-push verify
  fail -> chưa có receipt dù đã push giả lập; retry gặp tag tồn tại không build/push lại.
- Các test deploy failure sau writer/Monitoring đã có trong suite và review fixtures
  được tận dụng, không nhân bản toàn bộ 17 review scenarios thành unit tests trùng lặp.
- `temp/review_tests.py` đổi reproducer sang yêu cầu reject cross-account URI và giữ
  nguyên remote. Bộ này vẫn là review supplement, không phụ thuộc trong CI chính thức.

Suite chính tăng từ 130 lên **142 tests** (12 mới). Không xóa/skip tests hoặc giảm
assertions để làm CI pass. Code/fixtures dùng APIs tương thích Python 3.10.

### Kết quả chạy local

| Kiểm tra | Kết quả |
|---|---|
| Full Python suites, Windows/Python 3.10 | 142 application/CI + 30 Monitoring PASS, không failure/error/skip |
| Full Python suites, Linux/Python 3.12.3, Docker non-root, network none | 142 + 30 PASS, không failure/error/skip |
| Supplement `python -B temp/review_tests.py` | 17/17 PASS; reproducer lỗi cũ nay xác nhận reject |
| `check_terraform.py` | Core/Add-ons validate PASS; 20/20 mocked plan tests PASS; fmt PASS |
| `validate.py`, Actionlint 1.7.12 | 11 object/contracts và ba workflows PASS |
| `schema_check.py`, kubeconform 0.8.0, pinned Rollouts CRD | 24 standard resources và hai Rollouts PASS |
| `validate_monitoring.py --schemas` | Contracts và hai pinned Monitoring CRD schemas PASS |
| `promql_test.py`, Prometheus v2.53.1 | 17 expressions và 17 scenarios PASS |
| `k6_smoke_test.py`, k6 0.54.0 | 5/5 cases PASS |
| `git diff --check` | PASS |

Hai Python suites chạy bằng harness `run_context_matrix.py --child`, chặn unmocked
external process ngoài Git/Python và remote connections ngoài loopback. Linux dùng
bản sao source không có state/tfvars/credentials; mount source read-only, copy vào thư
mục do container user sở hữu rồi Git init local. Container cài đúng requirements.txt
trong venv trước khi chạy tests với network none. Lần thử container ban đầu thiếu yaml
và ownership Git đã được xử lý ở môi trường test, không sửa/nới guards production.
Terraform helper chỉ init backend=false/validate và mocked plans trong scratch copy.

### Recovery, tái triển khai và giới hạn

RUNBOOK 7.1 phân biệt publish fail trước/sau push, outputs còn/không còn, writer bị
denied/stale và deploy fail trước/sau apply. Dùng failed-job/writer retry khi publish
đã success; nếu image tồn tại nhưng chưa có receipt thì dùng reviewed manifest PR
hoặc source commit mới. Không Re-run all/publish lại cùng immutable tag, không coi
deploy-existing là cơ chế cập nhật Git từ ECR; không xây dựng recovery workflow mới.

RUNBOOK 4.2 yêu cầu giữ main/source app V1, tái dựng Core -> Add-ons -> Monitoring,
xuất outputs mới, publish hai V1, cập nhật manifest PR và deploy-existing tới Healthy
trước khi merge Backend V2. Chỉ nghiệm thu automatic Writer khi Hiếu xác nhận Settings.
Không sửa app, Monitoring, Terraform, IAM/OIDC/RBAC, image references hoặc Settings.
Chưa kiểm chứng token/branch policy trên GitHub, ECR publish hay EKS deploy sau rebuild;
CI local không thay thế nghiệm thu cloud. Không commit/push/merge repository thật.

## Sửa fixtures sau Bootstrap V1 — 05/12/2026

Nhánh `chore/bootstrap-v1-images`, baseline `613bbaa` (`chore(deploy): bootstrap V1
image references`). Chạy local toàn bộ suite trước sửa tái hiện chính xác:
`Ran 111 tests; FAILED (failures=3, errors=1)`.

### Nguyên nhân từng lỗi

`test_cloud.cfg()` dùng account giả `123456789012` và SHA `a` lặp 40 ký tự, nhưng
RenderTests gọi `render(cfg())` với root mặc định là checkout thật.
DeploymentSequenceTests cũng mock `latest_tree` trả về checkout thật. Sau Bootstrap,
hai Rollouts đã chứa ECR URI account `536202634095`, SHA
`caa86403651788e8fe5da52adff6cb4b42cbe13e`.
Renderer chỉ lấy image từ config khi source là đúng placeholder; image đã commit
là nguồn có thẩm quyền. Vì vậy `image_sha()` từ chối account mismatch trước các
stage mà tests định kiểm tra. Image thật vẫn có SHA hợp lệ; lỗi nằm ở fixtures.

| Test | Trước sửa | Nhánh kiểm tra bị chặn |
|---|---|---|
| `RenderTests.test_complete_environment_has_no_tokens_and_revision_matches_image` | Error: `backend: expected configured ECR URI with a full Git SHA tag.` | Không render được output hợp lệ để kiểm APP_VERSION |
| `RenderTests.test_auth_uri_cannot_be_accidentally_rendered_into_plain_env` | Failure: mong `Secret-based`, nhận lỗi ECR ở trên | Chưa tới kiểm URI MongoDB |
| `DeploymentSequenceTests.test_missing_monitoring_prevents_any_application_apply` | Failure: mong `monitoring missing`, nhận lỗi ECR ở trên | Chưa tới Monitoring preflight mock |
| `DeploymentSequenceTests.test_evidence_failure_fails_job_without_promote_undo_or_monitoring_writes` | Failure: mong `no canary traffic`, nhận lỗi ECR ở trên | Chưa tới apply/smoke/evidence mocks |

Ngoài bốn lỗi, test thiếu `FRONTEND_IMAGE` trước sửa có thể pass vì chỉ bắt
`ValueError`, nhưng thực chất lỗi ở backend account. Assertion nay yêu cầu đúng lỗi
component bị thiếu (cả backend/frontend) và source fixture phải còn placeholder.

### Thay đổi và regression coverage

- Thêm `tests/manifest_fixture.py`: context manager tạo sáu manifests trong thư mục
  tạm, giữ cấu trúc từ source, chọn image theo tên container và chuẩn hóa APP_VERSION.
  Ba trạng thái rõ ràng: `pre-bootstrap`, `post-bootstrap`, `post-release`. Trạng thái
  release dùng hai SHA giả khác V1 và khác nhau giữa backend/frontend để phát hiện
  trường hợp dùng nhầm image hoặc giữ APP_VERSION cũ.
  Không thay text theo account/tag/placeholder đang có; không ghi vào checkout.
- `cfg()` chuyển từ test_cloud sang manifest_fixture để các test dùng chung cấu hình
  giả; test_branch_policy và test_monitoring_integration không còn import fixture từ
  một test module khác. Không đưa account/SHA thật vào unit tests.
- RenderTests truyền root tạm vào renderer thật; DeploymentSequenceTests trả root
  tạm qua latest_tree mock. Không mock/bỏ qua `render()`, `image_sha()` hoặc branch guard.
- Các kiểm tra render thành công, MongoDB URI, account mismatch, Monitoring preflight
  và evidence failure đều chạy ở cả ba trạng thái.
- Năm regression tests mới: committed images thắng bootstrap config (cả khi config
  thiếu images hoặc chứa tags cũ/mới khác); ECR/Git SHA sai vẫn bị từ chối ở cả ba trạng thái;
  configured ECR URI sai vẫn bị từ chối; fixture hoạt động từ cả ba source states với
  account khác, kiểm ma trận 3x3 và giữ nguyên bytes source; deploy thành công chỉ ghi
  sau toàn bộ năm server dry-runs, không tự promote/undo.
- Các negative image cases bao gồm sai account, region, repository/component, SHA
  ngắn, latest, SHA viết hoa/ký tự không hex, thiếu tag và digest thay cho full Git SHA.

Rà toàn bộ hai Python suites: chỉ RenderTests và DeploymentSequenceTests dùng checkout
thật làm input image cho renderer dưới config giả. Git writer/image updater đã dùng
temporary Git repos với account/tags tự sinh; contract và Monitoring validator tests
chỉ phụ thuộc cấu trúc manifests, không ràng buộc image account/tag hiện tại. IAM/OIDC
và input-generator tests kiểm contracts tương ứng, không suy account từ Rollout images.
Các tests còn lại dùng mocks hoặc HTTP loopback. Không tìm thêm giả định account/tag
triển khai cần sửa ngoài các fixtures trên.

Production scripts, workflows/permissions, IAM, Terraform và Monitoring source giữ
nguyên. Không xóa/skip tests hoặc nới production validation. Hai Rollout manifests
giữ nguyên từng byte và hai image references Bootstrap V1. Không thao tác AWS,
Terraform apply/destroy, Git commit/push/merge trên repository đang làm việc.
Các Git operations và deployment calls trong tests thuộc disposable fixtures/mocks.

### Các bước Infrastructure CI đã chạy local

Python 3.10, PyYAML 6.0.3 và jsonschema 4.25.1 trên Windows; Docker Linux chạy các
images pinned giống workflow cho PromQL/k6. Không gọi AWS account hoặc cluster thật.

| Bước | Kết quả |
|---|---|
| `unittest discover -s k8s-manifests/tests -p 'test_*.py'` | 116/116 PASS, tăng 5 tests từ baseline; không skip |
| `unittest discover -s monitoring/tests -p 'test_*.py'` | 30/30 PASS; không skip |
| `run_context_matrix.py` | 5/5 contexts PASS: local, feature_push, main_push, pull_request, workflow_dispatch; mỗi context 116 + 30 tests, 0 failures/errors/skips |
| `check_terraform.py` (source-only scratch copy, provider cache local) | Core/Add-ons validate PASS; 20/20 mocked plan tests PASS; fmt PASS |
| `validate.py` | 11 objects và hai workflow contracts PASS |
| Actionlint 1.7.12 trên cả ba workflows | PASS |
| `schema_check.py`, kubeconform 0.8.0, pinned Rollouts v1.7.2 CRD | 24 standard resources và hai Rollouts PASS; không skip/error |
| `validate_monitoring.py --schemas` | Monitoring contracts, 12-panel dashboard và hai pinned CRD schemas PASS |
| `promql_test.py`, Prometheus v2.53.1 | 17 expressions và 17 scenarios PASS |
| `k6_smoke_test.py`, k6 0.54.0 | 5/5 cases PASS, gồm success, error threshold và input caps |
| `git diff --check` | PASS |

Matrix kiểm runner command files giữ nguyên và chặn subprocess ngoài Git/Python,
kết nối ngoài loopback nếu chưa mock. Logs của lượt hoàn tất nằm tại
`%TEMP%/nt548-context-logs-sq4jjzn0/`, gồm `results.json` và năm logs theo context.
Đây là kết quả chạy local; không trigger/rerun GitHub Actions bằng commit/push.

Lệnh tái chạy Python suites và runner-context matrix:

```powershell
python -B -m unittest discover -s k8s-manifests/tests -p 'test_*.py' -v
python -B -m unittest discover -s monitoring/tests -p 'test_*.py' -v
python -B k8s-manifests/tests/run_context_matrix.py
```

Danh sách file sửa: `tests/manifest_fixture.py` (mới), `tests/test_cloud.py`,
`tests/test_monitoring_integration.py`, `tests/test_branch_policy.py` và report này.
Các đường dẫn `tests/` trong danh sách thuộc `k8s-manifests/`.

## Sửa test isolation trên Pull Request — 04/12/2026

Baseline `8be9f1a` gồm cả Terraform cross-platform checksums và PromQL Docker permissions
đã pass. Đợt này chỉ thay Python tests/test fixtures/test harness và report này. Không
sửa security guard, production scripts, workflows/permissions, IAM/OIDC, Terraform/locks,
Monitoring source/policies hoặc kiến trúc. Không AWS, Kubernetes thật, merge main,
commit/push hoặc sửa GitHub environment ở cấp workflow.

### Nguyên nhân chính xác của 4 failures

Đã chạy lại source trước sửa dưới context PR giả lập: 97 tests, đúng 4 failures, không
errors. `common.deployment_branch()` kiểm event trước ref và trước mọi cloud boundary.
Hai fixture chỉ patch `GITHUB_REF=''`, vẫn kế thừa `GITHUB_EVENT_NAME=pull_request`.
Guard vì thế từ chối đúng với `Only main push or workflow_dispatch may perform cloud
operations.`, trước khi test tới nhánh lỗi đang muốn kiểm chứng.

| Test trước sửa | Nhánh cần kiểm tra | Kết quả thực khi ambient event là PR |
|---|---|---|
| test_cloud.CloudGuardTests.test_ecr_denied_does_not_get_treated_as_absent_image | ECR read denied → Cannot establish | Event guard từ chối trước aws_identity/ECR mock |
| test_cloud.CloudGuardTests.test_ecr_existing_tag_blocks_docker_and_push | Image SHA đã tồn tại → already exists | Event guard từ chối trước ECR mock |
| test_monitoring_integration.DeploymentSequenceTests.test_evidence_failure_fails_job_without_promote_undo_or_monitoring_writes | Sau apply/smoke → no canary traffic | Event guard từ chối trước latest_tree/cluster/preflight |
| test_monitoring_integration.DeploymentSequenceTests.test_missing_monitoring_prevents_any_application_apply | Monitoring preflight → monitoring missing | Event guard từ chối trước preflight mock |

Feature push có event push nên không lộ lỗi kế thừa event. Không sửa production guard
để làm test qua. Full before-fix PR run: `Ran 97 tests in 77.035s; FAILED (failures=4)`.

### Phạm vi sửa và rà soát toàn bộ tests

- `github_fixture.py`: context manager test-only dùng patch.dict(clear=True), loại mọi
  GITHUB_*/RUNNER_* kế thừa rồi nạp context tối thiểu rõ ràng. Giữ PATH/TEMP/OS settings
  để Git và HTTP fixtures hoạt động; khôi phục toàn bộ môi trường khi thoát/lỗi. Helper
  đăng ký addCleanup/ExitStack, tương thích Python 3.10, không dùng TestCase.enterContext.
- `test_cloud.py`: CloudGuardTests dùng synthetic main push để tới đúng nhánh ECR mock.
- `test_monitoring_integration.py`: DeploymentSequenceTests.exercise dùng cùng fixture;
  giữ nguyên mocks cloud.run/latest_tree/cluster/preflight/current_rollout/seed/wait/smoke/
  evidence. Vì vậy pipeline errors kiểm chứng được tại đúng stage và không gọi cloud thật.
- `test_branch_policy.py`: context của từng test rõ ràng; ref mismatch phải trả đúng
  Workflow ref, PR event với main ref phải trả đúng Only main push. Trước đây ref test
  có thể pass vì lý do sai khi kế thừa event PR. Thêm main/local/dispatch allowed checks
  và deny tests gọi publish/deploy/cluster thật ở entrypoint nhưng mock mọi boundary.
- `test_git_writer.py`: cô lập cả command-file paths. common.output() có thể ghi vào
  GITHUB_OUTPUT thật nếu kế thừa; writer fixtures nay không chạm runner output/env files.
  Git commits/fetch/push trong regression chỉ thuộc temporary local bare repositories.
- `test_github_fixture.py`: kiểm không ghi command file, giữ PATH, restore cả khi exception
  và local context không kế thừa GITHUB_*/RUNNER_*.
- Rà tất cả test_*.py và environment reads của production helpers: các test render/IAM/
  contract/update-image dùng config/source/temp Git riêng; endpoint probe mock DNS/TCP/TLS,
  Monitoring dùng fake kube/API và HTTP loopback. read_request.operation nhận event/branch
  bằng arguments. Không còn test nào chỉ xóa ref rồi vô tình dùng event thật của runner.

8 tests mới đưa Python regression từ 97 lên 105: 5 branch-policy tests và 3 fixture tests.
Các deny cases bao gồm PR với main ref, feature push với config DEPLOY_BRANCH=main,
feature workflow_dispatch, pull_request_target/schedule/unknown. Cả publish, deploy và
cluster phải raise trước aws_identity/run/latest_tree/endpoint_probe/subprocess; các
mock đó đều assert_not_called. Không mock deployment_branch để bỏ qua security guard.

### Matrix độc lập và kết quả thực tế

`run_context_matrix.py` chạy cả hai Python suites trong subprocess mới cho từng context.
Nó loại ambient GitHub/runner/AWS variables, nạp event/ref/name/head/base giả lập; command
files GITHUB_OUTPUT/ENV/PATH/STATE/STEP_SUMMARY nằm trong sandbox, kiểm không bị sửa. Không
patch workflow thật. Trong child, subprocess ngoài Git/Python và kết nối ngoài loopback
bị fail ngay, để phát hiện cloud boundary chưa mock. Các HTTP loopback và Git fixture
là I/O local có chủ đích, không phải cloud operations.

| Context ngoài suite | GitHub event / ref | App/tooling regression | Monitoring | Command files |
|---|---|---|---|---|
| local | Không GitHub/runner context | PASS 105/105 (4.632s) | PASS 30/30 (1.554s) | Không tạo |
| feature_push | push / refs/heads/feat/fixture | PASS 105/105 (4.669s) | PASS 30/30 (1.470s) | Không đổi |
| main_push | push / refs/heads/main | PASS 105/105 (4.319s) | PASS 30/30 (1.778s) | Không đổi |
| pull_request | pull_request / refs/pull/42/merge, head feat/fixture, base main | PASS 105/105 (4.050s) | PASS 30/30 (1.389s) | Không đổi |
| workflow_dispatch | workflow_dispatch / refs/heads/main | PASS 105/105 (4.161s) | PASS 30/30 (1.495s) | Không đổi |

Matrix chạy Ubuntu 24.04/Python 3.12 trong Linux container, non-root UID:GID 10001:10001.
Không mount Docker socket, AWS config, kubeconfig hoặc credentials; source-only snapshot
không chứa audit/ignored inputs/history. Tổng 675 test executions, 0 failures/errors/
skips; matrix container exit 0. Đây là runtime tests local, chưa phải GitHub PR run thật.

Chạy thêm trên Windows/Python 3.10 với ambient PR: app/tooling 105/105 (103.211s), Monitoring
30/30 (6.053s), 0 failures/errors/skips, có cùng process/network fence. Contracts validate.py
cũng pass 11 objects và hai workflow contracts. AST/diff checks pass; tất cả production
scripts/workflows, IAM/Terraform/locks, Monitoring và audit so với HEAD giữ nguyên.

Lệnh chạy lại local (chỉ test harness, không đặt env trong workflow):

```powershell
python -B k8s-manifests/tests/run_context_matrix.py --log-dir "$env:TEMP/nt548-context-matrix"
```

```bash
python -B k8s-manifests/tests/run_context_matrix.py --log-dir /tmp/nt548-context-matrix
```

Log trước/sau và JSON từng suite được giữ ngoài repo ở thư mục TEMP của phiên kiểm tra.
Không chạy lại AWS/deploy, Terraform hoặc Docker semantics đã pass vì source của các
phần đó không đổi. Giữ các bằng chứng và giới hạn của đợt trước trong các mục bên dưới.
Cần commit/push/rerun PR để xác nhận cả ba workflow thật trên GitHub.

## Bản ghi các đợt kiểm tra trước

## Sửa tương thích CI Linux — 04/12/2026

Baseline `a92c0be` đã có checksums Windows/Linux cho cả hai provider lock files. Đợt
này chỉ sửa `monitoring/tests/promql_test.py`, thêm `test_promql_runner.py` và cập nhật
report này. Không đổi lock files/provider versions, PromQL/scenarios/thresholds, SM/AT,
dashboard, k6 policy hoặc kiến trúc. Không AWS, merge main, commit/push hay GitHub Settings.

### Nguyên nhân đã tái hiện

Python TemporaryDirectory trên Linux tạo directory mode `0700`, owner là runner. Image
`quay.io/prometheus/prometheus:v2.53.1` mặc định `nobody`, UID:GID `65534:65534`. Runner
trong replay là `10001:10001`. Bind mount `:ro` giữ quyền POSIX: nó chặn ghi, không cấp
quyền traverse/read cho UID khác. Vì vậy promtool không stat được syntax-rules.yaml;
chưa tới bước parse PromQL. Đây không phải lỗi cú pháp của 17 expressions.

Bản source trước sửa được chạy trên Linux filesystem thật trong Docker volume (không
mount fixture từ ổ C:). Kết quả đúng lỗi CI: exit 1, `permission denied`. Windows Docker
Desktop chia sẻ file qua lớp filesystem khác nên lượt test Windows trước đây không bộc
lộ ràng buộc owner/mode POSIX này. Không suy rộng rằng mọi backend Docker Desktop đều
bỏ qua Unix permissions.

Tham khảo chính thức: [Python tempfile](https://docs.python.org/3/library/tempfile.html#tempfile.mkdtemp),
[Docker bind mounts](https://docs.docker.com/engine/storage/bind-mounts/),
[Docker container user](https://docs.docker.com/engine/containers/run/#user).

### Cách sửa và kiểm tra least privilege

- POSIX: thêm `--user <os.getuid()>:<os.getgid()>`, dùng đúng identity tạo fixture.
  Runner test vẫn non-root `10001:10001`; không hardcode UID/GID của image hoặc runner.
- Windows: giữ default image user, không gọi getuid/getgid vốn không có trên Python Windows.
- Giữ `--network none`, bind mount `/work:ro`, timeout và truyền exit code lỗi nguyên vẹn.
  Không chmod/chown fixture, không root retry, privileged container, chmod 777 hoặc skip tests.
- Test Linux thêm umask 077: directory vẫn `0700`, cả ba generated YAML files `0600`,
  owner `10001:10001`; promtool check/test rules đều pass. Kiểm tra thực còn xác nhận
  container đọc được private fixture nhưng ghi bị `Read-only file system`.
- Ba regression tests kiểm identity POSIX, Windows không có UID APIs, không đổi mode,
  mount read-only/network none và lỗi được trả lại sau đúng một lần chạy, không nâng quyền.

### Rà các scripts khác

`k6_smoke_test.py` chạy image user k6 `12345:12345`, truyền JS qua stdin (`-i`, run `-`),
không mount temporary directory; không gặp lỗi owner traversal tương tự và không cần sửa.
`cloud.py` gửi Docker build context bằng client/daemon API, không bind mount private
context cho một UID khác. Terraform helper, schema checker, writer/kubeconfig temp files
và executable installer chạy subprocess cùng host identity; không có Docker bind-mount
cross-UID tương tự trong các đường dẫn đó. Không mở rộng quyền cho những scripts này.

### Kết quả thực tế

| Môi trường / kiểm tra | Kết quả |
|---|---|
| Linux bản cũ, image default nobody vs runner 10001, temp 0700 | Tái hiện exit 1 / permission denied như CI |
| Linux bản sửa, temp 0700 và YAML 0600 | PASS 17 expressions / 17 scenarios, không nới mode |
| Linux read-only negative control | Đọc được, ghi bị từ chối bởi read-only filesystem |
| Windows Docker Desktop, promql_test.py | PASS 17 expressions / 17 scenarios |
| Windows k6_smoke_test.py | PASS 5/5, giữ exit 0/99/107 theo từng case |
| Windows Monitoring unittest | PASS 30/30, gồm 3 tests mới |
| Ubuntu replay: Prepare validators | PASS venv + requirements |
| Ubuntu replay: source-only Terraform | PASS validate Core/Add-ons và 10/10 mock plans; checksum Linux từ baseline hợp lệ |
| Ubuntu replay: contracts + regression + tools/lint + schemas | PASS 97/97 tests (4.507s), 11 objects/contracts, Actionlint, 23 standard objects + dashboard ConfigMap, cả hai Rollout CRDs |
| Ubuntu replay: Monitoring contracts/schemas/unit | PASS 30/30 (1.369s), SM/AT pinned CRDs, dashboard 12 panels |
| Ubuntu replay: cuối workflow PromQL + k6 | PASS 17 expressions / 17 scenarios và k6 5/5 sau adapter mạng local bên dưới |
| Source invariants / whitespace | Canonical Monitoring sources, provider locks và audit không đổi; git diff --check PASS |

Replay chạy các `run` commands lấy trực tiếp từ ci-infrastructure.yml, trên Ubuntu 24.04
container/Linux WSL2 kernel, Python 3.12, Terraform 1.17.1, Docker CLI 28.5.1/server 29.7.2.
Tests chạy non-root UID:GID 10001:10001; source/temp trên Linux volume với cùng absolute
path phía Docker daemon để nested bind mounts đọc đúng fixture. Chỉ dùng source snapshot,
không copy audit/ignored inputs/credentials/Git history. Hạ tầng harness chỉ ở TEMP/local
Docker, không thêm workflow/architecture mới. Không dùng --privileged.

Giới hạn replay mạng: lượt cuối đầu tiên PromQL pass nhưng k6 good-traffic case fail
connection refused. Docker Desktop ánh xạ host-gateway thành `192.168.65.254` (Windows
host), trong khi fake HTTP backend của replay chạy trong Linux host network namespace.
Harness local được adapter đúng một đối số host.docker.internal:host-gateway sang gateway
Linux bridge thực `172.17.0.1`, tương ứng đường tới host của Docker native Linux; chạy lại
nguyên step cuối được exit 0, cả 5 k6 cases pass. Adapter chỉ nằm ngoài repo trong harness,
không sửa k6_smoke_test.py, workflow hay Docker daemon settings. Các bước trước đó đã pass
và không phụ thuộc adapter này. Không gọi kết quả đó là GitHub-hosted Actions đã xanh.

Lệnh kiểm tra Linux với permissions chặt hơn sau sửa:

```bash
(umask 077; python -B monitoring/tests/promql_test.py)
python -B monitoring/tests/k6_smoke_test.py
python -B -m unittest discover -s monitoring/tests -p 'test_*.py' -v
```

Kết luận: nguyên nhân quyền truy cập đã tái hiện và sửa; toàn bộ run steps Infrastructure
CI đã được thực thi local trên Linux với giới hạn network harness nêu rõ. Cần commit/push
và rerun trên GitHub runner để xác nhận run thật. Không triển khai AWS hoặc sửa main.

## Bản ghi tích hợp trước đợt sửa CI

Các số liệu ở các mục tiếp theo thuộc lần bàn giao tích hợp trước baseline a92c0be;
số Monitoring tests mới là 30 theo bảng cập nhật phía trên. Lỗi frontend Jest cũ vẫn
được lưu lại, không thuộc Infrastructure CI hay đợt sửa quyền Docker này.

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
